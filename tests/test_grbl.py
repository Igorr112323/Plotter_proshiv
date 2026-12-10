from __future__ import annotations

import socket
import threading
import time

import pytest
from fastapi.testclient import TestClient

from backend.app.plotter import grbl
from backend.app.plotter.grbl import (
    Bounds,
    GrblDriver,
    GrblError,
    PenConfig,
    parse_settings,
    parse_status,
    validate_job,
)


class FakeSerial:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.buffer = bytearray()
        self.writes: list[bytes] = []
        self.x, self.y = 63.1, 45.2
        self.wco: tuple[float, float, float] | None = None
        self.pins = ""
        self.hard_limits = 0
        self.report_mask = 1
        self.delay = False
        self.held = False
        self.waiting: list[bytes] = []
        self.error_for = ""
        self.closed = False

    def emit(self, data: bytes) -> None:
        self.buffer.extend(data)

    def write(self, data: bytes) -> int:
        with self.lock:
            self.writes.append(data)
            if data == b"?":
                wco = "" if self.wco is None else f"|WCO:{self.wco[0]},{self.wco[1]},0"
                field = "MPos" if self.report_mask & 1 else "WPos"
                x, y = self.x, self.y
                if field == "WPos" and self.wco is not None:
                    x, y = x - self.wco[0], y - self.wco[1]
                state = "Hold:0" if self.held else "Idle"
                self.emit(f"<{state}|{field}:{x:.3f},{y:.3f},0.000|FS:0,0|Pn:{self.pins}{wco}>\n".encode())
            elif data == b"\x18":
                self.waiting.clear()
            elif data in (b"!", b"~"):
                self.held = data == b"!"
                if data == b"~":
                    self.delay = False
                    for reply in self.waiting:
                        self.emit(reply)
                    self.waiting.clear()
            else:
                line = data.decode().strip()
                if line == "$$":
                    self.emit(
                        f"$0=3\n$10={self.report_mask}\n$13=0\n$20=0\n$21={self.hard_limits}\n$22=0\n$100=80.000\n$110=5000\n$111=5000\n$112=8000\n$130=300\n$131=300\n$132=300\nok\n".encode()
                    )
                elif line == "$N":
                    self.emit(b"$N0=\n$N1=\nok\n")
                elif line == "G92 X0 Y0":
                    self.wco = (self.x, self.y, 0)
                    self.emit(b"ok\n")
                elif line == self.error_for:
                    self.emit(b"error:20\n")
                elif self.delay and line.startswith("G1 "):
                    self.waiting.append(b"ok\n")
                else:
                    self.emit(b"ok\n")
            return len(data)

    def read(self, size: int) -> bytes:
        with self.lock:
            result = bytes(self.buffer[:size])
            del self.buffer[:size]
        if not result:
            time.sleep(0.005)
        return result

    def close(self) -> None:
        self.closed = True


@pytest.fixture()
def device(monkeypatch: pytest.MonkeyPatch) -> tuple[GrblDriver, FakeSerial]:
    serial = FakeSerial()
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: serial)
    driver = GrblDriver(timeout=0.3)
    driver.connect("COM9")
    yield driver, serial
    driver.disconnect()


def wait_job(driver: GrblDriver) -> dict:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        snap = driver.snapshot()
        if snap["job"]["state"] in {"completed", "error", "stopped"}:
            return snap
        time.sleep(0.01)
    pytest.fail("job timed out")


def setup_origin(driver: GrblDriver) -> None:
    driver.read_settings()
    driver.zero_here()
    driver.configure(Bounds(), PenConfig(), False)
    driver.install_calibration("G1 Z0 F8000", "G1 Z5 F8000")


def test_status_parser_and_settings() -> None:
    line = "<Idle|MPos:63.100,45.200,0.000|FS:0,0|Pn:XY>"
    parsed = parse_status(line)
    assert parsed["state"] == "Idle" and parsed["mpos"] == (63.1, 45.2, 0)
    assert parsed["wpos"] is None and parsed["pins"] == "XY"
    parsed = parse_status(line, (60, 40, 0))
    assert parsed["wpos"] == pytest.approx((3.1, 5.2, 0))
    assert parse_status("<Run|WPos:3,4,0|MPos:5,9,0|FS:3,0>")["wco"] == (2, 5, 0)
    derived = parse_status("<Idle|WPos:3,4,0|WCO:2,5,1>")
    assert derived["mpos"] == (5, 9, 1) and derived["mpos_derived"]
    assert parse_settings(["$0=3", "$11=0.010", "$100=80.000", "ok"]) == {0: 3, 11: 0.01, 100: 80}
    with pytest.raises(GrblError):
        parse_status("<Idle|MPos:nan,0,0>")


def test_connect_is_silent_zero_and_limits(device: tuple[GrblDriver, FakeSerial]) -> None:
    driver, fake = device
    assert fake.writes == []
    assert driver.status()["status"]["wpos"] is None
    with pytest.raises(GrblError, match="прочитайте"):
        driver.jog(1, 0, 100)
    driver.read_settings()
    with pytest.raises(GrblError, match="Рабочая позиция неизвестна"):
        driver.jog(1, 0, 100)
    setup_origin(driver)
    assert b"G92 X0 Y0\n" in fake.writes
    assert driver.status()["status"]["wpos"][:2] == pytest.approx((0, 0))
    before = fake.writes[:]
    with pytest.raises(GrblError, match="границами"):
        driver.jog(-1, 0, 100)
    assert not any(item.startswith(b"G1 ") for item in fake.writes[len(before) :])
    driver.jog(5, 4, 200)
    assert b"G1 X5 Y4 F200\n" in fake.writes
    driver.return_to_zero()
    assert b"G0 X0 Y0\n" in fake.writes


def test_settings_explicit_and_pen_calibration(device: tuple[GrblDriver, FakeSerial]) -> None:
    driver, fake = device
    settings = driver.read_settings()
    assert {k: settings[k] for k in (0, 10, 13, 20, 21, 22, 100)} == {
        0: 3,
        10: 1,
        13: 0,
        20: 0,
        21: 0,
        22: 0,
        100: 80,
    }
    with pytest.raises(GrblError):
        driver.write_setting(20, 9)
    driver.write_setting(20, 1)
    assert b"$20=1\n" in fake.writes  # only explicit user action
    setup_origin(driver)
    driver.set_pen(True)
    driver.set_pen(False)
    assert b"G1 Z0 F8000\n" in fake.writes and b"G1 Z5 F8000\n" in fake.writes
    driver.clear_calibration()
    with pytest.raises(GrblError):
        driver.install_calibration("G0 Z2", "G1 Z-2 F100")
    with pytest.raises(GrblError):
        driver.home()


