"""InkFlow Studio Preview — minimal offline desktop entry point."""

from __future__ import annotations

import argparse
import json
import logging
import multiprocessing
import os
import sys
import urllib.request
from pathlib import Path
from typing import IO

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.core.server import EmbeddedServer
from backend.preview_app import create_preview_app

logger = logging.getLogger("inkflow.preview")
_devnull_handles: list[IO[str]] = []


def ensure_stdio() -> None:
    """Redirect missing stdout/stderr when PyInstaller runs with console=False."""
    if sys.stdout is None:
        handle = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        _devnull_handles.append(handle)
        sys.stdout = handle
    if sys.stderr is None:
        handle = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        _devnull_handles.append(handle)
        sys.stderr = handle


def run_smoke(port: int) -> None:
    base = f"http://127.0.0.1:{port}"
    with urllib.request.urlopen(f"{base}/api/preview/status", timeout=10) as resp:
        status_data = json.loads(resp.read().decode("utf-8"))
        assert "available" in status_data, f"Unexpected status payload: {status_data}"

    req = urllib.request.Request(
        f"{base}/api/preview/render",
        data=json.dumps({"text": "Привет, мир!"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        render_data = json.loads(resp.read().decode("utf-8"))
        assert "strokes_mm" in render_data, f"Unexpected render payload: {render_data}"


def main(argv: list[str] | None = None) -> int:
    ensure_stdio()
    parser = argparse.ArgumentParser(description="InkFlow — Предпросмотр")
    parser.add_argument("--server", action="store_true", help="Run headless HTTP server")
    parser.add_argument("--smoke", action="store_true", help="Run offline smoke check and exit")
    parser.add_argument("--port", type=int, default=0, help="Port to bind (0 = random free port)")
    args = parser.parse_args(argv)

    app = create_preview_app()
    server = EmbeddedServer(app, host="127.0.0.1", port=args.port)
    server.start()

    try:
        if args.smoke:
            run_smoke(server.port)
            return 0

        if args.server:
            print(f"InkFlow Preview listening on http://127.0.0.1:{server.port}")
            server.wait()
            return 0

        import webview

        webview.create_window(
            "InkFlow — Предпросмотр",
            f"http://127.0.0.1:{server.port}/",
            width=960,
            height=720,
            min_size=(680, 520),
        )
        webview.start()
        return 0
    finally:
        server.stop()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
