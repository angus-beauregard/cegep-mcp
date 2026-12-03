# cegep-mcp

**A self-hosted MCP server for your own Omnivox student account.**

`cegep-mcp` is a small server that signs in to *your* Omnivox (Léa, MIO, news) on a schedule, keeps a private searchable copy on *your* computer, and lets an AI assistant such as Claude answer questions from it: "what is due this week?", "what's on test 2?", "summarize the new calculus slides", "what changed since yesterday?".

> **Unofficial.** Not affiliated with Omnivox, Skytech, or any college. Everything stays on hardware you control. Read [What it will and won't do](#what-it-will-and-wont-do) before you install.

![CEGEP MCP dashboard showing a successful refresh, a completeness check, study notes, and synced data totals](docs/images/dashboard.webp)

*Dashboard with fictional coursework and activity.*

## What you get

- **Everything in one place, kept complete.** Courses, documents (files, links, videos), grades, assignments, class calendar, news, "What's new", and all your messages with attachments. After every refresh it compares what it holds with the totals Omnivox itself prints, per course, and tells you about any gap.
- **A memory of changes.** Nothing is overwritten or deleted: if a teacher removes a file or moves a test date, the old version stays, tagged, and the change is a data point your assistant can read.
- **Search across everything.** One search covers document pages, messages, news, assignments, events and the dates found in course outlines.
- **Honest grades.** The portal's own current grade, how much of the course is marked so far, and a warning on courses that drop their lowest results.
- **Drafts and one safe action.** Your assistant can draft messages to teachers. Sending one needs *your* approval of the exact text, through a prompt the assistant cannot answer.
- **Runs anywhere.** macOS, Linux, a Raspberry Pi or NAS, a home server, a VPS: natively or in Docker.

## What it will and won't do

| It will | It won't |
|---|---|
| Read your own account, politely: one session, pauses between pages, capped requests | Touch anyone else's account, or run as a shared service |
| Keep your login encrypted (macOS Keychain, or an encrypted file with a separate key) | Send your data anywhere except from your college's Omnivox to your own machine |
| Send a message you drafted, **after you approve that exact text** | Send, or submit, anything on its own |
| Save assignment work to a local folder | Submit assignments, answer surveys, register for anything |
| Mark things "read" in Omnivox when it opens them (switchable off) | Hide this from you: it is documented in [Settings](docs/CONFIGURATION.md) |

Ask your college's IT whether automated read access to your own account is acceptable; the author has permission for their own account. Using it is your responsibility.

## Status

Working and tested against **John Abbott College's Omnivox in English** with an authenticator-app (TOTP) second factor. Other colleges on Omnivox may work with small changes ([docs/ADAPTING.md](docs/ADAPTING.md)); French portals need a text-pattern file. A 14-day reliability trial on a Raspberry Pi is in progress (see [docs/PROGRESS.md](docs/PROGRESS.md)), so do not make it your only source for deadlines yet.

## Before you start

1. **An Omnivox account that uses an authenticator app.** To sign in unattended the server needs your authenticator's **setup key** (the long text shown next to the QR code when you enrol the app, or the `otpauth://` link behind it). If you did not save it, enrol the authenticator again to get a new one. SMS or email codes cannot be automated; you would have to sign in by hand every ~2 hours (`cegep-mcp login --interactive`).
2. **A machine that is on when you want fresh data.** Your laptop is fine; a Raspberry Pi, NAS or small server is better.
3. **About 2 GB of disk** for the program and a few hundred MB per semester of documents.

## Install

Download the wheel or Docker deployment archive from [GitHub Releases](https://github.com/angus-beauregard/cegep-mcp/releases). The [release installation guide](docs/install/release.md) takes you from download through first sync and connection. The platform guides below cover system services, updates, and troubleshooting.

| You have | Follow |
|---|---|
| A Mac you use with Claude Desktop | [docs/install/macos.md](docs/install/macos.md) |
| A Linux PC or server (Python 3.12+) | [docs/install/linux.md](docs/install/linux.md) |
| Docker anywhere: Linux, NAS, home server, VPS, Mac | [docs/install/docker.md](docs/install/docker.md) |
| A Raspberry Pi (including CasaOS) | [docs/install/raspberry-pi.md](docs/install/raspberry-pi.md) |
| Windows | [docs/install/windows.md](docs/install/windows.md) (WSL2 or Docker) |

Not sure? **Docker** is the most uniform: the same few commands work on every platform above.

### Quick start on a Mac (about 10 minutes)

```bash
git clone https://github.com/angus-beauregard/cegep-mcp.git
cd cegep-mcp
python3 -m venv .venv && .venv/bin/pip install .       # needs Python 3.12 or newer
.venv/bin/cegep-mcp install-browser                     # one-time, about 100 MB
.venv/bin/cegep-mcp credentials-set                     # student number, password, authenticator key
.venv/bin/cegep-mcp login
.venv/bin/cegep-mcp scrape                              # first refresh: several minutes
.venv/bin/cegep-mcp doctor                              # should say "state: ok"
.venv/bin/cegep-mcp setup                               # adds it to Claude Desktop; then restart Claude Desktop
```

Details, alternatives (`uv`), scheduling and troubleshooting: [docs/install/macos.md](docs/install/macos.md).

## Connect your assistant

Local assistant on the same machine: `cegep-mcp setup` (Claude Desktop on macOS), or add the server by hand. For access from another machine, use an SSH tunnel, private network, or HTTPS reverse proxy and configure authentication. All the options, with copy-paste configuration: [docs/CONNECTING.md](docs/CONNECTING.md). The full list of tools is in [docs/TOOLS.md](docs/TOOLS.md).

Things to try once connected:

- "Run the doctor tool." (a plain-words health report)
- "What is due in the next 7 days?"
- "What's my grade in calculus, and how much of the course is marked?"
- "Search everything about test 2 in calculus and tell me if any sources disagree on the date."
- "What changed since yesterday?"
- "Draft a message to my English teacher saying I'll miss Friday's class." Review it, then ask it to send; you will get a confirmation prompt.

## Everyday commands

| Command | What it does |
|---|---|
| `cegep-mcp doctor` | Health report in plain words; safe to paste into a bug report |
| `cegep-mcp scrape [--scope all\|lea\|home\|mio\|courses]` | Refresh now |
| `cegep-mcp login [--interactive]` | Sign in again (`--interactive` opens a visible browser) |
| `cegep-mcp dashboard` | Local status page and settings |
| `cegep-mcp serve [--http]` | Run the MCP server (stdio, or HTTP for remote assistants) |
| `cegep-mcp drafts [ID] [--copy]` | See local drafts; copy one to paste yourself |
| `cegep-mcp export-calendar FILE.ics` | Calendar file for any calendar app |
| `cegep-mcp purge` | Delete all local data and stored credentials |

Everything else, including the less common commands, is in `cegep-mcp --help`; settings are in [docs/CONFIGURATION.md](docs/CONFIGURATION.md); backups, updates and uninstalling are in [docs/OPERATIONS.md](docs/OPERATIONS.md).

## When something goes wrong

Run `cegep-mcp doctor` first: it names the failing page and what to do. Then see [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md). If you open an issue, paste the doctor output (it contains no grades, names or message text).

## Security in brief

- Your password and authenticator key are stored encrypted, never in config files, logs or the repository.
- The scraper runs behind a default-deny network guard (read-only pages only). A test fails the build if any click, form fill or submit is added to the code.
- Everything from Omnivox is treated as untrusted data and labelled as such, to help the assistant distinguish portal content from user instructions.
- The server listens on localhost unless you choose otherwise, and refuses to listen on a network without a bearer token.

More: [SECURITY.md](SECURITY.md) and [docs/HARDENING.md](docs/HARDENING.md).

## Documentation map

[Install guides](docs/install/) · [Connecting assistants](docs/CONNECTING.md) · [Configuration](docs/CONFIGURATION.md) · [Tools](docs/TOOLS.md) · [Operations](docs/OPERATIONS.md) · [Troubleshooting](docs/TROUBLESHOOTING.md) · [Hardening a server](docs/HARDENING.md) · [Adapting to another college](docs/ADAPTING.md) · [Data schemas](docs/SCHEMAS.md) · [Client notes](docs/CLIENTS.md) · [How the portal is laid out](docs/PORTAL_MAP.md) · [Progress](docs/PROGRESS.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

## License

Code: [MIT](LICENSE), copyright 2026 Angus Beauregard. Your documents, messages and grades stay yours and your college's; the license does not cover them or any third-party software ([details](docs/LICENSING.md)).
