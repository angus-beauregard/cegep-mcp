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
