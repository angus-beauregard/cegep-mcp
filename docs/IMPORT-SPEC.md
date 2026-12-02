# Document import: spec (draft, 2026-12-01)

Goal: capture class work accurately. Claude reads and tags the material in chat, and cegep-mcp stores structured text locally. Original file storage is part of the planned photo inbox.

## Original flow (superseded by the revised plan below)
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

Only high-confidence `teacher_graded` and `teacher_provided` may be presented as fact.

## Rules
- Illegible/ambiguous reads are saved with `confidence: low` and excluded from fact and from weakness statistics.
- Path B will keep original photos and link them to records. The disk budget is open.
- Graded results are matched to the Omnivox grade row (course, title, date, score); mismatches are flagged, never auto-corrected.
- Weakness view rolls up per-question tags: topic, then technique, weighted by marks lost.
- Records are versioned and removable; Claude can edit/delete only through the same confirm step.
- Retrieved content stays untrusted data (existing prompt-injection rule applies to OCR text too).

## Payoffs (all four wanted)
Study help in a class chat; exam-prep plan weighted by weakness and Omnivox weights/dates; grade tracking and mismatch alerts; proactive nudges from the scheduler when a weak topic nears a test.

## Out of scope (cannot be done)
claude.ai connectors cannot read the photo library or other chats. Capture is per chat, via upload; past chats can be backfilled only by pasting/uploading again.

## Original milestones (superseded)
1. Schema + `import_document` + blob storage + provenance (tests, `--simulate`).
2. Graded-test breakdown + Omnivox match + `weak_topics`.
3. Retrieval tools for study/exam prep.
4. Scheduler nudges.

## Revised plan (2026-12-01, after round 2)
Two capture paths, one store.

**Path A: in-chat save (build first).** Work happens in claude.ai (often a Project). At the end of class work Claude proposes ONE bundled save per session, covering: the session summary (what was worked on, what you got wrong and why, what clicked), every document/photo it read (transcribed and organised), tags (course, topic, technique), and provenance per item. You confirm once in chat; the tool is local-store only so no extra dialog is needed. The server's MCP `instructions` and a short Project instruction tell Claude to propose saving without being asked, and to bundle so you aren't prompted repeatedly.

**Path B: photo inbox (build second).** A small home-screen page on the Pi, private to the tailnet (Tailscale app on the phone, free), for handouts that never go through a chat and for one-time bulk backfill from the photo library. Uploads are stored permanently with an optional one-line note. Claude later processes the inbox (`list_inbox`, then attaches the transcription/tags to the original photo). Also the way to attach original photos to Path A records, since a connector never receives image bytes.

**Facts vs everything else (the "best of both").** Two lanes with nothing lost:
- *Facts lane:* `teacher_graded` / `teacher_provided`, high confidence. Only this lane is stated as true and used for weakness statistics.
- *Context lane:* own work, low-confidence reads, Claude inferences, session notes. Fully searchable and used for hints, always labelled with its provenance; never presented as fact.
Originals are kept, so a low-confidence read can be corrected later instead of lost.

## Milestones (revised)
- [x] **1. Path A, in-chat save.** `save_study_items` saves one atomic local
  text bundle. Update, remove, search, get and list tools support provenance
  lanes and version history. Graded breakdown and section/total scores can
  be stored and validated. The dashboard shows counts and recent items.
  See [schemas](SCHEMAS.md) and [Claude Project instructions](CLAUDE-PROJECT-INSTRUCTIONS.md).
  Exercise a synthetic JSON bundle locally with
  `cegep-mcp study-import --simulate < bundle.json`.
- [ ] **2. Grade matching and weakness analysis.** Match stored graded records
  to Omnivox and add `weak_topics`.
- [ ] **3. Path B, photo inbox.** Add the inbox page, photo storage,
  `list_inbox`, record links and bulk upload.
- [ ] **4. Follow-up study tools.** Add exam prep retrieval and scheduler nudges.
