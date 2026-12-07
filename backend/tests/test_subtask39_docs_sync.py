from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_core_docs_exist_and_are_synchronized() -> None:
    required_files = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "ROADMAP.md",
        REPO_ROOT / "AGENTS.md",
        REPO_ROOT / "docs" / "ARCHITECTURE.md",
        REPO_ROOT / ".env.example",
        REPO_ROOT / ".agents" / "skills" / "crivo-dev-workflow" / "SKILL.md",
    ]
    for p in required_files:
        assert p.is_file(), f"Missing core doc file: {p}"

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "RoB 2" in readme
    assert "MMAT" in readme
    assert "Newcastle-Ottawa" in readme
    assert "CRIVO_ENV=production" in readme
    assert "uv run --directory backend pytest -v" in readme
    assert "npm --prefix frontend run build:mcp" in readme
    assert "não substitui" in readme

    roadmap = (REPO_ROOT / "ROADMAP.md").read_text(encoding="utf-8")
    for p1_subtask in (
        "Subtask 23 (Issue #25)",
        "Subtask 24 (Issue #26)",
        "Subtask 25 (Issue #27)",
        "Subtask 26 (Issue #28)",
        "Subtask 27 (Issue #29)",
        "Subtask 33 (Issue #35)",
        "Subtask 37 (Issue #39)",
        "Subtask 39 (Issue #41)",
    ):
        assert f"- [x] **{p1_subtask}" in roadmap, f"Unchecked P1 subtask in ROADMAP.md: {p1_subtask}"
