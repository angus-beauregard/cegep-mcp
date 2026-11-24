"""Fail closed on private filenames and known runtime/credential signatures."""

import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
paths = (
    subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root
    )
    .decode()
    .split("\0")
)
blocked = []
patterns = [
    re.compile(rb"otpauth://totp/[^\s]+\?[^\s]*secret=[A-Z2-7]{16,}"),
    re.compile(rb"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(rb"[?&](?:SID|Info)=[A-Za-z0-9%_+/-]{24,}"),
]
blocklist = Path.home() / ".cegep-mcp/blocklist.txt"
private = (
    [x.encode() for x in blocklist.read_text().splitlines() if len(x) > 3]
    if blocklist.exists()
    else []
)
for relative in paths:
    path = root / relative
    if not relative or not path.is_file():
        continue
    if path.name.lower() in (
        "login.md",
        "storage_state.json",
        "credentials.json",
    ) or path.suffix in (".sqlite3", ".db"):
        blocked.append(relative)
        continue
    content = path.read_bytes()
    if any(pattern.search(content) for pattern in patterns) or any(
        value in content for value in private
    ):
        blocked.append(relative)
if blocked:
    print("Private data detected in:", ", ".join(sorted(set(blocked))))
    sys.exit(1)
print("Secret scan passed; values never printed.")
