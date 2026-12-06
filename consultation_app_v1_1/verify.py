"""Run reproducible local quality checks without contacting paid model APIs."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--audit", action="store_true", help="Also query dependency advisories"
    )
    options = parser.parse_args()
    node = shutil.which("node")
    if not node:
        parser.error(
            "Node.js is required for the JavaScript checks. Runtime users do not need Node.js."
        )
    commands = [
        [sys.executable, "-m", "ruff", "check", "."],
        [sys.executable, "-m", "ruff", "format", "--check", "."],
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"],
        [node, "--check", "static/app.js"],
        [node, "--check", "tests/test_frontend.cjs"],
        [node, "tests/test_frontend.cjs"],
    ]
    if options.audit:
        commands.append([sys.executable, "-m", "pip_audit", "-r", "requirements.txt"])
    for command in commands:
        completed = subprocess.run(command, cwd=ROOT, check=False)
        if completed.returncode:
            return completed.returncode
    print("All selected checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
