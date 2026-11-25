# Contributing

Thanks for helping. This tool handles students' private data, so a few rules are strict.

## Ground rules

1. **Never commit private data.** No real names, student numbers, grades, messages, documents, sessions, screenshots or captures: not even in tests or issues. Fixtures must be synthetic; `cegep-mcp record` produces scrubbed structure from a private capture.
2. **Read-only stays read-only.** Do not add any code path that clicks, fills, submits or POSTs to Omnivox. The only reviewed exceptions are listed in `tests/unit/test_readonly_code.py`; changing that list is a security-relevant change and needs explanation in the pull request.
3. **The scraper never loops on the live site.** Tests use `fake_omnivox/` and `fixtures/`, never the real portal.
4. **Be polite to Omnivox.** One session, pauses between pages, capped requests.

## Set up

```bash
git clone https://github.com/angus-beauregard/cegep-mcp.git
cd cegep-mcp
make install        # creates .venv, installs dev tools, downloads Chromium
make verify         # lint, types, docs check, all tests, secret scan
make docker-verify  # the same inside the container (what CI mirrors)
```

Python 3.12+. Install the pre-commit hooks (`pip install pre-commit && pre-commit install`) so the secret scan and linter run on every commit.

## Layout

- `src/cegep_mcp/scraper/` browser flow, parsers, the network guard. Selectors are data in `src/cegep_mcp/selectors/*.yaml`.
- `src/cegep_mcp/adapters/local/` storage (SQLite index with versions, blob folder).
- `src/cegep_mcp/mcp/server.py` the MCP tools.
- `fake_omnivox/` a local fake portal with scenarios (new grade, removed file, expired session, layout change, paging, compose and send).
- `deploy/` Docker and systemd. `docs/` the guides.

## Changes

- Add or change behaviour **with a test**, usually an end-to-end test against `fake_omnivox`. A layout change in the real portal becomes a fixture/scenario first.
- `docs/TOOLS.md` and `docs/CONFIGURATION.md` are **generated**: run `python scripts/gen_docs.py` after adding a tool or a setting (the build fails if they are stale; new settings need a description there).
- Documentation changes are checked too: every `cegep-mcp` command named in the docs must exist, and links must resolve.
- Keep `make verify` green. Describe what you changed and how you checked it in the pull request.

## Reporting bugs

Use the bug-report template and paste `cegep-mcp doctor` output (it contains no private data). For layout problems, attach a **scrubbed** fixture rather than a capture.
