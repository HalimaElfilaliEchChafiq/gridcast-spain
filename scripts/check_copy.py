"""Fail on marketing filler, placeholder text and wording that dates the product."""

import re
import subprocess
import sys
from pathlib import Path

BANNED = (
    "lorem", "ipsum", "welcome to", "seamless", "revolutioni[sz]e", "cutting-edge", "unleash",
    "todo", "fixme", r"v2(?!\.\d)",
    "version 2", "revamp(ed)?", "rewrit(e|ten)", "rebuilt", "redesign",
    "new version", "old version", "legacy", "previous version", "migrated from",
)  # fmt: skip
PATTERN = re.compile(r"(?<![\w-])(" + "|".join(BANNED) + r")(?![\w-])", re.IGNORECASE)
SKIP = {"scripts/check_copy.py", "uv.lock", "web/pnpm-lock.yaml"}
SUFFIXES = {".py", ".md", ".ts", ".tsx", ".css", ".html", ".json", ".yml", ".yaml", ".toml"}


def scan(name: str) -> list[str]:
    """Return one message per banned expression in a file."""
    text = Path(name).read_text(encoding="utf-8", errors="replace")
    return [
        f"{name}:{number}: '{match[0]}'"
        for number, line in enumerate(text.splitlines(), 1)
        for match in PATTERN.finditer(line)
    ]


def main(arguments: list[str]) -> int:
    """Check the given files, or every tracked file when none is given."""
    names = arguments or subprocess.run(
        ["git", "ls-files"],  # noqa: S607
        capture_output=True, text=True, check=True, encoding="utf-8",
    ).stdout.splitlines()  # fmt: skip
    commit_message = len(arguments) == 1 and "COMMIT_EDITMSG" in arguments[0]
    checked = [
        n
        for n in names
        if Path(n).is_file() and n not in SKIP and (commit_message or Path(n).suffix in SUFFIXES)
    ]
    problems = [message for name in checked for message in scan(name)]
    for problem in problems:
        sys.stderr.write(problem + "\n")
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
