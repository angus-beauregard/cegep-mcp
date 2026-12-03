#!/bin/sh
# Run from a checkout or extracted release.
set -eu

usage() {
  cat <<'HELP'
Usage: sh install.sh [--native | --docker] [--with-deps]

macOS defaults to a native install. Linux and WSL2 default to Docker.
Native setup requires Python 3.12 or newer. Set PYTHON to choose the executable.
Docker setup requires a running Docker Engine with Compose v2 and OpenSSL.
--with-deps installs Chromium system libraries on Debian/Ubuntu native installs.
Docker installer options can follow --docker, for example --docker --data-dir /srv/cegep-mcp.
HELP
}

root="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)"
platform="$(uname -s)"
case "$platform" in
  Darwin) mode=native ;;
  Linux) mode=docker ;;
  *) mode=unsupported ;;
esac
case "${1:-}" in
  --help|-h) usage; exit 0 ;;
  --docker) mode=docker; shift ;;
  --native) mode=native; shift ;;
esac
case "$platform" in
  Darwin|Linux) ;;
  *) echo "Use a Linux terminal inside WSL2 on Windows, or a Linux Docker host." >&2; exit 1 ;;
esac

if [ "$mode" = docker ]; then
  cd "$root"
  exec sh "$root/deploy/docker/install.sh" "$@"
fi

with_deps=0
if [ "${1:-}" = --with-deps ] && [ "$platform" = Linux ]; then
  with_deps=1
  shift
fi
if [ "$#" -ne 0 ]; then
  usage >&2
  exit 2
fi

python="${PYTHON:-python3}"
if ! command -v "$python" >/dev/null || ! "$python" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
  echo "Install Python 3.12 or newer, set PYTHON to its executable, or use --docker." >&2
  exit 1
fi

venv="${XDG_DATA_HOME:-$HOME/.local/share}/cegep-mcp/venv"
if [ ! -x "$venv/bin/python" ]; then
  "$python" -m venv "$venv"
fi
"$venv/bin/python" -m pip install --upgrade pip
"$venv/bin/python" -m pip install "$root"
cli="$venv/bin/cegep-mcp"
if [ "$with_deps" -eq 1 ]; then
  "$cli" install-browser --with-deps
else
  "$cli" install-browser
fi
"$venv/bin/python" - <<'PY'
from playwright.sync_api import sync_playwright

with sync_playwright() as playwright:
    playwright.chromium.launch().close()
PY

"$cli" --version
printf '\nInstalled at %s\n' "$cli"
printf 'Store your Omnivox login with "%s" credentials-set\n' "$cli"
printf 'Then run "%s" login and "%s" scrape\n' "$cli" "$cli"
if [ "$platform" = Darwin ]; then
  printf 'Connect Claude Desktop with "%s" setup\n' "$cli"
fi
