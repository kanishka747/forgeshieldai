"""
ForgeShield AI — Layer 7a: Editor Fingerprint Scanner
====================================================
Loads backend/forensics/data/editor_signatures.json and scans:
  • PDF Info dictionary, XMP (xmp:CreatorTool, pdf:Producer, xmpMM:History,
    xmpMM:DerivedFrom, photoshop:History), PieceInfo/AIPrivateData streams,
    ICC profiles (Adobe RGB), and Canva font-subset / RGB-without-ICC signals
  • Image EXIF (exifread + Pillow), IPTC, APP13 8BIM blocks, XMP, PNG text chunks
  • DOCX docProps/app.xml & docProps/core.xml
"""

from __future__ import annotations

import json
import logging
import re
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image, ExifTags

from config import settings

logger = logging.getLogger(__name__)

_DEFAULT_SIG_PATH = Path(__file__).parent / "data" / "editor_signatures.json"


def load_signature_db(db_path: str | Path | None = None) -> dict[str, Any]:
    """Load the declarative editor/generator JSON signature database."""
    path = Path(db_path) if db_path else Path(getattr(settings, "EDITOR_SIGNATURE_DB", _DEFAULT_SIG_PATH))
    if not path.exists():
        path = _DEFAULT_SIG_PATH
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning(f"Failed loading editor signature DB {path}: {e}")
        return {"editors": [], "programmatic_generators": [], "ai_image_generators": []}


def scan_editor_fingerprints(file_path: Path | str, ext: str | None = None) -> dict[str, Any]:
    """
    Scan a document/image for editing tool and creator fingerprints.
    Returns:
        {
            "detected_tools": [{"tool", "version", "category", "confidence", "evidence"}],
            "primary_tool": str | None,
            "raw_signals": list[str],
            "adobe_signals": list[str],
            "canva_signals": list[str],
            "font_subset_fingerprint": str,
            "is_rgb_without_icc": bool,
        }
    """
    file_path = Path(file_path)
    ext = (ext or file_path.suffix).lower()
    db = load_signature_db()
    corpus_entries: list[tuple[str, str]] = []  # (source_label, value)
    adobe_signals: list[str] = []
    canva_signals: list[str] = []
    font_subsets: set[str] = set()
    is_rgb_without_icc = False

    if ext == ".pdf":
        pdf_info = _scan_pdf_containers(file_path)
        corpus_entries.extend(pdf_info["entries"])
        adobe_signals.extend(pdf_info["adobe_signals"])
        canva_signals.extend(pdf_info["canva_signals"])
        font_subsets.update(pdf_info["font_subsets"])
        is_rgb_without_icc = pdf_info["is_rgb_without_icc"]
    elif ext == ".docx":
        corpus_entries.extend(_scan_docx_metadata(file_path))
    else:
        img_info = _scan_image_containers(file_path)
        corpus_entries.extend(img_info["entries"])
        adobe_signals.extend(img_info["adobe_signals"])
        canva_signals.extend(img_info["canva_signals"])
        is_rgb_without_icc = img_info["is_rgb_without_icc"]

    detected_tools: list[dict[str, Any]] = []
    seen_tools: set[str] = set()

    all_rules = list(db.get("editors", [])) + list(db.get("programmatic_generators", []))
    for rule in all_rules:
        tool_name = rule.get("tool", "Unknown")
        category = rule.get("category", "consumer_editor")
        base_conf = float(rule.get("confidence", 0.85))
        patterns = [p.lower() for p in rule.get("patterns", [])]

        matched_evidence: list[str] = []
        detected_version: str | None = None

        for src_label, val in corpus_entries:
            val_low = val.lower()
            for pat in patterns:
                if pat in val_low:
                    matched_evidence.append(f"{src_label}: {val[:120]}")
                    if not detected_version:
                        detected_version = _extract_version(val)
                    break

        if rule.get("id") == "canva" and canva_signals:
            matched_evidence.extend(canva_signals)
        if rule.get("id", "").startswith("adobe_") and adobe_signals:
            # Attach Adobe structural signals (PieceInfo / Adobe RGB) only if that Adobe product matched
            # or if Adobe PDF Library/Photoshop structural marker explicitly matches
            if rule["id"] == "adobe_illustrator" and any("AIPrivateData" in s for s in adobe_signals):
                matched_evidence.extend([s for s in adobe_signals if "AIPrivateData" in s])
            elif rule["id"] == "adobe_photoshop" and any("8BIM" in s or "Adobe RGB" in s for s in adobe_signals):
                matched_evidence.extend([s for s in adobe_signals if "8BIM" in s or "Adobe RGB" in s])

        if matched_evidence and tool_name not in seen_tools:
            seen_tools.add(tool_name)
            # Skia/PDF alone without Canva XMP gets calibrated lower confidence
            conf = base_conf
            if rule.get("id") == "skia_pdf" and canva_signals:
                conf = min(0.92, base_conf + 0.15)
            detected_tools.append({
                "tool": tool_name,
                "version": detected_version,
                "category": category,
                "confidence": round(conf, 2),
                "evidence": _dedupe_list(matched_evidence)[:6],
            })

    # If Canva template/font signals triggered without explicit "Canva" producer text
    if canva_signals and "Canva" not in seen_tools:
        detected_tools.append({
            "tool": "Canva",
            "version": None,
            "category": "consumer_editor",
            "confidence": 0.84,
            "evidence": _dedupe_list(canva_signals)[:6],
        })

    # Sort highest confidence first, consumer/generator before generic Skia
    detected_tools.sort(key=lambda t: t["confidence"], reverse=True)
    font_fp = "|".join(sorted(font_subsets)[:10])

    return {
        "detected_tools": detected_tools,
        "primary_tool": detected_tools[0]["tool"] if detected_tools else None,
        "raw_signals": [f"{s}: {v[:100]}" for s, v in corpus_entries[:12]],
        "adobe_signals": _dedupe_list(adobe_signals),
        "canva_signals": _dedupe_list(canva_signals),
        "font_subset_fingerprint": font_fp,
        "is_rgb_without_icc": is_rgb_without_icc,
    }


