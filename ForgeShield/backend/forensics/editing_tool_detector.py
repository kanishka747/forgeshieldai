"""
ForgeShield AI — Phase 2: PDF & Image Editing Tool Identification
=================================================================
Evidence-based forensic attribution of PDF and raster image editing software.

Design rules:
  • Uses PyMuPDF (fitz), pypdf, pikepdf, Pillow, exifread, OpenCV, and optional
    ExifTool CLI (if present on PATH).
  • Reads signatures from a configurable JSON database
    (backend/forensics/data/editing_tool_signatures.json).
  • Strictly separates recorded Creator/Producer metadata from verified
    structural or pixel modification evidence. If metadata records "Adobe Acrobat",
    we state that Adobe Acrobat is recorded as producer/creator without claiming
    it performed a malicious edit unless corroborated.
  • Returns "Unknown" whenever file evidence cannot support tool attribution.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from config import settings

logger = logging.getLogger(__name__)

_DEFAULT_SIG_DB = Path(__file__).parent / "data" / "editing_tool_signatures.json"


def load_editing_tool_db() -> list[dict[str, Any]]:
    path = Path(getattr(settings, "EDITING_TOOL_SIGNATURE_DB", _DEFAULT_SIG_DB))
    if not path.exists():
        path = _DEFAULT_SIG_DB
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("applications", [])
    except Exception as exc:
        logger.warning(f"Failed loading editing tool signature DB {path}: {exc}")
        return []


def detect_editing_tool(
    file_path: Path | str,
    pdf_forensics: dict[str, Any] | None = None,
    ela_result: dict[str, Any] | None = None,
    tamper_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Analyze a PDF or raster image for modification signals and software attribution.

    Returns exact Phase 2 schema:
      modification_detected, suspected_editing_tool, metadata_creator,
      metadata_producer, creation_timestamp, modification_timestamp,
      structural_change_evidence, pixel_manipulation_evidence,
      attribution_confidence, evidence, limitations
    """
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return _unreadable_result(f"File does not exist or is unreadable: {path.name}")

    ext = path.suffix.lower()
    if ext == ".pdf":
        return _inspect_pdf(path, pdf_forensics=pdf_forensics, tamper_result=tamper_result)
    if ext in {".jpg", ".jpeg", ".png", ".tiff", ".tif", ".bmp", ".webp"}:
        return _inspect_image(path, ela_result=ela_result, tamper_result=tamper_result)

    return _unreadable_result(
        f"Unsupported file format '{ext or 'none'}' for editing tool forensics."
    )


def _unreadable_result(reason: str) -> dict[str, Any]:
    return {
        "modification_detected": False,
        "suspected_editing_tool": "Unknown",
        "metadata_creator": None,
        "metadata_producer": None,
        "creation_timestamp": None,
        "modification_timestamp": None,
        "structural_change_evidence": [],
        "pixel_manipulation_evidence": [],
        "attribution_confidence": "none",
        "evidence": [reason],
        "limitations": [
            "Forensic metadata and structural inspection could not be completed on this file."
        ],
        "digital_signatures": {"present": False, "count": 0, "valid": None, "details": []},
        "embedded_images_count": 0,
        "exiftool_used": False,
    }


