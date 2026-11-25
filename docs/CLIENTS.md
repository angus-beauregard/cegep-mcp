# MCP client notes

What has been verified, and what still needs the owner's own clients.

## Verified (automated)

- **stdio session against the real server process** (`tests/contract/test_stdio.py`): the same
  handshake Claude Desktop uses. Tool listing, bounded and labelled responses, search and doctor
  all work. Every tool result carries `label: UNTRUSTED DATA`, `approx_tokens` (budget 2,000,
  hard limit 6,000) and `next_cursor`.
- **Token budgets** hold for every tool (`tests/contract/test_mcp.py`, `tests/unit/test_core.py`),
  including Unicode content and large documents read section by section.
- **Page images**: `get_page_image` returns a real PNG content block (PDF pages render on demand
  and are cached); PPTX rendering needs the optional LibreOffice adapter and is reported, not
  faked.

## Verified by the owner

- Claude Desktop (macOS) loaded the local server and ran `status` and `list_courses`
  (2026-11-24, earlier build).

## Not yet checked (needs the owner's accounts)

- Whether Claude Desktop shows returned images inline, and how it presents `get_original_link`
  `file://` links (they may not be clickable). Markdown text is the primary channel by design.
- A free Claude account (one custom connector limit) and ChatGPT: remote-client support is
  deferred together with cloud hosting; the server binds to localhost only.

## Confirmation prompts (sending)

`send_draft` asks the human through MCP elicitation (a confirmation dialog the model cannot
answer). Tested with the library's own client handler. Whether Claude Desktop and other clients
show the dialog is not yet confirmed; when a client has none, the server falls back to the
dashboard Approve button, so a send is never possible without the person.

## Tips

- Prefer `search` first, then `get_item`, then `read_document` / `read_message` for the part you
  need; each call is small by design.
- Resume changes with `changes_since(consumer="<name>")` and `ack_changes`.
