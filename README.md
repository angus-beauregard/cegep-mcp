# cegep-mcp

**A local MCP server that gives your AI assistant read access to your own Omnivox student account.** Courses, documents, grades, assignments, events, news, messages and what changed since it last looked, all searchable and kept on your own computer.

Unofficial and not affiliated with Omnivox, Skytech, or any college. Reading is the default: it only ever reads your account. The **one write it can do is send a message you approved**: your assistant drafts it, you approve that exact text through a prompt the assistant cannot answer, then it is sent. It never submits assignments or answers surveys (assignment work is saved to a local folder for you to upload yourself). Opening a message or document in Omnivox may mark it as read (you can switch that off, see below).

> Early development. The 14-day reliability trial is not complete, so do not rely on it as your only source for grades or deadlines.

## What it does

- **Keeps everything, and says what changed.** Every item is versioned. If a teacher removes or replaces a file, or a date changes, the old version stays, tagged `removed` or `superseded`, and the change is a data point your assistant can read (`changes_since`, `get_history`).
- **Checks itself against the portal.** The portal prints its own totals (for example "Distributed documents 78"). Every refresh compares them with what was found and what is stored, per course, and reports any gap.
- **Serves data; the only action is a human-approved message.** When two sources disagree (a message says the test moved, the calendar says it did not) both are served with their source and age. Your assistant decides.
- **Searches across everything.** One `search` covers documents and their pages, messages, news, assignments, events, and dates found in course outlines. Default depth is thorough.
- **A browsable library.** `~/.cegep-mcp/data/library/<course>/<category>/` holds every file; links and videos are clickable `.webloc`/`.url` files.
- **Calendar feed.** Titles lead with the course ("Cellular Biology: Midterm").

## Sending a message (human approval required)

Your assistant saves a draft (`draft_mio_message` / `draft_mio_reply`), shows it to you in the chat, and calls `send_draft`. You are then asked through your client's own confirmation prompt, which the assistant cannot answer. If your client cannot show one, the draft waits on the dashboard for an **Approve** button instead, and the assistant calls `send_draft` again afterwards.

- An approval covers one exact text. Editing the draft cancels it, it expires after 15 minutes, and it works once.
- Recipients are limited to your teachers, people you already exchange messages with, and yourself. Up to 5 messages a day, one a minute.
- A send that cannot be confirmed is never retried automatically; check the Sent folder.
- Replies are sent as a new message to the sender with an `RE:` subject (not threaded).
- Only the compose pages and the recipient picker are reachable while sending; the network guard blocks the final Send until the form is filled and the recipient verified.

## Quick setup (macOS + Claude Desktop)

Requirements: macOS, Claude Desktop, Python 3.12+, and `uv`.

```bash
brew install uv
git clone https://github.com/angus-beauregard/cegep-mcp.git
cd cegep-mcp
uv tool install --from . cegep-mcp
cegep-mcp install-browser
cegep-mcp credentials-set      # student number, password, authenticator key (hidden input, stored in the Keychain)
cegep-mcp login                # headless sign-in; use --interactive for a visible browser
cegep-mcp setup                # adds the server to Claude Desktop; restart Claude Desktop afterwards
cegep-mcp scrape               # first refresh (a few minutes; messages and files take longer)
cegep-mcp dashboard            # optional: local status page and settings
cegep-mcp schedule-install     # optional: refresh every few hours (prints the launchctl command)
```

The login lasts roughly two hours; refreshes sign in again once automatically, and stop and say so in `doctor` if that fails.

## Running it on a Raspberry Pi (CasaOS or any Docker host)

`deploy/casaos/` has a compose file (scheduler, MCP server on port 8765 with a bearer token, dashboard on 8766) and an installer. From the Mac, `sh deploy/casaos/push-to-pi.sh` copies the code, builds the images on the Pi, moves your login into the Pi's encrypted credential file (Linux has no Keychain; the key lives in a separate file), signs in, and starts the scheduled refreshes. `cegep-mcp doctor` on the Pi reports the 14-day trial: days elapsed and the share of clean full refreshes against the 95% goal. Binding beyond localhost always requires the bearer token.

## Commands

| Command | Purpose |
|---|---|
| `install-browser` | Download the private Chromium used for refreshes |
| `credentials-set` | Store the college login in the macOS Keychain |
| `login [--interactive]` | Sign in and save the browser session |
| `scrape [--scope all\|lea\|home\|mio\|courses]` | Refresh local data |
| `doctor` | Plain-words health report, safe to paste in a GitHub issue |
| `dashboard` | Local status page and settings (localhost only, private link) |
| `serve [--http]` | Run the MCP server (stdio by default) |
| `drafts [ID] [--copy]` | List or show local drafts; copy a body to paste into Omnivox yourself |
| `rebuild-library`, `rebuild-derived`, `reprocess` | Regenerate the library folder, search tags and outline data, or re-convert stored files |
| `export-calendar FILE.ics`, `rotate-calendar-token` | Calendar export and feed token |
| `schedule-install`, `schedule-remove` | macOS launchd refresh job |
| `purge` | Delete all local data and Keychain entries |

## Settings

Edit from the dashboard or `~/.cegep-mcp/config.yaml`: `search_depth` (fast, balanced, thorough), `interval_hours`, `mark_as_read` (`avoid` never opens unread messages), `mio_body_days` (how far back message bodies are fetched; older messages keep list details), `events_months_back/ahead`, `mio_details_per_run`. The server stores no per-agent preferences, only a change cursor per consumer, so your assistant filters and you can change assistants freely.

## Security and privacy

- Password and authenticator key live only in the macOS Keychain. The browser session is private under `~/.cegep-mcp/session/`.
- Everything stays under `~/.cegep-mcp/`; nothing is sent anywhere except to your college's Omnivox over HTTPS. Link destinations are saved but never contacted.
- The scraper runs behind a default-deny network guard: GET only, an allow-list of read-only pages, and two reviewed exceptions: the message list's page change, and the compose flow, which is armed only for one approved message and cannot Send until the form is verified. A test fails the build if any click, form fill or submit is added to the code.
- Everything read from Omnivox is untrusted data: tool results are labelled. The only tool that can write to Omnivox is `send_draft`, and it cannot run without a human approval it has no way to give itself.
- The dashboard binds to 127.0.0.1, needs a private token, and checks Host and Origin. It never displays credentials, messages or grades.
- `cegep-mcp purge` deletes local data and Keychain entries. Never commit credentials, session files, real portal captures, grades, or teacher documents.

## Development

```bash
uv sync --extra dev
uv run playwright install chromium
make verify          # lint, types, tests (unit, contract, end-to-end on a fake portal), secret scan
make docker-verify   # the same inside the container
```

Tests never touch the live site: a local fake portal (`fake_omnivox/`) and synthetic fixtures cover login with an authenticator step, expired sessions, layout changes, removals, replaced files, paging and failures.

See [the PRD](PRD-omnivox-mcp.md), [milestones](docs/MILESTONES.md), [progress](docs/PROGRESS.md), [portal map](docs/PORTAL_MAP.md), [schemas](docs/SCHEMAS.md), [client notes](docs/CLIENTS.md), and [license notes](docs/LICENSING.md). Project code is MIT licensed; college and teacher content is excluded.
