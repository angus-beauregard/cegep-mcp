#!/bin/sh
# Install cegep-mcp with Docker on any Linux host, NAS, Raspberry Pi, or WSL2.
#
#   sh deploy/docker/install.sh [--data-dir DIR] [--lan HOST] [--no-build]
#
#   --data-dir DIR  where data and secrets live (default: ./state next to this script)
#   --lan HOST      publish the MCP server and dashboard on your network, reachable as HOST
#                   (an IP or name). Without it they only listen on this machine.
#   --no-build      use an image already loaded as cegep-mcp:local (for low-disk machines)
set -eu
DIR="$(cd "$(dirname "$0")" && pwd)"
DATA="$DIR/state"; LAN=""; BUILD=1
while [ $# -gt 0 ]; do
  case "$1" in
    --data-dir) [ "$#" -ge 2 ] || { echo "Missing data directory" >&2; exit 2; }; DATA="$2"; shift 2 ;;
    --lan) [ "$#" -ge 2 ] || { echo "Missing LAN host" >&2; exit 2; }; LAN="$2"; shift 2 ;;
    --no-build) BUILD=0; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

D=docker
docker info >/dev/null 2>&1 || D="sudo docker"
$D info >/dev/null 2>&1 || { echo "Docker is not available. Install Docker first (https://docs.docker.com/engine/install/)." >&2; exit 1; }
$D compose version >/dev/null 2>&1 || { echo "Docker Compose v2 is required (the 'docker compose' command)." >&2; exit 1; }
command -v openssl >/dev/null || { echo "openssl is required to create the keys." >&2; exit 1; }

case "$LAN" in
  *[!a-zA-Z0-9.-]*) echo "Use an IPv4 address or DNS name for --lan" >&2; exit 2 ;;
esac
mkdir -p "$DATA/data"
DATA="$(cd "$DATA" && pwd -P)"
umask 077
# Encryption key for the stored login (kept apart from the data folder) and the MCP bearer token.
[ -f "$DATA/secret.key" ] || (key="$(openssl rand -base64 32)"
  printf '%s\n' "$key" | tr '+/' '-_' > "$DATA/secret.key" )
if [ ! -f "$DIR/.env" ]; then
  bearer="$(openssl rand -hex 24)"
  {
    echo "CEGEP_MCP_BEARER_TOKEN=$bearer"
    echo "CEGEP_MCP_DASHBOARD_HOSTS=${LAN:-localhost}"
    echo "# Set all four GitHub OAuth settings to use a claude.ai connector."
    echo "# CEGEP_MCP_GITHUB_CLIENT_ID="
    echo "# CEGEP_MCP_GITHUB_CLIENT_SECRET="  # pragma: allowlist secret
    echo "# CEGEP_MCP_PUBLIC_URL="
    echo "# CEGEP_MCP_GITHUB_ALLOWED_USER="
  } > "$DIR/.env"
fi
{
  escaped_data="$(printf '%s' "$DATA" | sed "s/'/\\\\'/g")"
  printf "CEGEP_DATA_DIR='%s'\n" "$escaped_data"
  echo "CEGEP_BIND=${LAN:+0.0.0.0}"
  echo "TZ=${TZ:-America/Montreal}"
} > "$DIR/.compose.env"
sed -i.bak 's/^CEGEP_BIND=$/CEGEP_BIND=127.0.0.1/' "$DIR/.compose.env" && rm -f "$DIR/.compose.env.bak"
sed -i.bak "s/^CEGEP_MCP_DASHBOARD_HOSTS=.*/CEGEP_MCP_DASHBOARD_HOSTS=${LAN:-localhost}/" "$DIR/.env"
rm -f "$DIR/.env.bak"

compose() {
  $D compose --env-file "$DIR/.compose.env" -f "$DIR/docker-compose.yml" "$@"
}
if [ "$BUILD" = 1 ]; then compose build; fi
# The containers run as uid 10001: hand them the data folder and the key, and nobody else.
$D run --rm --user root --entrypoint sh -v "$DATA:/b" cegep-mcp:local -c \
  'chown -R 10001:10001 /b/data /b/secret.key && chmod 700 /b/data && chmod 400 /b/secret.key'
compose up -d --no-build

echo
echo "cegep-mcp is running. Next steps (see docs/install/docker.md):"
echo "  1. Store your college login:   ./deploy/docker/cegep credentials-set"
echo "  2. Sign in:                     ./deploy/docker/cegep login"
echo "  3. First refresh:               ./deploy/docker/cegep scrape"
echo "  4. Health check:                ./deploy/docker/cegep doctor"
echo "MCP endpoint: http://${LAN:-localhost}:8765/mcp   (token is in $DIR/.env)"
echo "Dashboard:    http://${LAN:-localhost}:8766        (private link: $D logs cegep-mcp-dashboard-1)"