def test_job_preflight_is_fail_closed() -> None:
    pen = PenConfig(mode="custom", custom_up="G1 Z0 F8000", custom_down="G1 Z5 F8000")
    assert validate_job(["G0 X20 Y30", "G1 Z5 F8000", "G1 X30 F500", "G1 Z0 F8000"], (0, 0), Bounds(), pen)
    for line in [
        "G91",
        "G20",
        "G2 X1 Y1 I2 J3",
        "G0 X999",
        "G92 X0",
        "$20=1",
        "G0 X1\nM3 S40",
        "M3 S999",
        "G1 Z-50",
        "G1 X1 F99999",
        "G1 X1",
    ]:
        with pytest.raises(GrblError):
            validate_job([line], (0, 0), Bounds(), pen)


def test_stream_acks_return_pen_up_and_error_stops(device: tuple[GrblDriver, FakeSerial]) -> None:
    driver, fake = device
    setup_origin(driver)
    driver.start_stream(["G0 X5 Y5", "G1 Z5 F8000", "G1 X10 Y10 F500", "G1 Z0 F8000"])
    snap = wait_job(driver)
    assert snap["job"]["state"] == "completed" and snap["job"]["acked"] == 4
    assert fake.writes[-2:] == [b"G0 X0 Y0\n", b"?"]
    assert fake.writes[-4] == b"G1 Z0 F8000\n"  # raise before returning to origin
    fake.error_for = "G1 X20 Y20 F500"
    driver.start_stream(["G1 X20 Y20 F500", "G1 X30 Y30 F500"])
    snap = wait_job(driver)
    assert snap["job"]["state"] == "error" and "error:20" in snap["job"]["error"]
    assert fake.writes[-1] == b"\x18" and snap["desynced"]


def test_pause_resume_stop_no_auto_return(device: tuple[GrblDriver, FakeSerial]) -> None:
    driver, fake = device
    setup_origin(driver)
    fake.delay = True
    driver.start_stream([f"G1 X{i} Y1 F500" for i in range(1, 20)])
    deadline = time.monotonic() + 1
    while len(fake.waiting) < 4 and time.monotonic() < deadline:
        time.sleep(0.005)
    driver.pause()
    assert fake.writes[-1] == b"!"
    count = len([x for x in fake.writes if x.startswith(b"G1 ")])
    time.sleep(0.05)
    assert len([x for x in fake.writes if x.startswith(b"G1 ")]) == count
    driver.resume()
    assert wait_job(driver)["job"]["state"] == "completed"
    fake.delay = True
    driver.start_stream([f"G1 X{i} Y1 F500" for i in range(1, 20)])
    deadline = time.monotonic() + 1
    while len(fake.waiting) < 4 and time.monotonic() < deadline:
        time.sleep(0.005)
    before = len(fake.writes)
    driver.stop()
    assert wait_job(driver)["job"]["state"] == "stopped"
    assert b"\x18" in fake.writes[before:]
    assert b"G0 X0 Y0\n" not in fake.writes[before:]


def test_windows_bluetooth_socket_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeSocket:
        def __init__(self, *args: object) -> None:
            self.args, self.address, self.sent = args, None, []

        def settimeout(self, value: float) -> None:
            pass

        def connect(self, address: object) -> None:
            self.address = address

        def sendall(self, data: bytes) -> None:
            self.sent.append(data)

        def recv(self, size: int) -> bytes:
            raise TimeoutError

        def close(self) -> None:
            pass

    monkeypatch.setattr(socket, "AF_BLUETOOTH", 32, raising=False)
    monkeypatch.setattr(socket, "BTPROTO_RFCOMM", 3, raising=False)
    monkeypatch.setattr(socket, "socket", FakeSocket)
    driver = GrblDriver()
    driver.connect("AA:BB:CC:DD:EE:FF", transport="bluetooth", channel=1)
    assert driver.device.sock.address == ("AA:BB:CC:DD:EE:FF", 1)
    assert driver.device.sock.sent == []
    driver.disconnect()


def test_api_requires_user_confirmation(client: TestClient) -> None:
    response = client.post("/api/plotter/connect", json={"port": "COM9"})
    assert response.status_code == 400 and "перо поднято" in response.json()["detail"]
    assert client.post("/api/plotter/run", json={"lines": ["G0 X0 Y0"]}).status_code == 400


def test_stop_during_preflight_cannot_be_cleared(
    device: tuple[GrblDriver, FakeSerial], monkeypatch: pytest.MonkeyPatch
) -> None:
    driver, fake = device
    setup_origin(driver)
    original = grbl.validate_job

    def stop_during_validation(*args: object, **kwargs: object) -> list[str]:
        result = original(*args, **kwargs)
        driver.stop()
        return result

    monkeypatch.setattr(grbl, "validate_job", stop_during_validation)
    before = len(fake.writes)
    driver.start_stream(["G1 X1 Y1 F500"])
    assert wait_job(driver)["job"]["state"] == "stopped"
    new = fake.writes[before:]
    assert b"\x18" in new
    assert b"G1 X1 Y1 F500\n" not in new
    with pytest.raises(GrblError):
        driver._exchange("G1 X2 Y2")


def test_startup_banner_and_unexpected_reset(device: tuple[GrblDriver, FakeSerial]) -> None:
    driver, fake = device
    with fake.lock:
        fake.emit(b"Grbl 1.3a ['$' for help]\r\n")
    assert driver.read_settings()[13] == 0
    with fake.lock:
        fake.emit(b"Grbl 1.3a ['$' for help]\r\n")
    with pytest.raises(GrblError, match="перезапустился"):
        driver.status()
    assert driver.snapshot()["desynced"]


def test_inch_reports_do_not_authorize_motion(device: tuple[GrblDriver, FakeSerial]) -> None:
    driver, fake = device
    original = fake.write

    def inch_reply(data: bytes) -> int:
        if data == b"$$\n":
            with fake.lock:
                fake.writes.append(data)
                fake.emit(b"$13=1\nok\n")
            return len(data)
        return original(data)

    fake.write = inch_reply
    assert driver.read_settings()[13] == 1
    assert not driver.snapshot()["report_mm_verified"]
    with pytest.raises(GrblError, match="\\$13=0"):
        driver.zero_here()
    assert b"G92 X0 Y0\n" not in fake.writes


