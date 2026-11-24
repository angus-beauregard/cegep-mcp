# Milestones (rebuilt from owner answers, 2026-11-24)

Principles from the owner's answers (apply to every milestone):

- **Complete and accurate beats clever.** Every data point is extracted; nothing is silently dropped. Fast local download.
- **Nothing is ever deleted.** Removed or replaced items are kept, tagged `removed` / `superseded`, with the old value retrievable. A removal or change is itself a data point.
- **The server serves data, it does not act.** No remote actions. Conflicting data points (MIO says one date, calendar says another) are both served with provenance; the connected agent decides.
- **Agent-first change feed.** Every call can ask "what is new/changed/removed since my last cursor", like commits.
- **Search is thorough by default** (tags first, then every data stream), with a `search_depth` setting. Settings live in a local web dashboard / onboarding later.
- **Preferences live in the agent, not the server.** The server always serves everything and offers filters; it stores only per-consumer cursors.
- **Links are saved as links** (clickable `.webloc`/`.url` with the final resolved URL). Uploaded files are saved in full and versioned.

Each milestone ends with: `make verify` green, acceptance checks below, a commit, and a PROGRESS.md entry. Live Omnivox is contacted only when the owner says so.

## M1 — Versioned data core (offline) — IN PROGRESS
1. Entity state (`active` / `removed`), `first_seen`, `last_seen`, `removed_at`, `version`.
2. `entity_versions` history: every observed version kept; tag `current` / `superseded` / `removed`.
3. Typed change events: `created`, `updated`, `removed`, `restored`, with per-field diffs and a monotonically increasing `seq` cursor.
4. Safe tombstoning: only after a complete listing; refuse mass removal or removal from an empty listing.
5. MCP: `get_history(kind, id)`, `changes_since(after_seq=…)`, `include_removed` on listings.
6. Migration of an existing live index without data loss.
- Accept: unit tests for create/update/remove/restore/history/migration; e2e removed-document scenario on the fake portal.

## M2 — Completeness reconciliation
1. Read per-course counts from the Léa landing page (documents, assignments, grades, events) as the portal's own checksum.
2. Compare to indexed counts per course and kind; store a `reconciliation` record; surface in `status`/`doctor`.
3. A scrape is `verified` only when every count matches; otherwise it lists the exact course/kind gap.
4. Fix the known gaps: semester filter, grade-row parser (101 rows vs 77), evaluation layout, document listing (86 vs 160).
- Accept: fake portal with a hidden-item scenario fails verification; live run (owner approval) matches mobile counts: 160 documents, 20 assignments, 77 grades, 5 events for Fall 2026.

## M3 — Documents and links
1. Link items saved as `.webloc`/`.url` with the redirect-resolved final URL; no page archiving.
2. Uploaded files: full original kept per version; replaced/removed files tagged, old blob retained.
3. Detect replaced files cheaply (listing size/date, then hash on re-download of changed items).
4. Metadata fidelity: original filename, posted date, category, teacher.
- Accept: replaced-file scenario yields two versions, old one `superseded`; link scenario yields a valid link file.

## M4 — Remaining data streams
News, What's new (every sub-list), events carousel, academic calendar, class schedule, MIO folders, pagination and attachments, assignment instruction changes.
- Accept: per-stream reconciliation (M2 style) where the portal shows a count; fixtures and fake-portal scenarios for each.

## M5 — Agent-facing API
1. Tag-first, multi-stream search (`search_depth`: thorough default, balanced, fast).
2. Provenance on every item (source stream, observed_at, version) so conflicts are visible.
3. Course-outline extraction (evaluation dates, topics) as separate data points.
4. Per-consumer change cursors (`changes_since` resume).
- Accept: contract tests; a "study for test X" fixture scenario returns outline + practice tests + relevant MIO.

## M6 — Settings and local web dashboard
Onboarding (login mode, schedule, search depth, mark-as-read), status, reconciliation view, storage guard. Localhost only.

## M7 — Drafts and message workflow
Drafts stay local; agent can fetch teacher/course context to compose. Pushing a draft into the compose box, and any sending, are gated behind a separate explicit owner decision (see QUESTIONS.md).

## M8 — Reliability and release
Retries, screenshots on failure, storage guard and purge checks, Claude client checkpoint, 14-day trial, multi-arch Docker, secret scan, private GitHub repo, license and permission note.

## Later
Document-to-calendar-event descriptions; R-score integration; cloud adapters and hosting.
