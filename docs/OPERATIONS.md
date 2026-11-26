# Operations

Day-to-day running: health, updating, backups, logs, and removal.

## Health

```bash
cegep-mcp doctor            # plain words; exit code 0 = healthy, 1 = needs attention
cegep-mcp doctor --as-json  # same, for scripts
```

What it tells you: whether you are signed in, when the last refresh ran and how it ended, when the next one is due, whether the scraper is paused after repeated failures, the completeness check against Omnivox's own totals, how much data is held, unknown item types (kept as raw data; please report them), disk use, and the settings in effect. In Docker, run it as `./deploy/docker/cegep doctor`.

The **dashboard** (`cegep-mcp dashboard`) shows the same, live.

## The refresh cycle

- Every `interval_hours` (default 3) a full refresh runs, plus a random delay of up to `jitter_minutes` (default 45), skipping **01:30-05:00** local time. The first run happens shortly after the scheduler starts.
- An Omnivox session lasts about **two hours**. When it expires the refresh signs in again once, automatically, using your stored login. A second failure is reported, never retried in a loop.
- **Three failed refreshes in a row** mark the scraper broken and pause scheduled runs until a manual `cegep-mcp scrape` succeeds (so a layout change cannot hammer your account). `doctor` says so.
- A refresh pauses by itself when free disk space drops below 1 GiB.
- Refreshes are polite: one session, 1-3 second pauses, and a cap on requests.

Refresh now: `cegep-mcp scrape`. Only part of it: `--scope lea` (courses), `home` (news, What's new), `mio` (messages).

## Where things are

Data folder (`~/.cegep-mcp`, or `CEGEP_MCP_HOME`):

| Path | What |
|---|---|
| `index.sqlite3` | The searchable database (versioned; WAL mode adds `-wal` and `-shm` files) |
| `data/originals`, `data/markdown`, `data/library` | Downloaded files, their text, and a browsable copy (`library/<course>/<category>/`) |
| `data/assignments` | Work files your assistant saved for assignments (never uploaded) |
| `config.yaml` | Your settings ([Configuration](CONFIGURATION.md)) |
| `session/` | The signed-in browser session |
| `secrets/` | The encrypted login and its key (Linux/Docker; on macOS the login is in the Keychain) |
| `logs/runs.jsonl` | One line per refresh, no private data (feeds the reliability trial) |
| `raw/screenshots/` | A screenshot of the last failing pages, for debugging. May contain private content; never share it |

## Updating

```bash
git pull
```

then reinstall the way you installed: `pip install .` in your venv, `uv tool install --reinstall --from . cegep-mcp`, or `sh deploy/docker/install.sh` (rebuilds and restarts; data kept). Restart the scheduler or services afterwards. The database upgrades itself on first start. Read [CHANGELOG.md](../CHANGELOG.md) for anything that needs your attention.

If a refresh starts failing after Omnivox changes its pages, `doctor` names the page and field. Updates that adjust the selectors are the usual fix ([ADAPTING.md](ADAPTING.md)).

## Backup and restore

Back up the data folder. For a consistent copy of the database while it runs, use SQLite's backup, not a plain copy of the `.sqlite3` file:

```bash
sqlite3 ~/.cegep-mcp/index.sqlite3 ".backup '/path/to/backup/index.sqlite3'"
cp -R ~/.cegep-mcp/data ~/.cegep-mcp/config.yaml /path/to/backup/
```

(Or stop the scheduler and copy everything.) You do not need to back up `session/`; sign in again after a restore. Treat backups as sensitive: they contain your grades and messages. The encrypted login is only recoverable with its key file, which you should store separately; on macOS the Keychain holds the login, so re-enter it with `credentials-set` on a new machine.

**Restore:** stop the scheduler, put the files back, `cegep-mcp credentials-set`, `cegep-mcp login`, `cegep-mcp doctor`.

**Move to another machine:** copy the data folder, then on the new machine store the login (`credentials-set`, or pipe it: `cegep-mcp credentials-export | ssh host '... credentials-import'`).

## The 14-day reliability trial

`doctor` reports "day N of 14, X/Y full refreshes clean" from `logs/runs.jsonl`. It passes at 14 days and 95% clean. A run counts as clean when it finished with no errors.

## Logs

- Docker: `docker logs cegep-mcp-scheduler-1` (and `-mcp-1`, `-dashboard-1`).
- systemd: `journalctl --user -u cegep-mcp-scheduler`.
- macOS schedule: `~/.cegep-mcp/logs/launchd.err`.

Logs and `doctor` never contain passwords, message text or grades.

## Uninstall

`cegep-mcp purge` deletes the data folder and the stored login. Then remove the scheduler (launchd/systemd/Docker), remove the assistant configuration entry, and delete the clone. In Docker: `./deploy/docker/cegep purge`, then `docker compose ... down` and delete the data folder.
