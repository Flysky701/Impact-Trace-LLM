"""Build, test and package the frontend for the Chapter 5 experiment."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from time import perf_counter
import zipfile


def timed(seconds, name, operation):
    started = perf_counter()
    operation()
    seconds[name] = round(perf_counter() - started, 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reuse-dependencies", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    frontend = root / "frontend"
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    dist = frontend / "dist"
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if npm is None:
        parser.error("npm is required")
    mode = "repeat" if args.reuse_dependencies else "clean"
    seconds = {}

    def run(*command):
        print(f"> {' '.join(command)}", flush=True)
        try:
            subprocess.run(command, cwd=frontend, check=True)
        except subprocess.CalledProcessError as error:
            raise SystemExit(f"{command[0]} failed with exit code {error.returncode}") from error

    def clean():
        if dist.exists():
            shutil.rmtree(dist)
        if not args.reuse_dependencies:
            run(npm, "ci", "--no-audit", "--no-fund")

    timed(seconds, "clean_install", clean)
    timed(seconds, "compile", lambda: run(npm, "run", "build"))
    timed(seconds, "test", lambda: run(npm, "test"))
    version = json.loads((frontend / "package.json").read_text(encoding="utf-8"))["version"]
    artifacts = sorted(path for path in dist.rglob("*") if path.is_file())
    archive = output / f"impact-trace-web-{version}-{mode}.zip"

    def package():
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zipped:
            for path in artifacts:
                entry = zipfile.ZipInfo(path.relative_to(dist).as_posix())
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                zipped.writestr(entry, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)

    timed(seconds, "package", package)
    results = {
        "mode": mode,
        "seconds": seconds,
        "zip_bytes": archive.stat().st_size,
        "zip_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "files": {
            path.relative_to(dist).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in artifacts
        },
    }
    payload = json.dumps(results, indent=2) + "\n"
    (output / f"{mode}.json").write_text(payload, encoding="utf-8")
    print(payload, end="")


if __name__ == "__main__":
    main()
