# Connecting an assistant

`cegep-mcp` speaks the Model Context Protocol (MCP), so any MCP-capable assistant can use it. There are two ways to connect, depending on where the assistant runs.

| Assistant runs... | Use | Authentication |
|---|---|---|
| On the **same machine** as the data | **stdio**: the assistant starts `cegep-mcp serve` itself | No |
| On **another machine** (server, Pi, NAS) | **HTTP**: `http://<host>:8765/mcp` | Bearer token |
| In **Claude's cloud** (web or phone) | **HTTPS**: `<PUBLIC_URL>/mcp` | GitHub OAuth |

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

## claude.ai web and phone

Claude connects from its cloud, so it needs a public HTTPS URL. GitHub OAuth protects the MCP endpoint and checks the signed-in GitHub login on every authenticated request.

1. Keep port 8765 bound to localhost on the host. Use the machine's full Tailscale DNS name to form the public HTTPS origin, for example `https://mcp.example-tailnet.ts.net`. [Tailscale Funnel](https://tailscale.com/docs/reference/tailscale-cli/funnel)
2. In GitHub, open **Settings → Developer settings → OAuth Apps** and register a new OAuth app. Use the public HTTPS origin as the homepage and `<PUBLIC_URL>/auth/callback` as the authorization callback URL. Generate a client secret. [GitHub OAuth app setup](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app)
3. Set the four variables below in `deploy/docker/.env` or in the environment of `cegep-mcp serve --http`. GitHub OAuth takes precedence over any configured static bearer token.

   ```dotenv
   CEGEP_MCP_GITHUB_CLIENT_ID=<GitHub OAuth app client ID>
   CEGEP_MCP_GITHUB_CLIENT_SECRET=<GitHub OAuth app client secret>
   CEGEP_MCP_PUBLIC_URL=https://mcp.example.com
   CEGEP_MCP_GITHUB_ALLOWED_USER=<your GitHub login>
   ```

   On Docker, this command recreates the MCP container with the new settings.

   ```bash
   docker compose --env-file deploy/docker/.compose.env -f deploy/docker/docker-compose.yml up -d --no-deps mcp
   ```

4. Once the MCP server is running with OAuth, run `tailscale funnel --bg 8765` on the host. Confirm that Funnel prints the same public HTTPS origin you configured.
5. In claude.ai, open **Customize → Connectors** (or **Settings → Connectors** where available). Choose **Add → Custom → Web** and enter `<PUBLIC_URL>/mcp`. Select **Register automatically** if Claude asks how to register its OAuth client, then sign in with the allowed GitHub account. Use the same Claude account to access the connector on your phone. [Claude connector setup](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)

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