def test_plotter_api_fake_serial_end_to_end(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.app.api.routes import plotter

    fake = FakeSerial()
    driver = GrblDriver(timeout=0.3)
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: fake)
    monkeypatch.setattr(plotter, "driver", driver)
    try:
        response = client.post("/api/plotter/connect", json={"port": "COM9", "pen_raised_confirmed": True})
        assert response.status_code == 200 and fake.writes == []
        assert client.get("/api/plotter/snapshot").json()["connected"]
        assert fake.writes == []
        assert client.post("/api/plotter/zero").status_code == 409
        assert client.get("/api/plotter/settings").json()["13"] == 0
        assert client.post("/api/plotter/zero").status_code == 200
        assert (
            client.post(
                "/api/plotter/profile", json={"pen_mode": "servo", "pen_up": 10, "pen_down": 40}
            ).status_code
            == 409
        )
        assert client.post("/api/plotter/profile", json={}).status_code == 200
        assert client.post("/api/plotter/pen", json={"action": "up"}).status_code == 409
        assert client.post("/api/plotter/calibration/start", json={"initial": "down"}).status_code == 200
        for index, result in ((0, "up"), (1, "down")):
            assert (
                client.post(
                    "/api/plotter/calibration/test", json={"index": index, "confirmed": True}
                ).status_code
                == 200
            )
            assert client.post("/api/plotter/calibration/observe", json={"result": result}).status_code == 200
        assert (
            client.post(
                "/api/plotter/calibration/finish", json={"up": "G1 Z0 F8000", "down": "G1 Z5 F8000"}
            ).status_code
            == 200
        )
        assert client.post("/api/plotter/pen", json={"action": "up"}).status_code == 200
        assert client.post("/api/plotter/jog", json={"x": -1, "y": 0, "feed": 500}).status_code == 409
        assert (
            client.post(
                "/api/plotter/run", json={"lines": ["G0 X1 Y2", "M3 S0", "G1 X2 Y3 F500"], "confirmed": True}
            ).status_code
            == 409
        )
        assert client.post("/api/plotter/disconnect").status_code == 200
    finally:
        driver.disconnect()


def test_active_limit_inputs_block_xy_motion(device: tuple[GrblDriver, FakeSerial]) -> None:
    driver, fake = device
    setup_origin(driver)
    fake.pins = "XY"
    driver.configure(Bounds(), PenConfig(), False, no_limit_switches=False)
    fake.hard_limits = 1
    driver.read_settings()
    before = len(fake.writes)
    with pytest.raises(GrblError, match="концевиков XY"):
        driver.jog(1, 1, 100)
    with pytest.raises(GrblError, match="концевиков XY"):
        driver.start_stream(["G0 X1 Y1"])
    assert not any(item.startswith((b"G1 ", b"G0 ")) for item in fake.writes[before:])


def test_paused_worker_does_not_enqueue_motion_until_resume(device: tuple[GrblDriver, FakeSerial]) -> None:
    driver, fake = device
    driver._paused.set()
    thread = threading.Thread(target=driver._write, args=(b"G0 X0 Y0\n",), kwargs={"job": True})
    thread.start()
    time.sleep(0.08)
    assert b"G0 X0 Y0\n" not in fake.writes
    driver._paused.clear()
    thread.join(timeout=1)
    assert not thread.is_alive()
    assert fake.writes == [b"G0 X0 Y0\n"]


def test_floating_xy_ignored_when_hard_limits_disabled(device: tuple[GrblDriver, FakeSerial]) -> None:
    driver, fake = device
    setup_origin(driver)
    fake.pins = "XY"
    driver.configure(Bounds(), PenConfig(), False, no_limit_switches=False)
    driver.jog(1, 1, 100)
    assert b"G1 X1 Y1 F100\n" in fake.writes
    fake.hard_limits = 1
    driver.read_settings()
    driver.configure(Bounds(), PenConfig(), False, no_limit_switches=True)
    driver.jog(1, 1, 100)  # user explicitly declares the pins unconnected


def test_calibration_requires_observation_and_restores_only_same_port(
    device: tuple[GrblDriver, FakeSerial], monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.app.plotter.calibration import CalibrationWizard

    driver, fake = device
    driver.read_settings()
    driver.zero_here()
    wizard = CalibrationWizard()
    with pytest.raises(GrblError, match="калибровки"):
        driver.set_pen(True)
    state = wizard.start(driver, "down")
    assert state["candidates"] == list(grbl.PEN_CANDIDATES)
    with pytest.raises(GrblError, match="наблюдать"):
        wizard.finish(driver, "M5", "M3 S0")
    for index, command in enumerate(grbl.PEN_CANDIDATES):
        before = fake.writes.count((command + "\n").encode())
        state = wizard.test(driver, index)
        assert state["pending"] == command
        assert fake.writes.count((command + "\n").encode()) == before + 1
        with pytest.raises(GrblError, match="предыдущей"):
            wizard.test(driver, index)
        result = "up" if command == "G1 Z0 F8000" else "down"
        wizard.observe(driver, result)
    assert wizard.finish(driver, "G1 Z0 F8000", "G1 Z5 F8000")["calibrated"]
    driver.set_pen(True)
    driver.set_pen(False)
    assert fake.writes[-2:] == [b"G1 Z5 F8000\n", b"?"]
    driver.disconnect()
    fresh = FakeSerial()
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: fresh)
    driver.connect("COM9")
    wizard.restore(driver)
    assert driver.calibrated and driver.pen.command(True) == "G1 Z0 F8000"
    assert fresh.writes == []  # restoration does not move the machine
    driver.disconnect()
    driver.connect("COM10")
    wizard.restore(driver)
    assert not driver.calibrated  # a different port cannot silently inherit calibration


def test_terminal_presets_and_bounded_commands(device: tuple[GrblDriver, FakeSerial]) -> None:
    driver, fake = device
    assert "<Idle" in driver.terminal("?")[0]
    assert "$21=0" in driver.terminal("$$")
    assert driver.terminal("$I") == ["ok"]
    for forbidden in ("G92 X0 Y0", "G1 X10 Y10 F100", "G1 Z0 F8000", "M3 S0", "M5"):
        with pytest.raises(GrblError):
            driver.terminal(forbidden)
    before = fake.writes[:]
    for unsafe in ("G1 X300 Y1 F100", "G91", "$20=1", "M3 S2000", "G0 Z-99", "G0 X1\n$20=1"):
        with pytest.raises(GrblError):
            driver.terminal(unsafe)
    assert not any(item == b"$20=1\n" for item in fake.writes[len(before) :])


def test_sheet_wizard_captures_only_idle_machine_positions_and_persists(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.app.api.routes import plotter
    from backend.app.plotter.sheet_wizard import SheetWizard

    fake = FakeSerial()
    driver = GrblDriver(timeout=0.3)
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: fake)
    monkeypatch.setattr(plotter, "driver", driver)
    monkeypatch.setattr(plotter, "sheet_wizard", SheetWizard())
    try:
        assert (
            client.post(
                "/api/plotter/connect", json={"port": "COM9", "pen_raised_confirmed": True}
            ).status_code
            == 200
        )
        assert fake.writes == []
        assert client.post("/api/plotter/sheet/start", json={}).status_code == 409
        assert client.get("/api/plotter/settings").status_code == 200
        assert client.post("/api/plotter/sheet/start", json={}).status_code == 200
        assert client.post("/api/plotter/sheet/capture", json={"corner": "br"}).status_code == 400
        assert (
            client.post(
                "/api/plotter/sheet/capture", json={"corner": "tl", "pen_manually_raised": True}
            ).status_code
            == 409
        )
        for corner, x, y in (("bl", 12, 2), ("br", 222, 2), ("tl", 12, 299), ("tr", 180, 299)):
            fake.x, fake.y = x, y
            before = len(fake.writes)
            response = client.post(
                "/api/plotter/sheet/capture", json={"corner": corner, "pen_manually_raised": True}
            )
            assert response.status_code == 200
            if corner == "bl":
                assert fake.writes[before:] == [b"?", b"?", b"G21\n", b"G92 X0 Y0\n", b"?"]
            else:
                assert fake.writes[before:] == [b"?"]  # other corners are read-only
        assert response.json()["draft"]["errors"]
        assert client.post("/api/plotter/sheet/finish").status_code == 409
        fake.x = 222
        fixed = client.post("/api/plotter/sheet/capture", json={"corner": "tr", "pen_manually_raised": True})
        assert fixed.json()["draft"]["errors"] == []
        finished = client.post("/api/plotter/sheet/finish")
        assert finished.status_code == 200
        assert finished.json()["saved"]["port"] == "COM9"
        assert client.get("/api/plotter/sheet").json()["saved"]["corners"]["tr"] == {"x": 222, "y": 299}
        assert client.post("/api/plotter/sheet/reset", json={}).status_code == 400
        assert client.post("/api/plotter/sheet/reset", json={"confirmed": True}).json()["saved"] is None
    finally:
        driver.disconnect()


