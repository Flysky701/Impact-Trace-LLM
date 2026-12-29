"""Check backend and frontend line coverage independently, and report branch coverage."""
import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
METRICS = ("lines", "branches")


def percentage(value: str) -> float:
    number = float(value)
    if not 0 <= number <= 100:
        raise argparse.ArgumentTypeError("expected a percentage between 0 and 100")
    return number


def read_counts(side: str, path: Path) -> dict[str, tuple[int, int]]:
    if side == "backend":
        root = ET.parse(path).getroot()
        if root.tag != "coverage":
            raise ValueError("expected a Cobertura <coverage> root")
        return {
            key: (int(root.attrib[f"{key}-covered"]), int(root.attrib[f"{key}-valid"]))
            for key in METRICS
        }

    total = json.loads(path.read_text(encoding="utf-8-sig"))["total"]
    return {key: (total[key]["covered"], total[key]["total"]) for key in METRICS}


def check_report(side: str, path: Path, thresholds: dict) -> dict:
    result = {"passed": True}
    for key, (covered, total) in read_counts(side, path).items():
        if type(covered) is not int or type(total) is not int or not 0 <= covered <= total:
            raise ValueError(f"invalid {key} counts: {covered!r}/{total!r}")
        if key == "lines" and total == 0:
            raise ValueError("report contains no executable lines")
        # A file set with no branches has no uncovered branches.
        pct = 100 * covered / total if total else 100.0
        if thresholds[key] is not None and pct < thresholds[key]:
            result["passed"] = False
        result[key] = {"covered": covered, "total": total, "pct": round(pct, 2)}
    return result


def print_report(side: str, report: dict, thresholds: dict) -> None:
    parts = [side, "PASS" if report["passed"] else "FAIL"]
    for key in METRICS:
        item = report[key]
        label = f"{key} {item['pct']:.2f}% ({item['covered']}/{item['total']})"
        if thresholds[key] is not None:
            label += f" (minimum {thresholds[key]:.2f}%)"
        parts.append(label)
    print("  ".join(parts))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", type=Path, default=ROOT / "backend/coverage.xml")
    parser.add_argument("--frontend", type=Path, default=ROOT / "frontend/coverage/coverage-summary.json")
    parser.add_argument("--only", choices=("backend", "frontend", "all"), default="all")
    parser.add_argument("--min-line-coverage", type=percentage, default=75.0, help="minimum per side (default 75%%)")
    parser.add_argument("--min-branch-coverage", type=percentage, help="optional minimum per side (default report only)")
    parser.add_argument("--json", action="store_true", help="print only JSON to stdout")
    parser.add_argument("--json-out", type=Path, help="also write the JSON summary to this file")
    args = parser.parse_args()

    thresholds = {"lines": args.min_line_coverage, "branches": args.min_branch_coverage}
    summary = {"thresholds": thresholds, "passed": True}
    for side, path in (("backend", args.backend), ("frontend", args.frontend)):
        if args.only not in ("all", side):
            continue
        try:
            report = check_report(side, path, thresholds)
        except (OSError, ET.ParseError, ValueError, LookupError, TypeError) as exc:
            parser.error(f"cannot read {side} coverage from {path}: {exc}")
        summary[side] = report
        if not report["passed"]:
            summary["passed"] = False
        if not args.json:
            print_report(side, report, thresholds)

    if args.json or args.json_out:
        output = json.dumps(summary, indent=2)
        if args.json:
            print(output)
        if args.json_out:
            try:
                args.json_out.parent.mkdir(parents=True, exist_ok=True)
                args.json_out.write_text(output + "\n", encoding="utf-8")
            except OSError as exc:
                parser.error(f"cannot write summary to {args.json_out}: {exc}")
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
