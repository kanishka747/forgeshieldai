"""
Double JPEG Compression Detector (DCT Histogram & Periodicity Analysis)
======================================================================
Uses NumPy + SciPy 2D-DCT over 8x8 aligned luminance blocks to inspect low-frequency
AC coefficient histograms for periodic double-quantization comb artifacts and
non-monotonicity deviations.

CRITICAL EPISTEMIC RULE:
- Returns `possible_double_compression`, `status` (`possible_double_compression`,
  `not_detected`, `inconclusive`, `not_applicable`), `confidence`, `supporting_evidence`,
  and `limitations`.
- Double JPEG compression indicates multiple compression cycles (which commonly
  happens on WhatsApp/web downloads, scans, or re-saves) and NEVER automatically
  proves malicious tampering or specific editing software.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from scipy.fft import dctn

# Low-frequency zigzag AC positions (row, col) in 8x8 block most sensitive to double quantization
_TARGET_AC_POSITIONS: list[tuple[int, int]] = [
    (0, 1), (1, 0),
    (2, 0), (1, 1), (0, 2),
    (0, 3), (1, 2), (2, 1), (3, 0),
]


def _extract_8x8_luma_dct(gray_u8: np.ndarray) -> np.ndarray:
    """Compute exact Type-II 2D DCT (ortho) across aligned 8x8 blocks."""
    h, w = gray_u8.shape
    h8 = (h // 8) * 8
    w8 = (w // 8) * 8
    trimmed = gray_u8[:h8, :w8].astype(np.float64) - 128.0
    # Reshape to (nb_h, 8, nb_w, 8) -> (nb_h * nb_w, 8, 8)
    blocks = trimmed.reshape(h8 // 8, 8, w8 // 8, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8)
    return dctn(blocks, type=2, norm="ortho", axes=(1, 2))


def detect_double_jpeg(file_path: str | Path) -> dict[str, Any]:
    """
    Analyze JPEG 8x8 DCT AC histograms for double-compression comb periodicity
    and non-monotonic quantization artifacts.
    """
    path = Path(file_path)
    raw_head = path.read_bytes()[:4] if path.exists() else b""

    if raw_head[:2] != b"\xff\xd8":
        return {
            "applicable": False,
            "status": "not_applicable",
            "possible_double_compression": False,
            "confidence": "none",
            "periodicity_score": 0.0,
            "monotonicity_violation_rate": 0.0,
            "supporting_evidence": ["File is not a JPEG bitstream; double-JPEG DCT histogram analysis is not applicable."],
            "limitations": [],
        }

    with Image.open(path) as img:
        qtables = getattr(img, "quantization", None) or {}
        luma_q = qtables.get(0)
        y_img = img.convert("YCbCr").split()[0]
        y_arr = np.asarray(y_img, dtype=np.uint8)

    h, w = y_arr.shape
    if h < 64 or w < 64:
        return {
            "applicable": True,
            "status": "inconclusive",
            "possible_double_compression": False,
            "confidence": "none",
            "periodicity_score": 0.0,
            "monotonicity_violation_rate": 0.0,
            "supporting_evidence": [f"Image resolution ({w}x{h}) is too small for reliable 8x8 DCT histogram statistics."],
            "limitations": ["Double JPEG detection requires >= 64x64 pixels of textured content."],
        }

    dct_blocks = _extract_8x8_luma_dct(y_arr)
    if dct_blocks.shape[0] < 64:
        return {
            "applicable": True,
            "status": "inconclusive",
            "possible_double_compression": False,
            "confidence": "none",
            "periodicity_score": 0.0,
            "monotonicity_violation_rate": 0.0,
            "supporting_evidence": ["Too few 8x8 blocks for reliable DCT histogram analysis."],
            "limitations": ["Insufficient non-flat 8x8 blocks."],
        }

    # Check if image is largely synthetic/flat graphics (near-zero AC texture)
    ac_energy = float(np.mean(np.abs(dct_blocks[:, 0, 1]) + np.abs(dct_blocks[:, 1, 0])))
    if ac_energy < 1.2:
        return {
            "applicable": True,
            "status": "inconclusive",
            "possible_double_compression": False,
            "confidence": "none",
            "periodicity_score": 0.0,
            "monotonicity_violation_rate": 0.0,
            "supporting_evidence": ["Low AC texture energy (mostly uniform/synthetic regions); DCT histogram cannot reliably distinguish single vs double JPEG."],
            "limitations": ["Flat/graphic images naturally lack Laplacian AC tails needed for DCT comb analysis."],
        }

    periodicity_scores: list[float] = []
    violation_rates: list[float] = []
    comb_modes: list[str] = []

    for r, c in _TARGET_AC_POSITIONS:
        coeffs = dct_blocks[:, r, c]
        q_step = float(luma_q[r * 8 + c]) if (luma_q and len(luma_q) == 64) else 8.0
        q_step = max(1.0, q_step)

        # Quantize spatial DCT values onto integer grid implied by current table step
        q_coeffs = np.round(coeffs / q_step).astype(np.int32)
        non_zero = q_coeffs[(q_coeffs != 0) & (np.abs(q_coeffs) <= 24)]
        if non_zero.size < 120:
            continue

        # Positive & negative side magnitudes for integer bins 1..20
        mags = np.abs(non_zero)
        hist = np.bincount(mags, minlength=22)[1:21].astype(np.float64)
        total = float(hist.sum())
        if total < 80:
            continue

        # 1. Monotonicity violation: under single-JPEG Laplacian decay, H[k] >= H[k+1]
        #    allowing tiny sampling jitter (~2 + 0.08*H[k])
        violations = 0
        checks = 0
        for k in range(min(12, len(hist) - 1)):
            if hist[k] + hist[k + 1] < 10:
                continue
            checks += 1
            margin = max(2.5, 0.14 * hist[k])
            if hist[k + 1] > hist[k] + margin:
                violations += 1
        viol_rate = (violations / checks) if checks >= 4 else 0.0
        violation_rates.append(viol_rate)

        # 2. Spectral comb periodicity on detrended non-zero histogram (bins 1..20)
        smooth = np.convolve(hist, np.ones(3) / 3.0, mode="same")
        residual = hist - smooth
        fft_mag = np.abs(np.fft.rfft(residual))
        if fft_mag.size > 3 and np.mean(fft_mag[1:]) > 1e-6:
            peak_ratio = float(np.max(fft_mag[2:]) / (np.median(fft_mag[1:]) + 1e-6))
        else:
            peak_ratio = 0.0
        periodicity_scores.append(peak_ratio)

        # Check alternating even/odd zero-valley signature (classic Q1 > Q2 recompression comb)
        evens = np.mean(hist[1::2])
        odds = np.mean(hist[0::2])
        if min(evens, odds) > 0:
            alt_ratio = max(evens, odds) / min(evens, odds)
            if alt_ratio >= 2.2 and (evens + odds) > 12:
                comb_modes.append(f"AC({r},{c}) even/odd ratio={alt_ratio:.2f}")

    if not periodicity_scores:
        return {
            "applicable": True,
            "status": "inconclusive",
            "possible_double_compression": False,
            "confidence": "none",
            "periodicity_score": 0.0,
            "monotonicity_violation_rate": 0.0,
            "supporting_evidence": ["Insufficient populated non-zero AC bins (heavy quantization or flat content); double-JPEG status is inconclusive."],
            "limitations": ["Quantization too coarse or image texture too sparse for DCT histogram decision."],
        }

    mean_periodicity = round(float(np.mean(periodicity_scores)), 3)
    mean_violation = round(float(np.mean(violation_rates)) if violation_rates else 0.0, 3)

    # Conservative decision logic: require corroborated histogram comb / non-monotonicity
    # Single clean JPEG photos occasionally hit mild jitter (~0.10-0.18 violation); double compression
    # with distinct Q1/Q2 shifts creates repeated non-monotonic spikes across multiple AC modes.
    strong_signal = (mean_violation >= 0.28 and mean_periodicity >= 2.6) or (len(comb_modes) >= 2 and mean_violation >= 0.22)
    moderate_signal = (mean_violation >= 0.19 and mean_periodicity >= 2.2) or len(comb_modes) >= 2

    evidence: list[str] = [
        f"Evaluated {len(periodicity_scores)} low-frequency 8x8 AC modes: mean DCT periodicity={mean_periodicity:.2f}, monotonicity violation rate={mean_violation:.2f}."
    ]
    if comb_modes:
        evidence.append("Periodic histogram comb alternation observed in " + ", ".join(comb_modes[:3]) + ".")

    limitations = [
        "Double JPEG traces occur in benign re-saves (camera -> messaging/social download -> upload) as well as edited workflows; never treated alone as proof of tampering.",
        "If Q1 == Q2 or a subtle edit occurred at identical quantization tables, double compression may go undetected (false negative).",
    ]

    if strong_signal:
        return {
            "applicable": True,
            "status": "possible_double_compression",
            "possible_double_compression": True,
            "confidence": "high" if mean_violation >= 0.36 else "medium",
            "periodicity_score": mean_periodicity,
            "monotonicity_violation_rate": mean_violation,
            "supporting_evidence": evidence + ["Multiple AC histograms violate smooth single-JPEG Laplacian decay, consistent with prior JPEG quantization stage(s)."],
            "limitations": limitations,
        }

    if moderate_signal:
        return {
            "applicable": True,
            "status": "inconclusive",
            "possible_double_compression": False,
            "confidence": "low",
            "periodicity_score": mean_periodicity,
            "monotonicity_violation_rate": mean_violation,
            "supporting_evidence": evidence + ["Weak/borderline AC histogram irregularity; classified conservatively as inconclusive rather than asserting double compression."],
            "limitations": limitations,
        }

    return {
        "applicable": True,
        "status": "not_detected",
        "possible_double_compression": False,
        "confidence": "medium",
        "periodicity_score": mean_periodicity,
        "monotonicity_violation_rate": mean_violation,
        "supporting_evidence": evidence + ["AC coefficient distributions show smooth monotonic decay without periodic double-quantization valleys."],
        "limitations": limitations,
    }
