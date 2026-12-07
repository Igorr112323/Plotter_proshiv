# ruff: noqa: E402
"""Bake vendored open fonts / scans into fast normalized ``StrokePack`` ``.npz`` files.

Run after ``scripts/fetch_open_fonts.py``:
    .venv/bin/python scripts/bake_builtin_packs.py
"""

from __future__ import annotations

import argparse
import json
import math
import string
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from backend.app.services.handwriting.font_importer import (
    DEFAULT_OPTIONS,
    ImporterOptions,
    import_outline_font,
)
from backend.app.services.handwriting.pack_models import (
    REQUIRED_KRN_CHARS,
    PackAllograph,
    PackInfo,
    StrokePack,
)
from backend.app.services.handwriting.pack_sources import (
    plotterm_dict_to_pack,
    scanned_dir_to_pack,
)
from backend.app.services.handwriting.pack_store import save_pack_npz

FONTS_DIR = REPO_ROOT / "backend" / "data" / "fonts" / "handwriting"
OUT_DIR = REPO_ROOT / "backend" / "data" / "strokepacks"

# (pack_id, source_folder, font_file, display_name_ru, connected, donor_for_missing)
OUTLINE_SPECS: list[tuple[str, str, str, str, bool, str | None]] = [
    ("scan_student", "", "", "Живой студенческий конспект (сканы)", True, "caveat"),
    ("bad_script", "bad_script", "BadScript-Regular.ttf", "Размашистый связный (Bad Script)", True, "caveat"),
    ("caveat", "caveat", "Caveat-Regular.ttf", "Быстрый наклонный (Caveat)", True, None),
    ("neucha", "neucha", "Neucha-Regular.ttf", "Живой полупечатный (Neucha)", False, "caveat"),
    ("underdog", "underdog", "Underdog-Regular.ttf", "Неровный тетрадный (Underdog)", False, "caveat"),
    (
        "bellota_italic",
        "bellota_italic",
        "Bellota-LightItalic.ttf",
        "Лёгкий изящный (Bellota)",
        True,
        "caveat",
    ),
    (
        "shantell_italic",
        "shantell_italic",
        "ShantellSans-Italic.ttf",
        "Лаконичный наклонный (Shantell)",
        False,
        "caveat",
    ),
    ("pangolin", "pangolin", "Pangolin-Regular.ttf", "Круглый прямой (Pangolin)", False, "caveat"),
    (
        "balsamiq_italic",
        "balsamiq_italic",
        "BalsamiqSans-Italic.ttf",
        "Свободный наклонный (Balsamiq)",
        False,
        "caveat",
    ),
]

PLOTTERM_SPECS: list[tuple[str, str, str, bool, str | None]] = [
    ("propis", "propis.json", "Школьная пропись (связная)", True, "caveat"),
    ("gost_a", "gost_a.json", "Чертежный узкий (ГОСТ А)", False, "caveat"),
    ("gost_b", "gost_b.json", "Чертежный широкий (ГОСТ Б)", False, "caveat"),
]


def _fill_missing(pack: StrokePack, donor: StrokePack | None) -> int:
    if donor is None:
        return 0
    added = 0
    fill_chars = dict.fromkeys([*REQUIRED_KRN_CHARS, *string.ascii_letters, "²³_×°№–—«»"])
    for ch in fill_chars:
        if ch not in pack.glyphs and ch in donor.glyphs:
            # Clone donor allographs scaled to target pack's typical width
            src_adv = donor.info.mean_advance
            dst_adv = pack.info.mean_advance
            scale = dst_adv / max(0.1, src_adv)
            clones: list[PackAllograph] = []
            for a in donor.glyphs[ch][:2]:
                clones.append(
                    PackAllograph(
                        id=f"{a.id}_donor",
                        advance=max(0.05, a.advance * scale),
                        strokes=[[(round(x * scale, 4), y) for x, y in st] for st in a.strokes],
                        post=[[(round(x * scale, 4), y) for x, y in st] for st in a.post],
                        closed_loops=list(a.closed_loops),
                        entry=(round(a.entry[0] * scale, 4), a.entry[1]),
                        exit=(round(a.exit[0] * scale, 4), a.exit[1]),
                        entry_type=a.entry_type,
                        exit_type=a.exit_type,
                    )
                )
            pack.glyphs[ch] = clones
            added += 1
    return added


