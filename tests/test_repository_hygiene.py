from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIRECTORIES = ("data", "datasets", "history", "log", "logs", "result", "results", "runs")


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_runtime_directories_are_fully_ignored() -> None:
    for directory in RUNTIME_DIRECTORIES:
        probe = f"{directory}/release-audit-probe.txt"
        result = git("check-ignore", "--quiet", probe)
        assert result.returncode == 0, f"{probe} is not ignored"


def test_runtime_directories_have_no_tracked_files() -> None:
    result = git("ls-files", "--", *RUNTIME_DIRECTORIES)
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""


def test_environment_templates_are_trackable_but_real_environment_is_ignored() -> None:
    assert git("check-ignore", "--quiet", ".env").returncode == 0
    assert git("check-ignore", "--quiet", ".env.deploy").returncode == 0
    assert git("check-ignore", "--quiet", ".env.example").returncode == 1
    assert git("check-ignore", "--quiet", ".env.deploy.example").returncode == 1
