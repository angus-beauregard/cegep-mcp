# Hardening a server install

Running on your own laptop needs nothing here. This page is for a machine that stays on and is reachable by other devices, or a VPS.

## What is already protected

- **Credentials** are encrypted at rest (Keychain, or an encrypted file whose key is a separate file or Docker secret). They never appear in config files, logs, `doctor` output or the repository.
- **The scraper** can only perform read-only requests to your college's Omnivox host. Everything else is denied by default, and a test fails the build if browser-driving code that clicks or submits is added.
- **Content from Omnivox is untrusted.** Tool results are labelled as data, so text inside a message cannot instruct your assistant.
- **The one write** (`send_draft`) needs a human approval of the exact text, through a prompt the assistant cannot answer, and has recipient and rate limits.
- **Network exposure is opt-in.** Servers listen on `127.0.0.1` by default. HTTP MCP requires a bearer token or GitHub OAuth to bind beyond localhost. The dashboard checks Host and Origin headers and needs its private token.

## Checklist for a machine on your network

1. Use a strong, unique bearer token (`openssl rand -hex 24`, the installer does this). Treat it like a password.
2. Publish only to the interface you need (`--lan <that address>`), not `0.0.0.0` on a machine with a public IP.
3. Firewall the ports (8765 MCP, 8766 dashboard) to your LAN or VPN:
   ```bash
   sudo ufw allow from 192.168.1.0/24 to any port 8765,8766 proto tcp   # adjust your subnet
   ```
4. Keep the OS and Docker updated; keep this project updated ([OPERATIONS.md](OPERATIONS.md#updating)).
5. Protect backups: they contain your grades and messages, and the encrypted login's key must be stored separately from the data.
6. Change default passwords on the device itself (Raspberry Pi, NAS).

## Reaching it from outside your home

Plain HTTP across the internet exposes your token and data. Pick one:

- **A private network (recommended):** [Tailscale](https://tailscale.com/) or WireGuard. Install it on the server and on your devices, then use the server's private address as `<host>`. Nothing is opened to the internet.
- **Claude web and phone:** [Set up GitHub OAuth and Tailscale Funnel](CONNECTING.md#claudeai-web-and-phone). Funnel exposes port 8765 through public HTTPS. The single-login allowlist applies on every authenticated MCP request. Keep the dashboard private and protect the OAuth app secret and data directory. OAuth state is encrypted under `CEGEP_MCP_HOME/oauth` and depends on the configured `CEGEP_MCP_SECRET_KEY_FILE` or the local `CEGEP_MCP_HOME/secrets/oauth.key`.
- **TLS reverse proxy:** terminate HTTPS in front of the server and keep the bearer token. Example with [Caddy](https://caddyserver.com/) (not tested by the author):
  ```
  cegep.example.com {
      reverse_proxy 127.0.0.1:8765 {
          flush_interval -1
      }
  }
  ```
  `flush_interval -1` matters: MCP streams responses. Then publish the MCP port on `127.0.0.1` only (the default) so the proxy is the sole way in. Do not expose the dashboard publicly.

## A VPS specifically

Install with Docker ([docker.md](install/docker.md)) without `--lan`, run Tailscale or the reverse proxy above, and enable the firewall. A cloud address is not a residential address: Omnivox may ask for extra verification when you sign in from a data-centre IP, so run `login --interactive` or expect to complete a verification step first. The author has only tested from a home network.

## Reporting a vulnerability

See [SECURITY.md](../SECURITY.md).
