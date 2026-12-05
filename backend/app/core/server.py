"""Embedded Uvicorn runner used by the pywebview desktop shell and headless mode."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import socket
import sys
import threading
import time
from collections.abc import Iterable

import uvicorn
from fastapi import FastAPI

logger = logging.getLogger(__name__)


def find_free_port(host: str = "127.0.0.1") -> int:
    """Bind to port 0 and return an available TCP port on ``host``."""
    with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


class _ThreadSafeServer(uvicorn.Server):
    """Uvicorn server that does not install signal handlers outside the main thread."""

    def install_signal_handlers(self) -> None:
        if threading.current_thread() is threading.main_thread():
            super().install_signal_handlers()


class EmbeddedServer:
    """Runs FastAPI in a background daemon thread for the desktop window."""

    def __init__(
        self,
        app: FastAPI,
        host: str = "127.0.0.1",
        port: int = 0,
        log_level: str = "warning",
    ) -> None:
        if sys.platform == "win32":
            # Selector loop is reliable inside background threads on Windows + WebView2.
            with contextlib.suppress(Exception):
                asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        self.host = host
        self.port = port or find_free_port(host)
        config = uvicorn.Config(
            app,
            host=self.host,
            port=self.port,
            log_level=log_level,
            access_log=False,
            lifespan="on",
        )
        self._server = _ThreadSafeServer(config=config)
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        display_host = "127.0.0.1" if self.host in ("0.0.0.0", "::") else self.host
        return f"http://{display_host}:{self.port}"

    def start(self, timeout: float = 15.0) -> str:
        if self._thread and self._thread.is_alive():
            return self.url
        self._thread = threading.Thread(
            target=self._server.run,
            name="inkflow-uvicorn",
            daemon=True,
        )
        self._thread.start()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._server.started:
                logger.info("InkFlow backend listening at %s", self.url)
                return self.url
            if not self._thread.is_alive():
                raise RuntimeError("Uvicorn thread exited before startup completed")
            time.sleep(0.02)
        raise TimeoutError(f"Backend did not start within {timeout:.0f}s")

    def stop(self, timeout: float = 5.0) -> None:
        if not self._thread:
            return
        self._server.should_exit = True
        if self._thread.is_alive():
            self._thread.join(timeout=timeout)


def create_application_server(
    app: FastAPI,
    host: str = "127.0.0.1",
    port: int = 0,
    log_level: str = "warning",
) -> EmbeddedServer:
    return EmbeddedServer(app=app, host=host, port=port, log_level=log_level)


def iter_supported_drivers() -> Iterable[str]:
    return (
        "virtual_simulator",
        "grbl_serial",
        "bluetooth_serial",
        "custom_protocol",
    )
