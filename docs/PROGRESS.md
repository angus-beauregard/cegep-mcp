# Progress

## Restart decisions — 2026-11-24

Owner requested a fresh implementation, replacing the deleted prior implementation.
Private destination: angus-beauregard/cegep-mcp. Copyright: Angus Beauregard.
Owner confirms IT permission for their own John Abbott account.
Current semester only; previous semesters deferred. Read-status changes allowed.
No remote message sending, submissions, account management, or surveys.
Credentials migrated and verified in macOS Keychain; plaintext login.md removed.
14-day reliability trial remains pending and must not be reported complete.
Local stdio clients first; cloud hosting and remote client compatibility deferred.

## Gate 0 — in progress

Password plus generated TOTP successfully authenticated in the shared browser.
Home, Léa, course document listing, PDF response, MIO inbox and message detail reached.
PDF retrieval returned application/pdf with a nonempty body.
Session lifetime has not been measured. Standalone headless scraper not yet verified.
No claims of Gate 0 completion until the standalone probe passes.

## Verification update — 2026-11-24

The `make docker-verify` run completed successfully on the local ARM64 container:
Ruff check/format, mypy (23 source files), 17 tests, and secret scan all passed.
The 17 tests include the fake portal's TOTP login, incremental grade/document
changes, layout failure, and expired session.

The Claude Desktop setup command now preserves other configured MCP servers,
sets private permissions, attempts Keychain login, and starts the initial scrape.
The README documents macOS setup and current project limitations.

Live index counts previously observed: 6 courses, 86 documents, 101 parsed grade
rows, and 20 assignments. User's portal totals are 159 documents, 77 grades, and
20 assignments. Therefore document and grade parsing are not reconciled. Do not
use those live index counts as authoritative. A new live run is required only
after the semester filter and grade row parser are corrected.

Remaining before a complete release: explicit semester filtering; reconcile
course-by-course document and grade totals; document metadata fidelity; news and
What's New details; events, calendar, and schedule ingestion; MIO folder,
attachment, and pagination coverage; retries and screenshots; storage guard and
purge checks; Claude client end-to-end checkpoint; 14-day reliability trial;
private GitHub repository creation and push.

## Claude Desktop client check

The owner confirmed that Claude Desktop loaded the local MCP server and ran
`status` and `list_courses` successfully. The latter returned six courses.
The mobile Léa baseline for Fall 2026, all classes, is 160 documents, 20
assignments, 77 grades, and 5 events. The cached index has 86 documents, 20
evaluations, and 101 grade rows. Of those grade rows, 77 have numeric scores
and 24 have no numeric score. This matches the mobile grade count numerically.
The document gap and evaluation layout errors remain open. The old run
counted documents only after finishing each course's download loop, so the run
count of one underreported the files already indexed.

## M1 — Versioned data core — complete (2026-11-24)

Plan: see docs/MILESTONES.md (rebuilt from owner answers). Open questions: QUESTIONS.md.

Built: entity state (`active`/`removed`), per-version history tagged
`current`/`superseded`/`removed`, typed change events (`created`, `updated`, `removed`,
`restored`) with per-field diffs and a `seq` cursor, and tombstoning that never deletes.
The scraper tombstones only after a complete listing and refuses to remove anything when
the listing is empty or would remove most of the held items (`removal_blocked_incomplete_listing`).
MCP: new `get_history`, `changes_since(after_seq=…)`, and `include_removed` on documents,
grades and evaluations (24 tools, none can write to Omnivox).

Verification: `make verify` and `make docker-verify` green (24 tests). The migration was run
on a copy of the live index: all counts preserved (6 courses, 86 documents, 20 evaluations,
101 grades, 7 messages) and every item received a version-1 history row.
No live Omnivox contact in this milestone.

Known limits carried to later milestones: replaced files under an unchanged document id are
not yet detected (M3); search still returns chunks of removed documents without a tag (M5);
the live count mismatch (86 vs 160 documents) is unchanged (M2).

## M2 — Completeness reconciliation — complete (2026-11-24)

Cause of the 86-of-160 gap: the document parser read only `tr.itemDataGrid` rows, but the
portal alternates with `itemDataGridAltern`; it also dropped external links and videos, and
its category regex discarded every mixed-case category. Fixed: the title anchor is now the
unit, items have a `kind` (file/link/video/unknown), and categories are kept as filed.
The Léa entry chain also changed (bootstrap redirects through /cvir/Service.aspx); the guard
now accepts those hops only as redirect targets, and a stalled parallel-fetch bug was fixed
(see docs/PORTAL_MAP.md). Assignment pages with none are read as empty, not a layout error.

