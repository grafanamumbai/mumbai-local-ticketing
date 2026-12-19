FROM node:22-alpine AS plugin
WORKDIR /build
COPY package.json ./
RUN npm install --legacy-peer-deps --no-audit --no-fund
COPY . .
RUN npm run build && test -s dist/module.js && test -s dist/plugin.json

FROM grafana/grafana:11.4.0
COPY --from=plugin /build/dist/ /opt/monsoon-plugins/monsoon-commuter-app/
COPY start.sh /opt/monsoon-plugins/start.sh
ENTRYPOINT ["/bin/sh", "/opt/monsoon-plugins/start.sh"]
