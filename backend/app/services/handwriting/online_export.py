"""Online handwriting trajectory exporter (``[dx, dy, pen_up]`` in millimetres).

Converts InkFlow pen-stroke polylines (from v2 StrokePack synthesis or a Stage 4 pipeline
page) into standard online-handwriting ML sequences for HTR / kinematic models
(IAM-OnDB / DeepWriting style), with exact inverse decoding back to polylines.

Coordinate & event contract
---------------------------
- Units: millimetres on the physical sheet, ``+X`` right, ``+Y`` **down** (plotter frame).
- ``start_mm = [x0, y0]``: absolute sheet position of the first point of the first stroke.
- Each row ``[dx, dy, pen_up]`` advances the pen by ``(dx, dy)`` from the previous position:
  - ``pen_up = 0``: pen is **down** — ink is laid along the segment;
  - ``pen_up = 1``: pen is **up** — air travel to the first point of the next stroke
    (closes the current stroke and starts a new one at the arrived position).

CLI
---
    python -m backend.app.services.handwriting.online_export --out dataset.npz --profiles 12
    python -m backend.app.services.handwriting.online_export --text-file lines.txt --format both
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from backend.app.services.baseline_gravity.models import DocumentPagePipeline
    from backend.app.services.handwriting.models import (
        HandwritingProfile,
        RenderTextResponse,
    )

ONLINE_FORMAT_VERSION = 1


class OnlineSample(BaseModel):
    """One continuous writing line/record with ground-truth text and ``[dx, dy, pen_up]`` steps."""

    model_config = ConfigDict(extra="forbid")

    sample_id: str
    text: str
    profile_id: str = ""
    base_pack_id: str = ""
    x_height_mm: float = 2.05
    pen_width_mm: float = 0.27
    page_index: int = 0
    block_id: str = ""
    line_index: int = 0
    start_mm: tuple[float, float]
    offsets: list[tuple[float, float, int]] = Field(min_length=1)
    pen_down_mm: float = 0.0
    pen_up_mm: float = 0.0


def strokes_to_offsets(
    strokes_mm: list[list[tuple[float, float]]],
) -> tuple[np.ndarray, np.ndarray]:
    """Encode polylines into ``(start_mm[2], offsets[N, 3])`` (float32).

    Single-point strokes are emitted as a zero-length pen-down dab ``[0, 0, 0]``.
    """
    clean = [st for st in strokes_mm if len(st) >= 1]
    if not clean:
        raise ValueError("Нет штрихов для онлайн-экспорта")
    start = np.array([float(clean[0][0][0]), float(clean[0][0][1])], dtype=np.float64)
    cur = start.copy()
    rows: list[tuple[float, float, int]] = []
    for si, st in enumerate(clean):
        x0, y0 = float(st[0][0]), float(st[0][1])
        if si > 0:
            rows.append((round(x0 - cur[0], 4), round(y0 - cur[1], 4), 1))
            cur = np.array([x0, y0], dtype=np.float64)
        if len(st) == 1:
            rows.append((0.0, 0.0, 0))
            continue
        for x, y in st[1:]:
            nx, ny = float(x), float(y)
            rows.append((round(nx - cur[0], 4), round(ny - cur[1], 4), 0))
            cur = np.array([nx, ny], dtype=np.float64)
    return start.astype(np.float32), np.asarray(rows, dtype=np.float32)


def offsets_to_strokes(
    start_mm: np.ndarray | tuple[float, float] | list[float],
    offsets: np.ndarray | list[tuple[float, float, int]],
) -> list[list[tuple[float, float]]]:
    """Decode ``start_mm`` + ``[dx, dy, pen_up]`` back into pen-down polylines (mm)."""
    arr = np.asarray(offsets, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] != 3 or arr.shape[0] == 0:
        raise ValueError("offsets должен иметь форму (N, 3) и N >= 1")
    pos = np.asarray(start_mm, dtype=np.float64).reshape(2).copy()
    strokes: list[list[tuple[float, float]]] = [[(round(float(pos[0]), 4), round(float(pos[1]), 4))]]
    for dx, dy, up in arr:
        pos = pos + np.array([dx, dy], dtype=np.float64)
        pt = (round(float(pos[0]), 4), round(float(pos[1]), 4))
        if round(up) >= 1:
            if len(strokes[-1]) == 1 and len(strokes) > 0 and strokes[-1][0] == pt:
                continue
            strokes.append([pt])
        else:
            if len(strokes[-1]) == 1 and strokes[-1][0] == pt:
                # zero-length dab stays single point
                continue
            strokes[-1].append(pt)
    return [st for st in strokes if st]


def _lengths(offsets: np.ndarray) -> tuple[float, float]:
    down = offsets[:, 2] < 0.5
    seg = np.hypot(offsets[:, 0], offsets[:, 1])
    return round(float(seg[down].sum()), 3), round(float(seg[~down].sum()), 3)


def sample_from_strokes(
    sample_id: str,
    text: str,
    strokes_mm: list[list[tuple[float, float]]],
    *,
    profile: HandwritingProfile | None = None,
    x_height_mm: float | None = None,
    page_index: int = 0,
    block_id: str = "",
    line_index: int = 0,
) -> OnlineSample:
    start, offsets = strokes_to_offsets(strokes_mm)
    down_mm, up_mm = _lengths(offsets)
    xh = x_height_mm if x_height_mm is not None else (profile.style.x_height_mm if profile else 2.05)
    return OnlineSample(
        sample_id=sample_id,
        text=text,
        profile_id=profile.id if profile else "",
        base_pack_id=(profile.base_pack_id if profile else "") or "",
        x_height_mm=round(float(xh), 4),
        pen_width_mm=profile.pen_width_mm if profile else 0.27,
        page_index=page_index,
        block_id=block_id,
        line_index=line_index,
        start_mm=(round(float(start[0]), 4), round(float(start[1]), 4)),
        offsets=[(float(dx), float(dy), int(up)) for dx, dy, up in offsets],
        pen_down_mm=down_mm,
        pen_up_mm=up_mm,
    )


def samples_from_render(
    res: RenderTextResponse,
    text: str,
    *,
    profile: HandwritingProfile | None = None,
    sample_prefix: str | None = None,
) -> list[OnlineSample]:
    """Split a ``RenderTextResponse`` into one ``OnlineSample`` per visual line."""
    prefix = sample_prefix or f"{res.profile_id}:{res.metrics.elapsed_ms:.3f}"
    out: list[OnlineSample] = []
    for ln in res.lines:
        strokes = [res.strokes_mm[i] for i in ln.stroke_indices if 0 <= i < len(res.strokes_mm)]
        if not strokes:
            continue
        out.append(
            sample_from_strokes(
                f"{prefix}:line-{ln.line_index}",
                ln.text or text,
                strokes,
                profile=profile,
                page_index=0,
                line_index=ln.line_index,
            )
        )
    return out


def samples_from_pipeline_page(page: DocumentPagePipeline) -> list[OnlineSample]:
    """Export every rendered handwriting block of a Stage 4 pipeline page."""
    out: list[OnlineSample] = []
    for blk in page.blocks:
        if not blk.strokes_mm:
            continue
        txt = (blk.text or blk.rendered_text or "").strip()
        if not txt:
            continue
        out.append(
            sample_from_strokes(
                f"{blk.id}:p{page.page_index}",
                txt,
                blk.strokes_mm,
                x_height_mm=blk.computed_x_height_mm or 2.05,
                page_index=page.page_index,
                block_id=blk.id,
            )
        )
    return out


def write_online_jsonl(samples: list[OnlineSample], path: str | Path) -> Path:
    dst = Path(path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("w", encoding="utf-8") as fh:
        for smp in samples:
            payload: dict[str, Any] = {
                "format": "inkflow-online-dxdy-penup",
                "version": ONLINE_FORMAT_VERSION,
                "units": "mm",
                "y_down": True,
                **smp.model_dump(),
            }
            fh.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    return dst


def read_online_jsonl(path: str | Path) -> list[OnlineSample]:
    samples: list[OnlineSample] = []
    with Path(path).open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            raw = json.loads(line)
            raw.pop("format", None)
            raw.pop("version", None)
            raw.pop("units", None)
            raw.pop("y_down", None)
            samples.append(OnlineSample.model_validate(raw))
    return samples


def write_online_npz(samples: list[OnlineSample], path: str | Path) -> Path:
    """Ragged-safe compressed NPZ: flat ``offsets`` + ``sample_ptr`` boundaries (shape R+1)."""
    dst = Path(path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    ptr = [0]
    chunks: list[np.ndarray] = []
    starts: list[tuple[float, float]] = []
    for smp in samples:
        arr = np.asarray(smp.offsets, dtype=np.float32)
        chunks.append(arr)
        ptr.append(ptr[-1] + int(arr.shape[0]))
        starts.append(smp.start_mm)
    offsets = np.concatenate(chunks, axis=0) if chunks else np.zeros((0, 3), dtype=np.float32)
    np.savez_compressed(
        dst,
        format_version=np.array([ONLINE_FORMAT_VERSION], dtype=np.int32),
        offsets=offsets,
        sample_ptr=np.asarray(ptr, dtype=np.int64),
        start_mm=np.asarray(starts, dtype=np.float32).reshape(-1, 2),
        sample_ids=np.asarray([s.sample_id for s in samples]),
        texts=np.asarray([s.text for s in samples]),
        profile_ids=np.asarray([s.profile_id for s in samples]),
        base_pack_ids=np.asarray([s.base_pack_id for s in samples]),
        x_height_mm=np.asarray([s.x_height_mm for s in samples], dtype=np.float32),
        pen_down_mm=np.asarray([s.pen_down_mm for s in samples], dtype=np.float32),
        pen_up_mm=np.asarray([s.pen_up_mm for s in samples], dtype=np.float32),
    )
    return dst


def read_online_npz(path: str | Path) -> list[OnlineSample]:
    with np.load(Path(path), allow_pickle=False) as z:
        ptr = z["sample_ptr"]
        offsets = z["offsets"]
        out: list[OnlineSample] = []
        for i in range(len(ptr) - 1):
            chunk = offsets[ptr[i] : ptr[i + 1]]
            out.append(
                OnlineSample(
                    sample_id=str(z["sample_ids"][i]),
                    text=str(z["texts"][i]),
                    profile_id=str(z["profile_ids"][i]),
                    base_pack_id=str(z["base_pack_ids"][i]),
                    x_height_mm=float(z["x_height_mm"][i]),
                    start_mm=(float(z["start_mm"][i][0]), float(z["start_mm"][i][1])),
                    offsets=[(float(dx), float(dy), int(up)) for dx, dy, up in chunk],
                    pen_down_mm=float(z["pen_down_mm"][i]),
                    pen_up_mm=float(z["pen_up_mm"][i]),
                )
            )
    return out


DEFAULT_CORPUS = [
    "Косилка предназначена для скашивания высокоурожайных и полеглых трав.",
    "МТЗ-80/82, Т-40, ВОМ 540 об/мин, масса 2,1 кг, до 7°.",
    "Огурчикова Анна Ивановна, гр. 21-А, проверил Ёжкин С.П.",
    "ам-ал-им-оя-шл нн мм сс 111 222 ёж яг фц щь ъЫэЮ",
]


def synthesize_corpus(
    texts: list[str],
    *,
    profiles_count: int = 12,
    seed: int = 20261205,
) -> list[OnlineSample]:
    """Generate unique v2 profiles across built-in packs and synthesize each corpus line."""
    import tempfile

    from backend.app.services.handwriting.models import (
        GenerateProfileRequest,
        ProfilePatchRequest,
        RenderTextRequest,
    )
    from backend.app.services.handwriting.pack_store import get_pack_store
    from backend.app.services.handwriting.registry import ProfileRegistry
    from backend.app.services.handwriting.synthesizer import get_synthesizer

    rng = np.random.default_rng(seed)
    packs = [p.pack_id for p in get_pack_store().list_packs()]
    samples: list[OnlineSample] = []
    with tempfile.TemporaryDirectory(prefix="inkflow-online-") as tmp:
        reg = ProfileRegistry(Path(tmp) / "profiles.db")
        synth = get_synthesizer()
        for idx in range(profiles_count):
            gen = reg.generate(GenerateProfileRequest(seed=int(rng.integers(1, 2**31)), candidates=48))
            prof = gen.profile
            if packs and idx < len(packs):
                updated = reg.patch(
                    prof.id,
                    ProfilePatchRequest(base_pack_id=packs[idx], donor_pack_ids=[]),
                )
                if updated is not None:
                    prof = updated
            committed = reg.commit(prof.id) or prof
            for ti, line in enumerate(texts):
                res = synth.render(
                    committed,
                    RenderTextRequest(
                        profile_id=committed.id,
                        text=line,
                        x_mm=25.0,
                        baseline_y_mm=66.2,
                        max_width_mm=150.0,
                        line_pitch_mm=5.69,
                        max_lines=4,
                        pen_preset=committed.pen_preset,
                        ink_color=committed.ink_color,
                    ),
                    seed_salt=ti * 31 + idx,
                )
                samples.extend(
                    samples_from_render(res, line, profile=committed, sample_prefix=f"gen{idx:02d}-t{ti:02d}")
                )
    return samples


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export [dx, dy, pen_up] online handwriting dataset")
    parser.add_argument("--out", type=Path, default=Path("local-data/online_dataset.npz"))
    parser.add_argument("--format", choices=["npz", "jsonl", "both"], default=None)
    parser.add_argument("--text-file", type=Path, default=None)
    parser.add_argument("--profiles", type=int, default=12)
    parser.add_argument("--seed", type=int, default=20261205)
    args = parser.parse_args(argv)

    texts = DEFAULT_CORPUS
    if args.text_file:
        texts = [ln.strip() for ln in args.text_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
    samples = synthesize_corpus(texts, profiles_count=max(1, args.profiles), seed=args.seed)
    fmt = args.format or (
        "both" if args.out.suffix.lower() not in {".npz", ".jsonl"} else args.out.suffix[1:]
    )
    written: list[Path] = []
    if fmt in {"npz", "both"}:
        npz_path = args.out if args.out.suffix == ".npz" else args.out.with_suffix(".npz")
        written.append(write_online_npz(samples, npz_path))
    if fmt in {"jsonl", "both"}:
        jl_path = args.out if args.out.suffix == ".jsonl" else args.out.with_suffix(".jsonl")
        written.append(write_online_jsonl(samples, jl_path))
    total_steps = sum(len(s.offsets) for s in samples)
    total_down = sum(s.pen_down_mm for s in samples)
    print(
        f"Exported {len(samples)} lines · {total_steps} steps · pen-down {total_down / 1000:.2f} m → "
        + ", ".join(str(p) for p in written)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