def _scan_pdf_containers(pdf_path: Path) -> dict[str, Any]:
    entries: list[tuple[str, str]] = []
    adobe_signals: list[str] = []
    canva_signals: list[str] = []
    font_subsets: set[str] = set()
    is_rgb_without_icc = False

    try:
        raw_bytes = pdf_path.read_bytes()
    except Exception:
        raw_bytes = b""

    # Scan raw PDF bytes for PieceInfo, AIPrivateData, ICC profiles, XMP
    raw_sample = (raw_bytes[:600000] + (raw_bytes[-300000:] if len(raw_bytes) > 600000 else b"")).decode("latin-1", errors="ignore")
    if "PieceInfo" in raw_sample:
        adobe_signals.append("PDF PieceInfo stream present (Adobe application private data)")
        entries.append(("PDF Stream", "PieceInfo"))
    if "AIPrivateData" in raw_sample:
        adobe_signals.append("AIPrivateData stream present (Adobe Illustrator)")
        entries.append(("PDF Stream", "AIPrivateData"))
    if "Adobe RGB (1998)" in raw_sample:
        adobe_signals.append("Adobe RGB (1998) ICC color profile embedded")
        entries.append(("ICC Profile", "Adobe RGB (1998)"))

    has_device_rgb = "/DeviceRGB" in raw_sample
    has_icc = "/ICCBased" in raw_sample
    if has_device_rgb and not has_icc:
        is_rgb_without_icc = True

    # Inspect with pikepdf when available (deep XMP & Info dict)
    try:
        import pikepdf

        with pikepdf.open(str(pdf_path)) as pdf:
            if pdf.docinfo:
                for k, v in pdf.docinfo.items():
                    val_str = str(v).strip()
                    if val_str:
                        entries.append((f"PDF Info {k}", val_str))

            # Inspect XMP metadata stream
            if "/Metadata" in pdf.Root:
                xmp_bytes = bytes(pdf.Root["/Metadata"].read_bytes())
                xmp_text = xmp_bytes.decode("utf-8", errors="ignore")
                entries.extend(_extract_xmp_entries(xmp_text))

            # Inspect font subset prefixes + Canva characteristic template/font naming
            for page in pdf.pages:
                resources = page.get("/Resources", {})
                if "/Font" in resources:
                    for _, fobj in resources["/Font"].items():
                        base_font = str(fobj.get("/BaseFont", "")).lstrip("/")
                        if base_font:
                            font_subsets.add(base_font)
                            if "canva" in base_font.lower():
                                canva_signals.append(f"Canva font subset detected: {base_font}")
    except Exception as e:
        logger.debug(f"pikepdf inspection fallback for {pdf_path.name}: {e}")
        # Fallback to pypdf
        try:
            import pypdf
            reader = pypdf.PdfReader(str(pdf_path))
            for k, v in (reader.metadata or {}).items():
                if v:
                    entries.append((f"PDF Info {k}", str(v).strip()))
        except Exception:
            pass

    # Also extract inline XMP from raw bytes in case pikepdf missed unlinked XMP
    entries.extend(_extract_xmp_entries(raw_sample))

    # Detect Canva characteristic Skia/PDF + Canva template ID + RGB-only without ICC
    joined_low = " ".join(v.lower() for _, v in entries)
    if "skia/pdf" in joined_low and ("canva" in joined_low or is_rgb_without_icc):
        if "canva" in joined_low:
            canva_signals.append("Skia/PDF producer paired with Canva XMP/template reference")
        elif is_rgb_without_icc and any(re.match(r"^[A-Z]{6}\+", f) for f in font_subsets):
            canva_signals.append("Skia/PDF with subset fonts and RGB-only color space without ICC profile")

    return {
        "entries": entries,
        "adobe_signals": adobe_signals,
        "canva_signals": canva_signals,
        "font_subsets": font_subsets,
        "is_rgb_without_icc": is_rgb_without_icc,
    }


