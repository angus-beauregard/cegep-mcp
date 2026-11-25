#!/bin/sh
# Run on the Pi from the unpacked project folder:  sh deploy/casaos/install.sh [pi-ip-or-hostname]
set -eu
HOSTNAME_OR_IP="${1:-$(hostname -I | awk '{print $1}')}"
BASE=/DATA/AppData/cegep-mcp
DIR="$(cd "$(dirname "$0")" && pwd)"

D=docker; docker info >/dev/null 2>&1 || D="sudo docker"
command -v docker >/dev/null || { echo "Docker is required (CasaOS installs it)."; exit 1; }
mkdir -p "$BASE/data"

# Encryption key for the credential file (kept apart from the data folder) and the MCP bearer token.
if [ ! -f "$BASE/secret.key" ]; then
  (umask 077; openssl rand -base64 32 | tr '+/' '-_' > "$BASE/secret.key")
fi
if [ ! -f "$BASE/.env" ]; then
  (umask 077; {
    echo "CEGEP_MCP_BEARER_TOKEN=$(openssl rand -hex 24)"
    echo "CEGEP_MCP_DASHBOARD_HOSTS=$HOSTNAME_OR_IP,$(hostname).local"
  } > "$BASE/.env")
fi

$D compose -f "$DIR/docker-compose.yml" build
# The container runs as uid 10001: give it the data folder and the key, and nobody else.
$D run --rm --user root --entrypoint sh -v "$BASE:/b" cegep-mcp:local -c \
  'chown -R 10001:10001 /b/data /b/secret.key && chmod 700 /b/data && chmod 400 /b/secret.key'
$D compose -f "$DIR/docker-compose.yml" up -d
echo
echo "Installed. Next, from your computer (replace <this machine>):"
echo "  cegep-mcp credentials-export | ssh admin@$HOSTNAME_OR_IP '$D exec -i cegep-mcp-scheduler-1 cegep-mcp credentials-import'"
echo "  ssh admin@$HOSTNAME_OR_IP '$D exec cegep-mcp-scheduler-1 cegep-mcp login'"
echo "MCP endpoint: http://$HOSTNAME_OR_IP:8765/mcp   (bearer token in $BASE/.env)"
