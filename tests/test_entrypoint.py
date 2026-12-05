from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from backend import main as desktop_main


def test_smoke_entrypoint_succeeds_with_windowed_none_streams(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolated_data_dir: Path,
) -> None:
    """Regression: PyInstaller console=False sets stdout/stderr to None on Windows."""
    repo_dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if (repo_dist / "index.html").is_file():
        monkeypatch.setenv("INKFLOW_FRONTEND_DIST", str(repo_dist))
    else:
        dist = tmp_path / "dist"
        dist.mkdir()
        (dist / "index.html").write_text(
            '<html lang="ru"><title>InkFlow Studio</title><body></body></html>', encoding="utf-8"
        )
        monkeypatch.setenv("INKFLOW_FRONTEND_DIST", str(dist))

    orig_stdout, orig_stderr = sys.stdout, sys.stderr
    smoke_out = tmp_path / "report" / "smoke.json"
    try:
        sys.stdout = None  # type: ignore[assignment]
        sys.stderr = None  # type: ignore[assignment]
        code = desktop_main.main(["--smoke", "--smoke-out", str(smoke_out)])
    finally:
        sys.stdout, sys.stderr = orig_stdout, orig_stderr

    assert code == 0
    report = json.loads(smoke_out.read_text(encoding="utf-8"))
    assert report["status"] == "ok"
    assert report["frontend_ok"] is True
    assert report["health"]["status"] == "ok"


def test_smoke_entrypoint_reports_failure_without_raising(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolated_data_dir: Path,
) -> None:
    def broken_create_app(*_args, **_kwargs):
        raise RuntimeError("simulated frozen startup failure")

    monkeypatch.setattr(desktop_main, "create_app", broken_create_app)
    smoke_out = tmp_path / "smoke-fail.json"
    code = desktop_main.main(["--smoke", "--smoke-out", str(smoke_out)])

    assert code == 1
    report = json.loads(smoke_out.read_text(encoding="utf-8"))
    assert report["status"] == "fail"
    assert "simulated frozen startup failure" in report["error"]