Reconciliation: each run compares the portal's own landing counts with the listed items and
with what is indexed, per course and kind (documents, assignments, weighted grade total).
Result in `status` (first item) and the `reconciliation` status record. `verified` = no
mismatch or unreadable page; `complete` = also nothing unverifiable. An unread page can
never count as verified.

Live result (read-only, 62 requests, no errors): documents 163 listed = 163 on the landing
page = 163 indexed (147 files, 12 links, 4 videos; all 147 files downloaded);
assignments 20 = 20; grades 101 rows, 77 scored (= mobile count). Weighted grade totals match
the landing page for 4 of 6 courses; the other 2 drop their lowest results, so their nominal
weights cannot sum to the portal total and are reported as unverifiable gaps (`complete`
is therefore false). Web shows 163 documents where the mobile app showed 160.

Verification: `make verify` and `make docker-verify` green (35 tests). Pre-change index
backed up outside the repo before the live run.

Open for later milestones: events (5 on mobile) and schedule are not ingested yet (M4); two
files are converted_state=unsupported (M3); links/videos are metadata only until M3 saves
link files and resolves the final URL; replaced-file detection by listed size (M3).

## M3 — Documents and links — complete (2026-11-24)

- Browsable `library/<course>/<category>/<date> <title>.<ext>` under the data folder: hard
  links to the content-addressed originals (no extra disk), `.webloc` + `.url` files for
  links and videos, and `_superseded/` / `_removed/` folders for replaced or removed items.
  `cegep-mcp rebuild-library` regenerates it from the index.
- External links keep the destination the portal prints (not contacted: no third-party
  requests). Portal videos are resolved to their embedded player as a normal watch link.
- Replaced files: the listing's filename, size and date are a fingerprint; a change
  re-downloads, the new hash becomes a new version, the old original and markdown stay.
- Converters: RTF added; `cegep-mcp reprocess` re-converts stored originals (fixed the 2
  previously unsupported files; no download). Teacher is parsed from the course card.
- Live (read-only): 163 documents verified, 147 converted, 16/16 links and videos have a
  URL, 179 library entries. Verification: `make verify` green (38 tests).

## M4 — Remaining data streams — complete (2026-11-24)

Added: latest news (full body + links), What's new (per-service counts), class calendar
events (month walk, per-class, tombstoned when removed), weekly schedule from the course
card, MIO (inbox, sent, drafts, deleted; paged; bodies within `mio_body_days`; attachments
downloaded and converted like documents; per-run detail cap; messages in two folders keyed
separately). Added a single scrape runner with a lock, one automatic re-login, and a
low-disk guard. The old MIO code keyed messages by row position (tr1...); those 7 records
are retired (kept, tagged removed).

Verification: `make verify` green (48 tests). Live results: see the M4 live note below.

M4 live result (read-only, 112 requests, no errors): news 20 (all with bodies), What's new 5
services, schedule 12 weekly meetings, class events 11, documents 164 (a teacher posted one
during the session; reconciled), MIO inbox 419 + sent 88 messages, bodies for messages within
the 150-day window (`mio_body_days`; older ones keep list metadata only), attachments
converted and indexed. Unread MIO count reconciles against the What's new count.
Environment note: the disk filled during this milestone (outside this project); the scraper
now refuses to run below 1 GiB free.

## M5 — Agent-facing API — complete (2026-11-24)

- Tags and one full-text table across every stream (derived data, `cegep-mcp rebuild-derived`;
  rebuilt automatically after every scrape). Removed items stay searchable, flagged.
- `search(query, depth)`: `thorough` (default: tags, then full text, then document pages, then
  related items), `balanced`, `fast`. `search_depth` is a setting. Results are pointers with
  provenance (stream, version, first/last seen) and why they matched.
- `get_item(kind, id)`: record, tags, version count and related data points (e.g. a test's
  evaluation date next to a calendar event or outline date), so disagreements are visible.
  The server never decides which source is right.
- `list_outline`: dated evaluations/topics extracted from course plans and schedules
  (heuristic, source line kept; live: 38 items across 4 courses).
- Per-consumer change cursors: `changes_since(consumer=...)` + `ack_changes`. The server
  stores only the cursor, never preferences.
- Calendar feed titles lead with the course ("Cellular Biology: Midterm") and include outline
  items; their description names the source document.
Known gap: ranking is heuristic; the "study for test" scenario passes in tests, and live
ranking looks sensible but is not tuned further. Verification: `make verify` green (58 tests).

## M6 — Settings and local dashboard — complete (2026-11-24)

