from __future__ import annotations

import json
import subprocess
import tomllib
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
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    result = run_release("check", f"v{version}")
    assert result.returncode == 0, result.stderr
    assert f"release metadata ok: v{version}" in result.stdout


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


def test_draft_release_is_found_from_release_list() -> None:
    workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    assert 'gh api "repos/${GITHUB_REPOSITORY}/releases" --paginate' in workflow
    assert 'select(.tag_name == \\"${GITHUB_REF_NAME}\\")' in workflow
    assert "/releases/tags/" not in workflow


def test_tauri_bundle_declares_square_linux_icon() -> None:
    config_path = ROOT / "frontend" / "src-tauri" / "tauri.conf.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    icons = config["bundle"]["icon"]
    assert "icons/128x128.png" in icons
    for icon in icons:
        assert (config_path.parent / icon).is_file()
