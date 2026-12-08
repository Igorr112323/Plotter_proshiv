from pathlib import Path

import cv2
import numpy as np
import pytest

from backend.app.handwriting.photo_matcher import decode_photo, extract_ink_mask


def test_real_document_uses_blue_ink() -> None:
    image = decode_photo(Path("samples/filled.pdf").read_bytes())
    mask, kind = extract_ink_mask(image)
    assert kind == "blue"
    assert np.count_nonzero(mask) > 1000
    assert mask.shape == image.shape[:2]


def test_empty_and_bad_data() -> None:
    with pytest.raises(ValueError, match="изображение"):
        decode_photo(b"bad")
    blank = np.full((300, 300, 3), 255, np.uint8)
    with pytest.raises(ValueError, match="мало чернил"):
        extract_ink_mask(blank)


def test_black_fallback_and_blue_excludes_print() -> None:
    page = np.full((200, 500, 3), 255, np.uint8)
    cv2.putText(page, "PRINT", (10, 80), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 2)
    cv2.putText(page, "ink", (10, 160), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (156, 66, 40), 2)
    mask, kind = extract_ink_mask(page)
    assert kind == "blue"
    assert not np.any(mask[:90])
    assert np.count_nonzero(mask[90:]) > 100
    page[90:] = 255
    mask, kind = extract_ink_mask(page)
    assert kind == "dark"
    assert np.count_nonzero(mask[:90]) > 100


def test_matching_three_distorted_profiles_and_real_clone(tmp_path: Path) -> None:
    from backend.app.handwriting.photo_matcher import (
        clone_style_from_photo,
        extract_photo_style_features,
        match_saved_profiles,
        render_reference,
    )
    from backend.app.services.handwriting.models import HandwritingProfile, StyleParams
    from backend.app.services.handwriting.registry import ProfileRegistry

    registry = ProfileRegistry(tmp_path / "profiles.db")
    profiles = []
    for i, (slant, aspect, height, hurry) in enumerate(
        [
            (-5, 0.7, 1.5, 0.1),
            (2, 0.8, 2, 0.3),
            (8, 1, 2.4, 0.5),
            (15, 1.2, 3, 0.7),
            (22, 1.3, 1.7, 0.9),
            (28, 0.9, 2.8, 0.2),
        ]
    ):
        p = HandwritingProfile(
            id=str(i),
            name=str(i),
            seed=123 + i,
            status="committed",
            base_pack_id="scan_student",
            style=StyleParams(slant_deg=slant, aspect_ratio=aspect, x_height_mm=height, hurry=hurry),
        )
        registry._save(p)
        profiles.append(p)
    for p in (profiles[0], profiles[2], profiles[4]):
        raw, _ = render_reference(p)
        image = decode_photo(raw)
        h, w = image.shape[:2]
        matrix = cv2.getRotationMatrix2D((w / 2, h / 2), 3, 1)
        image = cv2.warpAffine(image, matrix, (w, h), borderValue=(255, 255, 255))
        image = np.uint8(
            np.clip(
                image * np.linspace(0.65, 1, w)[None, :, None]
                + np.random.default_rng(1).normal(0, 1, image.shape),
                0,
                255,
            )
        )
        image = cv2.GaussianBlur(image, (3, 3), 0.6)
        _, encoded = cv2.imencode(".png", image)
        result = match_saved_profiles(extract_photo_style_features(encoded.tobytes()), registry)
        assert p.id in [candidate["profile_id"] for candidate in result["candidates"][:2]]
    features = extract_photo_style_features(Path("samples/filled.pdf").read_bytes())
    assert features["ink_kind"] == "blue" and 0 < features["slant_deg"] <= 28
    result = clone_style_from_photo(features, "Реальный образец", registry, "scan_student")
    profile = result["profile"]
    assert (profile["pen_width_mm"], profile["ink_color"], profile["ink_opacity"]) == (0.225, "#28429C", 0.88)
    assert registry.get(profile["id"]) is not None
    registry.close()


def test_fallback_warning_and_api_errors(client) -> None:
    from backend.app.handwriting.photo_matcher import DARK_WARNING, extract_photo_style_features

    page = np.full((200, 500, 3), 255, np.uint8)
    cv2.putText(page, "some words", (10, 90), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 2)
    _, image = cv2.imencode(".png", page)
    assert DARK_WARNING in extract_photo_style_features(image.tobytes())["warnings"]
    response = client.post("/api/handwriting/match-photo", files={"file": ("bad.png", b"bad", "image/png")})
    assert response.status_code == 422 and "изображение" in response.json()["detail"]


def test_explicit_reuse_recorded(client) -> None:
    from backend.app.services.handwriting.models import GenerateProfileRequest
    from backend.app.services.handwriting.registry import get_profile_registry

    reg = get_profile_registry()
    profile = reg.generate(GenerateProfileRequest(name="Для повтора", seed=889)).profile
    result = client.post(f"/api/handwriting/profiles/{profile.id}/select-reuse")
    assert result.status_code == 200 and result.json()["explicit_reuse"] is True
    assert reg.usage(profile.id)[0].action == "explicit_reuse"
    next_profile = reg.generate(GenerateProfileRequest(seed=890)).profile
    assert next_profile.id != profile.id
