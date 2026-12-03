# Install from a release

Download the files for the same version from [GitHub Releases](https://github.com/angus-beauregard/cegep-mcp/releases). The first sync needs a supported Omnivox account and the authenticator setup key. See the [prerequisites](../../README.md#before-you-start).

The deployment archive includes the one-command installer. Extract it and run `sh install.sh` to use the native setup on macOS or the Docker setup on Linux and WSL2. Pass `--docker` on macOS for Docker, or `--native` on Linux for a Python environment.

## Docker on a server, NAS, or Raspberry Pi

Install Docker with Compose v2 and OpenSSL. Download `cegep-mcp-v0.3.1-deploy.tar.gz` and extract it. Use a 64-bit OS on Raspberry Pi.

```sh
tar -xzf cegep-mcp-v0.3.1-deploy.tar.gz
cd cegep-mcp-v0.3.1
sh install.sh --docker
./deploy/docker/cegep credentials-set
./deploy/docker/cegep login
./deploy/docker/cegep scrape
./deploy/docker/cegep doctor
```

Keep this directory for day-to-day use. It contains `deploy/docker/.env` and, by default, `deploy/docker/state`. To update from a later archive, back up both, copy them into the new release directory, stop the old stack using the [Docker operations commands](docker.md#everyday-operations), then run the installer from the new directory. If you used `--data-dir`, pass the same absolute path again and leave that data in place.

The installer builds the container on your machine. Docker publishes MCP on localhost port 8765 and the dashboard on localhost port 8766. Use the [Docker guide](docker.md) to find the bearer token and dashboard link. For a Pi with limited disk space, use the [Raspberry Pi guide](raspberry-pi.md).

## Python on macOS or Linux

Install Python 3.12 or newer. Download `cegep_mcp-0.3.1-py3-none-any.whl` and run these commands from the download directory. The machine needs internet access to install dependencies and Chromium.

```sh
python3 -m venv ~/.local/share/cegep-mcp/venv
. ~/.local/share/cegep-mcp/venv/bin/activate
python -m pip install --upgrade pip
python -m pip install ./cegep_mcp-0.3.1-py3-none-any.whl
cegep-mcp install-browser
cegep-mcp credentials-set
cegep-mcp login
cegep-mcp scrape
cegep-mcp doctor
```

On Linux, use the [Linux guide](linux.md) if Chromium needs operating system libraries. Windows users can run the Linux commands inside WSL2 or follow the [Windows Docker guide](windows.md).

## Connect and schedule

Run `cegep-mcp setup` for Claude Desktop on macOS and restart the client. For other clients, follow the [connection guide](../CONNECTING.md). Docker starts the scheduler automatically. Native installs can use the scheduling steps in the [macOS](macos.md) or [Linux](linux.md) guide.

Each release includes `SHA256SUMS`. From the download directory, compare `shasum -a 256 <filename>` with the corresponding entry before installing.
