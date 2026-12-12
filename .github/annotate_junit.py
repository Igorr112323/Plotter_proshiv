#!/usr/bin/env python
"""Публикует упавшие тесты из junit.xml как ::error:: аннотации GitHub Actions."""
import sys
import xml.etree.ElementTree as ET


def main(path: str) -> int:
    try:
        root = ET.parse(path).getroot()
    except Exception as exc:  # нет отчёта
        print(f"::warning::junit.xml не прочитан: {exc}")
        return 0

    failed = 0
    for case in root.iter("testcase"):
        for tag in ("failure", "error"):
            node = case.find(tag)
            if node is None:
                continue
            failed += 1
            name = f"{case.get('classname', '')}::{case.get('name', '')}"
            msg = (node.get("message") or "").strip()
            text = (node.text or "").strip()
            body = (msg + "\n" + text)[-3000:]
            body = body.replace("\r", "")
            body = body.replace("%", "%25").replace("\n", "%0A")
            print(f"::error title={name}::{body}")
    if failed:
        print(f"Упавших тестов: {failed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "junit.xml"))