def test_sheet_draft_invalidated_by_reconnect(device: tuple[GrblDriver, FakeSerial]) -> None:
    from backend.app.plotter.sheet_wizard import SheetWizard

    driver, _ = device
    driver.read_settings()
    wizard = SheetWizard()
    wizard.start(driver, 210, 297)
    driver.disconnect()
    driver.connect("COM9")
    assert not wizard.state(driver)["draft"]["session_valid"]
    with pytest.raises(GrblError, match="заново"):
        wizard.capture(driver, "br")


def test_legacy_pen_records_are_not_restored(device: tuple[GrblDriver, FakeSerial]) -> None:
    from backend.app.plotter.calibration import CalibrationWizard

    driver, fake = device
    wizard = CalibrationWizard()
    wizard._save({driver.connection_key or "": {"up": "M5", "down": "M3 S255"}})
    wizard.restore(driver)
    assert not driver.calibrated
    assert fake.writes == []
    for up, down in (("M5", "M3 S0"), ("G1 Z5 F8000", "G1 Z0 F8000")):
        with pytest.raises(GrblError):
            driver.install_calibration(up, down)
    with pytest.raises(GrblError):
        driver.try_pen_candidate("M5")
    assert fake.writes == []


def test_pen_calibration_waits_for_idle_after_ack(monkeypatch: pytest.MonkeyPatch) -> None:
    class MovingSerial(FakeSerial):
        def __init__(self) -> None:
            super().__init__()
            self.motion_reports = 0

        def write(self, data: bytes) -> int:
            if data == b"?" and self.motion_reports:
                self.writes.append(data)
                self.motion_reports -= 1
                self.emit(b"<Run|MPos:63.1,45.2,0|WCO:63.1,45.2,0>\n")
                return len(data)
            result = super().write(data)
            if data == b"G1 Z0 F8000\n":
                self.motion_reports = 2
            return result

    fake = MovingSerial()
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: fake)
    driver = GrblDriver(timeout=0.3)
    driver.connect("COM9")
    try:
        driver.read_settings()
        driver.zero_here()
        driver.try_pen_candidate("G1 Z0 F8000")
        i = fake.writes.index(b"G1 Z0 F8000\n")
        assert fake.writes[i + 1 :] == [b"?", b"?", b"?"]
    finally:
        driver.disconnect()


def test_legacy_routes_cannot_bypass_sheet_print_gate(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.app.api.routes import plotter

    fake = FakeSerial()
    driver = GrblDriver(timeout=0.3)
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: fake)
    monkeypatch.setattr(plotter, "driver", driver)
    try:
        driver.connect("COM9")
        setup_origin(driver)
        before = len(fake.writes)
        for path, body in (
            ("/api/plotter/run", {"lines": ["G0 X1 Y1"], "confirmed": True}),
            ("/api/plotter/jog", {"x": 1, "y": 0}),
            ("/api/plotter/return", {}),
            ("/api/plotter/home", {}),
            ("/api/plotter/terminal", {"command": "G0 X1 Y1"}),
            ("/api/plotter/terminal", {"command": "M3 S255"}),
        ):
            assert client.post(path, json=body).status_code == 409
        assert fake.writes[before:] == []
    finally:
        driver.disconnect()


def test_sheet_capture_uses_status_field_selected_by_10(device: tuple[GrblDriver, FakeSerial]) -> None:
    from backend.app.plotter.sheet_wizard import SheetWizard

    driver, fake = device
    fake.report_mask = 0
    driver.read_settings()
    wizard = SheetWizard()
    wizard.start(driver, 210, 297)
    with pytest.raises(GrblError, match="WCO"):
        wizard.capture(driver, "bl")
    fake.wco = (10, 20, 0)
    for corner, x, y in (("bl", 12, 2), ("br", 222, 2), ("tl", 12, 299), ("tr", 222, 299)):
        fake.x, fake.y = x, y
        wizard.capture(driver, corner)
    result = wizard.finish(driver)
    assert result["saved"]["coordinateFrame"] == "WPos"
    assert result["saved"]["workOffsetXY"] == {"x": 12, "y": 2}
    assert result["saved"]["machineOriginBL"] == {"x": 12, "y": 2}
    assert result["saved"]["corners"]["br"] == {"x": 210, "y": 0}
    assert result["saved"]["corners"]["bl"] == {"x": 0, "y": 0}
    assert result["saved"]["offsetsFromBL"]["tl"] == {"x": 0, "y": 297}


def test_sheet_capture_rejects_changed_work_offset_or_report_mode(
    device: tuple[GrblDriver, FakeSerial],
) -> None:
    from backend.app.plotter.sheet_wizard import SheetWizard

    driver, fake = device
    fake.report_mask = 0
    fake.wco = (10, 20, 0)
    driver.read_settings()
    wizard = SheetWizard()
    wizard.start(driver, 210, 297)
    wizard.capture(driver, "bl")
    fake.wco = (11, 20, 0)
    with pytest.raises(GrblError, match="WCO изменились"):
        wizard.capture(driver, "br")
    assert "br" not in wizard.state(driver)["draft"]["corners"]
    fake.report_mask = 1
    driver.read_settings()
    with pytest.raises(GrblError, match="Система координат"):
        wizard.capture(driver, "br")


def test_sheet_capture_requires_matching_report_field(device: tuple[GrblDriver, FakeSerial]) -> None:
    from backend.app.plotter.sheet_wizard import SheetWizard

    driver, fake = device
    driver.read_settings()
    wizard = SheetWizard()
    wizard.start(driver, 210, 297)
    fake.report_mask = 0
    with pytest.raises(GrblError, match="поле MPos отсутствует"):
        wizard.capture(driver, "bl")


