# Connecting an assistant

`cegep-mcp` speaks the Model Context Protocol (MCP), so any MCP-capable assistant can use it. There are two ways to connect, depending on where the assistant runs.

| Assistant runs... | Use | Needs a token? |
|---|---|---|
| On the **same machine** as the data | **stdio**: the assistant starts `cegep-mcp serve` itself | No |
| On **another machine** (server, Pi, NAS) | **HTTP**: `http://<host>:8765/mcp` | **Yes**, always |

Tested by the author: stdio with Claude Desktop (macOS), and HTTP with a bearer token from a Python MCP client. Other clients are expected to work because they use standard MCP, but have not been tried; see [CLIENTS.md](CLIENTS.md).

## stdio (same machine)

**Claude Desktop on macOS:** run `cegep-mcp setup`, then quit and reopen Claude Desktop. It edits the configuration for you and keeps your other servers.

**By hand** (Claude Desktop on any OS, or another client with the same format). Add this to the client's MCP configuration, using the *full path* printed by `command -v cegep-mcp` (or `.venv/bin/cegep-mcp` inside the clone):

```json
{
  "mcpServers": {
    "cegep-mcp": {
      "command": "/full/path/to/cegep-mcp",
      "args": ["serve"]
    }
  }
}
```

Claude Desktop's file is `~/Library/Application Support/Claude/claude_desktop_config.json` on macOS and `%APPDATA%\Claude\claude_desktop_config.json` on Windows.

**Claude Code:**

```bash
claude mcp add cegep-mcp -- /full/path/to/cegep-mcp serve
```

## HTTP (another machine)

You need the server's address and its bearer token.

- **Docker:** token is the `CEGEP_MCP_BEARER_TOKEN=` line in `deploy/docker/.env`; install with `--lan <address>` so the port is reachable ([docker.md](install/docker.md)).
- **systemd / by hand:** the token is whatever you put in `CEGEP_MCP_BEARER_TOKEN` ([linux.md](install/linux.md)).

The endpoint is `http://<host>:8765/mcp` and every request must carry `Authorization: Bearer <token>`. Without it the server answers `401`.

**Claude Code:**

```bash
claude mcp add --transport http cegep-mcp http://<host>:8765/mcp --header "Authorization: Bearer <token>"
```

**Generic JSON** (many clients accept this shape; check yours for the exact keys):

```json
{
  "mcpServers": {
    "cegep-mcp": {
      "type": "http",
      "url": "http://<host>:8765/mcp",
      "headers": { "Authorization": "Bearer <token>" }
    }
  }
}
```

**Clients that only start local programs** (for example Claude Desktop reaching a remote server) can use a bridge such as [`mcp-remote`](https://www.npmjs.com/package/mcp-remote) as the `command`. That route is untested here.

**Cloud-hosted connectors** (an assistant running on the vendor's servers) cannot reach a machine on your home network. Use a local client, or expose the server safely over TLS first ([Hardening](HARDENING.md)).

**Check from Python** (this is what the author ran against a Raspberry Pi):

```python
import asyncio
from fastmcp import Client

async def main():
    async with Client("http://<host>:8765/mcp", auth="<token>") as client:
        print(len(await client.list_tools()), "tools")
        print((await client.call_tool("doctor", {})).data["items"][0]["lines"])

asyncio.run(main())
```

## Check it works

Ask the assistant: **"Run the doctor tool."** It should report your last refresh and the completeness check in plain words. Then try the examples in the [README](../README.md#connect-your-assistant). All tools are listed in [TOOLS.md](TOOLS.md).

## Sending messages

The assistant can draft (`draft_mio_message`, `draft_mio_reply`) and, only with your approval, send (`send_draft`).

1. Ask for a draft. It saves it locally and shows you the text.
2. Ask it to send. Your client shows a **confirmation prompt** with the full message. You answer it; the assistant cannot.
3. If your client cannot show such a prompt, the draft waits on the **dashboard** (`cegep-mcp dashboard`) with an **Approve** button. After you approve there, ask the assistant to send again.

An approval covers one exact text, works once, and expires after 15 minutes. Editing the draft cancels it. Recipients are limited to your teachers, people you already exchange messages with, and yourself; there is a daily limit (`max_sends_per_day`). Replies go out as a new message with an `RE:` subject.

## Rotating the token

Docker: edit `CEGEP_MCP_BEARER_TOKEN` in `deploy/docker/.env`, then restart the `mcp` container. systemd: edit `~/.config/cegep-mcp/server.env` and `systemctl --user restart cegep-mcp-server`. Update your clients.
