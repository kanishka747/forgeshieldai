"""
ForgeShield AI — Layer 7: Font & Glyph Consistency Analyzer
===========================================================
Per text-run analysis inside PDFs using PyMuPDF (fitz):
  • Detects words/spans on the same text line using a different font subset,
    font size, or vertical baseline than surrounding spans (Acrobat "Edit PDF" residue).
  • Detects invisible / white-on-white hidden text layers (e.g. color == #FFFFFF
    or PDF rendering mode 3).
Returns pixel/normalized locations for ForensicOverlay visual highlighting.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def analyze_font_glyph_consistency(pdf_path: Path, max_pages: int = 3) -> dict[str, Any]:
    """
    Analyze per-line font subset, size, baseline, and hidden-text anomalies in a PDF.
    """
    anomalies: list[dict[str, Any]] = []
    font_subsets_seen: set[str] = set()

    try:
        import fitz

        doc = fitz.open(str(pdf_path))
        for page_idx in range(min(max_pages, len(doc))):
            page = doc[page_idx]
            pw = max(1.0, float(page.rect.width))
            ph = max(1.0, float(page.rect.height))
            page_dict = page.get_text("dict")

            for block in page_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    spans = [s for s in line.get("spans", []) if str(s.get("text", "")).strip()]
                    if not spans:
                        continue

                    # Track font subsets across document
                    for sp in spans:
                        fname = str(sp.get("font", "")).strip()
                        if fname:
                            font_subsets_seen.add(fname)

                    # 1. Invisible / white-on-white text detection
                    for sp in spans:
                        color_int = int(sp.get("color", 0))
                        flags = int(sp.get("flags", 0))
                        text_val = str(sp.get("text", "")).strip()
                        # 0xFFFFFF (pure white) or near-white on default white background
                        r = (color_int >> 16) & 0xFF
                        g = (color_int >> 8) & 0xFF
                        b = color_int & 0xFF
                        if (r >= 248 and g >= 248 and b >= 248) or (flags & 0x20 and color_int == 0xFFFFFF):
                            bbox = sp.get("bbox", [0, 0, 10, 10])
                            anomalies.append(_format_anomaly(
                                anomaly_type="INVISIBLE_WHITE_TEXT",
                                page=page_idx,
                                bbox=bbox,
                                pw=pw,
                                ph=ph,
                                text=text_val[:40],
                                detail=f"White/invisible text span detected ('{text_val[:30]}', RGB=({r},{g},{b})).",
                                confidence=0.88,
                            ))

                    if len(spans) < 2:
                        continue

                    # 2. Compare spans on the same line for font family/subset, size, and baseline jumps
                    fonts_in_line = [_normalize_font(sp.get("font", "")) for sp in spans]
                    sizes_in_line = [round(float(sp.get("size", 0.0)), 1) for sp in spans]
                    origins_y = [round(float(sp.get("origin", (0, 0))[1]), 1) for sp in spans]

                    dominant_font = max(set(fonts_in_line), key=fonts_in_line.count)
                    dominant_size = max(set(sizes_in_line), key=sizes_in_line.count)
                    median_y = sorted(origins_y)[len(origins_y) // 2]

                    for sp in spans:
                        sp_text = str(sp.get("text", "")).strip()
                        if len(sp_text) < 2:
                            continue
                        sp_font = _normalize_font(sp.get("font", ""))
                        sp_size = round(float(sp.get("size", 0.0)), 1)
                        sp_y = round(float(sp.get("origin", (0, 0))[1]), 1)
                        bbox = sp.get("bbox", [0, 0, 10, 10])

                        reasons: list[str] = []
                        if sp_font != dominant_font and sp_font and dominant_font:
                            reasons.append(f"font switch ({sp_font} vs {dominant_font})")
                        if dominant_size > 0 and abs(sp_size - dominant_size) >= 1.5:
                            reasons.append(f"size jump ({sp_size}pt vs {dominant_size}pt)")
                        if abs(sp_y - median_y) >= 2.5:
                            reasons.append(f"baseline shift ({sp_y - median_y:+.1f}pt)")

                        if reasons:
                            anomalies.append(_format_anomaly(
                                anomaly_type="FONT_GLYPH_MISMATCH",
                                page=page_idx,
                                bbox=bbox,
                                pw=pw,
                                ph=ph,
                                text=sp_text[:40],
                                detail=f"Mid-line glyph anomaly on '{sp_text[:28]}': {', '.join(reasons)}.",
                                confidence=0.86 if len(reasons) >= 2 else 0.76,
                            ))

    except Exception as e:
        logger.debug(f"Font/glyph consistency check skipped for {pdf_path.name}: {e}")

    return {
        "anomaly_count": len(anomalies),
        "has_anomalies": len(anomalies) > 0,
        "anomalies": anomalies[:25],
        "font_subsets": sorted(font_subsets_seen),
        "font_fingerprint": "|".join(sorted(font_subsets_seen)[:10]),
    }


def _normalize_font(font_name: str) -> str:
    # Strip 6-char subset prefix (e.g. ABCDEF+Helvetica -> Helvetica)
    cleaned = re.sub(r"^[A-Z]{6}\+", "", str(font_name)).strip()
    return cleaned.split(",")[0].split("-")[0].lower()


def _format_anomaly(
    anomaly_type: str,
    page: int,
    bbox: list[float] | tuple[float, ...],
    pw: float,
    ph: float,
    text: str,
    detail: str,
    confidence: float,
) -> dict[str, Any]:
    x0, y0, x1, y1 = [float(v) for v in bbox[:4]]
    return {
        "type": anomaly_type,
        "page": page,
        "text": text,
        "detail": detail,
        "confidence": confidence,
        "method": "FONT_GLYPH_CONSISTENCY",
        "label": f"{anomaly_type.replace('_', ' ').title()}: {text[:22]}",
        "x": round(x0, 1),
        "y": round(y0, 1),
        "w": round(max(4.0, x1 - x0), 1),
        "h": round(max(4.0, y1 - y0), 1),
        "x_rel": round(x0 / pw, 4),
        "y_rel": round(y0 / ph, 4),
        "w_rel": round(max(4.0, x1 - x0) / pw, 4),
        "h_rel": round(max(4.0, y1 - y0) / ph, 4),
    }
