# Install on a Raspberry Pi (including CasaOS)

Tested on a Raspberry Pi running CasaOS (Debian 13, 64-bit, 4 GB RAM) alongside Home Assistant. Same steps work on Raspberry Pi OS (64-bit) and other ARM boards.

## What you need

| | Minimum | Notes |
|---|---|---|
| Board | Pi 4 or 5, **64-bit OS** (`uname -m` prints `aarch64`) | 32-bit systems are not supported |
| RAM | 4 GB recommended (2 GB is tight while Chromium runs) | The scheduler container is capped at 1.5 GB |
| Free disk | **6 GB** to build on the Pi; **3 GB** if you build elsewhere | Check with `df -h /` |
| Software | Docker with Compose v2 | CasaOS includes it; on Raspberry Pi OS: <https://docs.docker.com/engine/install/debian/> |

Raspberry Pi OS Bookworm ships Python 3.11, which is too old for a native install: use Docker, as below.

## Option A: build on the Pi (enough disk)

Follow [docker.md](docker.md). On CasaOS, keep the data in CasaOS' app folder so it shows up with your other apps:

```bash
sh deploy/docker/install.sh --lan <pi-address> --data-dir /DATA/AppData/cegep-mcp
```

`<pi-address>` is how you reach the Pi (its IP, or `raspberrypi.local`).

## Option B: build on another computer (small SD card)

The image is built on a computer with the **same CPU architecture** (an Apple-silicon Mac or another ARM machine) and streamed to the Pi, so the Pi never needs build space. On a different architecture, add `--platform linux/arm64` to the build and use `docker buildx`.

Before each upgrade, check free space on the filesystem that holds Docker's
data. Run `docker info --format '{{.DockerRootDir}}'` on the Pi to find it,
then run `df -h` on that directory. Docker needs space to unpack new layers
while the old image is still present. Budget at least the new image's full
uncompressed size plus working space, even when the transfer is compressed.
Keep the current image until the replacement is verified, then remove the
superseded image by ID if no containers use it. If the disk regularly runs
short, put Docker's data on a larger drive.

On the computer, in the cloned repository:

```bash
docker build --target scraper -t cegep-mcp:local .
docker save cegep-mcp:local | gzip -1 | ssh admin@<pi-address> 'gunzip | docker load'
```

(Use `sudo docker load` on the Pi if your user is not in the `docker` group.) Then copy the project to the Pi and install without building:

```bash
ssh admin@<pi-address> 'mkdir -p ~/cegep-mcp'
git archive HEAD | ssh admin@<pi-address> 'tar -x -C ~/cegep-mcp'
ssh -t admin@<pi-address> 'cd ~/cegep-mcp && sh deploy/docker/install.sh --no-build --lan <pi-address> --data-dir /DATA/AppData/cegep-mcp'
```

## Move your login to the Pi without typing it again

If you already stored it on your computer (`cegep-mcp credentials-set`), pipe it over SSH. It is never printed or written to disk on the way:

```bash
cegep-mcp credentials-export | ssh admin@<pi-address> 'cd ~/cegep-mcp && ./deploy/docker/cegep credentials-import'
```

(If a login is already stored there, the import refuses and changes nothing; add `--replace` to overwrite it.) Or just run `credentials-set` on the Pi (`./deploy/docker/cegep credentials-set`). Then:

```bash
ssh admin@<pi-address> 'cd ~/cegep-mcp && ./deploy/docker/cegep login && ./deploy/docker/cegep scrape'
```

Signing in from the Pi's address worked without extra verification in testing.

## Check it

```bash
ssh admin@<pi-address> 'cd ~/cegep-mcp && ./deploy/docker/cegep doctor'
```

Then connect your assistant to `http://<pi-address>:8765/mcp` with the token from `deploy/docker/.env` ([Connecting assistants](../CONNECTING.md)).

## Tips for small machines

- The first full refresh takes longer than on a laptop (about 25-45 minutes on a Pi 4 with a large inbox). Later refreshes only fetch what changed.
- If the disk gets low, refreshes pause by themselves under 1 GiB free and `doctor` says so. Free space, or set a smaller `mio_body_days` ([Configuration](../CONFIGURATION.md)).
- `doctor` also shows the **reliability trial**: how many full refreshes were clean and for how many days. Useful for deciding whether to trust it.
- Keep the Pi's own password strong; the MCP server and dashboard are on your network.
