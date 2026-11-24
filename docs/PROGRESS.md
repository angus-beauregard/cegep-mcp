# Gate 0 Progress

## Tasks

- [x] Git repo init, branch claude/gate0
- [x] Directory skeleton (PRD section 5)
- [x] pyproject.toml, Makefile, README, .gitignore
- [x] Python venv + Playwright + Chromium
- [x] Pre-commit hook (detect-secrets + ruff)
- [x] ~/.cegep-mcp/ directories (chmod 700)
- [x] `cegep-mcp login` (headed, persistent context, waits for home page)
- [x] `cegep-mcp setup-credentials` (keyring, TOTP support)
- [ ] User runs login + 2FA
- [ ] Portal exploration (home, Lea, Mio)
- [ ] Headless session test
- [ ] One document download
- [ ] Side-effects test (unread counts)
- [ ] docs/PORTAL_MAP.md
- [ ] docs/HOST.md
- [ ] docs/GATE0_REPORT.md
- [ ] Final commit

## Decisions

| Decision | Rationale |
|---|---|
| Python 3.13.1 (not 3.12) | 3.12 not installed; 3.13 is a strict superset for our uses |
| TOTP targeted for stored-credentials mode | User confirmed TOTP is available; SMS would require human interaction |
| Test course: 345-101-MQ DOCUMENTING MYTHS | User-specified |
| 2FA frequency: only on new/untrusted devices | User confirmed — trusted session persists |
| Download method: direct link (expected) | User confirmed — will verify during exploration |

## Questions for user (QUESTIONS.md if unblocked)

None currently.

## Notes

- Using `launch_persistent_context` for login so cookies + localStorage are persisted
  to the user data dir automatically, in addition to `storage_state()` export.
- Exploration halts immediately on suspicious activity, CAPTCHA, or account-lock signals.
