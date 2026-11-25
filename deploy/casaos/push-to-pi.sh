#!/bin/sh
# Run this from YOUR Terminal on the Mac, inside the cegep-mcp folder:
#     sh deploy/casaos/push-to-pi.sh [user@host]        (default admin@192.168.18.61)
# Builds the image here (the Pi has little disk and is the same arm64 architecture), streams it to
# the Pi, starts the containers, moves your college login from the Mac Keychain into the Pi's
# encrypted store, signs in, and runs the first refresh. ssh asks for the Pi password a few times.
set -eu
PI="${1:-admin@192.168.18.61}"
HOST="${PI#*@}"
CEGEP="${CEGEP:-cegep-mcp}"
command -v "$CEGEP" >/dev/null || CEGEP=".venv/bin/cegep-mcp"
cd "$(git rev-parse --show-toplevel)"
D='D=docker; $D info >/dev/null 2>&1 || D="sudo docker";'
B=/DATA/AppData/cegep-mcp

echo "1/5 building the image on this Mac..."
docker build --target scraper -t cegep-mcp:local .

echo "2/5 sending it to the Pi (about 700 MB compressed)..."
docker save cegep-mcp:local | gzip -1 | ssh "$PI" "gunzip | { $D \$D load; }"

echo "3/5 setting up folders, keys and the containers..."
ssh -t "$PI" "sudo mkdir -p $B/data && sudo chown \$(id -u) $B"
scp deploy/casaos/docker-compose.yml "$PI:$B/docker-compose.yml"
ssh -t "$PI" "cd $B && [ -f secret.key ] || (umask 077; openssl rand -base64 32 | tr '+/' '-_' > secret.key); \
  [ -f .env ] || (umask 077; printf 'CEGEP_MCP_BEARER_TOKEN=%s\nCEGEP_MCP_DASHBOARD_HOSTS=$HOST,raspberrypi.local\n' \$(openssl rand -hex 24) > .env); \
  sudo chown -R 10001:10001 data secret.key && sudo chmod 700 data && sudo chmod 400 secret.key && \
  $D \$D compose up -d --no-build"

echo "4/5 moving your login to the Pi (encrypted there; never printed)..."
"$CEGEP" credentials-export | ssh "$PI" "$D \$D exec -i cegep-mcp-scheduler-1 cegep-mcp credentials-import"

echo "5/5 signing in from the Pi and starting the first refresh..."
ssh "$PI" "$D \$D exec cegep-mcp-scheduler-1 cegep-mcp login && \$D exec -d cegep-mcp-scheduler-1 sh -c 'cegep-mcp scrape --scope all >/data/logs/first-scrape.json 2>&1'"
echo "Done. The scheduler now refreshes every few hours, and the 14-day trial has started."
echo "Check any time: ssh $PI 'sudo docker exec cegep-mcp-scheduler-1 cegep-mcp doctor'"
