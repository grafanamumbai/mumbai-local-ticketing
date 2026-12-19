from . import telemetry

telemetry.setup("booking-service")

# Give the first real refund a zero baseline for the five-minute increase alert.
for corridor in ("western", "central", "harbour"):
    telemetry.count("refund_required", {"route_corridor": corridor}, value=0,
                    description="Paid but seats released (money in limbo)")
    telemetry.count("refund_required_inr", {"route_corridor": corridor}, value=0,
                    description="Rupees paid but not ticketed, awaiting refund")
