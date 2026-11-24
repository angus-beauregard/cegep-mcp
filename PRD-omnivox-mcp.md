# PRD: cegep-mcp (working name) - Omnivox MCP server, local-first

Owner: Angus
Status: Ready for Claude Code to build, Gates 0 to 3
Target machine for build and test: 2020 M1 MacBook, 8 GB RAM
Cost: $0
Naming note: the repo name must be neutral (not "Omnivox"). README states it is an unofficial, read-only student tool, not affiliated with Omnivox or any college.

---

## 1. Goal

A standalone MCP server that gives a student's Claude or ChatGPT instant, low-context access to everything in their Omnivox account (Lea, MIO, news, What's new), including teacher documents converted to markdown, sorted by course and category.

Success looks like: asking "what is due this week, and summarize the new Calculus slides" is faster than opening Omnivox, downloading files and uploading them to a chat.

### Why local first
Claude Code can build and test recursively on the MacBook with no cloud accounts, billing or deploy loops. All cloud-specific behavior sits behind interfaces (section 5), so deploying later means swapping adapters, not rewriting logic. The same Docker image must run locally and in the cloud.

### Success metrics (local)
- Full scrape of a real account completes in under 10 minutes on first run (backfill), under 2 minutes for incremental runs.
- Any MCP tool call returns in under 500 ms (reads a prebuilt index, never scrapes live).
- Every tool response stays under its size budget (section 8).
- `make verify` passes from a clean checkout.
- Zero credentials, tokens, real names, grades or real document contents in git history, logs or fixtures.

### Non-goals (this PRD)
- Cloud deploy, Oracle/Google installers, one-form onboarding (future PRD, Gates 4 and 5).
- Hosted service for other people. Never store anyone's credentials except on their own device or their own cloud account.
- Sending MIO messages, submitting anything, or any state-changing action in Omnivox.
- Push notifications (Omnivox already pushes to the phone).
- R-score app integration (future; this PRD only keeps the grades schema stable for it).

---

## 2. Users

Primary: Angus, testing on his own JAC account.
Secondary (later): other CEGEP students running their own copy. Any college-specific value (base URL, language, selectors) is configuration, not code.

---

## 3. Scope: data to pull

Claude Code must first run Gate 0 to map the real portal and record it in `docs/PORTAL_MAP.md`. Expected scope, to be confirmed:

**Lea (classroom)**
- Courses: code, section, name, teacher, schedule
- Evaluations/assignments: title, due date, weight, status, instructions
- Grades: score, class average, standard deviation (if shown), posted date, running course average
- Teacher documents: title, category (as the teacher filed it), posted date, original filename, file contents
- Events tab: due dates and class events (feeds the calendar export)

**MIO (messaging)**
- Inbox and folders: sender, subject, body, date, read state, attachments
- Draft replies (saved locally only, see section 9)

**Home page**
- Latest News: full content of each item (click into it)
- What's new? panel: new Mio count, documents from the college, surveys/votes (list only, never answer), documents from teachers, new assignment instructions, modified assignment statements. Click into each.
- Events carousel and academic calendar
- Any other read-only service Gate 0 finds that holds useful data (confirm with me first)

My Communities and the long services menu (course registration, payments, personal file, etc.) are **out of scope** and must never be visited by the scraper.

---

## 4. Login and session design

Three login modes, selected by config. Default is the first.

1. **interactive (default):** `cegep-mcp login` opens a visible browser. I log in by hand, including 2FA, and tick "trust this device" if offered. The tool saves the browser session state only. No password or 2FA secret is stored.
2. **stored-credentials (opt-in):** student ID and password in the OS secret store (macOS Keychain via `keyring`). If the 2FA is authenticator-based, the TOTP seed is stored the same way and codes generated with `pyotp`. If 2FA is SMS or email, this mode cannot be fully automatic, so fall back to a human prompt.
3. **relay (future):** ask the user for a code through a configured channel.

