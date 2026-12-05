"""Write synthetic demo blank.pdf + filled.pdf into samples/generated/ (or --out DIR)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.services.demo_generator import generate_demo_pair  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Генерация демо-фикстур InkFlow Studio")
    parser.add_argument("--out", type=Path, default=ROOT / "samples" / "generated")
    args = parser.parse_args()
    artifacts = generate_demo_pair(args.out)
    print(f"blank.pdf : {artifacts.blank_pdf} ({artifacts.blank_pdf.stat().st_size} Б)")
    print(f"filled.pdf: {artifacts.filled_pdf} ({artifacts.filled_pdf.stat().st_size} Б)")
    print(f"Базовые линии (мм, шаг 5.68): {artifacts.line_baselines_mm}")


if __name__ == "__main__":
    main()
