from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.app.plotter.sheet_calibration import (
    CORNER_ORDER,
    Corners,
    MachinePoint,
    SheetCalibration,
    geometry_issues,
    load_calibration,
    reset_calibration,
    save_calibration,
)
from backend.app.plotter.sheet_plan import build_sheet_plan


def rotated(angle: float = 0, *, mirrored: bool = False) -> SheetCalibration:
    a = math.radians(angle)

    def pt(x: float, y: float) -> MachinePoint:
        if mirrored:
            x = -x
        return MachinePoint(x=12 + x * math.cos(a) - y * math.sin(a), y=6 + x * math.sin(a) + y * math.cos(a))

    return SheetCalibration(
        sheetWidthMm=210,
        sheetHeightMm=297,
        corners=Corners(bl=pt(0, 0), br=pt(210, 0), tl=pt(0, 297), tr=pt(210, 297)),
        createdAt=datetime.now(UTC),
        port="COM9",
    )


def test_corner_order_and_bilinear_rotated_mirrored() -> None:
    assert CORNER_ORDER == ("bl", "br", "tl", "tr")
    for angle in (0, 5, 10, -10):
        for mirrored in (False, True):
            c = rotated(angle, mirrored=mirrored)
            assert c.work_offset(0, 0) == pytest.approx((0, 0))
            for x, y, corner in ((210, 0, c.corners.br), (0, 297, c.corners.tl), (210, 297, c.corners.tr)):
                p = c.machine_point(x, y)
                assert (p.x, p.y) == pytest.approx((corner.x, corner.y))
            center = c.machine_point(105, 148.5)
            assert center.x == pytest.approx(
                sum(p.x for p in (c.corners.bl, c.corners.br, c.corners.tl, c.corners.tr)) / 4
            )
            assert center.y == pytest.approx(
                sum(p.y for p in (c.corners.bl, c.corners.br, c.corners.tl, c.corners.tr)) / 4
            )


def test_skew_quadrilateral_and_invalid_geometry() -> None:
    c = rotated()
    skew = c.model_copy(update={"corners": c.corners.model_copy(update={"tr": MachinePoint(x=225, y=300)})})
    valid = SheetCalibration.model_validate(skew.model_dump())
    assert valid.machine_point(210, 297).x == 225
    crossed = c.corners.model_copy(update={"tr": c.corners.br, "br": c.corners.tr})
    issues = geometry_issues(crossed, 210, 297)
    assert any("угол" in error.lower() or "углы" in error.lower() for error in issues)
    with pytest.raises(ValidationError, match="четырёхугольник"):
        SheetCalibration.model_validate({**c.model_dump(), "corners": crossed.model_dump()})
    bad_length = c.corners.model_copy(update={"br": MachinePoint(x=50, y=6)})
    assert any("BL–BR" in issue for issue in geometry_issues(bad_length, 210, 297))
    for x, y in ((-0.01, 0), (210.01, 0), (0, -1), (0, float("nan"))):
        with pytest.raises(ValueError, match="пределами"):
            c.machine_point(x, y)


def test_calibration_atomic_roundtrip_corrupt_and_reset(tmp_path: Path) -> None:
    path = tmp_path / "profile" / "calibration.json"
    assert load_calibration(path) is None
    cal = rotated(7)
    save_calibration(cal, path)
    assert load_calibration(path) == cal
    path.write_text('{"version":1,"corners":', encoding="utf-8")
    assert load_calibration(path) is None
    reset_calibration(path)
    assert not path.exists()


