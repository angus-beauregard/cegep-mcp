# Questions and decisions

## Answered
1. "R-score screenshots" (2026-11-24): screenshots tied to an R-score prediction app, using the student's Omnivox transcript. Interpretation to confirm: the student screenshots their Omnivox transcript and an R-score prediction app reads it; the MCP only keeps the grades schema stable for that. Deferred integration.
2. Writing to Omnivox (2026-11-24): the MCP SHOULD be able to send MIO messages and submit assignments, but only after specific, explicit user verification. This reverses the PRD non-goal and rule 3 ("never add any code path that clicks Send/Submit"). Design is pending the verification-mechanism answer; until then no write path is built and the read-only guard stays unchanged.

## Open
3. Calendar event descriptions built from documents (owner answer 6): a teacher's schedule document says what each class covers (slides, quiz, lab number). I asked whether linking that document content into calendar event descriptions stays deferred until after the first release. Awaiting answer.