def _optional_exiftool_dump(path: Path) -> tuple[bool, dict[str, Any]]:
    """Run ExifTool CLI if available on system PATH; return (used, dict)."""
    exe = shutil.which("exiftool")
    if not exe:
        return False, {}
    try:
        proc = subprocess.run(
            [exe, "-j", "-G1", str(path)],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            parsed = json.loads(proc.stdout)
            if isinstance(parsed, list) and parsed:
                return True, parsed[0]
    except Exception as exc:
        logger.debug(f"Optional ExifTool execution skipped for {path.name}: {exc}")
    return False, {}


def _match_applications(
    tagged_sources: list[tuple[str, str, str]],
) -> list[dict[str, Any]]:
    """
    Match observed file text signals against configurable editing_tool_signatures.json.
    tagged_sources: [(source_kind: 'metadata'|'xmp'|'structural', field_name, value)]
    Returns sorted list of candidate matches with explicit evidence.
    """
    apps = load_editing_tool_db()
    candidates: list[dict[str, Any]] = []

    for app in apps:
        ev: list[str] = []
        matched_kinds: set[str] = set()
        for source_kind, field_name, value in tagged_sources:
            val_low = value.lower()
            patterns = (
                app.get("metadata_patterns", [])
                if source_kind == "metadata"
                else app.get("xmp_patterns", [])
                if source_kind == "xmp"
                else app.get("structural_markers", [])
            )
            for pat in patterns:
                if pat.lower() in val_low:
                    matched_kinds.add(source_kind)
                    snippet = value.strip()[:120]
                    ev.append(f"{field_name} contains '{pat}' (recorded value: '{snippet}')")
                    break

        if ev:
            # Structural + metadata/XMP corroboration -> high, metadata+xmp -> medium/high, single tag -> low/medium
            if "structural" in matched_kinds and len(matched_kinds) >= 2:
                conf_label = "high"
                rank = 3
            elif len(matched_kinds) >= 2:
                conf_label = "medium"
                rank = 2
            else:
                conf_label = "medium" if app.get("category") in ("pdf_editor", "raster_editor", "design_editor", "online_pdf_editor", "mobile_photo_editor") else "low"
                rank = 1
            candidates.append({
                "tool": app["name"],
                "category": app.get("category", "unknown"),
                "confidence": conf_label,
                "rank": rank,
                "evidence": list(dict.fromkeys(ev)),
            })

    candidates.sort(key=lambda c: (c["rank"], len(c["evidence"])), reverse=True)
    return candidates


def _inspect_pdf(
    pdf_path: Path,
    pdf_forensics: dict[str, Any] | None = None,
    tamper_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    tagged_sources: list[tuple[str, str, str]] = []
    structural_evidence: list[str] = []
    pixel_evidence: list[str] = []
    evidence: list[str] = []
    limitations: list[str] = []

    creator: str | None = None
    producer: str | None = None
    creation_ts: str | None = None
    mod_ts: str | None = None
    embedded_images_count = 0
    sig_info: dict[str, Any] = {"present": False, "count": 0, "valid": None, "details": []}

    raw_bytes = b""
    try:
        raw_bytes = pdf_path.read_bytes()
    except Exception as exc:
        return _unreadable_result(f"Failed reading PDF bytes: {exc}")

    if not raw_bytes.lstrip().startswith(b"%PDF"):
        return _unreadable_result("File does not have a valid %PDF header (corrupted or mismatched format).")

    # 1. PyMuPDF (fitz) inspection: Info metadata, XMP, embedded images, signatures, fonts
    font_families: set[str] = set()
    xmp_text = ""
    try:
        import fitz

        doc = fitz.open(str(pdf_path))
        meta = doc.metadata or {}
        creator = (meta.get("creator") or "").strip() or None
        producer = (meta.get("producer") or "").strip() or None
        creation_ts = (meta.get("creationDate") or "").strip() or None
        mod_ts = (meta.get("modDate") or "").strip() or None

        if creator:
            tagged_sources.append(("metadata", "PDF Creator", creator))
        if producer:
            tagged_sources.append(("metadata", "PDF Producer", producer))

        xmp_text = doc.get_xml_metadata() or ""
        if xmp_text:
            for match in re.findall(r"(?:xmp:CreatorTool|pdf:Producer|stEvt:softwareAgent)[=>\"'\s]+([^<\"']+)", xmp_text):
                if match.strip():
                    tagged_sources.append(("xmp", "PDF XMP", match.strip()))
            if "xmp:CreatorTool" in xmp_text or "pdf:Producer" in xmp_text:
                tagged_sources.append(("xmp", "PDF XMP Stream", xmp_text[:2000]))

        # Embedded images & fonts across pages
        for page_idx in range(min(10, len(doc))):
            page = doc[page_idx]
            imgs = page.get_images(full=True)
            embedded_images_count += len(imgs)
            for font in page.get_fonts(full=True):
                if len(font) > 3 and font[3]:
                    base = re.sub(r"^[A-Z]{6}\+", "", str(font[3])).strip()
                    font_families.add(base)

        # Signature widgets via PyMuPDF
        sig_widgets = []
        for page in doc:
            for widget in page.widgets() or []:
                if getattr(widget, "field_type", None) == fitz.WIDGET_TYPE_SIGNATURE or str(getattr(widget, "field_type_string", "")).lower() == "signature":
                    sig_widgets.append(getattr(widget, "field_name", "Signature"))
        if sig_widgets:
            sig_info["present"] = True
            sig_info["count"] = len(sig_widgets)
            sig_info["details"].extend([f"Signature field '{name}' found via PyMuPDF" for name in sig_widgets[:5]])

        doc.close()
    except Exception as exc:
        logger.warning(f"PyMuPDF inspection failed for {pdf_path.name}: {exc}")
        return _unreadable_result(f"Corrupted or unreadable PDF structure ({exc}).")

    # 2. pypdf inspection: incremental updates, XObjects, AcroForm/Sig ByteRange validity check
    eof_count = len(re.findall(rb"%%EOF", raw_bytes))
    if eof_count > 1:
        structural_evidence.append(f"PDF contains {eof_count} %%EOF markers indicating incremental updates/re-saves.")

    try:
        import pypdf

        reader = pypdf.PdfReader(str(pdf_path))
        root = reader.trailer.get("/Root", {})
        if hasattr(root, "get_object"):
            root = root.get_object()

        # Check AcroForm signature fields & ByteRange coverage
        acro = root.get("/AcroForm", {}) if isinstance(root, dict) else {}
        if hasattr(acro, "get_object"):
            acro = acro.get_object()
        fields = acro.get("/Fields", []) if isinstance(acro, dict) else []
        for ref in fields:
            obj = ref.get_object() if hasattr(ref, "get_object") else ref
            if isinstance(obj, dict) and obj.get("/FT") == "/Sig":
                sig_info["present"] = True
                sig_info["count"] = max(sig_info["count"], 1)
                v_obj = obj.get("/V", {})
                if hasattr(v_obj, "get_object"):
                    v_obj = v_obj.get_object()
                if isinstance(v_obj, dict):
                    br = v_obj.get("/ByteRange")
                    if br and len(br) == 4:
                        signed_end = int(br[2]) + int(br[3])
                        if signed_end < len(raw_bytes) - 4:
                            sig_info["valid"] = False
                            msg = f"Digital signature ByteRange covers {signed_end}/{len(raw_bytes)} bytes (file modified after signing)."
                            sig_info["details"].append(msg)
                            structural_evidence.append(msg)
                        else:
                            sig_info["valid"] = True if sig_info["valid"] is not False else False
                            sig_info["details"].append("Signature ByteRange covers full file length (cryptographic cert chain not externally validated offline).")

        # Check Form XObjects
        xobj_forms = 0
        for page in reader.pages:
            res = page.get("/Resources", {})
            if hasattr(res, "get_object"):
                res = res.get_object()
            xobjs = res.get("/XObject", {}) if isinstance(res, dict) else {}
            if hasattr(xobjs, "get_object"):
                xobjs = xobjs.get_object()
            if isinstance(xobjs, dict):
                for xk in xobjs:
                    xo = xobjs[xk]
                    if hasattr(xo, "get_object"):
                        xo = xo.get_object()
                    if isinstance(xo, dict) and xo.get("/Subtype") == "/Form":
                        xobj_forms += 1
        if xobj_forms > 0:
            structural_evidence.append(f"Detected {xobj_forms} Form XObject container(s) that can act as overlay patches.")
    except Exception as exc:
        limitations.append(f"pypdf deep object scan partial warning: {exc}")

    # 3. pikepdf inspection: PieceInfo, AIPRIVATE, object stream markers
    try:
        import pikepdf

        with pikepdf.open(str(pdf_path)) as pk:
            if "/PieceInfo" in pk.Root:
                pi_str = repr(pk.Root["/PieceInfo"])
                tagged_sources.append(("structural", "PDF Root /PieceInfo", pi_str[:500]))
                structural_evidence.append("PDF Root contains /PieceInfo application private state.")
            if b"AIPRIVATE" in raw_bytes or b"/AIPrivateData" in raw_bytes:
                tagged_sources.append(("structural", "PDF Binary Stream", "AIPRIVATE"))
                structural_evidence.append("Embedded Adobe Illustrator PrivateData stream detected.")
    except Exception as exc:
        logger.debug(f"pikepdf inspection partial for {pdf_path.name}: {exc}")

    # 4. Existing pdf_forensics / font checks / optional ExifTool
    if pdf_forensics:
        for f in pdf_forensics.get("findings", []):
            if f.get("type") in ("FONT_INCONSISTENCY", "METADATA_MODIFICATION", "XOBJECT_TEXT_OVERLAY", "INCREMENTAL_UPDATE_DETECTED"):
                structural_evidence.append(f.get("detail", f.get("type", "")))
    elif len(font_families) > 4:
        structural_evidence.append(f"Document embeds {len(font_families)} distinct font families ({', '.join(sorted(font_families)[:6])}).")

    if tamper_result and tamper_result.get("tampered"):
        for f in tamper_result.get("findings", []):
            pixel_evidence.append(f.get("detail", f.get("type", "Visual tamper anomaly")))

    exiftool_used, exif_dict = _optional_exiftool_dump(pdf_path)
    if exiftool_used:
        for k in ("PDF:Creator", "PDF:Producer", "XMP:CreatorTool", "XMP:HistorySoftwareAgent"):
            if exif_dict.get(k):
                tagged_sources.append(("metadata", f"ExifTool {k}", str(exif_dict[k])))

    # XMP IDs / ModifyDate > CreateDate
    if xmp_text:
        doc_id = _first(xmp_text, [r'xmpMM:DocumentID="([^"]+)"', r"<xmpMM:DocumentID>([^<]+)</xmpMM:DocumentID>"])
        inst_id = _first(xmp_text, [r'xmpMM:InstanceID="([^"]+)"', r"<xmpMM:InstanceID>([^<]+)</xmpMM:InstanceID>"])
        if doc_id and inst_id and doc_id.strip() != inst_id.strip():
            structural_evidence.append("XMP DocumentID differs from InstanceID (re-saved or modified post-creation).")

    if creation_ts and mod_ts and creation_ts != mod_ts:
        structural_evidence.append(f"ModDate ({mod_ts}) differs from CreationDate ({creation_ts}).")

    is_clean_image_scan = (
        len(font_families) == 0
        and embedded_images_count >= 1
        and eof_count <= 1
    )
    if not creator and not producer and not creation_ts:
        if is_clean_image_scan:
            evidence.append("Single-revision image-only scanned PDF omits Info metadata (common in mobile/scanner exports).")
            limitations.append("Single-revision image-only PDF omits Creator/Producer tags; tool attribution cannot be established from Info dictionary.")
        else:
            structural_evidence.append("PDF Info dictionary metadata (Creator, Producer, CreationDate) is stripped or absent.")
            limitations.append("Metadata was stripped or omitted; tool attribution cannot be established from Info dictionary.")

    candidates = _match_applications(tagged_sources)
    suspected_tool = candidates[0]["tool"] if candidates else "Unknown"
    confidence = candidates[0]["confidence"] if candidates else "none"

    # Build honest, nuanced evidence statements
    if producer:
        evidence.append(
            f"Metadata records '{producer}' as the PDF Producer (note: recorded Producer alone indicates creation/export software and does not automatically prove unauthorized editing without structural/pixel corroboration)."
        )
    if creator and creator != producer:
        evidence.append(f"Metadata records '{creator}' as the PDF Creator.")
    if candidates:
        evidence.extend(candidates[0]["evidence"])
    if embedded_images_count > 0:
        evidence.append(f"Document embeds {embedded_images_count} raster image XObject(s).")
    if sig_info["present"]:
        evidence.extend(sig_info["details"])

    # Determine whether modification was actually detected
    mod_signals = [
        e for e in structural_evidence
        if ("incremental" in e.lower() or "differs" in e.lower() or "modified after signing" in e.lower()
            or "xobject" in e.lower() or "font" in e.lower() or "stripped" in e.lower())
    ]
    modification_detected = bool(mod_signals or pixel_evidence)

    if not exiftool_used:
        limitations.append("ExifTool CLI not installed on system PATH; inspection used PyMuPDF, pypdf, pikepdf, and XMP streams.")
    if sig_info["present"] and sig_info["valid"] is True:
        limitations.append("PDF digital signature ByteRange is intact, but offline certificate chain/CA revocation validation was not performed.")
    if suspected_tool == "Unknown":
        limitations.append("No recognized editing application signature matched present metadata or binary structures.")

    return {
        "modification_detected": modification_detected,
        "suspected_editing_tool": suspected_tool,
        "metadata_creator": creator,
        "metadata_producer": producer,
        "creation_timestamp": creation_ts,
        "modification_timestamp": mod_ts,
        "structural_change_evidence": list(dict.fromkeys(structural_evidence)),
        "pixel_manipulation_evidence": list(dict.fromkeys(pixel_evidence)),
        "attribution_confidence": confidence,
        "evidence": list(dict.fromkeys(evidence)),
        "limitations": list(dict.fromkeys(limitations)),
        "digital_signatures": sig_info,
        "embedded_images_count": embedded_images_count,
        "exiftool_used": exiftool_used,
    }


def _inspect_image(
    img_path: Path,
    ela_result: dict[str, Any] | None = None,
    tamper_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from PIL import Image, ExifTags

    tagged_sources: list[tuple[str, str, str]] = []
    structural_evidence: list[str] = []
    pixel_evidence: list[str] = []
    evidence: list[str] = []
    limitations: list[str] = []

    creator: str | None = None
    producer: str | None = None
    creation_ts: str | None = None
    mod_ts: str | None = None

    try:
        with Image.open(img_path) as im:
            im.verify()
        with Image.open(img_path) as im:
            exif = im.getexif()
            for tag_id, val in exif.items():
                name = ExifTags.TAGS.get(tag_id, str(tag_id))
                val_str = str(val).strip()
                if not val_str:
                    continue
                if name == "Software":
                    producer = val_str
                    tagged_sources.append(("metadata", "EXIF Software", val_str))
                elif name in ("Artist", "Make"):
                    creator = creator or val_str
                elif name == "DateTimeOriginal":
                    creation_ts = val_str
                elif name == "DateTime":
                    mod_ts = val_str
                elif name == "ProcessingSoftware":
                    tagged_sources.append(("metadata", "EXIF ProcessingSoftware", val_str))

            for k, v in (im.info or {}).items():
                if k.lower() in ("icc_profile", "dpi", "exif"):
                    continue
                txt = v.decode("utf-8", errors="ignore") if isinstance(v, bytes) else str(v)
                if txt and k.lower() in ("software", "creator", "xmp", "xml:com.adobe.xmp", "comment", "author"):
                    tagged_sources.append(("xmp" if "xmp" in k.lower() else "metadata", f"Image {k}", txt[:800]))
                    if not producer and k.lower() in ("software", "creator"):
                        producer = txt.strip()[:120]

            if hasattr(im, "quantization") and im.quantization:
                evidence.append(f"JPEG quantization tables extracted ({len(im.quantization)} table(s)).")
    except Exception as exc:
        return _unreadable_result(f"Corrupted or unreadable raster image ({exc}).")

    # Binary APP13 Photoshop 8BIM / XMP scan
    try:
        raw = img_path.read_bytes()
        head = raw[:524288].decode("latin-1", errors="ignore")
        if "8BIM" in head or "Photoshop 3.0" in head:
            tagged_sources.append(("structural", "JPEG APP13 Marker", "8BIM Photoshop resource block"))
            structural_evidence.append("JPEG contains Photoshop 8BIM APP13 resource block.")
        for m in re.findall(r"<xmp:CreatorTool>([^<]+)</xmp:CreatorTool>", head):
            tagged_sources.append(("xmp", "XMP CreatorTool", m.strip()))
            creator = creator or m.strip()
        for m in re.findall(r'xmp:CreatorTool="([^"]+)"', head):
            tagged_sources.append(("xmp", "XMP CreatorTool", m.strip()))
            creator = creator or m.strip()
    except Exception:
        pass

    exiftool_used, exif_dict = _optional_exiftool_dump(img_path)
    if exiftool_used:
        for k in ("EXIF:Software", "XMP:CreatorTool", "XMP:HistorySoftwareAgent"):
            if exif_dict.get(k):
                tagged_sources.append(("metadata", f"ExifTool {k}", str(exif_dict[k])))
                producer = producer or str(exif_dict[k])

    # ELA & Tamper detector pixel evidence
    if ela_result and ela_result.get("tamper_score", 0.0) > 15.0:
        pixel_evidence.append(
            f"ELA recompression variance score {ela_result['tamper_score']}% with {len(ela_result.get('region_boxes', []))} localized hotspot(s)."
        )
    if tamper_result and tamper_result.get("tampered"):
        det = tamper_result.get("detector_results", {})
        if det.get("copy_move", {}).get("triggered"):
            pixel_evidence.append(det["copy_move"].get("evidence", "Copy-move cloning trace detected."))
        if det.get("noise", {}).get("triggered"):
            pixel_evidence.append(det["noise"].get("evidence", "Spatial noise residual inconsistency detected."))
        if det.get("ela", {}).get("triggered"):
            pixel_evidence.append(det["ela"].get("evidence", "ELA compression mismatch detected."))
        if not pixel_evidence:
            pixel_evidence.append(f"Image tamper engine score={tamper_result.get('tamper_score', 0)}%.")

    if not producer and not creator:
        limitations.append("Image lacks EXIF Software or Creator metadata tags (stripped or scrubbed during messaging/re-encoding).")

    if not exiftool_used:
        limitations.append("ExifTool CLI not installed; image inspection relied on Pillow, exifread markers, and binary APP13/XMP scan.")

    candidates = _match_applications(tagged_sources)
    suspected_tool = candidates[0]["tool"] if candidates else "Unknown"
    confidence = candidates[0]["confidence"] if candidates else "none"

    if producer:
        evidence.append(f"EXIF/metadata records Software/Producer tag '{producer}'.")
    if candidates:
        evidence.extend(candidates[0]["evidence"])
    if suspected_tool == "Unknown":
        limitations.append("No verified editing tool software signature found; pixel-only anomalies cannot identify a specific editor.")

    modification_detected = bool(pixel_evidence or structural_evidence or (creation_ts and mod_ts and creation_ts != mod_ts))

    return {
        "modification_detected": modification_detected,
        "suspected_editing_tool": suspected_tool,
        "metadata_creator": creator,
        "metadata_producer": producer,
        "creation_timestamp": creation_ts,
        "modification_timestamp": mod_ts,
        "structural_change_evidence": list(dict.fromkeys(structural_evidence)),
        "pixel_manipulation_evidence": list(dict.fromkeys(pixel_evidence)),
        "attribution_confidence": confidence,
        "evidence": list(dict.fromkeys(evidence)),
        "limitations": list(dict.fromkeys(limitations)),
        "digital_signatures": {"present": False, "count": 0, "valid": None, "details": []},
        "embedded_images_count": 1,
        "exiftool_used": exiftool_used,
    }


def _first(text: str, patterns: list[str]) -> str | None:
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return m.group(1)
    return None
