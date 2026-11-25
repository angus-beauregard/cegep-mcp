# Adapting to another college or language

Everything specific to the portal's layout is **data**, not code. The defaults target John Abbott College in English. Other colleges on Omnivox share much of the structure, but this has **not been verified**, so treat this as a guide for the adventurous.

## 1. Point it at your college

In `config.yaml` (see [Configuration](CONFIGURATION.md)):

```yaml
base_url: https://yourcollege.omnivox.ca
timezone: America/Montreal
```

The read-only guard allows only your college's Omnivox hosts, derived from the first part of `base_url`: `<college>.omnivox.ca`, `<college>-lea.omnivox.ca`, `<college>-mio.omnivox.ca`, `<college>-estd.omnivox.ca`. If your college uses different host names, the guard blocks them and `doctor` shows the blocked paths.

## 2. Check it

```bash
cegep-mcp credentials-set
cegep-mcp login --interactive      # watch the sign-in once
cegep-mcp scrape --scope courses   # a short test: landing page only
cegep-mcp doctor
```

If `doctor` shows `courses: cards missing` (or another `page: field missing`), the page structure differs.

## 3. Use your own selectors file

`src/cegep_mcp/selectors/jac.yaml` lists every CSS selector and every text pattern the parsers use: course cards, document rows, message list, the portal's count labels ("Distributed documents N"), and so on. Copy it, edit it, and point the program at the copy:

```bash
cp src/cegep_mcp/selectors/jac.yaml ~/my-college.yaml
export CEGEP_MCP_SELECTORS=~/my-college.yaml    # in Docker/systemd set it in the service environment
```

A selectors file must keep all the top-level sections of the default (the program names any that are missing).

## French portals

Text patterns in the `counts:` and `evaluations.empty_text` entries match English words ("Distributed documents", "No assignment is available"). The simplest route is to switch your Omnivox display language to English. Otherwise, copy the French phrases from your portal into a selectors file. Without them, those totals are reported as **unverifiable** (never as zero) and the rest keeps working.

## Tips

- Save a page for inspection: sign in interactively in your own browser, use "Save page as", and study the HTML. Never share captures: they contain your data.
- `cegep-mcp record INPUT OUTPUT` turns a private capture in `~/.cegep-mcp/raw/` into a **scrubbed, synthetic** fixture safe to share in an issue or pull request.
- Contributions that make another college work are welcome: see [CONTRIBUTING.md](../CONTRIBUTING.md). Describe what you changed and which pages you confirmed.