def bake_all(
    fonts_dir: Path = FONTS_DIR, out_dir: Path = OUT_DIR, only: set[str] | None = None
) -> list[PackInfo]:
    out_dir.mkdir(parents=True, exist_ok=True)
    packs: dict[str, StrokePack] = {}
    t_all = time.perf_counter()

    def _bake_one(spec: tuple[str, str, str, str, bool, str | None]) -> None:
        pid, folder, fname, title, connected, _donor = spec
        t0 = time.perf_counter()
        if pid == "scan_student":
            pack = scanned_dir_to_pack(
                fonts_dir / "scan_student" / "scan_masks.npz",
                pack_id=pid,
                name_ru=title,
            )
            # Visual gate: б variant 1 loses its bowl; 4 variant 3 loses
            # its crossbar. Keep the other scanned allographs, not a fake glyph.
            for ch, bad_id in (("б", "scan_student_v1"), ("4", "scan_student_v3")):
                pack.glyphs[ch] = [a for a in pack.glyphs[ch] if a.id != bad_id]
            # The first scanned capital Ф has both bowls; the other scanned
            # variants have a visibly incomplete or diminished right bowl.
            pack.glyphs["Ф"] = [a for a in pack.glyphs["Ф"] if a.id == "scan_student_v1"]
            from backend.app.services.handwriting.scan_stitch import stitch_scan_allograph

            for ch in "абвгдеёжзийклмнопрстуфхцчшщъыьэюя":
                if ch in pack.glyphs:
                    pack.glyphs[ch] = [stitch_scan_allograph(a) for a in pack.glyphs[ch]]
        else:
            opts: ImporterOptions = DEFAULT_OPTIONS
            if pid == "shantell_italic":
                opts = ImporterOptions(smooth_sigma_px=2.3, rdp_eps_px=1.35)
            pack = import_outline_font(
                fonts_dir / folder / fname,
                pack_id=pid,
                name_ru=title,
                info_kw={"connected": connected},
                options=opts,
            )
        pack.info.builtin = True
        packs[pid] = pack
        cov, _miss = pack.coverage_of(REQUIRED_KRN_CHARS)
        print(
            f"[{pid:16s}] {time.perf_counter() - t0:5.1f}s  glyphs={len(pack.glyphs):3d} "
            f"krn={cov}/{len(REQUIRED_KRN_CHARS)}  allographs={sum(len(v) for v in pack.glyphs.values())}"
        )

    outline_todo = [s for s in OUTLINE_SPECS if (not only or s[0] in only or s[5] in only)]
    # A selective bake uses already-baked donors, rather than unexpectedly
    # rebuilding and rewriting unrelated outline packs.
    for s in outline_todo:
        _bake_one(s)

    for pid, jname, title, _connected, _donor in PLOTTERM_SPECS:
        if only and pid not in only:
            continue
        t0 = time.perf_counter()
        raw = json.loads((fonts_dir / "plotterm" / jname).read_text(encoding="utf-8"))
        pack = plotterm_dict_to_pack(
            raw,
            pack_id=pid,
            name_ru=title,
            default_x_height=100.0 if pid == "propis" else 5.786,
        )
        pack.info.builtin = True
        packs[pid] = pack
        cov, _miss = pack.coverage_of(REQUIRED_KRN_CHARS)
        print(
            f"[{pid:16s}] {time.perf_counter() - t0:5.1f}s  glyphs={len(pack.glyphs):3d} "
            f"krn={cov}/{len(REQUIRED_KRN_CHARS)}  allographs={sum(len(v) for v in pack.glyphs.values())}"
        )

    manifest = []
    if (out_dir / "manifest.json").is_file():
        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        by_id = {m["pack_id"]: m for m in manifest}
    else:
        by_id = {}
    targets = set(packs)
    for pid, *_rest, donor_id in [*OUTLINE_SPECS, *PLOTTERM_SPECS]:
        if pid not in targets:
            continue
        pack = packs[pid]
        donors: list[str] = ([donor_id] if donor_id else []) + ["balsamiq_italic"]
        added = 0
        for did in dict.fromkeys(donors):
            if not did or did == pid:
                continue
            if did not in packs and (out_dir / f"{did}.npz").is_file():
                from backend.app.services.handwriting.pack_store import load_pack_npz

                packs[did] = load_pack_npz(out_dir / f"{did}.npz")
            n = _fill_missing(pack, packs.get(did))
            if n:
                added += n
                pack.info.license += f"; {n} missing glyphs from {did} (SIL OFL 1.1)"
        if pid == "propis":
            # The original open «о» resembles a u-shaped letter. Keep the
            # lead-in and exit, but close the oval along its upper shoulder.
            oval = [
                (0.0, 0.0),
                (0.12, -0.38),
                (0.22, -0.75),
                (0.28, -0.90),
                (0.35, -0.97),
                (0.44, -0.98),
                (0.53, -0.94),
                (0.59, -0.84),
                (0.63, -0.69),
                (0.64, -0.51),
                (0.62, -0.34),
                (0.57, -0.19),
                (0.50, -0.08),
                (0.42, -0.02),
                (0.33, -0.02),
                (0.25, -0.07),
                (0.19, -0.17),
                (0.15, -0.31),
                (0.14, -0.48),
                (0.15, -0.64),
                (0.19, -0.78),
                (0.25, -0.89),
                (0.35, -0.97),
                (0.44, -0.98),
                (0.53, -0.94),
                (0.59, -0.84),
                (0.69, -0.80),
            ]
            pack.glyphs["о"][0].strokes = [oval]
            pack.glyphs["о"][0].bbox_x = None
            # Physical endpoints, not the nominal spacing anchors from the
            # source. Secondary diacritics remain post-strokes.
            for ch in "абвгдеёзийклмнопрстуцыьэюя":
                for allo in pack.glyphs.get(ch, []):
                    if not allo.id.startswith("propis_") or len(allo.strokes) != 1:
                        continue
                    st = allo.strokes[0]
                    if len(st) < 2:
                        continue
                    allo.entry, allo.exit = st[0], st[-1]

                    def unit(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
                        dx, dy = b[0] - a[0], b[1] - a[1]
                        length = max(1e-9, math.hypot(dx, dy))
                        return (dx / length, dy / length)

                    allo.entry_tangent = unit(st[0], st[1])
                    allo.exit_tangent = unit(st[-2], st[-1])
            # Hand-drawn monoline digits replace noisy outline-skeleton donors.
            # The open bowls distinguish 3 from 8 and 5 from 6.
            for ch, points in {
                "0": [
                    (0.48, -1.40),
                    (0.31, -1.36),
                    (0.19, -1.23),
                    (0.11, -1.03),
                    (0.08, -0.77),
                    (0.10, -0.50),
                    (0.17, -0.25),
                    (0.28, -0.11),
                    (0.43, -0.07),
                    (0.58, -0.14),
                    (0.67, -0.30),
                    (0.72, -0.55),
                    (0.72, -0.82),
                    (0.68, -1.08),
                    (0.59, -1.30),
                    (0.48, -1.40),
                ],
                "1": [(0.15, -1.16), (0.35, -1.28), (0.49, -1.40), (0.49, -0.07)],
                "2": [
                    (0.12, -1.19),
                    (0.19, -1.33),
                    (0.33, -1.40),
                    (0.49, -1.39),
                    (0.62, -1.31),
                    (0.67, -1.18),
                    (0.65, -1.03),
                    (0.56, -0.84),
                    (0.43, -0.66),
                    (0.26, -0.42),
                    (0.09, -0.08),
                    (0.71, -0.08),
                ],
                "3": [
                    (0.10, -1.29),
                    (0.23, -1.39),
                    (0.43, -1.42),
                    (0.61, -1.36),
                    (0.68, -1.25),
                    (0.66, -1.12),
                    (0.57, -1.00),
                    (0.40, -0.85),
                    (0.54, -0.82),
                    (0.65, -0.72),
                    (0.70, -0.59),
                    (0.68, -0.41),
                    (0.60, -0.24),
                    (0.47, -0.11),
                    (0.28, -0.05),
                    (0.10, -0.09),
                ],
                "4": [(0.52, -1.40), (0.09, -0.48), (0.74, -0.48)],
                "5": [
                    (0.70, -1.39),
                    (0.23, -1.39),
                    (0.18, -0.84),
                    (0.30, -0.88),
                    (0.45, -0.89),
                    (0.58, -0.84),
                    (0.66, -0.74),
                    (0.69, -0.60),
                    (0.66, -0.44),
                    (0.58, -0.27),
                    (0.46, -0.14),
                    (0.30, -0.07),
                    (0.15, -0.08),
                    (0.08, -0.13),
                ],
                "6": [
                    (0.60, -1.39),
                    (0.43, -1.34),
                    (0.29, -1.19),
                    (0.18, -0.98),
                    (0.11, -0.73),
                    (0.09, -0.46),
                    (0.14, -0.24),
                    (0.26, -0.10),
                    (0.43, -0.07),
                    (0.58, -0.13),
                    (0.67, -0.27),
                    (0.70, -0.44),
                    (0.66, -0.61),
                    (0.56, -0.72),
                    (0.42, -0.76),
                    (0.27, -0.72),
                    (0.14, -0.61),
                    (0.09, -0.46),
                ],
                "7": [(0.10, -1.39), (0.72, -1.39), (0.27, -0.07)],
                "8": [
                    (0.40, -0.75),
                    (0.23, -0.86),
                    (0.15, -1.00),
                    (0.16, -1.18),
                    (0.24, -1.33),
                    (0.39, -1.40),
                    (0.55, -1.36),
                    (0.65, -1.22),
                    (0.66, -1.06),
                    (0.58, -0.90),
                    (0.40, -0.75),
                    (0.23, -0.61),
                    (0.12, -0.45),
                    (0.12, -0.29),
                    (0.21, -0.14),
                    (0.38, -0.07),
                    (0.56, -0.12),
                    (0.67, -0.26),
                    (0.68, -0.43),
                    (0.60, -0.59),
                    (0.40, -0.75),
                ],
                "9": [
                    (0.68, -0.89),
                    (0.57, -0.76),
                    (0.42, -0.70),
                    (0.26, -0.72),
                    (0.15, -0.83),
                    (0.10, -1.00),
                    (0.13, -1.18),
                    (0.23, -1.33),
                    (0.38, -1.40),
                    (0.53, -1.36),
                    (0.64, -1.23),
                    (0.68, -1.03),
                    (0.68, -0.78),
                    (0.64, -0.53),
                    (0.55, -0.31),
                    (0.42, -0.15),
                    (0.24, -0.07),
                ],
            }.items():
                pack.glyphs[ch] = [
                    PackAllograph(
                        id=f"propis_digit_{ch}",
                        advance=0.82,
                        ligature_allowed=False,
                        entry=points[0],
                        exit=points[-1],
                        strokes=[points, [(0.52, -1.03), (0.52, -0.08)]] if ch == "4" else [points],
                    )
                ]
        if pid in {"scan_student", "propis"}:
            from backend.app.services.handwriting.stroke_cleanup import remove_micro_fragments

            print(f"  cleaned {remove_micro_fragments(pack)} tiny fragments from {pid}")
        cov, miss = pack.coverage_of(REQUIRED_KRN_CHARS)
        pack.info.coverage = cov
        pack.info.missing_required = miss
        path = save_pack_npz(pack, out_dir / f"{pid}.npz")
        size_kb = path.stat().st_size // 1024
        print(f"  -> {pid:16s} {size_kb:4d} KB  filled={added}  krn={cov}/{len(REQUIRED_KRN_CHARS)}")
        by_id[pid] = {
            **pack.info.model_dump(mode="json"),
            "allographs": sum(len(v) for v in pack.glyphs.values()),
            "size_bytes": path.stat().st_size,
        }
    manifest = sorted(by_id.values(), key=lambda m: m["pack_id"])
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    elapsed = time.perf_counter() - t_all
    print(f"Baked {len(packs)} (manifest {len(manifest)}) in {elapsed:.1f}s -> {out_dir}")
    return [p.info for p in packs.values()]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--only", nargs="*", default=None)
    args = ap.parse_args()
    bake_all(only=set(args.only) if args.only else None)
