# cegep-mcp

An **unofficial, read-only** MCP server that gives your AI assistant (Claude, ChatGPT) instant access to your CEGEP student portal (Omnivox) — courses, grades, teacher documents, messages and upcoming deadlines.

> **Disclaimer:** This project is not affiliated with, endorsed by, or in any way connected to Omnivox, Skytech Communications, or any CEGEP. It is a personal automation tool for read-only access to your own data.

## Status

Gate 0 — login and portal mapping in progress.

## Security

- Credentials are stored **only** in the macOS Keychain via `keyring`. No passwords or tokens are ever written to disk in plaintext, logged, or committed.
- Browser session state lives in `~/.cegep-mcp/session/` (chmod 700), never in this repo.
- The scraper is **read-only by construction**: no submit, send, register, delete, or form-filling code paths exist except the login form.

## Quick start (Gate 0)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
playwright install chromium

# Interactive login (you type your credentials in the browser)
cegep-mcp login

# (Optional) Save credentials to macOS Keychain for future automation
cegep-mcp setup-credentials
```

## License

TBD — will be chosen before the repo goes public.
