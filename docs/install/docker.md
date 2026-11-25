# Install with Docker

Best for: any always-on machine: a Linux server or VPS, a NAS, a Raspberry Pi, a home server, or a Mac. The same steps work on `amd64` and `arm64`. On Windows, run them inside WSL2 ([windows.md](windows.md)).

You get three small containers sharing one data folder:

| Container | Job |
|---|---|
| `scheduler` | Refreshes your data every few hours. The only part that talks to Omnivox. |
| `mcp` | The MCP server your assistant connects to over HTTP (bearer token required). |
| `dashboard` | Status page and settings. |

## What you need

- Docker Engine with **Compose v2** (`docker compose version`). Install: <https://docs.docker.com/engine/install/>.
- `git` and `openssl`.
- About **4 GB free disk** to build (the image is about 1.7 GB; data grows by a few hundred MB per semester) and about 2 GB of free RAM.
- Your student number, password and authenticator **setup key** ([details](../../README.md#before-you-start)).

If the machine has very little disk (a small Raspberry Pi), build the image on another computer instead: [raspberry-pi.md](raspberry-pi.md).

## 1. Install

```bash
git clone https://github.com/angus-beauregard/cegep-mcp.git
cd cegep-mcp
sh deploy/docker/install.sh
```

That builds the image, creates the data folder, an encryption key for your stored login and a bearer token, and starts the containers. By default the MCP server and dashboard listen **only on this machine** (`127.0.0.1`).

To make them reachable from other devices on your network, give the address or name you will use to reach this machine:

```bash
sh deploy/docker/install.sh --lan 192.168.1.20
```

Options: `--data-dir /srv/cegep-mcp` (where data and secrets live; default `deploy/docker/state`) and `--no-build` (use an image you already loaded as `cegep-mcp:local`).

Re-running the script is safe: it keeps your keys and data and rebuilds the image.

## 2. Store your login and sign in

A small wrapper runs `cegep-mcp` commands inside the containers:

```bash
./deploy/docker/cegep credentials-set      # student number, password, authenticator key
./deploy/docker/cegep login                # prints {"login_state": "authenticated"}
./deploy/docker/cegep scrape               # first refresh, roughly 10-30 minutes
./deploy/docker/cegep doctor
```

The login is stored in an encrypted file in the data folder; its key is a separate file (`secret.key`) mounted into the container as a Docker secret, so copying the data folder alone does not reveal your login.

The scheduler now refreshes automatically (every 3 hours by default, skipping 01:30-05:00 local time). Until a login is stored it waits quietly.

Set your time zone if it is not Montreal: `TZ=Europe/Paris sh deploy/docker/install.sh` (it is a standard tz name).

## 3. Connect an assistant

The MCP endpoint is `http://localhost:8765/mcp` (or `http://<--lan address>:8765/mcp`). The bearer token is the `CEGEP_MCP_BEARER_TOKEN=` line in `deploy/docker/.env`. Configuration for each kind of assistant: [Connecting assistants](../CONNECTING.md).

The dashboard's private link is printed in its log:

```bash
docker logs cegep-mcp-dashboard-1 2>&1 | grep Dashboard:
```

Open that link once; your browser then stays signed in. If you reach the dashboard by an address other than `localhost`, install with `--lan <that address>` so it answers to it.

## Everyday operations

```bash
./deploy/docker/cegep doctor               # health
docker compose --env-file deploy/docker/.compose.env -f deploy/docker/docker-compose.yml logs -f scheduler
docker compose --env-file deploy/docker/.compose.env -f deploy/docker/docker-compose.yml restart
docker compose --env-file deploy/docker/.compose.env -f deploy/docker/docker-compose.yml down     # stop (data is kept)
```

**Update:** `git pull && sh deploy/docker/install.sh`.
**Back up:** copy the data folder (see [Operations](../OPERATIONS.md#backup-and-restore)).
**Remove everything:** `./deploy/docker/cegep purge`, `down`, then delete the data folder.

## Good to know

- The data folder is owned by uid 10001 (the container's user). If you need to read it as yourself, use `sudo`.
- Ports are published on `127.0.0.1` unless you pass `--lan`. Going beyond your home network? Read [Hardening](../HARDENING.md) first (TLS, firewall, a private network such as Tailscale).
- Don't run two copies against the same data folder; a lock prevents overlapping refreshes inside one install.
