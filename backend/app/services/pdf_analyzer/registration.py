"""Fast digital-pair check + ORB RANSAC + pyramid ECC registration (filled -> blank)."""

from __future__ import annotations

import time

import cv2
import numpy as np

from backend.app.services.pdf_analyzer.models import RegistrationResult
from backend.app.services.pdf_analyzer.render import PageRender


def _resize_cap(img: np.ndarray, max_side: int) -> tuple[np.ndarray, float]:
    h, w = img.shape[:2]
    scale = min(1.0, max_side / max(h, w))
    if scale >= 1.0:
        return img, 1.0
    resized = cv2.resize(
        img, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA
    )
    return resized, scale


def _gradient_unit(gray: np.ndarray) -> np.ndarray:
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    gx = cv2.Sobel(blur, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(blur, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    peak = float(np.percentile(mag, 99.5)) + 1e-6
    return np.clip(mag / peak, 0.0, 1.0).astype(np.float32)


def _edge_ncc(a: np.ndarray, b: np.ndarray) -> float:
    h, w = a.shape[:2]
    my, mx = int(h * 0.03), int(w * 0.03)
    ac = a[my : h - my, mx : w - mx].astype(np.float64)
    bc = b[my : h - my, mx : w - mx].astype(np.float64)
    ac -= ac.mean()
    bc -= bc.mean()
    denom = float(np.sqrt(np.sum(ac * ac) * np.sum(bc * bc))) + 1e-9
    return float(np.sum(ac * bc) / denom)


def _warp_filled_to_blank(
    filled_rgb: np.ndarray, matrix_2x3_or_3x3: np.ndarray, out_w: int, out_h: int
) -> np.ndarray:
    """Warp with forward ``filled -> blank`` matrix (default OpenCV warpPerspective)."""
    m = np.asarray(matrix_2x3_or_3x3, dtype=np.float64)
    if m.shape == (2, 3):
        m = np.vstack([m, [0.0, 0.0, 1.0]])
    return cv2.warpPerspective(
        filled_rgb,
        m,
        (out_w, out_h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )


def _physical_params(
    matrix: np.ndarray, width_px: int, height_px: int, px_per_mm: float
) -> tuple[float, float, float, float, float]:
    m = np.asarray(matrix, dtype=np.float64)
    if m.shape == (2, 3):
        m = np.vstack([m, [0.0, 0.0, 1.0]])
    step_px = 10.0 * px_per_mm
    cx, cy = width_px / 2.0, height_px / 2.0
    pts = np.array([[[cx, cy]], [[cx + step_px, cy]], [[cx, cy + step_px]]], dtype=np.float64)
    warped = cv2.perspectiveTransform(pts, m)[:, 0, :]
    vx = (warped[1] - warped[0]) / step_px
    vy = (warped[2] - warped[0]) / step_px
    scale_x = float(np.hypot(vx[0], vx[1]))
    scale_y = float(np.hypot(vy[0], vy[1]))
    rot_deg = float(np.degrees(np.arctan2(vx[1], vx[0])))
    dx_mm = float((warped[0][0] - cx) / px_per_mm)
    dy_mm = float((warped[0][1] - cy) / px_per_mm)
    return round(dx_mm, 4), round(dy_mm, 4), round(scale_x, 6), round(scale_y, 6), round(rot_deg, 4)


def _plausible_affine(m: np.ndarray) -> bool:
    a = m[:2, :2]
    sx = float(np.hypot(a[0, 0], a[1, 0]))
    sy = float(np.hypot(a[0, 1], a[1, 1]))
    rot = abs(float(np.degrees(np.arctan2(a[1, 0], a[0, 0]))))
    return 0.90 <= sx <= 1.10 and 0.90 <= sy <= 1.10 and rot <= 10.0


def align_filled_to_blank(
    blank: PageRender,
    filled_rgb: np.ndarray,
    force_full: bool = False,
) -> tuple[np.ndarray, RegistrationResult]:
    """Align ``filled_rgb`` into ``blank`` pixel/mm frame and report physical transform."""
    t0 = time.perf_counter()
    out_h, out_w = blank.gray.shape
    in_h, in_w = filled_rgb.shape[:2]
    px_per_mm = blank.px_per_mm

    # Resize to same physical mm grid if pixel dimensions differ (e.g. 300 vs 324 DPI)
    if (in_w, in_h) != (out_w, out_h):
        filled_rgb = cv2.resize(filled_rgb, (out_w, out_h), interpolation=cv2.INTER_AREA)
    filled_gray = cv2.cvtColor(filled_rgb, cv2.COLOR_RGB2GRAY)

    b_small, scale = _resize_cap(blank.gray, 960)
    f_small, _ = _resize_cap(filled_gray, 960)
    b_f = b_small.astype(np.float32)
    f_f = f_small.astype(np.float32)
    window = cv2.createHanningWindow((b_small.shape[1], b_small.shape[0]), cv2.CV_32F)
    (shift_x_s, shift_y_s), phase_resp = cv2.phaseCorrelate(b_f, f_f, window)
    # phaseCorrelate(a, b) returns shift to apply to `b` so it aligns with `a` (b(x - dx)).
    dx_full = shift_x_s / scale
    dy_full = shift_y_s / scale
    dx_mm = dx_full / px_per_mm
    dy_mm = dy_full / px_per_mm

    gb_small = _gradient_unit(b_small)
    gf_small = _gradient_unit(f_small)
    ncc_before = _edge_ncc(gb_small, gf_small)

    def make_result(
        method: str, matrix: np.ndarray, applied: bool, inlier_ratio: float = 0.0
    ) -> RegistrationResult:
        m3 = matrix if matrix.shape == (3, 3) else np.vstack([matrix, [0.0, 0.0, 1.0]])
        aligned = _warp_filled_to_blank(filled_rgb, m3, out_w, out_h) if applied else filled_rgb
        ga_small = _gradient_unit(_resize_cap(cv2.cvtColor(aligned, cv2.COLOR_RGB2GRAY), 960)[0])
        ncc_after = _edge_ncc(gb_small, ga_small)
        p_dx, p_dy, sx, sy, rot = _physical_params(m3, out_w, out_h, px_per_mm)
        return RegistrationResult(
            applied=applied,
            method=method,  # type: ignore[arg-type]
            dx_mm=p_dx,
            dy_mm=p_dy,
            scale_x=sx,
            scale_y=sy,
            rotation_deg=rot,
            phase_response=round(float(phase_resp), 4),
            inlier_ratio=round(float(inlier_ratio), 4),
            correlation_before=round(ncc_before, 4),
            correlation_after=round(ncc_after, 4),
            matrix_filled_to_blank=[[round(float(v), 8) for v in row] for row in m3],
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        ), aligned

    identity = np.eye(3, dtype=np.float64)

    # Fast path 1: digital pair already aligned within 0.20 mm
    if (
        not force_full
        and phase_resp >= 0.22
        and abs(dx_mm) < 0.20
        and abs(dy_mm) < 0.20
        and ncc_before >= 0.65
    ):
        result, aligned = make_result("identity", identity, applied=False)
        return aligned, result

    # Fast path 2: uniform translation up to 6 mm — verify all 4 quadrants agree (no rotation/skew)
    if not force_full and phase_resp >= 0.12 and max(abs(dx_mm), abs(dy_mm)) <= 6.0:
        h_s, w_s = b_small.shape
        quad_shifts: list[tuple[float, float]] = []
        for qy in (0, h_s // 2):
            for qx in (0, w_s // 2):
                qb = b_f[qy : qy + h_s // 2, qx : qx + w_s // 2]
                qf = f_f[qy : qy + h_s // 2, qx : qx + w_s // 2]
                qw = cv2.createHanningWindow((qb.shape[1], qb.shape[0]), cv2.CV_32F)
                (qx_s, qy_s), qresp = cv2.phaseCorrelate(qb, qf, qw)
                if qresp >= 0.08:
                    quad_shifts.append((qx_s - shift_x_s, qy_s - shift_y_s))
        spread_mm = max(
            (float(np.hypot(sx, sy)) / scale / px_per_mm for sx, sy in quad_shifts),
            default=99.0,
        )
        trans = np.array([[1.0, 0.0, -dx_full], [0.0, 1.0, -dy_full], [0.0, 0.0, 1.0]])
        if spread_mm <= 0.35:
            result, aligned = make_result("phase_translation", trans, applied=True)
            if result.correlation_after >= ncc_before - 0.01:
                return aligned, result

    # Full path: ORB keypoints + RANSAC affine, refined by ECC on gradient pyramid
    orb = cv2.ORB_create(nfeatures=4500, fastThreshold=12)
    b_orb, orb_scale = _resize_cap(blank.gray, 1200)
    f_orb, _ = _resize_cap(filled_gray, 1200)
    kp_b, desc_b = orb.detectAndCompute(b_orb, None)
    kp_f, desc_f = orb.detectAndCompute(f_orb, None)

    m_init_orb: np.ndarray | None = None
    inlier_ratio = 0.0
    use_homography = False
    if desc_b is not None and desc_f is not None and len(kp_b) >= 12 and len(kp_f) >= 12:
        matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        knn = matcher.knnMatch(desc_f, desc_b, k=2)  # query=filled, train=blank => filled -> blank
        good = [m for pair in knn if len(pair) == 2 for m, n in [pair] if m.distance < 0.75 * n.distance]
        if len(good) >= 16:
            src = np.float32([kp_f[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
            dst = np.float32([kp_b[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
            m_aff, inliers = cv2.estimateAffine2D(
                src, dst, method=cv2.RANSAC, ransacReprojThreshold=2.5, maxIters=3000
            )
            if m_aff is not None and inliers is not None and _plausible_affine(m_aff):
                inlier_ratio = float(inliers.sum()) / len(good)
                if inlier_ratio >= 0.15:
                    m_init_orb = m_aff.astype(np.float32)
            if m_init_orb is None:
                h_mat, h_inliers = cv2.findHomography(src, dst, cv2.RANSAC, 3.0)
                if h_mat is not None and h_inliers is not None:
                    ratio = float(h_inliers.sum()) / len(good)
                    if ratio >= 0.20:
                        m_init_orb = h_mat.astype(np.float32)
                        inlier_ratio = ratio
                        use_homography = True

    if m_init_orb is None:
        if max(abs(dx_mm), abs(dy_mm)) <= 15.0 and phase_resp >= 0.08:
            trans = np.array([[1.0, 0.0, -dx_full], [0.0, 1.0, -dy_full], [0.0, 0.0, 1.0]])
            result, aligned = make_result("phase_translation", trans, applied=True)
            if result.correlation_after > ncc_before:
                return aligned, result
        result, aligned = make_result("failed_fallback_identity", identity, applied=False)
        return aligned, result

    # Rescale ORB matrix from ORB pyramid coords -> full-res coords
    s_mat = np.diag([1.0 / orb_scale, 1.0 / orb_scale, 1.0])
    inv_s = np.linalg.inv(s_mat)
    if m_init_orb.shape == (2, 3):
        m_full = s_mat @ np.vstack([m_init_orb, [0.0, 0.0, 1.0]]) @ inv_s
    else:
        m_full = s_mat @ m_init_orb @ inv_s
    m_full = (m_full / m_full[2, 2]).astype(np.float64)

    best_result, best_aligned = make_result(
        "orb_homography" if use_homography else "orb_affine", m_full, True, inlier_ratio
    )

    # ECC refinement at capped resolution (fast & robust against handwriting outliers)
    try:
        b_grad_ecc, es = _resize_cap(_gradient_unit(blank.gray), 900)
        f_grad_ecc, _ = _resize_cap(_gradient_unit(filled_gray), 900)
        se = np.diag([es, es, 1.0])
        # findTransformECC(template=blank, input=filled) estimates W: blank -> filled
        m_ecc_init_f2b = se @ m_full @ np.linalg.inv(se)
        m_ecc_init_b2f = np.linalg.inv(m_ecc_init_f2b)
        motion = cv2.MOTION_HOMOGRAPHY if use_homography else cv2.MOTION_AFFINE
        warp_ecc = (
            m_ecc_init_b2f[:2, :].astype(np.float32)
            if motion == cv2.MOTION_AFFINE
            else m_ecc_init_b2f.astype(np.float32)
        )
        criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 150, 1e-6)
        _, refined = cv2.findTransformECC(b_grad_ecc, f_grad_ecc, warp_ecc, motion, criteria, None, 5)
        if motion == cv2.MOTION_AFFINE:
            if not _plausible_affine(refined):
                raise cv2.error("implausible ECC affine")
            m_ref_b2f_small = np.vstack([refined, [0.0, 0.0, 1.0]])
        else:
            m_ref_b2f_small = refined / refined[2, 2]
        m_ref_small = np.linalg.inv(m_ref_b2f_small)  # back to filled -> blank
        m_ref_full = np.linalg.inv(se) @ m_ref_small @ se
        m_ref_full /= m_ref_full[2, 2]
        ecc_result, ecc_aligned = make_result(
            "orb_ecc_homography" if use_homography else "orb_ecc_affine",
            m_ref_full,
            True,
            inlier_ratio,
        )
        if ecc_result.correlation_after >= best_result.correlation_after:
            best_result, best_aligned = ecc_result, ecc_aligned
    except (cv2.error, np.linalg.LinAlgError, ValueError):
        pass

    best_result.elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return best_aligned, best_result
