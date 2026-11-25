# Install on macOS

Best for: a Mac you use with Claude Desktop. Tested on macOS 15 (Apple silicon).

## What you need

- Python **3.12 or newer** (`python3 --version`). If you have an older one: `brew install python@3.12`, or use the `uv` route below, which fetches Python for you.
- Your student number, password, and the authenticator **setup key** (see [Before you start](../../README.md#before-you-start)).
- About 2 GB free disk.

## 1. Install

Pick one.

**A. Plain Python (no extra tools)**

```bash
git clone https://github.com/angus-beauregard/cegep-mcp.git
cd cegep-mcp
python3 -m venv .venv
.venv/bin/pip install .
```

From here, run commands as `.venv/bin/cegep-mcp ...` (or `source .venv/bin/activate` and drop the prefix).

**B. `uv` (installs Python if needed, puts `cegep-mcp` on your PATH)**

```bash
brew install uv            # or: pip install uv
git clone https://github.com/angus-beauregard/cegep-mcp.git
cd cegep-mcp
uv tool install --from . cegep-mcp
uv tool update-shell       # only if it says the tool folder is not on your PATH; then open a new Terminal
```

Check it: `cegep-mcp --version` prints a version number.

## 2. Download the private browser (once)

```bash
cegep-mcp install-browser
```

About 100 MB. It is used only to read Omnivox, never for anything else.

## 3. Store your login

```bash
cegep-mcp credentials-set
```

It asks for your student number, password, and the authenticator setup key. Typing is hidden. They go into the **macOS Keychain** (nothing is written to a file). If you paste a bad key you get a plain message, not a crash; spaces and an `otpauth://` link are both accepted.

## 4. Sign in and do the first refresh

```bash
cegep-mcp login          # headless; prints {"login_state": "authenticated"}
cegep-mcp scrape         # first full refresh: roughly 10-30 minutes depending on your inbox
cegep-mcp doctor
```

A healthy `doctor` ends with lines like `Last refresh: ... (state: ok)` and `Completeness check: verified`. If the check says "verified with gaps", that is normal for courses that drop their lowest results (see [Troubleshooting](../TROUBLESHOOTING.md#completeness-check-says-verified-with-gaps)).

> The first time the Keychain is used from a new program, macOS may ask permission. Choose **Always Allow**, or scheduled refreshes will stall on the prompt.

## 5. Connect Claude Desktop

```bash
cegep-mcp setup
```

This adds `cegep-mcp` to Claude Desktop's configuration (keeping any other servers you have). **Quit and reopen Claude Desktop**, then ask it: *"Run the doctor tool."* Other assistants, or doing it by hand: [Connecting assistants](../CONNECTING.md).

## 6. Keep it fresh automatically (optional)

```bash
cegep-mcp schedule-install
```

It prints one `launchctl bootstrap ...` command; run it to start the schedule. The job runs every few hours (set `interval_hours` in [Configuration](../CONFIGURATION.md)), skips quiet hours (01:30-05:00), and signs in again by itself when the ~2 hour session expires. Remove it with `cegep-mcp schedule-remove`.

Your Mac must be awake for scheduled refreshes; a Raspberry Pi or home server is better for that ([Docker](docker.md), [Raspberry Pi](raspberry-pi.md)).

## 7. Optional extras

- **Dashboard:** `cegep-mcp dashboard` opens a local status page with settings and, when your assistant wants to send a message and cannot show a prompt, the Approve button.
- **Calendar:** `cegep-mcp export-calendar semester.ics` makes a file you can import into any calendar app.

## Update

```bash
cd cegep-mcp && git pull
.venv/bin/pip install .          # route A
uv tool install --reinstall --from . cegep-mcp   # route B
```

Your data and settings are untouched. See [Operations](../OPERATIONS.md).

## Uninstall

`cegep-mcp purge` deletes `~/.cegep-mcp` and the Keychain entries. Then remove the `cegep-mcp` entry from Claude Desktop's configuration, run `cegep-mcp schedule-remove` if you scheduled it, and delete the cloned folder.