`cegep-mcp dashboard` serves a localhost-only page (token link printed in the terminal, cookie
afterwards, Host and Origin checks against DNS rebinding and cross-site posts). It shows
health, the completeness check, data held per stream (with removed counts), a setup
checklist, and validated settings (search depth, refresh interval, mark-as-read, message-body
window, calendar months, per-run message cap) saved privately to config.yaml. It never shows
credentials, message text or grades, and the MCP tools cannot reach it, so an agent cannot
change its own settings. `mark_as_read: avoid` now really skips unread messages.
`cegep-mcp credentials-set` stores the login in the Keychain with hidden input.
Verification: `make verify` green (63 tests); the live page was loaded and inspected.

## M7 — Local drafts and assignment staging — complete (2026-11-24)

- Drafts: `draft_mio_reply` (recipient and RE: subject filled in), `draft_mio_message` (new
  message; teacher resolved from the course card), `update_draft` (every revision kept in
  history), `get_draft`, `list_drafts`, `delete_draft`. `cegep-mcp drafts [ID] [--copy]` shows a
  draft or copies its body so the student pastes it into Omnivox themselves. Every draft
  carries `sent: false`; there is no send path.
- Assignment staging: `stage_assignment_file` saves a work file (text or base64) under
  `data/assignments/<course>/<assignment>/` as a new numbered version each time, never
  overwritten, never uploaded (`uploaded: false`); `list_staged_files`.
- Guard: a code-scan test lists every browser interaction in the codebase (sign-in form and the
  MIO "next page" link only) and fails the build if a new click, fill, submit or POST appears;
  a second test asserts no tool name contains send/submit/upload/register.
Verification: `make verify` green (66 tests); a live draft round trip resolved a real teacher
and was deleted.

## M8 — Reliability and release prep — complete except the 14-day trial (2026-11-24)

Done and verified:
- Retries: page loads retry twice with backoff on server errors and timeouts (never on an
  expired session); a failing page leaves a private screenshot (owner-only, outside the repo,
  last 20 kept); three failed runs in a row set `scraper_broken` and pause scheduled runs
  until a manual run succeeds; one automatic re-login on an expired session.
- `doctor` (CLI and MCP tool): plain words, no private data; names the failing page and field
  after a layout change (mutation test), lists unknown item types, storage vs the 4 GB guard,
  config, schedule state. `schedule-install` writes the launchd job (not started by itself).
- Storage/low-disk guard (refuses to refresh under 1 GiB free); `purge` tested against a fake
  Keychain and a temporary home.
- Real stdio client session against the server process (docs/CLIENTS.md).
- Container: `make docker-verify` green on arm64 (74 tests); the service image builds for
  linux/amd64 and linux/arm64. Dependency licenses regenerated, none copyleft.
- Secret hygiene: the secret scan passes, and the real Keychain values are absent from every
  branch and tag in git history. Note: the T3 app's local checkpoint refs (`refs/t3/...`) hold
  an old snapshot containing the plaintext `login.md` from before it was migrated to the
  Keychain; those refs are local only and are never pushed. Consider changing the college
  password and re-enrolling the authenticator, since that plaintext file existed on disk.

NOT done, and not claimed: the 14-day reliability trial (95%+ scrape success on the schedule).
Start it with `cegep-mcp schedule-install` and the printed `launchctl bootstrap` command, then
check `cegep-mcp doctor` daily. Also not verified: other MCP clients (docs/CLIENTS.md).

## Post-M8 additions — 2026-11-24