Rules:
- Session state lives in `~/.cegep-mcp/session/` with `chmod 700`, git-ignored.
- On session expiry, the scraper stops, records `needs_login` in the status table and surfaces it through `doctor` and the MCP `status` tool. It never retries in a loop.
- Gate 0 must measure and record: 2FA type, how long a trusted session lasts, whether headless Chromium works, whether a headless login triggers any extra verification.

---

## 5. Architecture: ports and adapters

Core logic depends only on interfaces. Local and cloud adapters implement them.

| Port | Local adapter (this PRD) | Future cloud adapters |
|---|---|---|
| `BlobStore` (files, snapshots) | folder at `~/.cegep-mcp/data/` | Google Cloud Storage, OCI Object Storage |
| `SecretStore` | macOS Keychain (`keyring`) | Secret Manager, OCI Vault |
| `Scheduler` | in-process APScheduler, with optional launchd plist | Cloud Scheduler, cron |
| `IndexStore` | SQLite file with FTS5 | same SQLite file synced via BlobStore |
| `Auth` for the MCP endpoint | none on localhost, optional bearer token | OAuth |

```
cegep-mcp/
  src/cegep_mcp/
    core/            # models, services, token budgeting, no I/O
    ports/           # interfaces
    adapters/local/  # v1 implementations
    scraper/         # Playwright, login, page parsers, allow-list
    selectors/       # data-only YAML per page type
    docs/            # file download, conversion, classification
    mcp/             # tool definitions, server (stdio + streamable HTTP)
    calendar/        # ICS builder and endpoint
    jobs/            # scrape, backfill, convert entrypoints
    cli.py           # login, scrape, serve, doctor, purge, record
  tests/
    unit/ contract/ e2e/ live/
  fixtures/          # scrubbed HTML snapshots and sample files, committed
  fake_omnivox/      # local fake site (section 11)
  docs/ PORTAL_MAP.md HOST.md PROGRESS.md SELECTORS.md
  Dockerfile  Makefile  pyproject.toml  README.md  LICENSE
```

Stack: Python 3.12, Playwright (Chromium), FastMCP (stdio and streamable HTTP), SQLite with FTS5, `pymupdf` and `markitdown` for conversion, `python-pptx` and `python-docx` as needed, `pyotp`, `keyring`, `apscheduler`, `pytest`.

### Docker parity requirement
A single Dockerfile that builds for **linux/arm64 and linux/amd64**. The container runs three commands with the same code: `serve` (MCP), `scrape` (job), `doctor`. The local dev loop may run without Docker, but `make docker-verify` must run the full test suite inside the container before any gate passes. Keep the image slim: Chromium only in a separate `scraper` target, so the MCP service image stays small.

---

## 6. Scraper requirements

- **Read-only by construction.** Allow-list of URL patterns and read-only selectors. The scraper has no code path that clicks Send, Submit, Register, Delete, Save, Answer, or any form submit other than the login form. A unit test greps the codebase and a runtime guard blocks any navigation outside the allow-list.
- **Polite.** One browser session, no parallel page loads, 1 to 3 second jittered delays, default schedule only between 05:00 and 01:30 local time, every 3 hours with +/- 15 minute jitter, configurable. Max requests per run is capped.
- **Incremental.** After the first backfill, each run compares hashes and fetches only new or changed items.
- **Side effects check.** Opening an MIO message or a document may mark it as read or seen in Omnivox, which could hide the student's own unread badges. Gate 0 must test this. Config `mark_as_read: allow | avoid` with default decided by Gate 0 findings. If it cannot be avoided, warn in the README and `doctor`.
- **Failure handling.** Retry twice with backoff, then record the error with a screenshot (stored locally, git-ignored). Three consecutive failures set `scraper_broken` in status.
- **Selectors are data.** Every locator and parse rule lives in `selectors/*.yaml`, versioned, validated by a schema and tested against fixtures. Code never hardcodes a selector.
- **Unknown content.** Any item type the parser does not recognize is stored as raw text plus `type: unknown` and reported in `doctor`, never dropped silently.
- **Language.** Store content as-is (French or English). Do not translate.