def test_sheet_jog_preflight_and_exact_safe_sequence(device: tuple[GrblDriver, FakeSerial]) -> None:
    from backend.app.plotter.sheet_wizard import SheetWizard

    driver, fake = device
    setup_origin(driver)
    wizard = SheetWizard()
    wizard.start(driver, 210, 297)
    begin = len(fake.writes)
    wizard.jog(driver, 1, 0)
    sent = fake.writes[begin:]
    z = sent.index(b"G1 Z0 F8000\n")
    inc = sent.index(b"G91\n")
    move = sent.index(b"G1 X1 Y0 F1000\n")
    absolute = sent.index(b"G90\n", move)
    assert z < inc < move < absolute
    assert b"?" in sent[z + 1 : inc] and b"?" in sent[absolute + 1 :]
    assert all(b"M3" not in line and b"M5" not in line for line in sent)
    wizard.capture(driver, "bl")
    before = len(fake.writes)
    wizard.jog(driver, -10, 0)
    assert b"G1 X-10 Y0 F1000\n" in fake.writes[before:]
    for dx, dy in ((0, 0), (1, 1), (2, 0)):
        with pytest.raises(GrblError, match="шаг"):
            wizard.jog(driver, dx, dy)
    fake.x = 300
    with pytest.raises(GrblError, match=r"\[1, 299\]"):
        wizard.jog(driver, 1, 0)


def test_sheet_jog_restores_absolute_mode_when_motion_rejected(device: tuple[GrblDriver, FakeSerial]) -> None:
    from backend.app.plotter.sheet_wizard import SheetWizard

    driver, fake = device
    setup_origin(driver)
    wizard = SheetWizard()
    wizard.start(driver, 210, 297)
    fake.error_for = "G1 X1 Y0 F1000"
    with pytest.raises(GrblError, match="error:20"):
        wizard.jog(driver, 1, 0)
    assert fake.writes[-3:] == [b"G91\n", b"G1 X1 Y0 F1000\n", b"G90\n"]


def test_pen_state_is_conservative_and_log_contains_acknowledgements(
    device: tuple[GrblDriver, FakeSerial],
) -> None:
    driver, fake = device
    assert driver.snapshot()["pen_state"] == "unknown"
    setup_origin(driver)
    assert driver.snapshot()["pen_state"] == "unknown"
    driver.set_pen(True)
    snap = driver.snapshot()
    assert snap["pen_state"] == "up"
    assert "> G1 Z0 F8000" in snap["log"]
    assert "< ok" in snap["log"]
    assert snap["log"][-1].startswith("< <Idle|")
    driver.set_pen(False)
    assert driver.snapshot()["pen_state"] == "down"
    driver._handle("<Alarm|MPos:0,0,0>")
    assert driver.snapshot()["pen_state"] == "unknown"
    fake.error_for = "G1 Z0 F8000"
    with pytest.raises(GrblError):
        driver.set_pen(True)
    assert driver.snapshot()["pen_state"] == "unknown"
    driver.disconnect()
    assert driver.snapshot()["pen_state"] == "unknown"


def test_emergency_hold_api_never_resets_or_resumes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.app.api.routes import plotter

    fake = FakeSerial()
    driver = GrblDriver(timeout=0.3)
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: fake)
    monkeypatch.setattr(plotter, "driver", driver)
    try:
        driver.connect("COM9")
        setup_origin(driver)
        driver.set_pen(False)
        before = len(fake.writes)
        response = client.post("/api/plotter/stop")
        assert response.status_code == 200
        assert response.json()["pen_state"] == "unknown"
        assert fake.writes[before:] == [b"!", b"?"]
        assert response.json()["hold_confirmed"] is True
        driver._handle("<Idle|MPos:0,0,0>")
        assert driver.snapshot()["hold_confirmed"] is False
        with pytest.raises(GrblError, match=r"Hold|остановка"):
            driver.set_pen(True)
        assert b"~" not in fake.writes[before:] and b"\x18" not in fake.writes[before:]
    finally:
        driver.disconnect()


def test_sheet_jog_refuses_unknown_bounds_and_g91_error(device: tuple[GrblDriver, FakeSerial]) -> None:
    from backend.app.plotter.sheet_wizard import SheetWizard

    driver, fake = device
    setup_origin(driver)
    wizard = SheetWizard()
    wizard.start(driver, 210, 297)
    driver._settings.pop(130)
    before = len(fake.writes)
    with pytest.raises(GrblError, match=r"\$130"):
        wizard.jog(driver, 1, 0)
    assert fake.writes[before:] == []
    driver.read_settings()
    fake.error_for = "G91"
    before = len(fake.writes)
    with pytest.raises(GrblError, match="error:20"):
        wizard.jog(driver, 1, 0)
    assert b"G91\n" in fake.writes[before:]
    assert b"G1 X1 Y0 F1000\n" not in fake.writes[before:]


def test_sheet_jog_uses_wco_for_machine_bounds(device: tuple[GrblDriver, FakeSerial]) -> None:
    from backend.app.plotter.sheet_wizard import SheetWizard

    driver, fake = device
    fake.x, fake.y = 299, 100
    fake.wco = (200, 50, 0)
    fake.report_mask = 0
    driver.read_settings()
    driver.install_calibration("G1 Z0 F8000", "G1 Z5 F8000")
    wizard = SheetWizard()
    wizard.start(driver, 210, 297)
    before = len(fake.writes)
    with pytest.raises(GrblError, match=r"\[1, 299\]"):
        wizard.jog(driver, 1, 0)
    assert not any(line.startswith(b"G1 ") for line in fake.writes[before:])
    wizard.jog(driver, -1, 0)
    assert b"G1 X-1 Y0 F1000\n" in fake.writes[before:]


def test_rewrite_bl_rebases_wpos_and_preserves_raw_samples(device: tuple[GrblDriver, FakeSerial]) -> None:
    from backend.app.plotter.sheet_wizard import SheetWizard

    driver, fake = device
    fake.report_mask = 0
    fake.wco = (10, 20, 0)
    driver.read_settings()
    wizard = SheetWizard()
    wizard.start(driver, 210, 297)
    for corner, x, y in (("bl", 12, 2), ("br", 222, 2), ("tl", 12, 299), ("tr", 222, 299)):
        fake.x, fake.y = x, y
        wizard.capture(driver, corner)
    fake.x, fake.y = 13, 3
    draft = wizard.capture(driver, "bl")["draft"]
    assert draft["corners"]["br"] == {"x": 209, "y": -1}
    assert draft["raw_observations"]["br"]["point"] == {"x": 210, "y": 0}
    assert draft["raw_observations"]["br"]["workOffsetXY"] == {"x": 12, "y": 2}
    saved = wizard.finish(driver)["saved"]
    assert saved["machineOriginBL"] == {"x": 13, "y": 3}
    assert saved["offsetsFromBL"]["br"] == {"x": 209, "y": -1}
    assert saved["rawObservations"]["br"]["point"] == {"x": 210, "y": 0}


