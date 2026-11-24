# Host Environment Notes

> Status: **partially filled** — 2FA type confirmed by user; session lifetime and headless results pending Gate 0 exploration.

## 2FA

| Field | Value |
|---|---|
| Type | TOTP (authenticator app) — user confirmed |
| Frequency | Only on new / untrusted devices (not every login) |
| Trust mechanism | "Trust this device" option available |
| TOTP seed storage | macOS Keychain via `keyring` (optional, opt-in) |

## Session

| Field | Value |
|---|---|
| Session storage | `~/.cegep-mcp/session/` (chmod 700, Playwright persistent context) |
| Measured lifetime | TBD (Gate 0) |
| Headless viable | TBD (Gate 0) |
| Headless triggers extra check | TBD (Gate 0) |

## Headless results

To be filled after Gate 0 headless test.

## Side effects

| Action | Effect |
|---|---|
| Opening a Mio message | TBD — measuring before/after unread counts |
| Viewing a teacher document | TBD |