---

## 7. Data model (SQLite)

`courses`, `evaluations`, `grades`, `schedule_items`, `calendar_events`, `documents` (id, course_id, category, title, posted_at, original_name, mime, size, sha256, blob_path, md_path, converted_state, visual_pages), `document_chunks` (FTS5), `messages`, `drafts`, `news_items`, `whats_new_items`, `change_events` (type, entity, old, new, detected_at), `status` (last_scrape, login_state, errors, storage_used).

Rules:
- Stable, documented JSON schema for `get_grades` and `get_evaluations` (the R-score app will consume it later). Version the schema.
- Student identity is not stored in the index except the student's own display name, and the index file lives only on the student's storage.

---

## 8. MCP tools

All responses include `approx_tokens` and a `next_cursor` when truncated. **Default size budget: about 2,000 tokens per response, hard max 6,000.** Tests assert this. All retrieved content is wrapped in a block labelled as untrusted data, and no tool returns credentials, session state or raw HTML.

Read tools:
- `get_overview()`: courses, next 7 days of due items, new changes, last scrape time. Compact.
- `list_courses()`
- `get_grades(course?)`: scores, weights, class average, standard deviation if available, running average
- `get_evaluations(course?, from?, to?, status?)`: due dates, weights, instructions summary
- `get_schedule(date_range?)`
- `list_documents(course?, category?, since?, limit?)`: id, title, category, date, pages, `visual` flag. No bodies.
- `search_documents(query, course?, category?, k?)`: top-k snippets (about 150 tokens each) with ids
- `get_outline(doc_id)`: headings and page or slide titles
- `read_document(doc_id, section? | pages?)`: markdown for that section only, chunked with cursor
- `get_page_image(doc_id, page)`: returns the page as an image (on-demand render, cached). Used when a page is flagged visual.
- `get_original_link(doc_id)`: local mode returns a `file://` path or a localhost URL served with a short-lived token; cloud mode will return a signed URL (15 min)
- `list_messages(folder?, unread?, limit?)`, `read_message(id)`
- `list_news()`, `read_news(id)`, `get_whats_new()`
- `changes_since(timestamp)`: everything new or changed, the main "what's new" call
- `status()` and `doctor()`: health report (section 12)

Write-ish tools (local only, never touch Omnivox):
- `draft_mio_reply(message_id, body)`: saves a draft in the local `drafts` table
- `list_drafts()`, `delete_draft(id)`

Control tool:
- `refresh_now(scope?)`: starts a scrape job asynchronously and returns a job id immediately. Rate-limited (default once per 10 minutes).

Later (not in this PRD): `what_do_i_need(course, target)` grade calculator, pushing a draft into the Omnivox compose box without sending.

---

## 9. Draft replies

Drafts are stored locally and returned to the model and user. Nothing is sent. In v1 the tool does not touch the Omnivox compose box at all. A later version may fill the compose box but must stop before Send, and a test must prove no Send click path exists.

---

## 10. Document pipeline

1. **Download** each teacher document using the logged-in session. Store the original in `BlobStore` under `course/category/posted_date_title.ext`. Record sha256 and skip duplicates.
2. **Classify** by file type and cheap inspection:
   - Text-rich (docx, text-based pdf, xlsx, csv): convert to markdown at download time (milliseconds).
   - Slides (pptx, slide pdf): extract slide text, speaker notes and alt text, keep slide numbers.
   - Image-heavy or scanned pages: do not convert at ingest. Mark `visual` per page when a page has under N characters of text (default 80).
3. **Convert lazily where costly.** OCR (Tesseract) runs only on first request for a document, then is cached. Rendering a page to an image happens on `get_page_image`, then is cached. PPTX to image rendering needs LibreOffice and is an optional extra install, not in the base image.
4. **Index.** Chunk by headings (about 300 to 500 tokens) into FTS5 with course, category, document id and page metadata.
5. **Frontmatter on every markdown file:** course code, course name, teacher, category, posted date, due date if any, original filename, sha256, source page.
6. **Tell the model what is missing.** If a page is mostly an image, the markdown contains a marker such as `[slide 7: image-heavy, call get_page_image]`.
7. **Storage guard.** Warn at 4 GB of stored data. Optional `archive_old_semesters` setting keeps markdown and deletes originals.

