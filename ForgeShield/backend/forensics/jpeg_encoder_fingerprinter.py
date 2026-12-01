"""
JPEG Encoder Fingerprinting via DQT, SOF, Chroma Subsampling, and Stream Markers
==============================================================================
Deterministic offline analysis of JPEG bitstream structure:
- Quantization tables (DQT) extracted via Pillow + structural JPEG marker parsing
- IJG standard quality-curve matching (Q=1..100) vs custom / non-IJG tables
- Chroma subsampling inference (4:4:4, 4:2:2, 4:2:0, grayscale) from SOF0/SOF2
- Baseline (SOF0) vs Progressive (SOF2) encoding, DRI restart markers, APP0/APP14, ICC
- Configurable fingerprint DB loaded from `config.JPEG_ENCODER_FINGERPRINT_DB`

CRITICAL EPISTEMIC RULE:
DQT and encoding markers identify *JPEG encoder families* (e.g. libjpeg/Skia/IJG
vs Adobe APP14 vs custom non-IJG), NEVER definitive proof of a specific authoring
application such as Canva or Adobe Photoshop.
"""
from __future__ import annotations

import hashlib
import json
import struct
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from config import settings


@lru_cache(maxsize=1)
def _load_fingerprint_db() -> dict[str, Any]:
    db_path = Path(settings.JPEG_ENCODER_FINGERPRINT_DB)
    if db_path.exists():
        try:
            return json.loads(db_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _ijg_scale_table(base: list[int], quality: int) -> np.ndarray:
    """Compute standard IJG quantization table for quality Q in 1..100."""
    q = max(1, min(100, int(quality)))
    scale = 5000 // q if q < 50 else 200 - 2 * q
    arr = np.array(base, dtype=np.int32)
    scaled = np.clip((arr * scale + 50) // 100, 1, 255)
    return scaled


def _parse_jpeg_markers(raw_bytes: bytes) -> dict[str, Any]:
    """Parse JPEG bitstream markers (SOF0/SOF2, APP0, APP14 Adobe, DRI, subsampling)."""
    info: dict[str, Any] = {
        "is_jpeg_stream": False,
        "sof_marker": None,
        "progressive": None,
        "chroma_subsampling": "unknown",
        "has_jfif": False,
        "has_app14_adobe": False,
        "app14_transform": None,
        "has_restart_markers": False,
        "has_icc_profile": False,
        "marker_sequence": [],
    }
    if len(raw_bytes) < 4 or raw_bytes[:2] != b"\xff\xd8":
        return info

    info["is_jpeg_stream"] = True
    pos = 2
    n = len(raw_bytes)
    seen_markers: list[str] = []

    while pos < n - 1:
        if raw_bytes[pos] != 0xFF:
            pos += 1
            continue
        while pos < n and raw_bytes[pos] == 0xFF:
            pos += 1
        if pos >= n:
            break
        marker = raw_bytes[pos]
        pos += 1

        # Standalone markers (SOI, EOI, RST0..7, TEM)
        if marker in (0x00, 0x01, 0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
            if marker == 0xD9:
                break
            continue

        if pos + 2 > n:
            break
        seg_len = struct.unpack(">H", raw_bytes[pos : pos + 2])[0]
        if seg_len < 2 or pos + seg_len > n:
            break
        seg_data = raw_bytes[pos + 2 : pos + seg_len]
        pos += seg_len

        name = f"FF{marker:02X}"
        seen_markers.append(name)

        if marker == 0xE0 and seg_data.startswith(b"JFIF\x00"):
            info["has_jfif"] = True
        elif marker == 0xE2 and seg_data.startswith(b"ICC_PROFILE\x00"):
            info["has_icc_profile"] = True
        elif marker == 0xEE and seg_data.startswith(b"Adobe") and len(seg_data) >= 12:
            info["has_app14_adobe"] = True
            info["app14_transform"] = int(seg_data[11])
        elif marker == 0xDD:
            info["has_restart_markers"] = True
        elif marker in (0xC0, 0xC1, 0xC2):
            # Start Of Frame: C0=Baseline, C1=Extended sequential, C2=Progressive
            info["sof_marker"] = "SOF2 (Progressive)" if marker == 0xC2 else (
                "SOF0 (Baseline)" if marker == 0xC0 else "SOF1 (Extended Sequential)"
            )
            info["progressive"] = bool(marker == 0xC2)
            if len(seg_data) >= 6:
                num_components = seg_data[5]
                if num_components == 1:
                    info["chroma_subsampling"] = "grayscale"
                elif num_components >= 3 and len(seg_data) >= 6 + 3 * 3:
                    # Component 1 is Y (sampling byte: high nibble H, low nibble V)
                    # Components 2 & 3 are Cb, Cr
                    y_samp = seg_data[7]
                    cb_samp = seg_data[10]
                    yh, yv = (y_samp >> 4) & 0xF, y_samp & 0xF
                    cbh, cbv = (cb_samp >> 4) & 0xF, cb_samp & 0xF
                    if cbh > 0 and cbv > 0:
                        hr = yh / cbh
                        vr = yv / cbv
                        if hr == 1 and vr == 1:
                            info["chroma_subsampling"] = "4:4:4"
                        elif hr == 2 and vr == 1:
                            info["chroma_subsampling"] = "4:2:2"
                        elif hr == 2 and vr == 2:
                            info["chroma_subsampling"] = "4:2:0"
                        elif hr == 1 and vr == 2:
                            info["chroma_subsampling"] = "4:4:0"
                        else:
                            info["chroma_subsampling"] = f"custom({yh}x{yv}:{cbh}x{cbv})"
        elif marker == 0xDA:
            # Start Of Scan — entropy-coded payload follows until EOI
            break

    info["marker_sequence"] = seen_markers[:20]
    return info


def analyze_jpeg_encoder(
    file_path: str | Path,
    has_camera_make_model: bool = False,
) -> dict[str, Any]:
    """
    Analyze JPEG quantization tables, chroma subsampling, SOF mode, and markers
    to infer possible encoder families conservatively.
    """
    path = Path(file_path)
    ext = path.suffix.lower()
    raw = path.read_bytes()

    if raw[:2] != b"\xff\xd8":
        return {
            "is_jpeg": False,
            "available": True,
            "status": "not_applicable",
            "chroma_subsampling": "not_applicable",
            "progressive": None,
            "dqt_table_count": 0,
            "dqt_hashes": {},
            "estimated_ijg_quality": None,
            "ijg_exact_match": False,
            "possible_encoder_families": [],
            "markers": {},
            "evidence": [f"File ({ext or 'binary'}) is not a JPEG bitstream; JPEG DQT encoder fingerprinting skipped."],
            "limitations": [],
        }

    markers = _parse_jpeg_markers(raw)
    db = _load_fingerprint_db()
    base_luma = db.get("standard_ijg_base_tables", {}).get("luma") or [
        16, 11, 10, 16, 24, 40, 51, 61,
        12, 12, 14, 19, 26, 58, 60, 55,
        14, 13, 16, 24, 40, 57, 69, 56,
        14, 17, 22, 29, 51, 87, 80, 62,
        18, 22, 37, 56, 68, 109, 103, 77,
        24, 35, 55, 64, 81, 104, 113, 92,
        49, 64, 78, 87, 103, 121, 120, 101,
        72, 92, 95, 98, 112, 100, 103, 99,
    ]
    base_chroma = db.get("standard_ijg_base_tables", {}).get("chroma") or [
        17, 18, 24, 47, 99, 99, 99, 99,
        18, 21, 26, 66, 99, 99, 99, 99,
        24, 26, 56, 99, 99, 99, 99, 99,
        47, 66, 99, 99, 99, 99, 99, 99,
        99, 99, 99, 99, 99, 99, 99, 99,
        99, 99, 99, 99, 99, 99, 99, 99,
        99, 99, 99, 99, 99, 99, 99, 99,
        99, 99, 99, 99, 99, 99, 99, 99,
    ]

    qtables: dict[int, list[int]] = {}
    with Image.open(path) as img:
        qtables = getattr(img, "quantization", None) or {}
        if not markers.get("has_icc_profile") and img.info.get("icc_profile"):
            markers["has_icc_profile"] = True
        if markers.get("progressive") is None and "progressive" in img.info:
            markers["progressive"] = bool(img.info.get("progressive"))

    dqt_hashes: dict[str, str] = {}
    for tid, vals in sorted(qtables.items()):
        digest = hashlib.sha256(bytes(int(v) & 0xFF for v in vals)).hexdigest()[:16]
        dqt_hashes[f"table_{tid}"] = digest

    # Match luma DQT (table 0) against standard IJG Q=1..100
    est_q: int | None = None
    best_mae: float | None = None
    ijg_exact = False
    luma_vals = qtables.get(0)
    chroma_vals = qtables.get(1)

    if luma_vals and len(luma_vals) == 64:
        luma_arr = np.array(luma_vals, dtype=np.float64)
        best_q = None
        min_mae = 1e9
        for q in range(1, 101):
            ref_l = _ijg_scale_table(base_luma, q).astype(np.float64)
            mae = float(np.mean(np.abs(luma_arr - ref_l)))
            if chroma_vals and len(chroma_vals) == 64:
                ref_c = _ijg_scale_table(base_chroma, q).astype(np.float64)
                mae = 0.7 * mae + 0.3 * float(np.mean(np.abs(np.array(chroma_vals, dtype=np.float64) - ref_c)))
            if mae < min_mae:
                min_mae = mae
                best_q = q
        est_q = best_q
        best_mae = round(min_mae, 3)
        ijg_exact = min_mae == 0.0

    # Match against custom Adobe reference tables if non-exact IJG
    adobe_dqt_match: str | None = None
    if luma_vals and len(luma_vals) == 64 and not ijg_exact:
        luma_arr = np.array(luma_vals, dtype=np.float64)
        for ref in db.get("adobe_photoshop_reference_tables", []):
            ref_arr = np.array(ref.get("luma", []), dtype=np.float64)
            if ref_arr.size == 64 and float(np.mean(np.abs(luma_arr - ref_arr))) <= 0.5:
                adobe_dqt_match = ref.get("label")
                break

    possible_families: list[dict[str, Any]] = []
    evidence: list[str] = []

    sub = markers.get("chroma_subsampling", "unknown")
    prog = markers.get("progressive")
    mode_label = "Progressive (SOF2)" if prog else ("Baseline (SOF0)" if prog is False else str(markers.get("sof_marker") or "Unknown SOF"))
    evidence.append(
        f"JPEG stream structure: {mode_label}, chroma subsampling {sub}, {len(qtables)} DQT table(s)"
        + (f", closest IJG preset Q={est_q} (MAE={best_mae})." if est_q is not None else ".")
    )

    if ijg_exact and not markers.get("has_app14_adobe"):
        possible_families.append({
            "family": "IJG / libjpeg-turbo / Skia / Chromium Family",
            "confidence": "medium",
            "basis": f"DQT tables match standard IJG quality Q={est_q} formula bit-for-bit (MAE=0.0). Shared across libjpeg, Skia, Chromium, Pillow, and web canvas encoders.",
        })
        evidence.append(f"DQT table matches standard IJG Q={est_q} curve exactly (encoder family only; non-unique to any single app).")

    if markers.get("has_app14_adobe"):
        possible_families.append({
            "family": "Adobe JPEG Encoder / APP14 Color-Transform Pipeline",
            "confidence": "medium",
            "basis": f"JPEG stream includes APP14 'Adobe' marker (color transform={markers.get('app14_transform')})"
            + (f" and non-IJG DQT close to '{adobe_dqt_match}'." if adobe_dqt_match else "."),
        })
        evidence.append(f"JPEG APP14 Adobe segment present (color transform={markers.get('app14_transform')}).")
    elif adobe_dqt_match:
        possible_families.append({
            "family": "Custom Non-IJG Quantization Table (Adobe-like curve)",
            "confidence": "low",
            "basis": f"Custom non-IJG DQT resembles '{adobe_dqt_match}', though without APP14 or XMP/EXIF software tags this is non-conclusive.",
        })
        evidence.append(f"Non-IJG quantization matrix observed (closest reference: {adobe_dqt_match}).")

    if prog and sub == "4:2:0":
        possible_families.append({
            "family": "Progressive Web / Social Re-encoder Family",
            "confidence": "low",
            "basis": "Progressive SOF2 with 4:2:0 subsampling is common across web optimizers, MozJPEG, and social/messaging CDN re-compression.",
        })

    if has_camera_make_model and prog is False and sub in ("4:2:2", "4:2:0"):
        possible_families.append({
            "family": "Camera ISP Hardware Encoder Profile",
            "confidence": "medium",
            "basis": f"Baseline SOF0 with {sub} subsampling paired with genuine hardware camera EXIF.",
        })

    if not possible_families:
        possible_families.append({
            "family": "Unclassified / Non-Standard JPEG Encoder",
            "confidence": "low",
            "basis": "Quantization profile does not uniquely match a catalogued preset.",
        })

    limitations = [
        "DQT quantization tables identify JPEG encoder libraries or quality presets (encoder families), never definitively proving whether Canva, Photoshop, or another app authored the image.",
    ]

    return {
        "is_jpeg": True,
        "available": True,
        "status": "analyzed",
        "chroma_subsampling": sub,
        "progressive": prog,
        "dqt_table_count": len(qtables),
        "dqt_hashes": dqt_hashes,
        "estimated_ijg_quality": est_q,
        "ijg_mae": best_mae,
        "ijg_exact_match": ijg_exact,
        "possible_encoder_families": possible_families,
        "markers": {
            "sof_marker": markers.get("sof_marker"),
            "has_app14_adobe": markers.get("has_app14_adobe", False),
            "app14_transform": markers.get("app14_transform"),
            "has_jfif": markers.get("has_jfif", False),
            "has_restart_markers": markers.get("has_restart_markers", False),
            "has_icc_profile": markers.get("has_icc_profile", False),
        },
        "evidence": evidence,
        "limitations": limitations,
    }
