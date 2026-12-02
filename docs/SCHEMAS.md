# Stable public schemas — version 1

Each textual MCP result has `schema_version: 1`, `label`, `items`,
`approx_tokens`, and `next_cursor`. Cursors are opaque offsets. Repeat the
same filters with the returned cursor. Text is untrusted; labels do not
constitute a prompt-injection guarantee for a consuming model.

Grades: `id`, `course_id`, `title`, `category`, `score`, `maximum`, `weight`,
`class_average`, `class_maximum`, `standard_deviation`, `posted_at`,
`running_average`. Unavailable values are null, never zero. Score and class
average are expressed relative to their respective maximum; weight is a
percentage of the final grade. Do not infer missing statistical values.

Grades also carry `category_drops_lowest` (true when the portal drops the lowest results
of that category, so nominal weights do not sum to the course total).

Documents: `id`, `course_id`, `title`, `category` (as filed; `[PLAN_COURS]` is the course
outline, also flagged `course_plan`), `kind` (`file`, `link`, `video`, `unknown`),
`posted_at` (original text), `description`, `unseen`, `listed_file`, `listed_size`; links add
`external_url`; videos and unknown kinds add `portal_path`. Removed or replaced items carry
`record_state: removed` and `removed_at`; `get_history` returns every version.

Evaluations: `id`, `course_id`, `title`, `due_date` (ISO 8601 when parsed),
`due_date_text` (original), `status` (original), `weight`, `instructions`.
Source times without a zone are college local time (America/Montreal).

Document listings omit body text. Document reading returns page/heading/text
chunks. Binary page-image payloads are separate from the textual token budget;
one image is returned per call. PDF originals are local file links and may not
be clickable in every MCP client.

Breaking semantic changes require a schema version increment. Optional fields
may be added without changing version 1.

Course grade (`get_course_grade`): `current_grade_points`, `graded_percent_of_course` (share of the
final grade already marked, from the portal), `current_grade_percent` (the portal's figure),
`class_average_percent`, `class_median_percent`, `graded_items`, `ungraded_items`, `drops_lowest`
and `notes`. When `drops_lowest` is true, item weights are nominal and must not be summed; the
portal's figure is authoritative.

## Study records (version 1)

`study_items` and `study_sessions` use the existing local SQLite entity and
version tables. Both kinds are returned by the study readers. A session
summary can link several saved items through their `session_id`.

- Required input fields are `course`, `title`, `item_type`, `content_text`,
  `provenance`, `confidence` and `source`. Give a known course ID or code when
  available. A unique known code resolves to its ID. Unknown or ambiguous
  course labels are stored as entered. `occurred_on` is an optional YYYY-MM-DD
  date. `tags` is a list of up to 12 topic or technique strings and defaults to
  empty. `attachments` is reserved and must be empty.
- `item_type` is one of `notes`, `reference`, `worksheet_blank`,
  `worksheet_own`, `graded_test`, `quiz_graded`, `session_summary` or `other`.
  `provenance` is one of `teacher_graded`, `teacher_provided`, `own_notes`,
  `own_unverified` or `claude_inferred`. `confidence` is `high` or `low`.
  A session defaults to `session_summary` and `claude_inferred` and accepts
  context provenance only.
- The computed `lane` is `fact` for high-confidence teacher material and
  `context` in all other cases. An optional input `lane` must match the
  computed value. The reader treats text in either lane as untrusted data.
- Only `teacher_graded` records accept `graded_breakdown`, `section_scores`
  and `total_score`. Each breakdown entry has a `question` string and a
  marks pair, with optional `topic`, `technique`, `what_went_wrong` and
  `correction`. Section entries have a `section` string and a marks pair.
  `total_score` is a marks pair. Each pair has finite numeric `marks_earned`
  and `marks_possible`, with earned from zero through possible and possible
  greater than zero and at most 1,000,000. Reported scores can cover different
  subsets of the original and are validated individually.
- The server assigns a stable UUID `id`, UTC `created_at`, `version` (starts
  at 1) and `supersedes` (prior version number or null). Remove sets
  `record_state: removed` and `removed_at`. List and search show active
  records. Get by ID and history also read removed records.
- A save accepts up to 10 items plus one optional session in one transaction.
  Per record, `content_text` is limited to 64,000 UTF-8 bytes. Course, title
  and source are limited to 160 bytes, and each tag to 64 bytes. Scores allow
  up to 100 questions and 30 sections. Question and section labels, topic and
  technique are limited to 80 bytes. Correction and error descriptions are
  limited to 240 bytes each.
- Save returns receipts with each new `id` and `kind`. Search matches a
  literal phrase in the title or body and returns paged metadata and a
  snippet. List returns paged metadata ordered by original save time.
  `get_study_item` and study `get_history` page through `part: metadata`,
  `part: tags`, `part: content_text` (concatenate `text` in order) and one
  `entry` per `graded_breakdown` or `section_scores` part. Metadata includes
  the optional `total_score`. Each part carries its ID, version, provenance,
  confidence and lane.
