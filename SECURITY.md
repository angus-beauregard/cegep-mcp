# Security policy

## Reporting a vulnerability

Please **do not open a public issue** for a security problem. Use GitHub's private reporting: the repository's **Security** tab → **Report a vulnerability**. Include what you found, how to reproduce it (with synthetic data only) and the version (`cegep-mcp --version`). You will get a reply as soon as the maintainer can; this is a one-person project, so please allow some days.

## What is in scope

- Anything that could expose a user's credentials, authenticator key, session, grades, messages or documents.
- Any way to make the scraper or an AI assistant **write to Omnivox without human approval**, or reach pages outside the read-only allow-list.
- Bypassing the bearer token or the dashboard's token, Host or Origin checks.
- Prompt-injection paths where content from Omnivox could cause an action.

## Design guarantees you can test

- Credentials: macOS Keychain, or a Fernet-encrypted file with a separate key. Never in config files, logs, `doctor` output or git history; `make verify` runs a secret scan.
- Network guard: default-deny; GET to an allow-list of read-only pages, plus two reviewed exceptions (the message list's page change, and the compose flow armed for one approved message whose final Send is blocked until the form is verified). `tests/unit/test_readonly_code.py` fails the build if any new click, fill, submit or POST appears in the code.
- Sending: needs a human approval bound to the exact text (client prompt or dashboard), single use, 15-minute expiry, limited recipients, daily limit, never auto-retried.
- Servers listen on localhost by default and refuse to listen on a network without a bearer token.

See [docs/HARDENING.md](docs/HARDENING.md) for deploying safely, and the notes on [what you should never share](docs/TROUBLESHOOTING.md#still-stuck).

## Your responsibility

This tool uses your own Omnivox account. Make sure that is acceptable to your college, protect your machine and backups, and never publish captures, screenshots, sessions or database files: they contain your private data.
