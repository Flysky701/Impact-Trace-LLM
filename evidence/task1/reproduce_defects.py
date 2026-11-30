"""Reproduce the three task-one failures on isolated copies of the backend."""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


MUTATIONS = (
    ("D1", ".values(resolved=int(data.resolved))", ".values(resolved=int(not data.resolved))",
     "test_batch_closes_and_reopens_only_matching_notes"),
    ("D2", '            db.rollback()\n            raise HTTPException(404, "批量更新',
     '            db.commit()\n            raise HTTPException(404, "批量更新',
     "test_batch_rejects_missing_or_foreign_note_without_partial_write"),
    ("D3", "note_ids = list(dict.fromkeys(data.note_ids))", "note_ids = data.note_ids",
     "test_batch_deduplicates_in_input_order_and_can_be_repeated"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="A new directory for the isolated copies and logs")
    output = parser.parse_args().output.absolute()
    output.mkdir(parents=True)
    backend = Path(__file__).absolute().parents[2] / "backend"
    source = (backend / "app/main.py").read_text(encoding="utf-8")
    for defect, original, mutant, test in MUTATIONS:
        if source.count(original) != 1:
            raise SystemExit(f"{defect}: expected exact source from the task-one branch")
        target = output / defect
        target.mkdir()
        for folder in ("app", "tests"):
            shutil.copytree(backend / folder, target / folder,
                            ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(backend / "pyproject.toml", target / "pyproject.toml")
        (target / "app/main.py").write_text(source.replace(original, mutant), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--tb=short", "-k", test,
             f"--basetemp={output / (defect + '-pytest')}", "tests/test_note_batch_status.py"],
            cwd=target, capture_output=True, check=False,
        )
        (output / (defect + ".log")).write_bytes(result.stdout + result.stderr)
        if result.returncode != 1 or b" failed" not in result.stdout:
            raise SystemExit(f"{defect}: unexpected exit or output; check {output / (defect + '.log')}")
        print(f"{defect}: failure reproduced")


if __name__ == "__main__":
    main()
