# Install on Linux (without Docker)

Best for: a Linux PC, home server or VPS where you want a normal Python install. Tested on Ubuntu 24.04. Prefer Docker? See [docker.md](docker.md).

## What you need

- **Python 3.12 or newer.** Ubuntu 24.04 and Debian 13 have it. Older systems (Debian 12 / Raspberry Pi OS Bookworm have 3.11) should use the [`uv`](https://docs.astral.sh/uv/) route below or [Docker](docker.md).
- `git`, and `sudo` for one step.
- Your student number, password and authenticator **setup key** ([details](../../README.md#before-you-start)).

## 1. System packages

Debian / Ubuntu / Raspberry Pi OS:

```bash
sudo apt update
sudo apt install -y python3 python3-venv git libatomic1
```

`libatomic1` is needed by the browser installer on minimal systems; if it is missing, `cegep-mcp install-browser` tells you so. On Fedora: `sudo dnf install python3 git libatomic`.

## 2. Install the program

```bash
git clone https://github.com/angus-beauregard/cegep-mcp.git
cd cegep-mcp
python3 -m venv ~/.local/share/cegep-mcp-venv
~/.local/share/cegep-mcp-venv/bin/pip install .
mkdir -p ~/.local/bin
ln -sf ~/.local/share/cegep-mcp-venv/bin/cegep-mcp ~/.local/bin/cegep-mcp
cegep-mcp --version        # if "command not found", add ~/.local/bin to your PATH and reopen the shell
```

(`uv` alternative: `uv tool install --from . cegep-mcp`.)

## 3. The private browser

Chromium needs some system libraries. Install them once as root, then download the browser as **your own user**:

```bash
sudo ~/.local/share/cegep-mcp-venv/bin/python -m playwright install-deps chromium
cegep-mcp install-browser
```

(On Debian/Ubuntu `install-deps` uses `apt`; on other distributions install Chromium's libraries with your package manager and skip it.)

## 4. Store your login

```bash
cegep-mcp credentials-set
```

Linux has no Keychain, so the login is kept in an **encrypted file** (`~/.cegep-mcp/secrets/credentials.enc`) whose key is a separate file (`~/.cegep-mcp/secrets/key`), both readable only by you. That protects against copying the data folder or backups; it does not protect against someone who is already logged in as you, which is true of any unattended login. To keep the key elsewhere (for example a mounted secret), set `CEGEP_MCP_SECRET_KEY_FILE`.

## 5. Sign in, first refresh, check

```bash
cegep-mcp login
cegep-mcp scrape          # first run: roughly 10-30 minutes
cegep-mcp doctor
```

## 6. Run it in the background (systemd)

Unit files are in [`deploy/systemd/`](../../deploy/systemd/). As your normal user:

```bash
mkdir -p ~/.config/systemd/user ~/.config/cegep-mcp
cp deploy/systemd/*.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now cegep-mcp-scheduler
loginctl enable-linger "$USER"        # keep running when logged out and after reboots
systemctl --user status cegep-mcp-scheduler
journalctl --user -u cegep-mcp-scheduler -f      # live log
```

If `cegep-mcp` is not at `~/.local/bin/cegep-mcp`, edit `ExecStart` in the unit files (find the path with `command -v cegep-mcp`).

## 7. Let an assistant connect

- **Assistant on this machine** (for example Claude Code or a desktop app): add a stdio server whose command is `cegep-mcp` with argument `serve`. See [Connecting assistants](../CONNECTING.md).
- **Assistant on another machine:** run the HTTP server with a token.

```bash
echo "CEGEP_MCP_BEARER_TOKEN=$(openssl rand -hex 24)" > ~/.config/cegep-mcp/server.env
echo "CEGEP_MCP_BIND=0.0.0.0" >> ~/.config/cegep-mcp/server.env          # only if it must be reachable on your network
chmod 600 ~/.config/cegep-mcp/server.env
systemctl --user enable --now cegep-mcp-server
```

The server **refuses to start beyond localhost without a token**. Plain HTTP on a network is fine at home; across the internet put it behind TLS ([Hardening](../HARDENING.md)).

## Update and uninstall

```bash
cd cegep-mcp && git pull && ~/.local/share/cegep-mcp-venv/bin/pip install .
systemctl --user restart cegep-mcp-scheduler
```

Uninstall: `cegep-mcp purge`, `systemctl --user disable --now cegep-mcp-scheduler`, delete the unit files, the venv and the cloned folder.
