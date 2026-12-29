import json
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/check_coverage.py"


def run_check(tmp_path, *args):
    return subprocess.run(
        [sys.executable, "-X", "utf8", SCRIPT, "--backend", "coverage.xml",
         "--frontend", "coverage-summary.json", *args],
        cwd=tmp_path, capture_output=True, encoding="utf-8",
    )


def write_backend(tmp_path, covered=75, total=100):
    (tmp_path / "coverage.xml").write_text(
        f'<coverage lines-covered="{covered}" lines-valid="{total}" '
        'branches-covered="1" branches-valid="3"/>',
        encoding="utf-8",
    )


def write_frontend(tmp_path, covered=90):
    summary = {"total": {
        "lines": {"covered": covered, "total": 100, "pct": covered},
        "branches": {"covered": 1, "total": 8, "pct": 12.5},
    }}
    (tmp_path / "coverage-summary.json").write_text(json.dumps(summary), encoding="utf-8")


def test_both_pass_with_low_branch_coverage(tmp_path):
    write_backend(tmp_path)
    write_frontend(tmp_path)
    result = run_check(tmp_path)
    assert result.returncode == 0, result.stderr
    backend, frontend = result.stdout.splitlines()
    assert "backend" in backend and "lines 75.00% (75/100)" in backend
    assert "branches 33.33% (1/3)" in backend
    assert "frontend" in frontend and "lines 90.00% (90/100)" in frontend
    assert "branches 12.50% (1/8)" in frontend


@pytest.mark.parametrize("failing", ["backend", "frontend"])
def test_other_side_cannot_compensate_for_low_lines(tmp_path, failing):
    write_backend(tmp_path, 74 if failing == "backend" else 100)
    write_frontend(tmp_path, 74 if failing == "frontend" else 100)
    result = run_check(tmp_path, "--json", "--json-out", "reports/summary.json")
    assert result.returncode == 1
    summary = json.loads(result.stdout)
    assert summary == json.loads((tmp_path / "reports/summary.json").read_text(encoding="utf-8"))
    assert summary["thresholds"] == {"lines": 75.0, "branches": None}
    assert summary["passed"] is False
    for side in ("backend", "frontend"):
        assert summary[side]["passed"] == (side != failing)
    assert summary[failing]["lines"] == {"covered": 74, "total": 100, "pct": 74.0}
    assert summary["backend"]["branches"] == {"covered": 1, "total": 3, "pct": 33.33}


def test_backend_only_checks_before_rounding(tmp_path):
    write_backend(tmp_path, 74999, 100000)
    result = run_check(tmp_path, "--only", "backend")
    assert result.returncode == 1
    assert "FAIL" in result.stdout and "frontend" not in result.stdout
    assert run_check(tmp_path, "--only", "backend", "--min-line-coverage", "74.99").returncode == 0


def test_frontend_only_with_optional_branch_threshold(tmp_path):
    write_frontend(tmp_path)
    result = run_check(tmp_path, "--only", "frontend", "--json")
    assert result.returncode == 0, result.stderr
    assert "backend" not in json.loads(result.stdout)
    assert run_check(tmp_path, "--only", "frontend", "--min-branch-coverage", "50").returncode == 1


@pytest.mark.parametrize(("side", "filename", "content"), [
    ("backend", "coverage.xml", None),
    ("backend", "coverage.xml", "<coverage"),
    ("backend", "coverage.xml", "<coverage/>"),
    ("frontend", "coverage-summary.json", None),
    ("frontend", "coverage-summary.json", "{"),
    ("frontend", "coverage-summary.json", '{"total":{}}'),
])
def test_unreadable_or_incomplete_report(tmp_path, side, filename, content):
    if content is not None:
        (tmp_path / filename).write_text(content, encoding="utf-8")
    result = run_check(tmp_path, "--only", side)
    assert result.returncode == 2
    assert side in result.stderr and filename in result.stderr
    assert "Traceback" not in result.stderr
