# cegep-mcp

**A local MCP server that gives your AI assistant read access to your own Omnivox student account.** Courses, documents, grades, assignments, events, news, messages and what changed since it last looked, all searchable and kept on your own computer.

Unofficial and not affiliated with Omnivox, Skytech, or any college. It is **read-only in Omnivox**: it never sends a message, submits an assignment, or answers a survey. Replies and assignment work are saved as local drafts and files that you copy out yourself. Opening a message or document in Omnivox may mark it as read (you can switch that off, see below).

> Early development. The 14-day reliability trial is not complete, so do not rely on it as your only source for grades or deadlines.

## What it does

- **Keeps everything, and says what changed.** Every item is versioned. If a teacher removes or replaces a file, or a date changes, the old version stays, tagged `removed` or `superseded`, and the change is a data point your assistant can read (`changes_since`, `get_history`).
- **Checks itself against the portal.** The portal prints its own totals (for example "Distributed documents 78"). Every refresh compares them with what was found and what is stored, per course, and reports any gap.
- **Serves data, never acts.** When two sources disagree (a message says the test moved, the calendar says it did not) both are served with their source and age. Your assistant decides.
- **Searches across everything.** One `search` covers documents and their pages, messages, news, assignments, events, and dates found in course outlines. Default depth is thorough.
- **A browsable library.** `~/.cegep-mcp/data/library/<course>/<category>/` holds every file; links and videos are clickable `.webloc`/`.url` files.
- **Calendar feed.** Titles lead with the course ("Cellular Biology: Midterm").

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
| `drafts [ID] [--copy]` | List or show local drafts; copy a body to paste into Omnivox |
| `rebuild-library`, `rebuild-derived`, `reprocess` | Regenerate the library folder, search tags and outline data, or re-convert stored files |
| `export-calendar FILE.ics`, `rotate-calendar-token` | Calendar export and feed token |
| `schedule-install`, `schedule-remove` | macOS launchd refresh job |
| `purge` | Delete all local data and Keychain entries |

## Settings

Edit from the dashboard or `~/.cegep-mcp/config.yaml`: `search_depth` (fast, balanced, thorough), `interval_hours`, `mark_as_read` (`avoid` never opens unread messages), `mio_body_days` (how far back message bodies are fetched; older messages keep list details), `events_months_back/ahead`, `mio_details_per_run`. The server stores no per-agent preferences, only a change cursor per consumer, so your assistant filters and you can change assistants freely.

## Security and privacy

- Password and authenticator key live only in the macOS Keychain. The browser session is private under `~/.cegep-mcp/session/`.
- Everything stays under `~/.cegep-mcp/`; nothing is sent anywhere except to your college's Omnivox over HTTPS. Link destinations are saved but never contacted.
- The scraper runs behind a default-deny network guard: GET only, an allow-list of read-only pages, and a single reviewed POST (the message list's page change). A test fails the build if any click, form fill or submit is added to the code.
- Everything read from Omnivox is untrusted data: tool results are labelled, and no tool can send, submit or change anything in Omnivox.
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
