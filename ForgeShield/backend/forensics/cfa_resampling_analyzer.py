"""
CFA Demosaicing, Resampling, Cropping & Screenshot Processing Analyzer
======================================================================
Optional deterministic pixel-processing analyzer producing **supporting indicators only**:
- Bayer 2x2 Color Filter Array (CFA) green-channel checkerboard residual asymmetry
- 2nd-order difference FFT resampling trace detection (interpolation periodicity)
- Non-MCU dimension / cropping cues (e.g. non-multiple of 8 or atypical framing)
- Screenshot-like characteristics (zero camera EXIF + high flat-UI pixel ratio / 72-96 DPI / screen dims)

CRITICAL EPISTEMIC RULE:
All outputs are strictly **supporting forensic indicators only**. Modern smartphone ISPs
perform multi-frame HDR/AI denoising that can mask CFA traces, PNGs/screenshots naturally
lack CFA patterns, and messaging uploads frequently resize images without tampering.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

_COMMON_SCREEN_RES = {
    (1280, 720), (1366, 768), (1440, 900), (1536, 864),
    (1600, 900), (1920, 1080), (1920, 1200), (2560, 1440),
    (2560, 1600), (3840, 2160), (1170, 2532), (1080, 2400),
    (1080, 2340), (750, 1334), (828, 1792),
}


def analyze_cfa_and_processing(
    file_path: str | Path,
    has_camera_make_model: bool = False,
) -> dict[str, Any]:
    """
    Analyze CFA demosaicing periodicity, resampling traces, cropping cues,
    and screenshot-like image characteristics as supporting forensic indicators.
    """
    path = Path(file_path)
    with Image.open(path) as img:
        fmt = (img.format or path.suffix.lstrip(".")).upper()
        dpi = img.info.get("dpi")
        rgb = np.asarray(img.convert("RGB"), dtype=np.float64)

    h, w, _ = rgb.shape
    indicators: list[str] = []

    if h < 64 or w < 64:
        return {
            "supporting_only": True,
            "cfa_status": "inconclusive",
            "cfa_checkerboard_ratio": 1.0,
            "resampling_detected": False,
            "resampling_peak_score": 0.0,
            "cropping_indicator": False,
            "screenshot_likely": False,
            "flat_ui_ratio": 0.0,
            "indicators": [f"Image resolution ({w}x{h}) is too small for CFA/resampling spectral analysis."],
            "limitations": ["Minimum 64x64 resolution required for reliable Bayer/resampling residuals."],
        }

    # Crop center region up to 768x768 for bounded CPU cost
    cy, cx = h // 2, w // 2
    half_h, half_w = min(h // 2, 384), min(w // 2, 384)
    patch = rgb[cy - half_h : cy + half_h, cx - half_w : cx + half_w]
    g = patch[:, :, 1]
    luma = 0.299 * patch[:, :, 0] + 0.587 * g + 0.114 * patch[:, :, 2]

    # ── 1. Bayer 2x2 Green-Channel Checkerboard Residual ───────────────────
    # Bilinear prediction error: e = G(y,x) - 0.25*(N+S+E+W)
    pred = 0.25 * (g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    err = g[1:-1, 1:-1] - pred
    # Avoid flat/saturated areas where quantization dominates
    grad = np.abs(g[2:, 1:-1] - g[:-2, 1:-1]) + np.abs(g[1:-1, 2:] - g[1:-1, :-2])
    valid_mask = (grad >= 3.0) & (grad <= 120.0) & (g[1:-1, 1:-1] > 8.0) & (g[1:-1, 1:-1] < 248.0)

    yy, xx = np.indices(err.shape)
    even_mask = valid_mask & (((yy + xx) % 2) == 0)
    odd_mask = valid_mask & (((yy + xx) % 2) == 1)

    cfa_ratio = 1.0
    cfa_status = "inconclusive"
    if np.sum(even_mask) >= 300 and np.sum(odd_mask) >= 300:
        v_even = float(np.var(err[even_mask]))
        v_odd = float(np.var(err[odd_mask]))
        cfa_ratio = round(max(v_even, v_odd) / (min(v_even, v_odd) + 1e-6), 3)
        if cfa_ratio >= 1.18:
            cfa_status = "cfa_pattern_present"
            indicators.append(
                f"Supporting sensor trace: Bayer 2x2 green-channel residual asymmetry detected (ratio={cfa_ratio:.2f}), consistent with camera CFA demosaicing."
            )
        else:
            cfa_status = "weak_or_absent"
            indicators.append(
                f"Supporting processing trace: weak/absent Bayer CFA periodicity (ratio={cfa_ratio:.2f}); typical of re-encoded photos, smartphone computational HDR, screenshots, or synthetic renders."
            )
    else:
        indicators.append("Uniform/low-texture pixel regions prevent reliable CFA checkerboard measurement (inconclusive).")

    # ── 2. Resampling / Interpolation Periodicity ──────────────────────────
    # 2nd-order finite difference along X and Y reveals non-integer scaling harmonics
    d2_x = np.abs(luma[:, 2:] - 2.0 * luma[:, 1:-1] + luma[:, :-2])
    d2_y = np.abs(luma[2:, :] - 2.0 * luma[1:-1, :] + luma[:-2, :])

    def _fft_peak_score(d2: np.ndarray, axis: int) -> float:
        profile = np.mean(d2, axis=axis)
        profile = profile - np.mean(profile)
        if profile.size < 32 or np.std(profile) < 1e-5:
            return 0.0
        spec = np.abs(np.fft.rfft(profile))
        # Ignore DC and lowest 4 bins; focus on middle spatial frequencies
        lo = 5
        hi = max(lo + 4, int(spec.size * 0.92))
        band = spec[lo:hi]
        if band.size < 8:
            return 0.0
        med = float(np.median(band)) + 1e-6
        return float(np.max(band) / med)

    px = _fft_peak_score(d2_x, axis=0)
    py = _fft_peak_score(d2_y, axis=1)
    resamp_score = round(max(px, py), 2)
    # Periodic scaling peaks strongly exceed smooth natural spectrum median (>5.5x)
    # Guard against JPEG 8x8 block boundary harmonics alone (check if not purely tiny)
    resamp_detected = bool(resamp_score >= 6.5 and np.mean(d2_x) > 0.8)
    if resamp_detected:
        indicators.append(
            f"Supporting processing trace: periodic 2nd-difference spatial frequency spike (peak/median={resamp_score:.1f}), suggesting possible image resizing/resampling."
        )

    # ── 3. Cropping & Screen Characteristics ───────────────────────────────
    non_mcu_dims = (w % 8 != 0) or (h % 8 != 0)
    aspect = round(max(w, h) / max(1, min(w, h)), 3)
    unusual_crop_aspect = aspect > 2.25 or (w % 16 != 0 and h % 16 != 0 and non_mcu_dims)
    cropping_indicator = bool(non_mcu_dims and fmt == "JPEG") or bool(unusual_crop_aspect and fmt == "JPEG")
    if cropping_indicator:
        indicators.append(
            f"Supporting geometry cue: dimensions {w}x{h} (non-8x8 MCU aligned) are consistent with post-capture cropping or non-camera canvas export."
        )

    # Flat UI pixel dominance (adjacent exact-equal RGB triples)
    eq_h = np.all(patch[:, 1:, :] == patch[:, :-1, :], axis=2)
    eq_v = np.all(patch[1:, :, :] == patch[:-1, :, :], axis=2)
    flat_ui_ratio = round(float(np.mean(eq_h[:-1, :] & eq_v[:, :-1])), 3)

    is_standard_screen = (w, h) in _COMMON_SCREEN_RES or (h, w) in _COMMON_SCREEN_RES
    dpi_is_screen = False
    if isinstance(dpi, tuple) and len(dpi) >= 2:
        try:
            dpi_x = round(float(dpi[0]))
            dpi_is_screen = dpi_x in (72, 96, 120, 144, 192)
        except Exception:
            pass

    screenshot_score = 0
    if not has_camera_make_model:
        if flat_ui_ratio >= 0.28:
            screenshot_score += 2
        if fmt == "PNG" and dpi_is_screen:
            screenshot_score += 1
        if is_standard_screen:
            screenshot_score += 2
        if cfa_status == "weak_or_absent" and flat_ui_ratio >= 0.18:
            screenshot_score += 1

    screenshot_likely = screenshot_score >= 3
    if screenshot_likely:
        indicators.append(
            f"Supporting image type cue: high exact-flat pixel ratio ({flat_ui_ratio:.1%}), absent camera EXIF, and screen/PNG properties resemble a screenshot or UI capture."
        )

    limitations = [
        "CFA, resampling, cropping, and screenshot metrics are supporting indicators only — modern smartphone HDR/AI pipelines suppress Bayer residuals, and screenshots/messaging saves lack CFA traces.",
    ]

    return {
        "supporting_only": True,
        "cfa_status": cfa_status,
        "cfa_checkerboard_ratio": cfa_ratio,
        "resampling_detected": resamp_detected,
        "resampling_peak_score": resamp_score,
        "cropping_indicator": cropping_indicator,
        "screenshot_likely": screenshot_likely,
        "flat_ui_ratio": flat_ui_ratio,
        "indicators": indicators,
        "limitations": limitations,
    }
