"""Fail when a tracked text file or a commit message contains an emoji."""

import re
import subprocess
import sys
from pathlib import Path

EMOJI = re.compile(
    "[\U0001f000-\U0001faff\u2600-\u27bf\u2b00-\u2bff\u2300-\u23ff\ufe0f\u200d\u20e3]"
)
BINARY = {".png", ".parquet", ".ico", ".woff2"}


def main(arguments: list[str]) -> int:
    """Check the given files, or every tracked file when none is given."""
    names = arguments or subprocess.run(
        ["git", "ls-files"],  # noqa: S607
        capture_output=True, text=True, check=True, encoding="utf-8",
    ).stdout.splitlines()  # fmt: skip
    failures = 0
    for name in names:
        path = Path(name)
        if path.suffix in BINARY or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), 1):
            if EMOJI.search(line):
                failures += 1
                sys.stderr.write(f"{name}:{number}: emoji found\n")
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
