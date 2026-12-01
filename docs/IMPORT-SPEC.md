# Document import: spec (draft, 2026-12-01)

Goal: maximum accurate data, zero noise, nothing missed. Claude (in claude.ai web/phone, or Desktop) does the reading, thinking and tagging; cegep-mcp only stores structured results and the original file.

## Flow
1. Owner uploads a photo/PDF in a chat while working.
2. Claude reads it, classifies it (see types), builds the structured record, and **proposes** saving: one-line summary plus anything uncertain. Nothing is stored until the owner confirms.
3. Claude calls a new write tool (`import_document`, local-store only, never touches Omnivox). The server stores the record and the original image under the data dir.
4. Later chats read it back (`search_notes`, `weak_topics`, ...).

## Document types and what is stored
| Type | Stored | Provenance |
|---|---|---|
| Notes / reference sheet | Cleaned, organised text, topic tags, source course | `teacher_provided` if from teacher, else `own_notes` |
| Blank worksheet / assignment | Task text only | `teacher_provided` |
| Own ungraded attempt | Questions plus owner's answers | `own_unverified` (never quoted as fact) |
| Graded test/quiz | Per question: marks earned/possible, topic, technique, what went wrong, teacher's correction; section and total score | `teacher_graded` |
| Anything Claude derived | Summaries, inferred weaknesses | `claude_inferred` |

Only `teacher_graded` and `teacher_provided` may be presented as fact.

## Rules
- Illegible/ambiguous reads are saved with `confidence: low` and excluded from fact and from weakness statistics.
- Original photo is always kept and linked to the record (disk budget: open question).
- Graded results are matched to the Omnivox grade row (course, title, date, score); mismatches are flagged, never auto-corrected.
- Weakness view rolls up per-question tags: topic, then technique, weighted by marks lost.
- Records are versioned and removable; Claude can edit/delete only through the same confirm step.
- Retrieved content stays untrusted data (existing prompt-injection rule applies to OCR text too).

## Payoffs (all four wanted)
Study help in a class chat; exam-prep plan weighted by weakness and Omnivox weights/dates; grade tracking and mismatch alerts; proactive nudges from the scheduler when a weak topic nears a test.

## Out of scope (cannot be done)
claude.ai connectors cannot read the photo library or other chats. Capture is per chat, via upload; past chats can be backfilled only by pasting/uploading again.

## Suggested milestones
1. Schema + `import_document` + blob storage + provenance (tests, `--simulate`).
2. Graded-test breakdown + Omnivox match + `weak_topics`.
3. Retrieval tools for study/exam prep.
4. Scheduler nudges.
