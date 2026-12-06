"""Emit a compact GitHub Actions check-run annotation from a failed pytest log tail.

Keeps CI failure summaries readable in the Checks API / PR Checks tab even when raw log
downloads are blocked or expired.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

MAX_CHARS = 6000


def failure_excerpt(text: str) -> str:
    for marker in ("=== FAILURES ===", "= FAILURES =", "short test summary info"):
        idx = text.rfind(marker)
        if idx != -1:
            text = text[max(0, idx - 40) :]
            break
    if len(text) > MAX_CHARS:
        half = (MAX_CHARS - 10) // 2
        text = text[:half] + "\n...\n" + text[-half:]
    return text


def escape_annotation(msg: str) -> str:
    return msg.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: ci_fail_annotation.py <log-file>", file=sys.stderr)
        return 2
    text = Path(argv[1]).read_text(encoding="utf-8", errors="replace")
    excerpt = failure_excerpt(text)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::error title=Pytest failure summary::{escape_annotation(excerpt)}")
    print(excerpt, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
