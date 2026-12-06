"""Fast binary storage & cache for ``StrokePack`` (no pickle, ms-level load).

Built-in packs live in ``backend/data/strokepacks/{pack_id}.npz`` (bundled into ``_MEIPASS``).
User-imported packs are cached in ``{data_dir}/strokepacks/{pack_id}.npz``
(``%LOCALAPPDATA%\\InkFlow Studio\\strokepacks`` on Windows).
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from pathlib import Path
from typing import Any

import numpy as np

from backend.app.core.config import get_bundle_dir, get_settings
from backend.app.services.handwriting.models import AnchorType
from backend.app.services.handwriting.pack_models import PackAllograph, PackInfo, StrokePack

_SAFE_ID_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_ANCHOR_TYPES = list(AnchorType)


def safe_pack_id(raw: str) -> str:
    cleaned = _SAFE_ID_RE.sub("_", raw.strip()).strip("_").lower()
    return cleaned[:64] or "custom_pack"


def bundled_packs_dir() -> Path:
    return get_bundle_dir() / "backend" / "data" / "strokepacks"


def user_packs_dir() -> Path:
    d = Path(get_settings().data_dir) / "strokepacks"
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_pack_npz(pack: StrokePack, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pts_chunks: list[np.ndarray] = []
    meta_records: list[dict[str, Any]] = []
    offset = 0
    for ch, allos in pack.glyphs.items():
        for allo in allos:
            groups = (("body", allo.strokes), ("post", allo.post))
            closed_set = set(allo.closed_loops)
            rec: dict[str, Any] = {
                "ch": ch,
                "id": allo.id,
                "adv": round(float(allo.advance), 4),
                "nh": round(float(allo.natural_h), 4),
                "entry": allo.entry,
                "exit": allo.exit,
                "etan": allo.entry_tangent,
                "xtan": allo.exit_tangent,
                "lig": allo.ligature_allowed,
                "et": int(_ANCHOR_TYPES.index(allo.entry_type)),
                "xt": int(_ANCHOR_TYPES.index(allo.exit_type)),
                "closed_loops": sorted(closed_set),
                "strokes": [],
            }
            for kind, polys in groups[:2]:
                for pi, p in enumerate(polys):
                    arr = np.asarray(p, dtype=np.float32).reshape(-1, 2)
                    n = len(arr)
                    pts_chunks.append(arr)
                    closed = kind == "body" and pi in closed_set
                    rec["strokes"].append((kind, pi, offset, n, closed))
                    offset += n
            meta_records.append(rec)
    pts = np.concatenate(pts_chunks, axis=0) if pts_chunks else np.zeros((0, 2), dtype=np.float32)
    header = {"info": pack.info.model_dump(mode="json"), "records": meta_records}
    tmp = path.with_suffix(".tmp.npz")
    np.savez_compressed(
        tmp,
        header_json=np.asarray(json.dumps(header, ensure_ascii=False, separators=(",", ":"))),
        points=pts,
    )
    tmp.replace(path)
    return path


def load_pack_info_npz(path: Path) -> PackInfo:
    """Read only ``header_json`` from the zip archive (points array is never decompressed)."""
    with np.load(path, allow_pickle=False) as z:
        header = json.loads(str(z["header_json"]))
    return PackInfo.model_validate(header["info"])


def load_pack_npz(path: Path) -> StrokePack:
    with np.load(path, allow_pickle=False) as z:
        header = json.loads(str(z["header_json"]))
        pts = z["points"]
    info = PackInfo.model_validate(header["info"])
    glyphs: dict[str, list[PackAllograph]] = {}
    for rec in header["records"]:
        body: list[np.ndarray] = []
        post: list[np.ndarray] = []
        for kind, _pi, off, n, _closed in rec["strokes"]:
            poly = pts[off : off + n].astype(np.float64)
            (body if kind == "body" else post).append(poly)
        allo = PackAllograph(
            id=rec["id"],
            strokes=[[(float(x), float(y)) for x, y in poly] for poly in body],
            post=[[(float(x), float(y)) for x, y in poly] for poly in post],
            closed_loops=[int(c) for c in rec["closed_loops"]],
            advance=float(rec["adv"]),
            natural_h=float(rec["nh"]),
            entry=tuple(rec["entry"]),
            exit=tuple(rec["exit"]),
            entry_tangent=tuple(rec["etan"]),
            exit_tangent=tuple(rec["xtan"]),
            ligature_allowed=bool(rec["lig"]),
            entry_type=_ANCHOR_TYPES[int(rec["et"])],
            exit_type=_ANCHOR_TYPES[int(rec["xt"])],
        )
        glyphs.setdefault(rec["ch"], []).append(allo)
    return StrokePack(info=info, glyphs=glyphs)


class PackStore:
    """Thread-safe lazy loader for bundled + user stroke packs."""

    def __init__(self, bundled_dir: Path | None = None, user_dir: Path | None = None) -> None:
        self._bundled = bundled_dir
        self._user = user_dir
        self._cache: dict[str, StrokePack] = {}
        self._info_cache: list[PackInfo] | None = None
        self._lock = threading.Lock()

    @property
    def bundled(self) -> Path:
        return self._bundled if self._bundled is not None else bundled_packs_dir()

    @property
    def user(self) -> Path:
        if self._user is not None:
            self._user.mkdir(parents=True, exist_ok=True)
            return self._user
        return user_packs_dir()

    def path_for(self, pack_id: str) -> Path | None:
        pid = safe_pack_id(pack_id)
        for base in (self.user, self.bundled):
            p = base / f"{pid}.npz"
            if p.is_file():
                return p
        return None

    def list_packs(self) -> list[PackInfo]:
        with self._lock:
            if self._info_cache is not None:
                return list(self._info_cache)
        seen: dict[str, PackInfo] = {}
        for base in (self.bundled, self.user):
            if not base.is_dir():
                continue
            for p in sorted(base.glob("*.npz")):
                pid = p.stem
                if pid in seen:
                    continue
                try:
                    with self._lock:
                        cached = self._cache.get(pid)
                    seen[pid] = cached.info if cached is not None else load_pack_info_npz(p)
                except (OSError, ValueError, KeyError, TypeError):
                    continue
        result = sorted(seen.values(), key=lambda i: (not i.builtin, i.name_ru))
        with self._lock:
            self._info_cache = result
        return list(result)

    def get(self, pack_id: str) -> StrokePack:
        pid = safe_pack_id(pack_id)
        with self._lock:
            if pid in self._cache:
                return self._cache[pid]
        p = self.path_for(pid)
        if p is None:
            raise FileNotFoundError(f"StrokePack не найден: {pack_id}")
        pack = load_pack_npz(p)
        with self._lock:
            if len(self._cache) >= 48:
                # evict oldest non-builtin first
                for k, v in list(self._cache.items()):
                    if not v.info.builtin:
                        del self._cache[k]
                        break
                if len(self._cache) >= 48:
                    self._cache.pop(next(iter(self._cache)))
            self._cache[pid] = pack
        return pack

    def put_user_pack(self, pack: StrokePack, *, source_bytes: bytes | None = None) -> StrokePack:
        pack.info.builtin = False
        if not pack.info.pack_id.startswith("user_"):
            stem = safe_pack_id(pack.info.pack_id)
            fingerprint = (
                source_bytes
                if source_bytes is not None
                else (
                    f"{pack.info.name_ru}|{pack.info.source_format}|"
                    f"{pack.info.mean_advance:.4f}|{len(pack.glyphs)}"
                ).encode()
            )
            digest = hashlib.sha256(fingerprint).hexdigest()[:8]
            pack.info.pack_id = f"user_{stem}_{digest}"
        save_pack_npz(pack, self.user / f"{pack.info.pack_id}.npz")
        with self._lock:
            self._cache[pack.info.pack_id] = pack
            self._info_cache = None
        return pack

    def delete_user_pack(self, pack_id: str) -> bool:
        p = self.path_for(pack_id)
        if p is None:
            return False
        pack = self.get(pack_id)
        if pack.info.builtin:
            raise ValueError("Встроенную базу нельзя удалить")
        p.unlink(missing_ok=True)
        with self._lock:
            self._cache.pop(safe_pack_id(pack_id), None)
            self._info_cache = None
        return True


_DEFAULT_STORE: PackStore | None = None
_DEFAULT_LOCK = threading.Lock()


def get_pack_store() -> PackStore:
    global _DEFAULT_STORE
    with _DEFAULT_LOCK:
        if _DEFAULT_STORE is None:
            _DEFAULT_STORE = PackStore()
        return _DEFAULT_STORE


def reset_pack_store_for_tests() -> None:
    global _DEFAULT_STORE
    with _DEFAULT_LOCK:
        _DEFAULT_STORE = None
