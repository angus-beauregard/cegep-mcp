#!/bin/sh
# Run this from YOUR Terminal on the Mac, inside the cegep-mcp folder:
#     sh deploy/casaos/push-to-pi.sh [user@host]        (default admin@192.168.18.61)
# It copies the code to the Pi, builds and starts the containers, moves your college login from
# the Mac Keychain into the Pi's encrypted store, signs in, and starts the 14-day trial.
# ssh will ask for the Pi password a few times; nothing is stored.
set -eu
PI="${1:-admin@192.168.18.61}"
HOST="${PI#*@}"
CEGEP="${CEGEP:-cegep-mcp}"
command -v "$CEGEP" >/dev/null || CEGEP=".venv/bin/cegep-mcp"
cd "$(git rev-parse --show-toplevel)"

echo "1/4 copying the code (committed files only)..."
git archive --format=tar.gz HEAD | ssh "$PI" 'rm -rf ~/cegep-mcp && mkdir ~/cegep-mcp && tar -xz -C ~/cegep-mcp'

echo "2/4 building and starting the containers (first build takes several minutes)..."
ssh -t "$PI" "cd ~/cegep-mcp && sh deploy/casaos/install.sh $HOST"

D='D=docker; $D info >/dev/null 2>&1 || D="sudo docker";'
echo "3/4 moving your login to the Pi (encrypted there; never written to disk on the way)..."
"$CEGEP" credentials-export | ssh "$PI" "$D \$D exec -i cegep-mcp-scheduler-1 cegep-mcp credentials-import"

echo "4/4 signing in from the Pi and checking health..."
ssh -t "$PI" "$D \$D exec cegep-mcp-scheduler-1 cegep-mcp login && \$D exec cegep-mcp-scheduler-1 cegep-mcp scrape --scope courses && \$D exec cegep-mcp-scheduler-1 cegep-mcp doctor || true"
echo
echo "Done. The scheduler runs every few hours and the 14-day trial has started."
echo "Dashboard: http://$HOST:8766  (private link: ssh $PI '$D'; docker logs cegep-mcp-dashboard-1 | head -3)"
