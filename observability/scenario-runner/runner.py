"""Run one bounded experiment at a time against the internal ticketing APIs."""
from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import random
from threading import Lock, Thread
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

SEATS = "http://seat-service:8002/api/v1"
BOOKINGS = "http://booking-service:8001/api/v1/bookings"
SCENARIOS = {"commute", "replay", "contention", "refund"}
CORRIDORS = {"western": 1, "central": 2, "harbour": 3}
runs = deque(maxlen=15)
lock = Lock()


def now():
    return datetime.now(timezone.utc).isoformat()


def call(method, url, cid, body=None, headers=None):
    req = Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                  headers={"Content-Type": "application/json", "X-Correlation-Id": cid, **(headers or {})})
    try:
        response = urlopen(req, timeout=15)
    except HTTPError as exc:
        response = exc
    with response:
        return response.status, json.load(response), response.headers


class ScenarioError(Exception):
    pass


def perform(run, request=call):
    """The only injected fault releases this run's own seat before payment."""
    event = CORRIDORS[run["corridor"]]
    scenario = run["scenario"]
    cid = "demo-" + run["id"]
    started = monotonic()

    def update(**fields):
        with lock:
            run.update(fields)

    def step(label, status, outcome):
        with lock:
            run["steps"].append({"label": label, "http": status, "outcome": outcome,
                                 "elapsedMs": round((monotonic() - started) * 1000)})

    def require(ok, message):
        if not ok:
            raise ScenarioError(message)

    try:
        status, seats, _ = request("GET", f"{SEATS}/events/{event}/seats", cid)
        require(status == 200, f"Inventory returned HTTP {status}.")
        available = [s["seatNo"] for s in seats if s["status"] == "AVAILABLE"]
        require(available, "No free seats on this line. Choose another corridor.")
        random.shuffle(available)
        for seat in available[:4]:
            order = {"eventId": event, "seats": [seat], "customerEmail": "rider@example.invalid"}
            status, held, _ = request("POST", BOOKINGS, cid, order)
            if status != 409 or held.get("code") != "SEAT_UNAVAILABLE":
                break
        step("Hold one seat", status, held.get("status") or held.get("code"))
        require(status == 201 and held["status"] == "HELD", "Booking could not acquire a hold.")
        booking = held["bookingId"]
        update(bookingId=booking, fare=held["amount"])
        target = f"{BOOKINGS}/{booking}"

        if scenario == "contention":
            status, second, _ = request("POST", BOOKINGS, cid, order)
            step("Second commuter requests the same seat", status, second.get("code") or second.get("status"))
            require(status == 409 and second.get("code") == "SEAT_UNAVAILABLE", "Expected a seat conflict.")
            status, cancelled, _ = request("POST", target + "/cancel", cid)
            step("Release the first commuter’s hold", status, cancelled.get("status") or cancelled.get("code"))
            require(status == 200 and cancelled["status"] == "CANCELLED", "Could not cancel the hold.")
            update(summary="The competing booking was rejected and the original hold was cancelled.")
        else:
            if scenario == "refund":
                status, release, _ = request("POST", SEATS + "/seats/release", cid,
                                            {"eventId": event, "seats": [seat], "bookingId": booking})
                step("Inject a lost hold for this booking", status, f"{release.get('releasedCount', 0)} seat released")
                require(status == 200 and release.get("releasedCount") == 1, "The test seat was not released.")
            headers = {"Idempotency-Key": cid}
            status, paid, _ = request("POST", target + "/pay", cid, headers=headers)
            step("Pay and request ticket confirmation", status, paid.get("code") or paid.get("status"))
            if scenario == "refund":
                # HOLD_EXPIRED alone can also mean that payment never started.
                require(status == 409 and paid.get("code") == "HOLD_EXPIRED" and
                        "must be refunded" in paid.get("message", ""), "No paid-without-ticket outcome was proven.")
                update(refundInr=held["amount"], summary="Payment was approved. Seat confirmation failed. A refund is required.")
            else:
                require(status == 200 and paid.get("status") == "CONFIRMED" and paid.get("paymentId"),
                        "Ticket confirmation failed. Inspect the booking evidence.")
                update(paymentId=paid["paymentId"])
                if scenario == "replay":
                    status, repeated, response_headers = request("POST", target + "/pay", cid, headers=headers)
                    replayed = response_headers.get("Idempotent-Replayed") == "true"
                    step("Repeat payment with the same key", status, "Saved payment replayed" if replayed else "No replay header")
                    require(status == 200 and replayed and repeated.get("paymentId") == paid["paymentId"],
                            "The second response did not prove a replay of the same payment.")
                    update(summary="Both taps returned the same payment ID and the second response was marked as a replay.")
                else:
                    update(summary="The payment was approved and the booking was confirmed.")
        update(state="verified", finishedAt=now())
    except (ScenarioError, URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        message = str(exc) if isinstance(exc, ScenarioError) else f"Service call failed ({type(exc).__name__})."
        update(state="failed", summary=message, finishedAt=now())
    except Exception:
        logging.exception("Scenario failed")
        update(state="failed", summary="Unexpected runner error. Check the scenario-runner logs.", finishedAt=now())


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data):
        payload = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path.split("?")[0] != "/runs":
            return self.reply(404, {"message": "Unknown route"})
        with lock:
            snapshot = deepcopy(list(runs))
        self.reply(200, {"runs": snapshot})

    def do_POST(self):
        if self.path != "/runs":
            return self.reply(404, {"message": "Unknown route"})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 1024:
                raise ValueError()
            data = json.loads(self.rfile.read(size))
            request_id = str(UUID(data["id"]))
            if data["scenario"] not in SCENARIOS or data["corridor"] not in CORRIDORS:
                raise ValueError()
        except (ValueError, KeyError, TypeError):
            return self.reply(400, {"message": "Select a supported scenario, corridor and run ID."})
        with lock:
            existing = next((r for r in runs if r["id"] == request_id), None)
            if existing:
                if (existing["scenario"], existing["corridor"]) != (data["scenario"], data["corridor"]):
                    return self.reply(409, {"message": "Run ID already used for another scenario."})
                return self.reply(200, {"id": request_id})
            if any(r["state"] == "running" for r in runs):
                return self.reply(409, {"message": "Another scenario is running. Wait for its result."})
            run = {"id": request_id, "scenario": data["scenario"], "corridor": data["corridor"],
                   "state": "running", "startedAt": now(), "steps": []}
            runs.appendleft(run)
        Thread(target=perform, args=(run,), daemon=True).start()
        self.reply(202, {"id": request_id})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8090), Handler).serve_forever()