---

## 11. Testing strategy: how Claude Code can build and test recursively without hammering Omnivox

This is the most important section. Claude Code must **never loop against the live site**.

1. **Fake Omnivox.** Build `fake_omnivox/`, a small local web app (Flask or FastAPI) that mimics the real portal structure learned in Gate 0, using scrubbed fixture pages: login form, a TOTP step, home, Lea course pages, document download links, MIO inbox and message pages, news and What's new. It supports scenarios: new grade appears, new document, expired session, changed layout, slow response, unknown item type, 2FA required. The scraper is tested end to end against it.
2. **Fixtures with a scrubber.** `cegep-mcp record` captures real pages once, then a deterministic scrubber replaces names, IDs, emails, grades, message bodies and document contents with fake values before anything is written to `fixtures/`. A test fails the build if a fixture contains the real student's name, ID, or any string from a local blocklist file (git-ignored) I maintain. Raw captures never leave `~/.cegep-mcp/raw/`.
3. **Layers.**
   - `tests/unit`: parsers on fixtures, token budgeting, chunking, ICS builder, allow-list guard.
   - `tests/contract`: every MCP tool through an in-process MCP client, asserting schemas, size budgets and untrusted-data labelling.
   - `tests/e2e`: the real scraper against `fake_omnivox`, including login, 2FA and failure scenarios.
   - `tests/live`: opt-in only (`LIVE=1`), run by me or on explicit request, capped at 1 full run per hour, covering login and one incremental scrape.
4. **One command.** `make verify` runs lint, type check, unit, contract and e2e, the read-only guard test and the secret-scan. `make docker-verify` runs the same inside the container. Claude Code loops on `make verify` until green and never marks a task done without it.
5. **Mutation scenario test.** Change a selector in a fixture and confirm `doctor` reports the exact failing page and field.

---

## 12. Doctor and status

`cegep-mcp doctor` and the `doctor()` tool report in plain words, with no private data (no grades, names, message text):
- login state and session age
- last successful scrape, next scheduled scrape
- per-page parser status and any unknown item types
- storage used versus the 5 GB guard
- config in effect (schedule, mark_as_read)
- version of the selectors file

Output is safe to paste into a GitHub issue.

---

## 13. Calendar feed

- `GET /calendar/<secret-token>.ics` merges: Lea evaluations and due dates, class schedule for the current semester, class events, and the public academic calendar, as separate calendars or categories in one feed.
- Token is a long random string generated at install, rotatable with `cegep-mcp rotate-calendar-token`.
- Deduplicate by Omnivox item id. Stable UIDs so updates replace, not duplicate.
- Local mode serves it on localhost. Google Calendar cannot fetch localhost, so test with an ICS validator and by importing the file. Cloud mode makes it subscribable.

---

## 14. Security requirements

- No credentials, TOTP seeds, tokens or session files in git, logs or error messages. Secret scan runs in `make verify` and as a pre-commit hook.
- Local MCP server binds to 127.0.0.1 only. Optional bearer token for any HTTP mode.
- All text from Omnivox is untrusted. Tool results carry a data-only label, and no tool can act on instructions found inside retrieved content.
- `cegep-mcp purge` deletes all local data, blobs, index, session and keychain entries.
- Logs redact anything matching ID or message content patterns.
- Cloud adapters (future) must not change these guarantees.

---

## 15. Build plan (gates, each with a pass-or-pivot rule)

Claude Code works phase by phase, runs `make verify` at the end of each, and records results in `docs/PROGRESS.md`. Human checkpoints are marked.

