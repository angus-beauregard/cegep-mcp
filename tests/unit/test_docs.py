"""The guides are tested like code: commands exist, links resolve, references are current."""

import re
import subprocess
import sys
from pathlib import Path

import pytest
import typer.main

from cegep_mcp.cli import app

ROOT = Path(__file__).parents[2]
MARKDOWN = sorted(
    {
        *ROOT.glob("*.md"),
        *ROOT.glob("docs/**/*.md"),
        *ROOT.glob(".github/**/*.md"),
    }
    - {ROOT / "PRD-omnivox-mcp.md", ROOT / "claude.md"}
)
COMMANDS = set(typer.main.get_command(app).commands)  # type: ignore[attr-defined]


def slug(heading: str) -> str:
    text = re.sub(r"[`*_]", "", heading.strip().lower())
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def anchors(path: Path) -> set[str]:
    found = set()
    for line in path.read_text().splitlines():
        if match := re.match(r"#{1,6}\s+(.*)", line):
            found.add(slug(match.group(1)))
    return found


@pytest.mark.parametrize("path", MARKDOWN, ids=lambda p: str(p.relative_to(ROOT)))
def test_links_and_anchors_resolve(path):
    text = re.sub(r"```.*?```", "", path.read_text(), flags=re.S)
    for target in re.findall(r"\]\(([^)\s]+)\)", text):
        if re.match(r"(https?:|mailto:)", target):
            continue
        file_part, _, fragment = target.partition("#")
        resolved = (path.parent / file_part).resolve() if file_part else path
        assert resolved.exists(), f"{path.name}: broken link {target}"
        if fragment and resolved.suffix == ".md":
            assert fragment in anchors(resolved), f"{path.name}: no heading for #{fragment}"


def code_snippets(text: str) -> list[str]:
    blocks = re.findall(r"```[a-z]*\n(.*?)```", text, flags=re.S)
    inline = re.findall(r"`([^`\n]+)`", re.sub(r"```.*?```", "", text, flags=re.S))
    return blocks + inline


@pytest.mark.parametrize("path", MARKDOWN, ids=lambda p: str(p.relative_to(ROOT)))
def test_every_command_in_the_docs_exists(path):
    for snippet in code_snippets(path.read_text()):
        for line in snippet.splitlines():
            if "claude mcp add" in line or line.lstrip().startswith("#"):
                continue
            for word in re.findall(r"(?:cegep-mcp|deploy/docker/cegep)[ \t]+([a-z][a-z-]*)", line):
                if word in ("is", "the", "server", "command", "folder", "serve --http"):
                    continue
                assert word in COMMANDS, (
                    f"{path.name}: `{line.strip()[:70]}` uses unknown command {word!r}"
                )


def test_generated_references_are_current():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/gen_docs.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_every_environment_variable_is_documented():
    used = set()
    for source in (ROOT / "src").rglob("*.py"):
        used |= set(re.findall(r"CEGEP_MCP_[A-Z_]+", source.read_text()))
    documented = (ROOT / "docs/CONFIGURATION.md").read_text()
    assert not [name for name in used if name not in documented]


def test_no_personal_or_private_details_in_published_files():
    banned = [r"192\.168\.18\.", r"F\.tos1ca", r"angus\.beauregard@", r"login\.md"]
    files = [*MARKDOWN, *ROOT.glob("deploy/**/*"), *ROOT.glob(".github/**/*")]
    for path in files:
        if not path.is_file() or path.name == "PROGRESS.md" and False:
            continue
        text = path.read_text(errors="ignore")
        for pattern in banned:
            if path.name in ("PROGRESS.md", "test_docs.py") and pattern == r"login\.md":
                continue
            assert not re.search(pattern, text), f"{path.relative_to(ROOT)} contains {pattern}"


@pytest.mark.parametrize(
    "script", ["deploy/docker/install.sh", "deploy/docker/cegep"], ids=lambda s: s
)
def test_shell_scripts_parse(script):
    assert subprocess.run(["sh", "-n", str(ROOT / script)]).returncode == 0


def test_install_guides_exist_for_every_platform_in_the_readme():
    readme = (ROOT / "README.md").read_text()
    for guide in ("macos", "linux", "docker", "raspberry-pi", "windows"):
        assert f"docs/install/{guide}.md" in readme
        assert (ROOT / f"docs/install/{guide}.md").exists()
