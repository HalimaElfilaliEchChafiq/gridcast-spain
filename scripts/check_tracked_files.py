"""Fail when a file that must stay private or out of git is tracked."""

import re
import subprocess
import sys
from pathlib import Path

# Folders with a leading dot hold local tools and notes; only these three belong to the project.
SHARED_FOLDERS = r"\.(?:devcontainer|github|storybook)/"
FORBIDDEN = re.compile(
    rf"(^|/)(?!{SHARED_FOLDERS})\.[^/]+/"
    r"|(^|/)(\.env$|\.env\.(?!example$)|node_modules/)"
    r"|^(?!README|CHANGELOG|CONTRIBUTING)[^/]+\.md$"
    r"|^(data|models|artifacts)/"
    r"|\.(mp4|webm|gif|wav|mp3|vtt|pt|ckpt|safetensors|onnx|duckdb|log|zip)$"
)
LOCAL_PATH = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]|/home/[a-z]+/|/Users/[A-Za-z]+/")
EMAIL = re.compile(r"[\w.+-]+@(?!example\.)[\w-]+\.(com|es|org|net|ma|fr)\b")
MAX_FILE_BYTES = 2_000_000
MAX_FIXTURE_BYTES = 5_000_000
BINARY = {".png", ".parquet", ".ico", ".woff2"}


def main() -> int:
    """Check every tracked file."""
    names = subprocess.run(
        ["git", "ls-files"],  # noqa: S607
        capture_output=True, text=True, check=True, encoding="utf-8",
    ).stdout.splitlines()  # fmt: skip
    problems, fixtures = [], 0
    for name in names:
        path = Path(name)
        if not path.is_file():
            continue
        size = path.stat().st_size
        fixtures += size if name.startswith("tests/fixtures/") else 0
        if FORBIDDEN.search(name):
            problems.append(f"{name}: must not be tracked")
        if size > MAX_FILE_BYTES:
            problems.append(f"{name}: {size} bytes is too large")
        if path.suffix in BINARY or name == "scripts/check_tracked_files.py":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        problems += [f"{name}: local path" for _ in LOCAL_PATH.finditer(text)]
        problems += [f"{name}: email address" for _ in EMAIL.finditer(text)]
    if fixtures > MAX_FIXTURE_BYTES:
        problems.append(f"tests/fixtures: {fixtures} bytes in total is too large")
    for problem in problems:
        sys.stderr.write(problem + "\n")
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