- **Grades:** `get_course_grade` returns the portal's own current grade, the share of the course
  already graded, class average/median, and tags courses that drop their lowest results
  (item weights are nominal there; trust the portal's figure).
- **Linux/Pi support:** encrypted-file credential store (Fernet; key in a separate file or a
  mounted secret), `credentials-export`/`-import` for moving the login without ever printing it,
  LAN binding only with a bearer token, Docker bundle and installer (`deploy/docker/`),
  scheduler runs one refresh 30 seconds after start, and `doctor` reports the 14-day trial
  (day count and clean-run rate against 95%). `push-to-pi.sh` does the whole install from the Mac.
- **Sending (owner decision: allow, with human approval):** `send_draft` + dashboard Approve
  fallback; approval bound to the exact text, 15-minute expiry, single use, recipient allow-list
  (teachers, past correspondents, the student), 5/day and 1/minute, never auto-retried, guard
  armed per message with the final Send blocked until the form is verified. Verified on the fake
  portal (95+ tests) and live: the recipient picker selected the student, the form was filled in a
  dry run, and ONE real test message addressed to the student was sent, confirmed in Sent, and
  arrived in the inbox with the exact body and line break (owner-approved test).
- **(Superseded below: the Pi deployment was completed using sudo.)** Pi deployment note: macOS Local Network privacy blocks this assistant's shell from
  reaching anything on the LAN (even the router), although the Pi works from the owner's phone.
  The owner runs the Docker installer from their own Terminal (or grants Local Network
  access to the app running the assistant). The 14-day trial has therefore NOT started.

## Raspberry Pi deployment and 14-day trial — started 2026-11-25

Reached the Pi by running ssh through `sudo` (root is not subject to macOS Local Network
privacy). The Pi is a Raspberry Pi (aarch64, Debian 13, 3.8 GB RAM, 15 GB disk with about 3 GB
free) that also runs Home Assistant and a Matter server, which were left untouched.
Because the disk is small the image is built on the Mac (headless Chromium shell only, 1.7 GB)
and streamed to the Pi; the Raspberry Pi guide now documents exactly that.

Running as three containers under /DATA/AppData/cegep-mcp: scheduler (refresh every 3 hours,
quiet hours 01:30-05:00), MCP server on :8765 (bearer token required, 401 without it) and
dashboard on :8766 (private token link). The college login was moved from the Mac Keychain into
the Pi's encrypted credential file (key in a separate file). Sign-in from the Pi's new address
worked without extra verification.

First runs: the first full refresh failed with "mio: message id missing" (the slower Pi read a
message list while it was still rendering); fixed by waiting for the list to settle and by
recording a folder problem instead of failing the run. The next full refresh was clean:
state ok, 0 errors, completeness check verified, same data as the Mac (200 documents, 509 messages,
38 outline items). Trial clock: first run 2026-11-25 01:20 UTC, so the earliest pass date is
2026-12-09; it counts that first failure. Check any time:
`ssh <user>@<pi-address> 'sudo docker exec cegep-mcp-scheduler-1 cegep-mcp doctor'`.

Verified over the network from the Mac: MCP server (35 tools, search and doctor answer, no-token
request refused) and dashboard (token required). Not yet verified: Claude Desktop / other clients
against the Pi (the owner will test), and the doctor's Linux wording fix is in the repo but not yet
in the deployed image.

## Public-ready documentation pass — 2026-11-25

- Guides for every platform (macOS, Linux, Docker, Raspberry Pi/CasaOS, Windows via WSL2/Docker),
  connecting assistants, operations, troubleshooting, server hardening and adapting to other
  colleges; project policies (SECURITY, CONTRIBUTING, CHANGELOG), issue/PR templates and CI.
- Every instruction was run, not guessed: macOS-style venv install from a fresh clone, `uv tool
  install`, Ubuntu 24.04 as a normal user (system libraries as root, browser as the user), the
  Docker installer from a fresh clone (wrapper, encrypted container store, token 401/OK, localhost
  only), and `systemd-analyze verify` on the unit files.
- Defects found by doing that and fixed: the browser installer needs `libatomic1` on minimal Linux
  (now detected with a clear message); `setup` could not find its own command outside PATH; a bad
  authenticator key printed a traceback; `purge` failed on a mounted Docker volume; the scheduler
  counted "no login stored yet" as a failure; 16 MCP tools had no description.
- Tests keep the docs honest: every `cegep-mcp` command shown must exist, links and anchors must
  resolve, `docs/TOOLS.md` and `docs/CONFIGURATION.md` are generated from the code and checked,
  every environment variable must be documented, and no private details may appear.
- Incident, disclosed: during the clean-room check a test import wrote dummy values into the real
  macOS Keychain, overwriting the stored college login. It was restored from the Raspberry Pi's
  encrypted copy and verified by a real sign-in. Safeguards added: `credentials-set` asks before
  replacing, `credentials-import` refuses without `--replace`, and the test suite is isolated from
  the real Keychain and home folder by default.
- Not changed: the Raspberry Pi still runs the previous image (the trial is unaffected); redeploy
  it with the Raspberry Pi guide when convenient.

## Fewer sign-in notices — 2026-11-26

The login now ticks the portal's trusted-device box, reuses long-lived cookies, saves refreshed
cookies after a refresh, drops the "Headless" label, and adds a random 0-45 minute delay per run.
`make verify`: 162 passed, secret scan passed. The Pi still runs the previous image.

## Sign-in notices checked — 2026-12-02

"Connect from a new device" notices arrived about every 3 hours until 2026-12-01 20:49 UTC. None
arrived in the following 27 hours, after the Pi was redeployed from a branch containing the
trusted-device change, while refreshes continued. Details in `PORTAL_MAP.md`.