def test_failed_bl_zero_invalidates_draft(device: tuple[GrblDriver, FakeSerial]) -> None:
    from backend.app.plotter.sheet_wizard import SheetWizard

    driver, fake = device
    driver.read_settings()
    wizard = SheetWizard()
    wizard.start(driver, 210, 297)
    fake.error_for = "G92 X0 Y0"
    # FakeSerial handles G92 first; use a simulated read failure instead.
    original = driver.zero_here

    def failed_zero() -> None:
        original()
        raise GrblError("ответ потерян")

    driver.zero_here = failed_zero  # type: ignore[method-assign]
    with pytest.raises(GrblError, match="ответ потерян"):
        wizard.capture(driver, "bl")
    assert wizard.state(driver)["draft"] is None


def test_hold_is_not_confirmed_just_because_command_was_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    class NoHold(FakeSerial):
        def write(self, data: bytes) -> int:
            result = super().write(data)
            if data == b"!":
                self.held = False
            return result

    fake = NoHold()
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: fake)
    driver = GrblDriver(timeout=0.3)
    driver.connect("COM9")
    try:
        with pytest.raises(GrblError, match="Hold не подтверждено"):
            driver.request_hold()
        assert not driver.snapshot()["hold_confirmed"]
        assert fake.writes[0] == b"!" and b"?" in fake.writes
        assert b"~" not in fake.writes and b"\x18" not in fake.writes
    finally:
        driver.disconnect()


def test_provisional_sheet_sender_streams_one_line_per_ack(device: tuple[GrblDriver, FakeSerial]) -> None:
    from datetime import UTC, datetime

    from backend.app.plotter.sheet_calibration import Corners, MachinePoint, SheetCalibration
    from backend.app.plotter.sheet_sender import SheetSender, plan_editor_strokes

    driver, fake = device
    driver.read_settings()
    corners = Corners(
        bl=MachinePoint(x=1, y=1),
        br=MachinePoint(x=211, y=1),
        tl=MachinePoint(x=1, y=298),
        tr=MachinePoint(x=211, y=298),
    )
    calibration = SheetCalibration(
        sheetWidthMm=210, sheetHeightMm=297, corners=corners, createdAt=datetime.now(UTC), port="COM9"
    )
    plan = plan_editor_strokes(calibration, [[(10, 30), (11, 30)]])
    before = len(fake.writes)
    sender = SheetSender(driver)
    sender.run(plan)
    assert sender.snapshot()["state"] == "completed"
    assert sender.snapshot()["sent"] == len(plan) and sender.snapshot()["stroke"] == 1
    writes = fake.writes[before:]
    commands = [item.decode().strip() for item in writes if item != b"?"]
    assert commands == plan
    for index, item in enumerate(writes):
        if item in (b"G1 Z0 F8000\n", b"G1 Z5 F8000\n"):
            assert writes[index + 1] == b"?"
    assert all(len(s) <= 79 and s and "M3" not in s and "M5" not in s for s in commands)


def test_provisional_sheet_sender_stops_after_error(device: tuple[GrblDriver, FakeSerial]) -> None:
    from backend.app.plotter.sheet_sender import SheetSender

    driver, fake = device
    fake.error_for = "G1 X5.00 Y5.00 F1000"
    sender = SheetSender(driver)
    sender.run(
        [
            "G21",
            "G90",
            "G1 Z0 F8000",
            "G0 X1.00 Y1.00 F5000",
            "G1 Z5 F8000",
            "G1 X5.00 Y5.00 F1000",
            "G1 X6.00 Y6.00 F1000",
        ]
    )
    assert sender.snapshot()["state"] == "error"
    assert "error:20" in sender.snapshot()["error"] and "неподдерживаемая" in sender.snapshot()["error"]
    assert b"G1 X6.00 Y6.00 F1000\n" not in fake.writes
    assert driver.snapshot()["pen_state"] == "unknown"


