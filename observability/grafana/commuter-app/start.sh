#!/bin/sh
set -eu
plugin_dir="${GF_PATHS_PLUGINS:-/var/lib/grafana/plugins}/monsoon-commuter-app"
mkdir -p "$plugin_dir"
cp -R /opt/monsoon-plugins/monsoon-commuter-app/. "$plugin_dir/"
exec /run.sh "$@"