def _scan_image_containers(image_path: Path) -> dict[str, Any]:
    entries: list[tuple[str, str]] = []
    adobe_signals: list[str] = []
    canva_signals: list[str] = []
    is_rgb_without_icc = False

    try:
        raw_bytes = image_path.read_bytes()
        raw_text = (raw_bytes[:524288] + (raw_bytes[-262144:] if len(raw_bytes) > 524288 else b"")).decode("latin-1", errors="ignore")
        if "8BIM" in raw_text or "Photoshop 3.0" in raw_text:
            adobe_signals.append("APP13 Photoshop 8BIM resource block detected")
            entries.append(("APP13 Block", "8BIM Photoshop resource block"))
        if "Adobe RGB (1998)" in raw_text:
            adobe_signals.append("Adobe RGB (1998) ICC profile signature")
            entries.append(("ICC Profile", "Adobe RGB (1998)"))
        entries.extend(_extract_xmp_entries(raw_text))
    except Exception:
        pass

    # Pillow EXIF & PNG text chunks
    try:
        with Image.open(image_path) as img:
            if img.mode == "RGB" and not img.info.get("icc_profile"):
                is_rgb_without_icc = True
            for k, v in (img.info or {}).items():
                if k.lower() in ("icc_profile", "dpi", "exif"):
                    continue
                val_str = v.decode("utf-8", errors="ignore") if isinstance(v, bytes) else str(v)
                if val_str.strip():
                    entries.append((f"Image Info {k}", val_str.strip()[:300]))
            exif = img.getexif()
            if exif:
                for tag_id, val in exif.items():
                    tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                    if tag_name in ("Software", "ProcessingSoftware", "Artist", "ImageDescription", "Copyright"):
                        s = str(val).strip()
                        if s:
                            entries.append((f"EXIF {tag_name}", s))
    except Exception as e:
        logger.debug(f"Pillow metadata error for {image_path.name}: {e}")

    # exifread for deep EXIF/IPTC tags
    try:
        import exifread
        with open(image_path, "rb") as fh:
            tags = exifread.process_file(fh, details=False)
            for tag_key in ("Image Software", "Image ProcessingSoftware", "EXIF Software", "Image Artist"):
                if tag_key in tags:
                    entries.append((f"exifread {tag_key}", str(tags[tag_key]).strip()))
    except Exception:
        pass

    return {
        "entries": entries,
        "adobe_signals": adobe_signals,
        "canva_signals": canva_signals,
        "is_rgb_without_icc": is_rgb_without_icc,
    }


def _scan_docx_metadata(docx_path: Path) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            for xml_name in ("docProps/app.xml", "docProps/core.xml"):
                if xml_name in zf.namelist():
                    xml_text = zf.read(xml_name).decode("utf-8", errors="ignore")
                    for tag in ("Application", "AppVersion", "Company", "Creator", "LastModifiedBy"):
                        for m in re.findall(rf"<[^:>]*:?{tag}[^>]*>([^<]+)</", xml_text, flags=re.IGNORECASE):
                            if m.strip():
                                entries.append((f"DOCX {tag}", m.strip()))
    except Exception as e:
        logger.debug(f"DOCX metadata read error for {docx_path.name}: {e}")
    return entries


def _extract_xmp_entries(text: str) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    tag_patterns = [
        ("XMP CreatorTool", r"<xmp:CreatorTool>([^<]{1,120})</xmp:CreatorTool>"),
        ("XMP CreatorTool", r'xmp:CreatorTool="([^"]{1,120})"'),
        ("XMP Producer", r"<pdf:Producer>([^<]{1,120})</pdf:Producer>"),
        ("XMP Producer", r'pdf:Producer="([^"]{1,120})"'),
        ("XMP Software", r"<tiff:Software>([^<]{1,120})</tiff:Software>"),
        ("XMP SoftwareAgent", r'stEvt:softwareAgent="([^"]{1,120})"'),
        ("XMP SoftwareAgent", r"<stEvt:softwareAgent>([^<]{1,120})</stEvt:softwareAgent>"),
        ("XMP PhotoshopHistory", r"<photoshop:History>([^<]{1,200})</photoshop:History>"),
        ("XMP DerivedFrom", r'stRef:documentID="([^"]{1,120})"'),
    ]
    for label, pat in tag_patterns:
        for m in re.findall(pat, text, flags=re.IGNORECASE):
            clean = m.strip()
            if clean:
                entries.append((label, clean))
    return entries


def _extract_version(text: str) -> str | None:
    m = re.search(r"\b(\d{1,2}(?:\.\d{1,2}){1,2})\b", text)
    return m.group(1) if m else None


def _dedupe_list(items: list[str]) -> list[str]:
    out: list[str] = []
    for x in items:
        if x not in out:
            out.append(x)
    return out
