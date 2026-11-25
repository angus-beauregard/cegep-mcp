# Troubleshooting

Start with `cegep-mcp doctor` (in Docker: `./deploy/docker/cegep doctor`). It names the problem in plain words. Find your symptom below.

## Install problems

### `python3 --version` shows 3.11 or older
You need Python 3.12+. Use `uv` (`uv tool install --from . cegep-mcp` fetches a suitable Python) or Docker ([docker.md](install/docker.md)).

### `cegep-mcp: command not found`
The install put it somewhere not on your PATH. Run it by full path (`.venv/bin/cegep-mcp`), or for `uv`: `uv tool update-shell` and open a new terminal; for the Linux symlink: add `~/.local/bin` to PATH.

### `install-browser` says "Missing system library libatomic"
`sudo apt install libatomic1` (Debian/Ubuntu/Raspberry Pi OS), then run it again.

### Chromium fails to start on Linux ("error while loading shared libraries", "Host system is missing dependencies")
Install Chromium's system libraries once as root: `sudo ~/.local/share/cegep-mcp-venv/bin/python -m playwright install-deps chromium` (adjust the venv path), then `cegep-mcp install-browser` as your own user. In Docker this is already done.

### `playwright ... Executable doesn't exist`
The browser was not downloaded for this user: run `cegep-mcp install-browser`. macOS may delete cached browsers if the disk fills up; run it again.

### Docker: `permission denied` talking to the Docker socket
Add yourself to the `docker` group (`sudo usermod -aG docker $USER`, log out and in), or the scripts fall back to `sudo docker` automatically.

### Docker: build runs out of space / the machine is very small
Build elsewhere and stream the image over: [raspberry-pi.md](install/raspberry-pi.md#option-b-build-on-another-computer-small-sd-card).

### macOS: "No route to host" when reaching a device on your network from a tool or app
macOS privacy blocks apps that lack **Local Network** permission. Enable it under System Settings → Privacy & Security → Local Network for the app you are using. This is about reaching *other devices* (for example a Raspberry Pi), not about cegep-mcp itself.

## Signing in

### "That authenticator key is not valid"
You need the long **setup key** (letters A-Z and digits 2-7, at least 16 characters), shown next to the QR code when you enrol an authenticator, or the `otpauth://` link behind it. A six-digit code is not the key. If you did not keep it, enrol the authenticator again in your account to get a new key. Spaces and dashes are fine.

### `login` fails or `doctor` says "Login: the session expired"
Run `cegep-mcp login`. If it keeps failing: check the student number and password with `credentials-set`; check your computer's clock is right (codes depend on it); try `cegep-mcp login --interactive` to see what the page shows. If you changed your password or authenticator, run `credentials-set` again.

### Your college uses SMS or email codes
They cannot be automated. Use `cegep-mcp login --interactive` (a visible browser opens; you sign in by hand). Sessions last about two hours, so refreshes will stop until you sign in again.

### "A login is already stored"
`credentials-set` asks before replacing a stored login, and `credentials-import` refuses unless you add `--replace`. This protects a working setup from being overwritten by accident.

### "Credentials missing" / "Credential file cannot be decrypted"
Nothing is stored yet, or the key file does not match the encrypted file (restored one without the other). Run `credentials-set` again. In Docker the key is `secret.key` in your data folder; keep it with your backups' key, apart from the data.

### On a new machine or IP the login asks for extra verification
Sign in once with `cegep-mcp login --interactive` on that machine, complete the extra step, and tick "trust this device" if offered. (A Raspberry Pi signed in without extra verification in testing, but colleges differ.)

## Refreshing

### `doctor` says the scraper is broken
Three refreshes in a row failed, so scheduled runs paused. Read "Last error". If it names a page and field (for example `courses: title or description missing`), Omnivox probably changed its layout: update to the latest version ([OPERATIONS.md](OPERATIONS.md#updating)) or see [ADAPTING.md](ADAPTING.md). A successful `cegep-mcp scrape` clears the pause.

### Refreshes stop with "low disk"
Less than 1 GiB free. Free some space; the next refresh resumes. A smaller `mio_body_days` stores fewer message bodies.

### The first refresh takes very long
Normal: it reads every message and downloads every file politely (1-3 second pauses). A large inbox can take 30-45 minutes on a small machine. Messages are fetched in batches (`mio_details_per_run`); the rest arrive on the next refresh.

### Completeness check says verified with gaps
Good, not a failure. "Gaps" are totals that Omnivox does not print or that cannot be compared: for example courses that **drop their lowest results**, where item weights do not add up to the portal's own grade. Those courses are labelled so the assistant uses the portal's grade. A real problem is a line starting `MISMATCH` or `problem:`, which names the course and kind (for example listed 77 of 80 documents).

### Completeness check shows a mismatch
Run `cegep-mcp scrape` again (a page may have loaded slowly). If it persists, the layout changed or an item type is not understood: run `doctor`, and open an issue with the output.

### `already_running`
A refresh is in progress (a lock prevents overlap). Wait for it.

### Messages from long ago have no text
Bodies are fetched only for the last `mio_body_days` days (default 150); older ones keep their list details. Set it larger, or empty for all.

## Using it with an assistant

### The assistant doesn't list the server
Quit and fully reopen the app after configuring. Check the command path is absolute, and run it yourself: `cegep-mcp serve` should start and wait. See [CONNECTING.md](CONNECTING.md).

### HTTP: `401 Unauthorized`
The bearer token is missing or wrong. Send `Authorization: Bearer <token>` (Docker: the value in `deploy/docker/.env`).

### HTTP: connection refused or times out
By default the server only listens on `127.0.0.1`. For other machines install with `--lan <address>` (Docker) or set `CEGEP_MCP_BIND=0.0.0.0` and a token (systemd), and open the firewall port. Check with `curl -i http://<host>:8765/mcp` (a 401 or 406 means it is reachable).

### The server refuses to start: "Binding beyond localhost requires CEGEP_MCP_BEARER_TOKEN"
By design. Set a long random token (`openssl rand -hex 24`).

### Dashboard says "Open the link printed by `cegep-mcp dashboard`"
You need the private link (it contains a token) once per browser. Docker: `docker logs cegep-mcp-dashboard-1 2>&1 | grep Dashboard:`. If you reach it by a name or IP other than `localhost`, that name must be in `CEGEP_MCP_DASHBOARD_HOSTS` (Docker: install with `--lan <name>`).

### Sending a message says "approval_required"
Your client cannot show a confirmation prompt. Open the dashboard, press **Approve** on the waiting message, then ask the assistant to send again.

### "The recipient must be one of your teachers..."
Recipients are limited to your teachers, people you already exchange messages with, and yourself, written the way their name appears in your messages. This guards against a misled assistant mailing strangers.

### A search or grade looks wrong
Ask for the source: `get_item` shows where an item came from, its versions, and related items from other streams (disagreements are served, not hidden). For grades use `get_course_grade`, which carries the portal's own figure and warns about dropped results.

## Still stuck

Open an issue using the bug-report template and paste `cegep-mcp doctor` output. It contains no grades, names or message text. Never paste anything from `raw/screenshots/`, `session/` or `secrets/`.
