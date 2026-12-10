"""InkFlow Studio desktop entry point.

Starts FastAPI/Uvicorn on a random free ``127.0.0.1`` port and opens a native
``pywebview`` window (Edge WebView2 on Windows 10/11). Also supports ``--server``
for headless development, CI smoke tests and browser previews.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import multiprocessing
import os
import sys
import traceback
import urllib.request
from pathlib import Path
from typing import IO

# Allow both `python -m backend.main` and frozen PyInstaller execution.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.core.config import APP_NAME, get_frontend_dist, get_settings
from backend.app.core.server import EmbeddedServer
from backend.app.core.settings_store import get_settings_store
from backend.app.main import create_app

logger = logging.getLogger("inkflow")
_devnull_handles: list[IO[str]] = []


def ensure_stdio() -> None:
    """PyInstaller ``console=False`` sets stdout/stderr to ``None`` on Windows.

    Redirect missing streams to ``os.devnull`` so ``print()`` and ``logging``
    never raise ``AttributeError`` (which would pop a modal bootloader dialog).
    """
    if sys.stdout is None:
        handle = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        _devnull_handles.append(handle)
        sys.stdout = handle
    if sys.stderr is None:
        handle = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        _devnull_handles.append(handle)
        sys.stderr = handle


ensure_stdio()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument(
        "--server", action="store_true", help="Запустить только локальный сервер без окна pywebview"
    )
    parser.add_argument("--host", default=None, help="Хост сервера (по умолчанию 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Порт сервера (0 — случайный свободный)")
    parser.add_argument(
        "--smoke", action="store_true", help="Проверить старт сервера и /api/health, затем выйти"
    )
    parser.add_argument("--smoke-out", default=None, help="Путь для JSON-отчёта smoke-проверки")
    return parser.parse_args(argv)


def run_server_blocking(app, host: str, port: int) -> int:
    import uvicorn

    actual_port = port
    if actual_port == 0:
        from backend.app.core.server import find_free_port

        actual_port = find_free_port(host)
    print(f"InkFlow Studio backend: http://{host}:{actual_port}", flush=True)
    uvicorn.run(app, host=host, port=actual_port, log_level="info", access_log=False)
    return 0


def run_desktop(server: EmbeddedServer) -> int:
    try:
        import webview
    except (ImportError, OSError, RuntimeError) as exc:  # pragma: no cover - depends on host GUI libraries
        logger.error("Не удалось загрузить pywebview: %s", exc)
        print(
            "Ошибка запуска окна pywebview. Убедитесь, что на Windows установлен Edge WebView2 Runtime.\n"
            f"Сервер доступен по адресу: {server.url}",
            file=sys.stderr,
        )
        return 1

    prefs = get_settings_store().get()
    dev_url = os.environ.get("INKFLOW_DEV_URL")
    target_url = dev_url or server.url

    webview.create_window(
        title=APP_NAME,
        url=target_url,
        width=1440,
        height=900,
        min_size=(1080, 700),
        text_select=True,
        background_color="#F5F5F7" if prefs.theme != "dark" else "#161618",
    )
    try:
        webview.start(debug=get_settings().debug, private_mode=False)
    finally:
        server.stop()
    return 0


def _write_smoke_report(smoke_out: str | None, report: dict[str, object]) -> None:
    if not smoke_out:
        return
    with contextlib.suppress(OSError):
        out_path = Path(smoke_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def run_smoke(host: str, port: int, smoke_out: str | None) -> int:
    """Self-contained smoke check; never lets exceptions reach the GUI bootloader."""
    server: EmbeddedServer | None = None
    exit_code = 0
    report: dict[str, object] = {}
    try:
        import fitz
        import numpy as np

        from backend.app.services.pdf_trace.content import extract_content_paths
        from backend.app.services.pdf_trace.raster import trace_centerlines

        mask = np.zeros((12, 12), dtype=bool)
        mask[5, 2:10] = True
        with fitz.open() as smoke_pdf:
            smoke_page = smoke_pdf.new_page(width=72, height=72)
            shape = smoke_page.new_shape()
            shape.draw_line((10, 10), (20, 20))
            shape.finish(color=(0.1, 0.2, 0.6), closePath=False)
            shape.commit()
            report["pdf_trace_ok"] = len(extract_content_paths(smoke_page)) == 1 and bool(
                trace_centerlines(mask)
            )
        if not report["pdf_trace_ok"]:
            raise RuntimeError("Проверка трассировки PDF не прошла")
        app = create_app(get_frontend_dist())
        server = EmbeddedServer(app, host=host, port=port, log_level="error")
        url = server.start(timeout=15.0)
        report["url"] = url
        with urllib.request.urlopen(f"{url}/api/health", timeout=5) as resp:
            health = json.loads(resp.read().decode("utf-8"))
            report["health"] = health
        with urllib.request.urlopen(f"{url}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            report["frontend_ok"] = resp.status == 200 and "InkFlow Studio" in html
        if not report["frontend_ok"] or health.get("status") != "ok":
            exit_code = 2
    except Exception as exc:  # noqa: BLE001 - top-level guard for frozen windowed binary
        report["error"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()
        exit_code = 1
    finally:
        if server is not None:
            with contextlib.suppress(Exception):
                server.stop(timeout=5.0)
        report["status"] = "ok" if exit_code == 0 else "fail"
        _write_smoke_report(smoke_out, report)

    verdict = "OK" if exit_code == 0 else "FAIL"
    print(f"SMOKE {verdict} ({exit_code}): {json.dumps(report, ensure_ascii=False)}")
    return exit_code


def _write_crash_log(exc: BaseException) -> None:
    with contextlib.suppress(Exception):
        log_path = get_settings().data_dir / "logs" / "crash.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        details = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        log_path.write_text(details, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    multiprocessing.freeze_support()
    ensure_stdio()
    args = parse_args(argv)

    if args.smoke:
        return run_smoke(args.host or "127.0.0.1", args.port or 0, args.smoke_out)

    logging.basicConfig(level=logging.DEBUG if get_settings().debug else logging.INFO)
    app = create_app(get_frontend_dist())

    if args.server:
        host = args.host or get_settings().host
        port = args.port if args.port is not None else get_settings().port
        return run_server_blocking(app, host, port)

    server = EmbeddedServer(app, host=args.host or "127.0.0.1", port=args.port or 0, log_level="warning")
    server.start()
    return run_desktop(server)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as fatal:  # noqa: BLE001 - persist crash log instead of modal bootloader dialog
        _write_crash_log(fatal)
        raise SystemExit(1) from None