def test_editor_preflight_rejects_missing_text_pen_and_wrong_port(
    device: tuple[GrblDriver, FakeSerial], monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC, datetime

    from backend.app.models.editor import EditorDocument
    from backend.app.plotter.sheet_calibration import Corners, MachinePoint, SheetCalibration
    from backend.app.plotter.sheet_sender import preflight_editor_job
    from backend.app.services.handwriting import editor_export

    driver, fake = device
    driver.read_settings()
    cal = SheetCalibration(
        sheetWidthMm=210,
        sheetHeightMm=297,
        port="COM9",
        createdAt=datetime.now(UTC),
        corners=Corners(
            bl=MachinePoint(x=1, y=1),
            br=MachinePoint(x=211, y=1),
            tl=MachinePoint(x=1, y=298),
            tr=MachinePoint(x=211, y=298),
        ),
    )
    doc = EditorDocument.model_validate(
        {"activePageId": "p", "pages": [{"id": "p", "name": "P", "guides": [], "layers": []}]}
    )
    with pytest.raises(GrblError, match="калибровку пера"):
        preflight_editor_job(driver, cal, doc)
    driver.install_calibration("G1 Z0 F8000", "G1 Z5 F8000")
    with pytest.raises(GrblError, match="текст"):
        preflight_editor_job(driver, cal, doc)
    with pytest.raises(GrblError, match="другому порту"):
        preflight_editor_job(driver, cal.model_copy(update={"port": "COM10"}), doc)
    doc = EditorDocument.model_validate(
        {
            "activePageId": "p",
            "pages": [
                {
                    "id": "p",
                    "name": "P",
                    "guides": [],
                    "layers": [
                        {
                            "id": "t",
                            "name": "T",
                            "type": "text",
                            "visible": True,
                            "locked": False,
                            "x": 10,
                            "baseline": 20,
                            "width": 100,
                            "text": "Привет",
                            "profileId": "p",
                            "xHeight": 2,
                            "ascender": 2,
                            "descender": 1,
                        }
                    ],
                }
            ],
        }
    )
    monkeypatch.setattr(
        editor_export,
        "editor_page_strokes",
        lambda page, include_guides: [editor_export.EditorStrokes("t", [[(1, 1), (2, 2)]], "Привет")],
    )
    before = len(fake.writes)
    plan = preflight_editor_job(driver, cal, doc)
    assert plan[0:3] == ["G21", "G90", "G1 Z0 F8000"]
    assert fake.writes[before:] == []


def test_provisional_sender_pause_resume_waits_for_status(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.app.plotter.sheet_sender import SheetSender

    class MovingFake(FakeSerial):
        def __init__(self) -> None:
            super().__init__()
            self.busy = True

        def write(self, data: bytes) -> int:
            if data == b"?" and self.busy and not self.held:
                with self.lock:
                    self.writes.append(data)
                    self.emit(b"<Run|MPos:20,20,0|WCO:0,0,0>\n")
                return 1
            result = super().write(data)
            if data == b"~":
                self.busy = False
            return result

    fake = MovingFake()
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: fake)
    driver = GrblDriver(timeout=0.3)
    driver.connect("COM9")
    sender = SheetSender(driver)
    try:
        sender.start(["G21", "G90", "G1 Z0 F8000", "G0 X1.00 Y1.00 F5000", "G1 Z5 F8000", "G1 Z0 F8000"])
        deadline = time.monotonic() + 2
        while b"G1 Z0 F8000\n" not in fake.writes and time.monotonic() < deadline:
            time.sleep(0.01)
        sender.pause()
        assert sender.snapshot()["state"] == "paused" and driver.snapshot()["hold_confirmed"]
        assert b"G0 X1.00 Y1.00 F5000\n" not in fake.writes
        sender.resume()
        assert sender._thread is not None
        sender._thread.join(3)
        assert sender.snapshot()["state"] == "completed"
        assert b"~" in fake.writes
    finally:
        driver.disconnect()


def test_provisional_sender_stop_confirms_hold_and_sends_no_reset(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.app.plotter.sheet_sender import SheetSender

    class MovingFake(FakeSerial):
        def write(self, data: bytes) -> int:
            if data == b"?" and not self.held:
                with self.lock:
                    self.writes.append(data)
                    self.emit(b"<Run|MPos:20,20,0|WCO:0,0,0>\n")
                return 1
            return super().write(data)

    fake = MovingFake()
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: fake)
    driver = GrblDriver(timeout=0.3)
    driver.connect("COM9")
    sender = SheetSender(driver)
    try:
        sender.start(["G21", "G90", "G1 Z0 F8000", "G0 X1.00 Y1.00 F5000"])
        deadline = time.monotonic() + 2
        while b"G1 Z0 F8000\n" not in fake.writes and time.monotonic() < deadline:
            time.sleep(0.01)
        sender.stop()
        assert sender._thread is not None
        sender._thread.join(2)
        assert sender.snapshot()["state"] == "stopped"
        assert driver.snapshot()["hold_confirmed"] and driver.snapshot()["pen_state"] == "unknown"
        assert b"!" in fake.writes and b"~" not in fake.writes and b"\x18" not in fake.writes
        assert b"G0 X1.00 Y1.00 F5000\n" not in fake.writes
    finally:
        driver.disconnect()


def test_provisional_session_prepares_confirms_bl_and_streams(
    device: tuple[GrblDriver, FakeSerial], monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC, datetime

    from backend.app.models.editor import EditorDocument
    from backend.app.plotter.sheet_calibration import Corners, MachinePoint, SheetCalibration
    from backend.app.plotter.sheet_sender import SheetJobSession
    from backend.app.services.handwriting import editor_export

    driver, fake = device
    fake.x, fake.y = 1, 1
    fake.wco = (0, 0, 0)
    driver.read_settings()
    driver.install_calibration("G1 Z0 F8000", "G1 Z5 F8000")
    cal = SheetCalibration(
        sheetWidthMm=210,
        sheetHeightMm=297,
        port="COM9",
        createdAt=datetime.now(UTC),
        corners=Corners(
            bl=MachinePoint(x=1, y=1),
            br=MachinePoint(x=211, y=1),
            tl=MachinePoint(x=1, y=298),
            tr=MachinePoint(x=211, y=298),
        ),
    )
    doc = EditorDocument.model_validate(
        {
            "activePageId": "p",
            "pages": [
                {
                    "id": "p",
                    "name": "P",
                    "guides": [],
                    "layers": [
                        {
                            "id": "t",
                            "name": "T",
                            "type": "text",
                            "visible": True,
                            "locked": False,
                            "x": 10,
                            "baseline": 20,
                            "width": 100,
                            "text": "Привет",
                            "profileId": "p",
                            "xHeight": 2,
                            "ascender": 2,
                            "descender": 1,
                        }
                    ],
                }
            ],
        }
    )
    monkeypatch.setattr(
        editor_export,
        "editor_page_strokes",
        lambda page, include_guides: [editor_export.EditorStrokes("t", [[(1, 290), (2, 290)]], "Привет")],
    )
    session = SheetJobSession()
    session.prepare(driver, cal, doc)
    assert driver.snapshot()["pen_state"] == "up"
    with pytest.raises(GrblError, match="Подтвердите"):
        session.confirm(driver, cal, confirmed=False)
    session.prepare(driver, cal, doc)
    fake.x = 2
    with pytest.raises(GrblError, match="не находится"):
        session.confirm(driver, cal, confirmed=True)
    fake.x = 1
    session.prepare(driver, cal, doc)
    before = len(fake.writes)
    sender = session.confirm(driver, cal, confirmed=True)
    assert sender._thread is not None
    sender._thread.join(4)
    assert sender.snapshot()["state"] == "completed"
    commands = fake.writes[before:]
    assert b"G92 X0 Y0\n" in commands
    assert commands.index(b"G92 X0 Y0\n") < commands.index(b"G0 X1.00 Y7.00 F5000\n")
    assert commands[-2:] == [b"G0 X0.00 Y0.00 F5000\n", b"?"]


def test_exclusive_serial_and_busy_port_message(monkeypatch: pytest.MonkeyPatch) -> None:
    class SerialConfig:
        def __init__(self, **kwargs: object) -> None:
            assert kwargs["exclusive"] is True
            self.dtr = self.rts = True
            self.port = None

        def open(self) -> None:
            raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(grbl.serial, "Serial", SerialConfig)
    driver = GrblDriver()
    with pytest.raises(GrblError, match="COM9 занят другим приложением"):
        driver.connect("COM9")
    assert driver.device is None


def test_sheet_api_gates_and_streams_editor_strokes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC, datetime

    from backend.app.api.routes import plotter
    from backend.app.plotter.sheet_calibration import Corners, MachinePoint, SheetCalibration
    from backend.app.plotter.sheet_sender import SheetJobSession
    from backend.app.services.handwriting import editor_export

    fake = FakeSerial()
    fake.x = fake.y = 1
    fake.wco = (0, 0, 0)
    driver = GrblDriver(timeout=0.3)
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: fake)
    monkeypatch.setattr(plotter, "driver", driver)
    monkeypatch.setattr(plotter, "sheet_job", SheetJobSession())
    monkeypatch.setattr(
        editor_export,
        "editor_page_strokes",
        lambda page, include_guides: [editor_export.EditorStrokes("t", [[(1, 290), (2, 290)]], "Hi")],
    )
    cal = SheetCalibration(
        sheetWidthMm=210,
        sheetHeightMm=297,
        port="COM9",
        createdAt=datetime.now(UTC),
        corners=Corners(
            bl=MachinePoint(x=1, y=1),
            br=MachinePoint(x=211, y=1),
            tl=MachinePoint(x=1, y=298),
            tr=MachinePoint(x=211, y=298),
        ),
    )
    monkeypatch.setattr(plotter, "load_calibration", lambda: cal)
    doc = {
        "activePageId": "p",
        "pages": [
            {
                "id": "p",
                "name": "P",
                "guides": [],
                "layers": [
                    {
                        "id": "t",
                        "name": "T",
                        "type": "text",
                        "visible": True,
                        "locked": False,
                        "x": 10,
                        "baseline": 20,
                        "width": 100,
                        "text": "Hi",
                        "profileId": "p",
                        "xHeight": 2,
                        "ascender": 2,
                        "descender": 1,
                    }
                ],
            }
        ],
    }
    driver.connect("COM9")
    try:
        driver.read_settings()
        driver.install_calibration("G1 Z0 F8000", "G1 Z5 F8000")
        assert client.post("/api/plotter/sheet/confirm", json={"confirmed": True}).status_code == 409
        before = len(fake.writes)
        assert client.post("/api/plotter/sheet/prepare", json={"editor": doc}).status_code == 200
        assert b"G92 X0 Y0\n" not in fake.writes[before:]
        assert not any(line.startswith(b"G0 X") for line in fake.writes[before:])
        response = client.post("/api/plotter/sheet/confirm", json={"confirmed": True})
        assert response.status_code == 200
        assert plotter.sheet_job.sender is not None and plotter.sheet_job.sender._thread is not None
        plotter.sheet_job.sender._thread.join(5)
        status = client.get("/api/plotter/sheet/job").json()
        assert status["state"] == "completed" and status["stroke"] == status["strokes"] == 1
        commands = fake.writes[before:]
        assert commands.index(b"G92 X0 Y0\n") < commands.index(b"G0 X1.00 Y7.00 F5000\n")
        assert all(len(x.strip()) <= 79 for x in commands)
        assert not any(b"M3" in x or b"M5" in x for x in commands)
    finally:
        driver.disconnect()


def test_raise_after_confirmed_hold_uses_reset_banner_and_separate_commands(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.app.plotter.sheet_sender import SheetSender

    class ResetFake(FakeSerial):
        def write(self, data: bytes) -> int:
            result = super().write(data)
            if data == b"\x18":
                self.held = False
                self.emit(b"Grbl 1.1h ['$' for help]\r\n")
            return result

    fake = ResetFake()
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: fake)
    driver = GrblDriver(timeout=0.3)
    driver.connect("COM9")
    sender = SheetSender(driver)
    try:
        fake.held = True
        driver._hold_requested.set()
        driver._hold_confirmed = True
        sender.state["state"] = "stopped"
        sender.state["pen_at_stop"] = "down"
        with pytest.raises(GrblError, match="Стартовые блоки"):
            sender.raise_after_stop()
        assert b"\x18" not in fake.writes
        sender.startup_blocks_empty = True
        sender.raise_after_stop()
        assert driver.snapshot()["pen_state"] == "up"
        assert driver.snapshot()["desynced"]
        assert [w for w in fake.writes if w != b"?"] == [
            b"\x18",
            b"$X\n",
            b"G21\n",
            b"G91\n",
            b"G1 Z-5 F8000\n",
            b"G90\n",
        ]
        assert "Положение потеряно" in sender.snapshot()["error"]
    finally:
        driver.disconnect()


def test_sheet_sender_exclusive_against_disconnect_and_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.app.plotter.sheet_sender import SheetSender

    fake = FakeSerial()
    fake.delay = True
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: fake)
    driver = GrblDriver(timeout=0.3)
    driver.connect("COM9")
    driver._running = True
    sender = SheetSender(driver)
    sender.start(["G1 Z0 F8000", "G0 X1.00 Y1.00 F5000"])
    try:
        deadline = time.monotonic() + 2
        while b"G1 Z0 F8000\n" not in fake.writes and time.monotonic() < deadline:
            time.sleep(0.005)
        # Connection is not closed behind the sender even if the ACK is still pending.
        with pytest.raises(GrblError, match="остановите"):
            driver.disconnect()
        assert not fake.closed
    finally:
        if sender._thread:
            sender._thread.join(6)
        driver.disconnect()


