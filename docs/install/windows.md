# Install on Windows

Native Windows is **not supported**: the scheduler relies on POSIX file locking, and credential storage and the browser setup are only tested on macOS and Linux. Use one of these instead.

## Option A: Docker Desktop (simplest)

1. Install [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) with the **WSL 2 backend**, and a WSL2 Linux distribution such as Ubuntu (`wsl --install`).
2. Open the **Ubuntu** terminal (not PowerShell). Install `git` if missing: `sudo apt install -y git openssl`.
3. With Git installed and GitHub CLI signed in to an account with access, run `gh repo clone angus-beauregard/cegep-mcp && sh cegep-mcp/install.sh`. For account setup, see the [Docker guide](docker.md#2-store-your-login-and-sign-in).

Windows reaches the containers at `http://localhost:8765/mcp` and `http://localhost:8766`.

## Option B: Linux inside WSL2

Open an Ubuntu 24.04 WSL terminal and follow [linux.md](linux.md). The systemd steps need systemd enabled in WSL (`/etc/wsl.conf` with `[boot]` / `systemd=true`, then `wsl --shutdown`); otherwise run `cegep-mcp schedule` in a terminal or use Docker.

## Connecting a Windows assistant

Point it at the HTTP endpoint with the bearer token ([Connecting assistants](../CONNECTING.md)). Automatic Claude Desktop setup (`cegep-mcp setup`) is macOS-only; add the server by hand.

These Windows routes follow the same Linux steps that are tested, but the author has not run them on a Windows machine. Please report problems.