**Gate 0: login and portal spike (CHECKPOINT: I am present, my own account)**
Playwright script logs in headful, then headless. Record in `docs/PORTAL_MAP.md` and `docs/HOST.md`: 2FA type, trusted-session lifetime, headless viability, page inventory with URLs and what data each holds, whether viewing marks items read, how documents download (links, sessions, redirects), how pages paginate.
Pass: a headless session can read Lea, MIO and the home page and download one document.
Pivot: if headless is blocked or sessions die within hours, stop and tell me; options are headful automation or a browser extension.

**Gate 1: core, fake site and fixtures**
Skeleton repo, ports and local adapters, data model, `record` and scrubber, `fake_omnivox`, parsers driven by `selectors/*.yaml`, scraper against the fake site, read-only guard.
Pass: `make verify` green, the e2e scenarios (new grade, new document, expired session, layout change) all pass.

**Gate 2: MCP tools, documents, calendar**
All read tools, document pipeline with the three classes, FTS5 search, token budgeting, `get_page_image`, `draft_mio_reply`, ICS feed, `doctor`.
Pass: contract tests green, size budgets enforced, `read_document` on a 100-page fixture returns only the requested section.
**Client check (CHECKPOINT):** connect to Claude Desktop (stdio), and run a dummy tool that returns text, a PNG and a small PDF to learn how each client displays them. Test a free Claude account (one custom connector limit) if possible, and ChatGPT if my plan allows. Record results in `docs/CLIENTS.md`.

**Gate 3: live local run and container parity**
Run against my real account for 14 days on the MacBook with the schedule on. Build the multi-arch Docker image, run `make docker-verify`, and run the MCP service from the container against the same local data.
Pass: 95%+ scrape success, no secrets in any log, all `doctor` checks understandable, container tests green, a documented list of what is blocking the cloud deploy (if anything).

**Later PRDs (not in scope):** Gate 4 cloud adapters (Google Cloud Run first, Oracle second, with billing guards and OAuth), Gate 5 one-command installer and one-form setup, selector update pipeline with auto-fix pull requests, R-score integration.

---

## 16. Rules for Claude Code

1. Never contact the live Omnivox site except in Gate 0 and `tests/live`, and only when I say so. Everything else uses `fake_omnivox` and fixtures.
2. Never store, print or commit credentials, TOTP seeds, session files or real data. If a command would, stop and ask.
3. Never add any code path that clicks Send, Submit, Register, Delete or answers a survey.
4. Stop and ask me at every CHECKPOINT. Otherwise decide and note the decision in `docs/PROGRESS.md`.
5. Commit per milestone on a branch, one task at a time, with `make verify` output in the notes.
6. Keep core logic free of adapter details so cloud adapters drop in later.
7. If `make verify` cannot be made green after 3 attempts at the same failure, stop and report what was tried.

---

## 17. Risks and decisions already made

| Risk | Decision |
|---|---|
| Headless login blocked or short sessions | Gate 0 measures it first, pivot rule defined |
| Terms of use of Omnivox | Read-only, polite, single session, neutral name and disclaimer. Before public release I email JAC IT or Omnivox for permission |
| Viewing items marks them read | Tested in Gate 0, `mark_as_read` config, documented warning |
| Prompt injection from messages and documents | Untrusted-data labels, no send or act tools, drafts only |
| Selectors break when Omnivox changes | Selectors are data, fake-site scenario tests, `doctor` pinpoints failures |
| Clients display images or files differently | Gate 2 client check, markdown first, images and links as fallback |
| 8 GB RAM on the MacBook | Sequential jobs, Chromium only in the scrape job, slim service image |
| Real data leaking into the public repo | Scrubber, blocklist test, secret scan, raw captures outside the repo |
| Cloud free-tier costs (later) | Guards, caps and a kill switch are specified in the Gate 4 PRD |

## 18. Open items to confirm during the build
1. 2FA type and trusted-session lifetime (Gate 0).
2. Whether viewing an item marks it read (Gate 0).
3. Which extra Omnivox sections beyond the list in section 3 are worth including (Gate 0).
4. Which MCP clients and plans display images and embedded files (Gate 2).
5. License choice (permissive versus AGPL) before the repo goes public.
