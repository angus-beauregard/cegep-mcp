# Questions and decisions

## Answered
1. R-score (2026-11-24): relates to a future R-score prediction app that reads the Omnivox transcript. Deferred; the grades schema stays stable for it.
2. Writing to Omnivox (2026-11-24, latest): the MCP may SEND MIO messages that Claude drafted, after the owner approves. Approval must come through a channel the AI cannot answer: a client confirmation prompt (MCP elicitation), with a local dashboard Approve button as fallback. Only a saved draft, bound to its exact text, single use, rate limited, recipients limited to teachers, past correspondents and the owner. Assignments are never submitted (staged locally only). The owner approved ONE real test message to themself.
3. Calendar (2026-11-24): event TITLES carry the content ("Biology: Test 2 + Slides 13-14"); descriptions only for specific extracted topics.
4. Live runs (2026-11-24): live read-only runs on the owner's own account are pre-approved.
5. Grades with dropped lowest results (2026-11-24): serve the portal's own current grade, tag it as affected by dropped results, and include how much of the course weight has been graded.
6. Credentials (2026-11-24): the owner will not rotate the college password or authenticator.
7. Hosting (2026-11-24): the 14-day trial runs on a Raspberry Pi with CasaOS (Linux, no Keychain: encrypted-file secret store).

8. Document import (2026-12-01): see docs/IMPORT-SPEC.md. Claude proposes, owner confirms; provenance tiers; per-question graded breakdown with topic+technique tags; own ungraded answers stored as `own_unverified`; low-confidence items saved but flagged and excluded from fact; keep original photos; payoffs = study help, exam prep, grade tracking, proactive nudges.

## Open
- Import: tag vocabulary per course (free-form vs controlled list the owner approves)?
- Import: how long to keep photos / disk budget on the Pi (about 3 GB free)?
- Import: may Claude edit or delete previously imported items on request (assumed yes, via the same confirm step)?

