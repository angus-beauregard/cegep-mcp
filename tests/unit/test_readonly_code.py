"""The PRD's grep test: every browser interaction in the code is known and reviewed.

Adding a click, fill, keypress, form submit or POST requires changing this list on purpose."""

import re
from pathlib import Path

SRC = Path(__file__).parents[2] / "src" / "cegep_mcp"
INTERACTIONS = re.compile(
    r"(?<!reconcile)\.(click|dblclick|fill|press|type|check|uncheck|select_option|set_input_files|"
    r"dispatch_event|submit|tap)\(|request\.(post|put|patch|delete)\(|\.requestSubmit|"
    r"httpx\.(post|put|patch|delete)|requests\.(post|put|patch|delete)"
)
ALLOWED = {
    # sign-in form only (username, password, trusted-device box, authenticator code)
    "scraper/login.py": 6,
    # the MIO list's "next page" link
    "scraper/engine.py": 1,
    # the approved-message flow: recipient search box, picker click, Save, Send (guarded)
    "scraper/sender.py": 6,
}


def test_only_reviewed_browser_interactions_exist():
    found: dict[str, int] = {}
    for path in SRC.rglob("*.py"):
        count = len(INTERACTIONS.findall(path.read_text()))
        if count:
            found[str(path.relative_to(SRC))] = count
    assert found == ALLOWED


def test_no_send_or_submit_actions_are_exposed():
    names = re.findall(r"def (\w+)\(", (SRC / "mcp" / "server.py").read_text())
    # the only tool that can reach Omnivox with a write is the human-gated send_draft
    assert not [n for n in names if re.search(r"submit|upload|register", n)]
    assert sorted(n for n in names if "send" in n) == ["send_draft"]
