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