def test_pdf_review_to_existing_sheet_sender(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import UTC, datetime

    import fitz

    from backend.app.api.routes import plotter
    from backend.app.plotter.sheet_calibration import Corners, MachinePoint, SheetCalibration
    from backend.app.plotter.sheet_sender import SheetJobSession

    fake = FakeSerial()
    fake.x = fake.y = 1
    fake.wco = (0, 0, 0)
    driver = GrblDriver(timeout=0.3)
    monkeypatch.setattr(grbl, "_open_serial", lambda port, baud: fake)
    monkeypatch.setattr(plotter, "driver", driver)
    monkeypatch.setattr(plotter, "sheet_job", SheetJobSession())
    calibration = SheetCalibration(
        sheetWidthMm=210,
        sheetHeightMm=297,
        port="COM9",
        createdAt=datetime.now(UTC),
        corners=Corners(
            bl=MachinePoint(x=1, y=1),
            br=MachinePoint(x=211, y=1),
            tl=MachinePoint(x=1, y=298),
            tr=MachinePoint(x=211, y=298),
        ),
    )
    monkeypatch.setattr(plotter, "load_calibration", lambda: calibration)
    doc = fitz.open()
    page = doc.new_page(width=210 * 72 / 25.4, height=297 * 72 / 25.4)
    shape = page.new_shape()
    shape.draw_line((20, 30), (40, 35))
    shape.finish(color=(0.1, 0.2, 0.6), closePath=False)
    shape.commit()
    doc.new_page(width=210 * 72 / 25.4, height=297 * 72 / 25.4)
    pdf = doc.tobytes()
    doc.close()
    driver.connect("COM9")
    try:
        driver.read_settings()
        driver.install_calibration("G1 Z0 F8000", "G1 Z5 F8000")
        assert (
            client.post("/api/plotter/sheet/pdf/info", files={"file": ("test.pdf", pdf)}).json()["pages"] == 2
        )
        trace = client.post(
            "/api/plotter/sheet/pdf/trace",
            files={"file": ("test.pdf", pdf)},
            data={"page_number": "1", "mode": "vector"},
        )
        assert trace.status_code == 200, trace.text
        result = trace.json()
        assert result["count"] == 1 and result["image"]
        token = result["id"]
        before = len(fake.writes)
        assert client.post("/api/plotter/sheet/pdf/prepare", json={"trace_id": token}).status_code == 400
        assert (
            client.post(
                "/api/plotter/sheet/pdf/prepare", json={"trace_id": token, "reviewed": True}
            ).status_code
            == 200
        )
        assert b"G92 X0 Y0\n" not in fake.writes[before:]
        assert client.post("/api/plotter/sheet/confirm", json={"confirmed": True}).status_code == 200
        sender = plotter.sheet_job.sender
        assert sender is not None and sender._thread is not None
        sender._thread.join(5)
        assert sender.snapshot()["state"] == "completed"
        writes = fake.writes[before:]
        assert b"G92 X0 Y0\n" in writes
        assert any(w.startswith(b"G0 X7.06 Y286.42") for w in writes)
        assert all(len(w.strip()) <= 79 and b"M3" not in w and b"M5" not in w for w in writes)
        blank = client.post(
            "/api/plotter/sheet/pdf/trace",
            files={"file": ("test.pdf", pdf)},
            data={"page_number": "2", "mode": "vector"},
        ).json()
        assert blank["count"] == 0
        assert (
            client.post(
                "/api/plotter/sheet/pdf/prepare", json={"trace_id": blank["id"], "reviewed": True}
            ).status_code
            == 409
        )
    finally:
        driver.disconnect()
