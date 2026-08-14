from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RELEASE_SCRIPT = ROOT / "scripts" / "release.sh"
RELEASE_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"


def run_release(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(RELEASE_SCRIPT), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_project_versions_are_in_sync() -> None:
    result = run_release("check", "v0.1.0")
    assert result.returncode == 0, result.stderr
    assert "release metadata ok: v0.1.0" in result.stdout


def test_changelog_notes_exclude_link_definitions(tmp_path: Path) -> None:
    output = tmp_path / "notes.md"
    result = run_release("notes", "v0.1.0", "--output", str(output))
    assert result.returncode == 0, result.stderr
    notes = output.read_text(encoding="utf-8")
    assert "GitHub Release" in notes
    assert "[Unreleased]:" not in notes


@pytest.mark.parametrize("tag", ["0.1.0", "v0.1", "v01.2.3", "latest"])
def test_release_tag_requires_stable_semver(tag: str) -> None:
    result = run_release("check", tag)
    assert result.returncode != 0
    assert "vMAJOR.MINOR.PATCH" in result.stderr


def test_missing_draft_release_is_detected_by_api_exit_status() -> None:
    workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    assert 'if release_id="$(gh api ' in workflow
    assert "--jq .id 2>/dev/null || true" not in workflow