def test_offline_plan_flips_y_and_preserves_pen_invariant() -> None:
    cal = rotated()
    # Editor's top-left (0,0) is sheet TL. BL becomes work offset (0,0).
    plan = build_sheet_plan(cal, [[(0, 0), (2, 0)], [(10, 297), (10, 296)]])
    assert plan[:4] == ["G21", "G90", "G1 Z0 F8000", "G0 X0.00 Y297.00 F5000"]
    assert "G0 X10.00 Y0.00 F5000" in plan
    assert plan[-2:] == ["G1 Z0 F8000", "G0 X0.00 Y0.00 F5000"]
    pen_is_up = False
    for line in plan:
        assert line and line.isascii() and len(line) <= 79 and "\n" not in line
        if line == "G1 Z0 F8000":
            pen_is_up = True
        elif line == "G1 Z5 F8000":
            pen_is_up = False
        elif line.startswith("G0 "):
            assert pen_is_up
    with pytest.raises(ValueError, match="пределы"):
        build_sheet_plan(cal, [[(0, 0), (211, 0)]])
    with pytest.raises(ValueError, match="Нет штрихов"):
        build_sheet_plan(cal, [])
    with pytest.raises(ValueError, match="Z0 и Z5"):
        build_sheet_plan(cal.model_copy(update={"penUpZ": 2}), [[(0, 0)]])


def test_offline_plan_rotation_compensates_calibrated_geometry() -> None:
    c = rotated(10)
    plan = build_sheet_plan(c, [[(20, 277), (30, 277)]])
    travel = next(line for line in plan if line.startswith("G0 X") and line != "G0 X0.00 Y0.00 F5000")
    x, y = c.work_offset(20, 20)
    assert travel == f"G0 X{x:.2f} Y{y:.2f} F5000"


def test_editor_preview_and_machine_coordinates_share_single_y_inversion(client: object) -> None:
    from fastapi.testclient import TestClient

    assert isinstance(client, TestClient)
    c = rotated(10)
    save_calibration(c)
    editor = {
        "activePageId": "p",
        "pages": [
            {
                "id": "p",
                "name": "A4",
                "guides": [],
                "layers": [
                    {
                        "id": "l",
                        "name": "Line",
                        "type": "line",
                        "visible": True,
                        "locked": False,
                        "points": [{"x": 20, "y": 30}, {"x": 21, "y": 30}],
                        "arrow": False,
                    }
                ],
            }
        ],
    }
    response = client.post("/api/plotter/sheet/preview", json={"editor": editor})
    assert response.status_code == 200
    result = response.json()
    assert result["strokes"][0][0] == [20, 30]  # preview is editor coordinates, Y down
    assert result["work_offsets"][0][0] == pytest.approx(c.work_offset(20, 297 - 30))
    expected_x, expected_y = result["work_offsets"][0][0]
    assert build_sheet_plan(c, [[(20, 30), (21, 30)]])[3] == f"G0 X{expected_x:.2f} Y{expected_y:.2f} F5000"


@pytest.mark.parametrize("angle", [5, 10])
def test_rotated_a4_height_exceeds_specified_300mm_machine_envelope(angle: int) -> None:
    radians = math.radians(angle)
    required_height = 210 * math.sin(radians) + 297 * math.cos(radians)
    assert required_height > 300  # geometric conflict, independent of translation or controller settings


def test_machine_envelope_zero_and_five_degrees() -> None:
    from backend.app.plotter.sheet_calibration import sheet_machine_fit

    flat = rotated()
    # Move a 210×297 sheet to machine origin: fits the full 300×300 envelope.
    points = Corners(
        bl=MachinePoint(x=0, y=0),
        br=MachinePoint(x=210, y=0),
        tl=MachinePoint(x=0, y=297),
        tr=MachinePoint(x=210, y=297),
    )
    assert sheet_machine_fit(points, "MPos", None)["fits"] is True
    rotated_points = rotated(5).corners
    result = sheet_machine_fit(rotated_points, "MPos", None)
    assert not result["fits"]
    assert result["angleDegrees"] == pytest.approx(5)
    assert result["heightMm"] == pytest.approx(314.1725, abs=0.001)
    assert "300×300" in str(result["message"]) and "0,8°" in str(result["message"])
    assert sheet_machine_fit(flat.corners, "MPos", None)["fits"] is False  # placement also matters
    translated = Corners.model_validate(
        {name: {"x": getattr(points, name).x - 5, "y": getattr(points, name).y - 5} for name in CORNER_ORDER}
    )
    assert sheet_machine_fit(translated, "WPos", MachinePoint(x=5, y=5))["fits"] is True


def test_a4_height_cannot_fit_between_two_2mm_jog_margins() -> None:
    assert 297 > 300 - 2 * 2
