# cegep-mcp

**A local MCP server for your own Omnivox student account.** Search course documents, check grades and upcoming assignments, and read campus updates from Claude Desktop.

Unofficial and not affiliated with Omnivox, Skytech, or any college. Read-only in Omnivox: it never sends MIOs, submits assignments, or answers surveys. Opening a message or document may mark it as read.

> Early development: data coverage and the 14-day reliability trial are not complete. Do not rely on it as the sole source for grades or deadlines.

## Quick setup: macOS + Claude Desktop

Requirements: macOS, Claude Desktop, Python 3.12+, and `uv`.

```bash
brew install uv
git clone https://github.com/angus-beauregard/cegep-mcp.git
cd cegep-mcp
uv tool install --from . cegep-mcp
cegep-mcp setup
cegep-mcp setup
```

The interactive login opens a browser for college sign-in and the authenticator step. Restart Claude Desktop after `setup`, then confirm `cegep-mcp` is connected. The first scrape can take several minutes.

Update after pulling code:

```bash
git pull
uv tool install --reinstall --from . cegep-mcp
```

## What Claude can do

- Search and summarize indexed current-semester course documents.
- List courses, assignments, and grades from the latest scrape.
- Read campus news and “What’s new” as those scrapers become available.
- Save a reply as a local draft. Nothing is sent to Omnivox.
- Export an ICS calendar with `cegep-mcp export-calendar semester.ics`.

Claude Desktop is the documented client. MCP support depends on the client and plan; you choose the Claude model. Tool results use cached data, so rerun `cegep-mcp scrape` to refresh.

## Security and privacy

- Password and TOTP setup secret use macOS Keychain for automatic login. Browser session files are private under `~/.cegep-mcp/session/`.
- Grades, messages, documents, and index stay under `~/.cegep-mcp/`.
- Never commit credentials, session files, real portal captures, grades, or teacher documents.
- To delete local app data and Keychain credentials, run `cegep-mcp purge`.

## Commands

| Command | Purpose |
|---|---|
| `cegep-mcp setup` | Configure Claude Desktop |
| `cegep-mcp login --interactive` | Sign in through a browser |
| `cegep-mcp scrape` | Refresh local data |
| `cegep-mcp serve` | Run MCP over stdio |
| `cegep-mcp doctor` | Show health status |
| `cegep-mcp export-calendar FILE.ics` | Export calendar |
| `cegep-mcp purge` | Delete local data and Keychain credentials |

## Development

```bash
uv sync --extra dev
uv run playwright install chromium
uv run make verify
```

See [the PRD](PRD-omnivox-mcp.md), [progress](docs/PROGRESS.md), [portal map](docs/PORTAL_MAP.md), and [license notes](docs/LICENSING.md). Project code is MIT licensed; college and teacher content is excluded.
