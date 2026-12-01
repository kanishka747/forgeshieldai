"""
ForgeShield AI — Digital Image Forensics (Editing App & Binary AI-Origin Detector)
===================================================================================
Implements two evidence-based capabilities without modifying existing scoring:
  1. Image Editing Application & Date Detection:
       Supports Canva, Adobe Photoshop, Adobe Lightroom, PicsArt, Snapseed,
       GIMP, Adobe Illustrator, Photopea, Pixlr, and others via EXIF, XMP,
       APP13 8BIM, JPEG compression, ELA, and OpenCV tampering signals.
       Separates creation timestamps (DateTimeOriginal / DateTimeDigitized /
       CreateDate) from modification timestamps (DateTime / ModifyDate).
       Never invents tools or dates; returns "UNKNOWN" when unverified.
  2. Non-Branded AI-Generated Image Detection:
       Returns strictly one of:
         • AI-GENERATED IMAGE DETECTED
         • LIKELY AI-GENERATED
         • NO AI-GENERATION EVIDENCE DETECTED
         • INCONCLUSIVE
       NEVER identifies specific LLMs or generators (no ChatGPT, Gemini,
       Claude, Midjourney, DALL-E, etc.).
  3. Graceful Service Fallbacks & Isolated Demo Mode (Off by Default).
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import ExifTags, Image

from config import settings
from forensics.c2pa_verifier import verify_c2pa_provenance
from forensics.cfa_resampling_analyzer import analyze_cfa_and_processing
from forensics.double_jpeg_detector import detect_double_jpeg
from forensics.jpeg_encoder_fingerprinter import analyze_jpeg_encoder
from forensics.openai_provenance import check_openai_provenance
from forensics.synthetic_image_detector import analyze_synthetic_image

logger = logging.getLogger(__name__)

# Known editing applications matched strictly from actual file metadata/XMP/8BIM markers
KNOWN_IMAGE_EDITORS: list[tuple[str, list[str]]] = [
    ("Canva", ["canva"]),
    ("Adobe Lightroom", ["adobe photoshop lightroom", "lightroom"]),
    ("Adobe Photoshop", ["adobe photoshop", "photoshop", "8bim"]),
    ("Adobe Illustrator", ["adobe illustrator", "illustrator"]),
    ("PicsArt", ["picsart"]),
    ("Snapseed", ["snapseed", "nik software"]),
    ("GIMP", ["gimp", "gnu image manipulation"]),
    ("Photopea", ["photopea"]),
    ("Pixlr", ["pixlr"]),
    ("Fotor", ["fotor"]),
    ("Adobe Express", ["adobe express", "adobe spark"]),
    ("CorelDRAW / Photo-Paint", ["coreldraw", "corel photo-paint"]),
    ("Paint.NET", ["paint.net"]),
    ("MS Paint", ["mspaint", "ms paint"]),
]

AI_STATUS_DETECTED = "AI-GENERATED IMAGE DETECTED"
AI_STATUS_LIKELY = "LIKELY AI-GENERATED"
AI_STATUS_NOT_DETECTED = "NO AI-GENERATION EVIDENCE DETECTED"
AI_STATUS_INCONCLUSIVE = "INCONCLUSIVE"


def get_demo_image_forensics_report() -> dict[str, Any]:
    """
    Predefined simulated demo sample ONLY when DEMO MODE is explicitly enabled.
    Never mixes with actual uploaded-file forensic outputs.
    """
    return {
        "file_name": "demo_sample_document.jpg",
        "simulated_demo": True,
        "demo_banner": "SIMULATED DEMO RESULT — NOT ACTUAL FORENSIC DETECTION.",
        "editing_analysis": {
            "editing_status": "EDITED",
            "editing_detected": "Yes",
            "editing_application": "Canva",
            "suspected_encoder": "IJG / libjpeg-turbo / Skia / Web Canvas Family",
            "editing_date": "28 November 2026",
            "editing_date_source": "Simulated Demo Fixture (XMP ModifyDate)",
            "creation_date": "20 November 2026",
            "creation_date_source": "Simulated Demo Fixture",
            "evidence": [
                "Software metadata indicates Canva.",
                "Modification traces detected in demonstration fixture.",
            ],
            "limitations": ["SIMULATED DEMO RESULT — NOT ACTUAL FORENSIC DETECTION."],
            "jpeg_encoder_fingerprint": {
                "is_jpeg": True,
                "status": "simulated_demo",
                "chroma_subsampling": "4:2:0",
                "progressive": False,
                "estimated_ijg_quality": 85,
                "possible_encoder_families": [{"family": "IJG / libjpeg-turbo / Skia / Web Canvas Family", "confidence": "medium"}],
            },
            "double_jpeg_analysis": {
                "status": "simulated_demo",
                "possible_double_compression": False,
                "confidence": "none",
                "supporting_evidence": ["Simulated demo sample."],
            },
            "cfa_processing_analysis": {
                "supporting_only": True,
                "cfa_status": "weak_or_absent",
                "resampling_detected": False,
                "cropping_indicator": False,
                "screenshot_likely": False,
                "indicators": ["Simulated demo sample."],
            },
        },
        "ai_analysis": {
            "ai_generated": "Detected",
            "ai_status": AI_STATUS_DETECTED,
            "confidence": "high",
            "classifier_probability": 0.96,
            "detection_method": "Simulated Demo Fixture (C2PA AI Provenance)",
            "evidence": [
                "Demonstration sample simulates verified AI-generation provenance without naming a model.",
            ],
            "limitations": ["SIMULATED DEMO RESULT — NOT ACTUAL FORENSIC DETECTION."],
        },
        "provenance": {
            "c2pa_present": True,
            "c2pa_validation_status": "valid",
            "c2pa_trust_status": "trusted",
            "c2pa_ai_asserted": True,
            "synthid": {
                "status": "VERIFICATION UNAVAILABLE",
                "detail": "Offline cryptographic SynthID verification unavailable without an authorized verifier service.",
                "independent_from_onnx": True,
            },
            "synthid_status": "VERIFICATION UNAVAILABLE (Requires Authorized Verifier Service)",
            "external_verification_status": "Disabled",
            "onnx_model_status": "simulated_demo",
        },
        "service_status": {
            "local_detection": "Available",
            "external_verification": "Disabled",
            "demo_mode": "On",
            "onnx_classifier": "Simulated Demo",
            "c2pa_verification": "Available",
            "synthid_verification": "VERIFICATION UNAVAILABLE",
        },
    }


def _build_separated_final_report(
    editing_analysis: dict[str, Any],
    ai_analysis: dict[str, Any],
    provenance: dict[str, Any],
) -> dict[str, Any]:
    """Always separate the 7 mandatory forensic buckets cleanly without fabrication."""
    unknown_or_inconclusive: list[str] = []
    if editing_analysis.get("editing_application") == "UNKNOWN":
        unknown_or_inconclusive.append("Editing application could not be verified from metadata and is reported as UNKNOWN.")
    if editing_analysis.get("editing_status") == "INCONCLUSIVE":
        unknown_or_inconclusive.append("Image editing status is INCONCLUSIVE.")
    if editing_analysis.get("editing_date") == "UNKNOWN":
        unknown_or_inconclusive.append("Verified editing timestamp is unavailable and reported as UNKNOWN.")
    if ai_analysis.get("ai_status") == AI_STATUS_INCONCLUSIVE:
        unknown_or_inconclusive.append("AI classifier / provenance assessment is INCONCLUSIVE.")
    dj = editing_analysis.get("double_jpeg_analysis") or {}
    if dj.get("status") == "inconclusive":
        unknown_or_inconclusive.append("Double-JPEG DCT histogram analysis is inconclusive.")
    cfa = editing_analysis.get("cfa_processing_analysis") or {}
    if cfa.get("cfa_status") == "inconclusive":
        unknown_or_inconclusive.append("Bayer CFA periodicity is inconclusive.")
    unknown_or_inconclusive.append(
        f"SynthID cryptographic watermark check: {(provenance.get('synthid') or {}).get('status', 'VERIFICATION UNAVAILABLE')}."
    )

    onnx_cl = ai_analysis.get("onnx_classifier") or {}
    return {
        "verified_provenance": {
            "c2pa_present": provenance.get("c2pa_present", False),
            "c2pa_validation_status": provenance.get("c2pa_validation_status", "absent"),
            "c2pa_trust_status": provenance.get("c2pa_trust_status", "none"),
            "c2pa_ai_asserted": provenance.get("c2pa_ai_asserted", False),
            "synthid_verification": (provenance.get("synthid") or {}).get("status", "VERIFICATION UNAVAILABLE"),
            "external_verification_status": provenance.get("external_verification_status", "Disabled"),
        },
        "ai_classifier_assessment": {
            "verdict": ai_analysis.get("ai_status"),
            "ai_generated": ai_analysis.get("ai_generated"),
            "classifier_probability": ai_analysis.get("classifier_probability"),
            "confidence": ai_analysis.get("confidence"),
            "onnx_status": onnx_cl.get("status"),
            "onnx_available": onnx_cl.get("available"),
            "detection_method": ai_analysis.get("detection_method"),
            "evidence": ai_analysis.get("evidence", []),
            "limitations": ai_analysis.get("limitations", []),
        },
        "editing_evidence": {
            "editing_status": editing_analysis.get("editing_status"),
            "editing_detected": editing_analysis.get("editing_detected"),
            "modification_evidence": editing_analysis.get("modification_evidence"),
            "evidence": editing_analysis.get("evidence", []),
            "limitations": editing_analysis.get("limitations", []),
        },
        "suspected_encoder": editing_analysis.get("suspected_encoder", "UNKNOWN"),
        "suspected_editing_application": editing_analysis.get("editing_application", "UNKNOWN"),
        "available_timestamps": {
            "editing_date": editing_analysis.get("editing_date", "UNKNOWN"),
            "editing_date_source": editing_analysis.get("editing_date_source", "Unavailable"),
            "creation_date": editing_analysis.get("creation_date", "UNKNOWN"),
            "creation_date_source": editing_analysis.get("creation_date_source", "Not recorded"),
        },
        "unknown_or_inconclusive_findings": unknown_or_inconclusive,
    }


def analyze_image_origin(
    file_path: Path | str,
    original_filename: str | None = None,
    ela_result: dict[str, Any] | None = None,
    tamper_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Analyze an image (or rendered raster page) for editing application, edit date,
    JPEG DQT encoder family, Double-JPEG DCT artifacts, CFA/resampling traces,
    non-branded AI-generation likelihood (ONNX + signals + C2PA), and service status.
    """
    path = Path(file_path)
    display_name = original_filename or path.name
    demo_flag = "On" if bool(getattr(settings, "IMAGE_FORENSICS_DEMO_MODE", False)) else "Off"

    if not path.exists() or not path.is_file():
        return _inconclusive_image_report(
            display_name,
            reason=f"Target image file does not exist or cannot be opened: {display_name}",
            local_available="Unavailable",
            demo_flag=demo_flag,
        )

    # Validate readable raster image
    try:
        with Image.open(path) as im:
            im.verify()
    except Exception as exc:
        return _inconclusive_image_report(
            display_name,
            reason=f"Corrupted or unreadable image file ({exc}).",
            local_available="Unavailable",
            demo_flag=demo_flag,
        )

    # ── 1. Image Modification, Application, DQT, Double-JPEG, CFA ────
    editing_analysis = _detect_image_editing(path, ela_result=ela_result, tamper_result=tamper_result)

    # ── 2. Binary Non-Branded AI-Image Detection + Provenance ────────
    ai_analysis, ext_status, provenance = _detect_ai_generated_image(path)
    onnx_info = ai_analysis.get("onnx_classifier") or {}

    return {
        "file_name": display_name,
        "simulated_demo": False,
        "demo_banner": None,
        "editing_analysis": editing_analysis,
        "ai_analysis": ai_analysis,
        "provenance": provenance,
        "final_report": _build_separated_final_report(editing_analysis, ai_analysis, provenance),
        "service_status": {
            "local_detection": "Available",
            "external_verification": ext_status,
            "demo_mode": demo_flag,
            "onnx_classifier": "Available" if onnx_info.get("available") else str(onnx_info.get("status", "Unavailable")),
            "c2pa_verification": "Available",
            "synthid_verification": "VERIFICATION UNAVAILABLE",
        },
    }


def _detect_image_editing(
    img_path: Path,
    ela_result: dict[str, Any] | None = None,
    tamper_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    evidence: list[str] = []
    limitations: list[str] = []
    software_tags: list[tuple[str, str]] = []  # (field_source, raw_value)

    dt_original: str | None = None
    dt_original_src: str | None = None
    dt_modify: str | None = None
    dt_modify_src: str | None = None
    camera_make_model = ""
    has_8bim = False
    recompressed_dqt = False

    try:
        with Image.open(img_path) as im:
            exif = im.getexif()
            make = ""
            model = ""
            for tag_id, val in exif.items():
                tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                sval = str(val).strip()
                if not sval:
                    continue
                if tag_name == "Make":
                    make = sval
                elif tag_name == "Model":
                    model = sval
                elif tag_name == "Software":
                    software_tags.append(("EXIF Software", sval))
                elif tag_name == "ProcessingSoftware":
                    software_tags.append(("EXIF ProcessingSoftware", sval))
                elif tag_name == "DateTimeOriginal":
                    dt_original = _format_timestamp(sval)
                    dt_original_src = "EXIF DateTimeOriginal"
                elif tag_name == "DateTimeDigitized" and not dt_original:
                    dt_original = _format_timestamp(sval)
                    dt_original_src = "EXIF DateTimeDigitized"
                elif tag_name == "DateTime":
                    dt_modify = _format_timestamp(sval)
                    dt_modify_src = "EXIF DateTime"

            camera_make_model = f"{make} {model}".strip()

            # Check PIL PNG/image info chunks & XMP
            for k, v in (im.info or {}).items():
                if k.lower() in ("icc_profile", "dpi", "exif"):
                    continue
                txt = v.decode("utf-8", errors="ignore") if isinstance(v, bytes) else str(v)
                if not txt:
                    continue
                if k.lower() in ("software", "creator", "processingsoftware"):
                    software_tags.append((f"Image Info '{k}'", txt.strip()[:140]))
                if "xmp" in k.lower() or "<?xpacket" in txt.lower():
                    _extract_xmp_editor_and_dates(txt, software_tags)
                    xmp_mod, xmp_mod_src, xmp_cre, xmp_cre_src = _extract_xmp_dates(txt)
                    if xmp_mod and not dt_modify:
                        dt_modify, dt_modify_src = xmp_mod, xmp_mod_src
                    if xmp_cre and not dt_original:
                        dt_original, dt_original_src = xmp_cre, xmp_cre_src

            # Check JPEG compression quantization (APP14 Adobe / DQT)
            if hasattr(im, "quantization") and im.quantization:
                recompressed_dqt = True
    except Exception as exc:
        logger.debug(f"Metadata inspection error for {img_path.name}: {exc}")

    # Raw header XMP / APP13 8BIM scan (safe bounded slice)
    try:
        raw = img_path.read_bytes()
        head = raw[:524288].decode("latin-1", errors="ignore")
        if "8BIM" in head or "Photoshop 3.0" in head:
            has_8bim = True
            software_tags.append(("JPEG APP13 8BIM", "Photoshop 8BIM resource marker"))
        if "<x:xmpmeta" in head.lower() or "xmp:" in head.lower():
            _extract_xmp_editor_and_dates(head, software_tags)
            xmp_mod, xmp_mod_src, xmp_cre, xmp_cre_src = _extract_xmp_dates(head)
            if xmp_mod and not dt_modify:
                dt_modify, dt_modify_src = xmp_mod, xmp_mod_src
            if xmp_cre and not dt_original:
                dt_original, dt_original_src = xmp_cre, xmp_cre_src
    except Exception:
        pass

    # Match recognized editing software strictly from observed evidence
    matched_app: str | None = None
    matched_source: str | None = None
    matched_raw_val: str | None = None
    for src_label, val in software_tags:
        val_low = val.lower()
        for app_name, patterns in KNOWN_IMAGE_EDITORS:
            if any(pat in val_low for pat in patterns):
                matched_app = app_name
                matched_source = src_label
                matched_raw_val = val
                break
        if matched_app:
            break

    # Compression / ELA / OpenCV pixel manipulation evidence
    pixel_signals: list[str] = []
    if ela_result and float(ela_result.get("tamper_score", 0.0)) > 15.0:
        pixel_signals.append(
            f"ELA recompression variance detected ({ela_result['tamper_score']:.1f}% score, {len(ela_result.get('region_boxes', []))} hotspot region(s))."
        )
    if tamper_result and tamper_result.get("tampered"):
        for f in tamper_result.get("findings", []):
            pixel_signals.append(f.get("detail", f.get("type", "OpenCV pixel anomaly")))

    # Distinguish normal camera creation vs actual post-capture modification
    # Notice: an unedited camera photo often sets EXIF DateTime == DateTimeOriginal with Make/Model and NO editor software tag.
    timestamps_differ = bool(dt_original and dt_modify and dt_original != dt_modify)
    # Also handle XMP ModifyDate present without a camera Make/Model when matched to editor software
    has_editor_evidence = bool(matched_app or has_8bim)

    # Check if Software tag only records camera firmware (e.g., "HDR+ 1.0", "Apple iOS 17.4", "Samsung Camera")
    if software_tags and not matched_app and camera_make_model:
        # Unknown non-editor tag or camera firmware — do NOT invent editor!
        pass

    if matched_app:
        evidence.append(f"{matched_source} metadata indicates {matched_app} (recorded value: '{matched_raw_val}').")
    elif software_tags:
        src_l, raw_v = software_tags[0]
        evidence.append(f"{src_l} records unrecognized software string '{raw_v}'.")

    if has_8bim:
        evidence.append("Photoshop 8BIM APP13 resource block detected in image binary headers.")
    if recompressed_dqt and pixel_signals:
        evidence.append("JPEG compression quantization inconsistencies coincide with pixel anomalies.")
    evidence.extend(pixel_signals)

    if timestamps_differ:
        evidence.append(
            f"Modification timestamp ({dt_modify} from {dt_modify_src}) differs from creation timestamp ({dt_original} from {dt_original_src})."
        )

    is_edited = bool(has_editor_evidence or pixel_signals or timestamps_differ)

    # ── Advanced Offline Forensic Signals (DQT, Double JPEG, CFA/Processing) ──
    jpeg_encoder = analyze_jpeg_encoder(img_path, has_camera_make_model=bool(camera_make_model))
    double_jpeg = detect_double_jpeg(img_path)
    cfa_proc = analyze_cfa_and_processing(img_path, has_camera_make_model=bool(camera_make_model))

    if jpeg_encoder.get("is_jpeg"):
        evidence.extend(jpeg_encoder.get("evidence", [])[:2])
        limitations.extend(jpeg_encoder.get("limitations", []))
    if double_jpeg.get("applicable"):
        evidence.extend(double_jpeg.get("supporting_evidence", [])[:2])
        limitations.extend(double_jpeg.get("limitations", []))
        if double_jpeg.get("possible_double_compression") and not is_edited:
            evidence.append(
                "Note: Multiple JPEG compression cycles detected without metadata/pixel tamper; recompression alone does not prove deliberate editing."
            )
    evidence.extend(cfa_proc.get("indicators", [])[:3])
    limitations.extend(cfa_proc.get("limitations", []))

    suspected_encoder = "Not applicable (non-JPEG)"
    if jpeg_encoder.get("is_jpeg"):
        fams = jpeg_encoder.get("possible_encoder_families") or []
        suspected_encoder = fams[0]["family"] if fams else "UNKNOWN"

    modification_evidence = {
        "ela_tamper_score": round(float(ela_result.get("tamper_score", 0.0)), 2) if ela_result else None,
        "opencv_tamper_detected": bool(tamper_result.get("tampered")) if tamper_result else None,
        "double_jpeg_status": double_jpeg.get("status"),
        "possible_double_compression": bool(double_jpeg.get("possible_double_compression")),
        "cfa_status": cfa_proc.get("cfa_status"),
        "resampling_detected": bool(cfa_proc.get("resampling_detected")),
        "cropping_indicator": bool(cfa_proc.get("cropping_indicator")),
        "screenshot_likely": bool(cfa_proc.get("screenshot_likely")),
    }

    # Never report DateTimeOriginal (camera capture date) as an editing date!
    if is_edited:
        editing_status = "EDITED"
        editing_detected = "Yes"
        editing_app = matched_app or "UNKNOWN"
        if dt_modify and (not dt_original or dt_modify != dt_original):
            editing_date = dt_modify
            editing_date_source = dt_modify_src or "Image modification metadata"
        else:
            editing_date = "UNKNOWN"
            editing_date_source = (
                "UNKNOWN (Only capture/creation date present; creation date is not treated as an editing date)"
                if dt_original
                else "UNKNOWN (No modification timestamp found in EXIF/XMP)"
            )
    else:
        editing_status = "NOT_DETECTED"
        editing_detected = "No"
        editing_app = "NONE"
        editing_date = "N/A"
        editing_date_source = "No modification detected"
        if camera_make_model:
            evidence.append(f"Camera EXIF signature recorded ({camera_make_model}); no editing application or tamper trace found.")
        elif not software_tags and not dt_modify:
            limitations.append("EXIF/XMP metadata tags are absent (removed or stripped). No visual tampering detected by ELA/OpenCV.")

    if matched_app:
        limitations.append(
            f"Recorded metadata mentions '{matched_app}'; metadata alone proves software association and requires pixel/structural traces to prove deliberate tampering."
        )
    if is_edited and editing_app == "UNKNOWN":
        limitations.append("Modification traces exist, but metadata is absent or unrecognized — editing application reported as UNKNOWN.")

    return {
        "editing_status": editing_status,
        "editing_detected": editing_detected,
        "editing_application": editing_app,
        "suspected_encoder": suspected_encoder,
        "editing_date": editing_date,
        "editing_date_source": editing_date_source,
        "creation_date": dt_original or "UNKNOWN",
        "creation_date_source": dt_original_src or "Not recorded",
        "modification_evidence": modification_evidence,
        "jpeg_encoder_fingerprint": jpeg_encoder,
        "double_jpeg_analysis": double_jpeg,
        "cfa_processing_analysis": cfa_proc,
        "evidence": list(dict.fromkeys(evidence)) or ["No image editing signatures or pixel modification anomalies detected."],
        "limitations": list(dict.fromkeys(limitations)),
    }


def _detect_ai_generated_image(img_path: Path) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """
    Run non-branded AI-generated detection combining C2PA verification, optional external
    provenance, local metadata/spectral/noise/DCT heuristics, and offline ONNX ViT-S inference.
    NEVER reports ChatGPT, Gemini, Claude, Midjourney, DALL-E, or model names.
    """
    evidence: list[str] = []
    limitations: list[str] = [
        "Does not identify specific LLM or generator brands/models by design.",
        "Absence of AI-generation evidence does not prove human creation.",
    ]

    # 1. C2PA Content Provenance Verification
    c2pa_res = verify_c2pa_provenance(img_path)
    c2pa_present = bool(c2pa_res.get("c2pa_present"))
    c2pa_val = str(c2pa_res.get("validation_status") or ("absent" if not c2pa_present else "unverified"))
    c2pa_trust = str(c2pa_res.get("trust_status") or ("none" if not c2pa_present else "untrusted"))
    c2pa_ai = bool(c2pa_res.get("ai_generation_action"))

    # 2. SynthID Verification Hook (honest offline reporting — independent from ONNX)
    limitations.append("Google SynthID watermark verification is VERIFICATION UNAVAILABLE offline without an authorized verifier service.")

    def _make_provenance(ext_st: str, onnx_st: str) -> dict[str, Any]:
        return {
            "c2pa_present": c2pa_present,
            "c2pa_validation_status": c2pa_val,
            "c2pa_trust_status": c2pa_trust,
            "c2pa_ai_asserted": c2pa_ai,
            "synthid": {
                "status": "VERIFICATION UNAVAILABLE",
                "detail": "Offline cryptographic SynthID verification is unavailable without an authorized verifier service.",
                "independent_from_onnx": True,
            },
            "synthid_status": "VERIFICATION UNAVAILABLE (Requires Authorized Verifier Service)",
            "external_verification_status": ext_st,
            "onnx_model_status": onnx_st,
        }

    if c2pa_present:
        if c2pa_trust == "trusted" and c2pa_val == "valid":
            if c2pa_ai:
                evidence.append("Verified C2PA Content Credentials assert algorithmic/AI media generation.")
                ext_st = _external_status_only(img_path)
                return {
                    "ai_generated": "Detected",
                    "ai_status": AI_STATUS_DETECTED,
                    "confidence": "high",
                    "classifier_probability": 0.99,
                    "onnx_classifier": {"available": False, "status": "short_circuited_by_trusted_c2pa"},
                    "detection_method": "C2PA Content Provenance Verification",
                    "evidence": evidence,
                    "limitations": limitations,
                }, ext_st, _make_provenance(ext_st, "not_needed")
        elif c2pa_val in ("invalid", "unverified", "valid_signature_untrusted_cert"):
            evidence.append(
                f"Embedded C2PA manifest has status '{c2pa_val}' (untrusted/invalid — ignored for verification)."
            )

    # 3. Optional External Verification Server (with graceful failure fallback)
    ext_res = check_openai_provenance(img_path)
    if not ext_res.get("enabled"):
        ext_status = "Disabled"
    elif ext_res.get("status") == "completed":
        ext_status = "Available"
        val_state = str(ext_res.get("validation_state") or "").lower()
        outcome = str(ext_res.get("c2pa_outcome") or ext_res.get("synthid_outcome") or "").lower()
        if val_state in ("valid", "verified") and ("ai" in outcome or "verified" in outcome):
            evidence.append("External content provenance service confirmed verifiable AI-generation provenance.")
            return {
                "ai_generated": "Detected",
                "ai_status": AI_STATUS_DETECTED,
                "confidence": "high",
                "classifier_probability": 0.98,
                "onnx_classifier": {"available": False, "status": "short_circuited_by_external_provenance"},
                "detection_method": "External Content Provenance Verification",
                "evidence": evidence,
                "limitations": limitations,
            }, ext_status, _make_provenance(ext_status, "not_needed")
    else:
        ext_status = "Unavailable"
        evidence.append(
            f"External provenance verification unavailable ({ext_res.get('error') or ext_res.get('status')}); fell back to offline forensic checks."
        )

    # 4. Local Non-Branded Metadata, Spectral/Noise/DCT & Offline ONNX Classifier
    syn = analyze_synthetic_image(image_path=img_path, is_full_page_scan=False)
    prob = float(syn.get("synthetic_image_probability", 0.0))
    onnx_res = syn.get("onnx_result") or {}
    onnx_prob = onnx_res.get("ai_probability")
    onnx_status = str(onnx_res.get("status", "unavailable"))
    limitations.extend(onnx_res.get("limitations", []))

    sigs = _sanitize_non_branded_signals(syn.get("signals", []))
    evidence.extend(sigs)
    if onnx_res.get("available") and onnx_prob is not None and not any("ONNX classifier" in s for s in evidence):
        evidence.append(
            f"Offline neural AI-image classifier score: {float(onnx_prob):.1%} likelihood (confidence={onnx_res.get('confidence', 'low')})."
        )

    onnx_summary = {
        "available": bool(onnx_res.get("available")),
        "status": onnx_status,
        "model_name": onnx_res.get("model_name", "CommunityForensics ViT-S ONNX"),
        "ai_probability": onnx_prob,
        "confidence": onnx_res.get("confidence", "none"),
    }
    prov = _make_provenance(ext_status, onnx_status)
    method_suffix = " + Offline ViT-S ONNX Classifier" if onnx_res.get("available") else ""

    # Handle invalid/corrupted C2PA claim with zero corroborating evidence cleanly as Inconclusive
    if c2pa_val == "invalid" and prob < 0.55 and (onnx_prob is None or float(onnx_prob) <= 0.77):
        return {
            "ai_generated": "Inconclusive",
            "ai_status": AI_STATUS_INCONCLUSIVE,
            "confidence": "low",
            "classifier_probability": round(prob, 3),
            "onnx_classifier": onnx_summary,
            "detection_method": f"C2PA + Local Image Forensics Fallback{method_suffix}",
            "evidence": evidence or ["Invalid C2PA credentials; reliable provenance cannot be established."],
            "limitations": list(dict.fromkeys(limitations)),
        }, ext_status, prov

    # Enforce strict policy: ONNX 0.50-0.77 -> INCONCLUSIVE (unless explicit AI metadata/PNG chunk prob >= 0.85)
    has_explicit_ai_meta = bool(syn.get("generator_detected") or syn.get("c2pa_ai_asserted"))
    if (
        onnx_prob is not None
        and 0.50 <= float(onnx_prob) <= 0.77
        and not has_explicit_ai_meta
    ):
        return {
            "ai_generated": "Inconclusive",
            "ai_status": AI_STATUS_INCONCLUSIVE,
            "confidence": "low",
            "classifier_probability": round(float(onnx_prob), 3),
            "onnx_classifier": onnx_summary,
            "detection_method": "Offline ViT-S ONNX Classifier + Local Signal Forensics",
            "evidence": evidence or [
                f"Offline ONNX classifier score ({float(onnx_prob):.1%}) is inside the 0.50-0.77 INCONCLUSIVE policy band."
            ],
            "limitations": list(dict.fromkeys(limitations)),
        }, ext_status, prov

    if (onnx_prob is not None and float(onnx_prob) > 0.77) or prob >= 0.75:
        conf = "high" if (prob >= 0.85 or (onnx_prob is not None and float(onnx_prob) >= 0.85)) else "medium"
        return {
            "ai_generated": "Likely",
            "ai_status": AI_STATUS_LIKELY,
            "confidence": conf,
            "classifier_probability": round(max(prob, float(onnx_prob or 0.0)), 3),
            "onnx_classifier": onnx_summary,
            "detection_method": f"Local Metadata & Spectral/Noise Forensics{method_suffix}",
            "evidence": evidence or [
                "Classifier/local indicators exceed 0.77 threshold (indicates LIKELY AI-GENERATED, not proven AI origin)."
            ],
            "limitations": list(dict.fromkeys(limitations)),
        }, ext_status, prov

    if prob >= 0.55 and onnx_prob is None:
        return {
            "ai_generated": "Likely",
            "ai_status": AI_STATUS_LIKELY,
            "confidence": "medium",
            "classifier_probability": round(prob, 3),
            "onnx_classifier": onnx_summary,
            "detection_method": "Local Spectral / Noise Residual Forensics",
            "evidence": evidence or ["Moderate local spectral/noise synthesis anomalies detected (not proven AI origin)."],
            "limitations": list(dict.fromkeys(limitations)),
        }, ext_status, prov

    # If external verification failed AND no C2PA was present, be conservative if nothing local triggered
    if ext_status == "Unavailable":
        return {
            "ai_generated": "Inconclusive",
            "ai_status": AI_STATUS_INCONCLUSIVE,
            "confidence": "low",
            "classifier_probability": round(prob, 3),
            "onnx_classifier": onnx_summary,
            "detection_method": f"Local Forensics (External Verification Unavailable){method_suffix}",
            "evidence": evidence or ["External verification service unavailable; local heuristic found insufficient signal for conclusive determination."],
            "limitations": list(dict.fromkeys(limitations)),
        }, ext_status, prov

    neg_conf = "medium" if (onnx_res.get("available") and onnx_prob is not None and float(onnx_prob) <= 0.25) else "low"
    return {
        "ai_generated": "Not detected",
        "ai_status": AI_STATUS_NOT_DETECTED,
        "confidence": neg_conf,
        "classifier_probability": round(max(prob, float(onnx_prob or 0.0)), 3),
        "onnx_classifier": onnx_summary,
        "detection_method": f"Local C2PA, Metadata & Spectral/Noise Forensics{method_suffix}",
        "evidence": evidence or ["No positive classifier detection or verified AI provenance (does not prove human creation)."],
        "limitations": list(dict.fromkeys(limitations)),
    }, ext_status, prov


def _sanitize_non_branded_signals(signals: list[str]) -> list[str]:
    """Strip any specific model/LLM brand names so Feature 2 never reports specific models."""
    cleaned: list[str] = []
    branded_re = re.compile(
        r"\b(chatgpt|gpt-4o|openai|dall-e|dall·e|gemini|imagen|claude|anthropic|midjourney|stable diffusion|automatic1111|comfyui|adobe firefly|firefly|ideogram|leonardo|flux|sora|grok|recraft|kling|runway|copilot)\b",
        re.IGNORECASE,
    )
    for sig in signals:
        sanitized = branded_re.sub("AI-generator signature", sig)
        cleaned.append(sanitized)
    return list(dict.fromkeys(cleaned))


def _external_status_only(img_path: Path) -> str:
    if not bool(getattr(settings, "OPENAI_PROVENANCE_ENABLED", False)):
        return "Disabled"
    if not str(getattr(settings, "OPENAI_API_KEY", "") or "").strip():
        return "Unavailable"
    return "Available"


def _inconclusive_image_report(
    display_name: str,
    reason: str,
    local_available: str,
    demo_flag: str,
) -> dict[str, Any]:
    ed = {
        "editing_status": "INCONCLUSIVE",
        "editing_detected": "Inconclusive",
        "editing_application": "UNKNOWN",
        "suspected_encoder": "UNKNOWN",
        "editing_date": "UNKNOWN",
        "editing_date_source": "Unavailable (file could not be parsed)",
        "creation_date": "UNKNOWN",
        "creation_date_source": "Unavailable",
        "evidence": [reason],
        "limitations": ["Corrupted or unreadable images cannot be reliably inspected."],
    }
    ai = {
        "ai_generated": "Inconclusive",
        "ai_status": AI_STATUS_INCONCLUSIVE,
        "confidence": "none",
        "classifier_probability": None,
        "onnx_classifier": {"available": False, "status": "unavailable"},
        "detection_method": "Fallback (File Unreadable)",
        "evidence": [reason],
        "limitations": [
            "Does not identify specific LLM or generator brands/models by design.",
            "Absence of verifiable provenance or readable pixels prevents determination.",
        ],
    }
    ext_st = "Disabled" if not getattr(settings, "OPENAI_PROVENANCE_ENABLED", False) else "Unavailable"
    prov = {
        "c2pa_present": False,
        "c2pa_validation_status": "unavailable",
        "c2pa_trust_status": "none",
        "c2pa_ai_asserted": False,
        "synthid": {
            "status": "VERIFICATION UNAVAILABLE",
            "detail": "Offline cryptographic SynthID verification is unavailable without an authorized verifier service.",
            "independent_from_onnx": True,
        },
        "synthid_status": "VERIFICATION UNAVAILABLE (Requires Authorized Verifier Service)",
        "external_verification_status": ext_st,
        "onnx_model_status": "unavailable",
    }
    return {
        "file_name": display_name,
        "simulated_demo": False,
        "demo_banner": None,
        "editing_analysis": ed,
        "ai_analysis": ai,
        "provenance": prov,
        "final_report": _build_separated_final_report(ed, ai, prov),
        "service_status": {
            "local_detection": local_available,
            "external_verification": ext_st,
            "demo_mode": demo_flag,
            "onnx_classifier": "Unavailable",
            "c2pa_verification": "Unavailable",
            "synthid_verification": "VERIFICATION UNAVAILABLE",
        },
    }


def _extract_xmp_editor_and_dates(xmp_text: str, software_tags: list[tuple[str, str]]) -> None:
    for pat, label in (
        (r'xmp:CreatorTool="([^"]+)"', "XMP CreatorTool"),
        (r"<xmp:CreatorTool>([^<]+)</xmp:CreatorTool>", "XMP CreatorTool"),
        (r'stEvt:softwareAgent="([^"]+)"', "XMP History softwareAgent"),
        (r"<stEvt:softwareAgent>([^<]+)</stEvt:softwareAgent>", "XMP History softwareAgent"),
        (r'pdf:Producer="([^"]+)"', "XMP Producer"),
    ):
        for m in re.findall(pat, xmp_text, re.IGNORECASE):
            if m.strip():
                software_tags.append((label, m.strip()))


def _extract_xmp_dates(xmp_text: str) -> tuple[str | None, str | None, str | None, str | None]:
    mod_val = None
    mod_src = None
    cre_val = None
    cre_src = None
    for pat, label in (
        (r'xmp:ModifyDate="([^"]+)"', "XMP ModifyDate"),
        (r"<xmp:ModifyDate>([^<]+)</xmp:ModifyDate>", "XMP ModifyDate"),
        (r'xmp:MetadataDate="([^"]+)"', "XMP MetadataDate"),
        (r"<xmp:MetadataDate>([^<]+)</xmp:MetadataDate>", "XMP MetadataDate"),
    ):
        m = re.search(pat, xmp_text, re.IGNORECASE)
        if m:
            mod_val = _format_timestamp(m.group(1))
            mod_src = label
            break

    for pat, label in (
        (r'xmp:CreateDate="([^"]+)"', "XMP CreateDate"),
        (r"<xmp:CreateDate>([^<]+)</xmp:CreateDate>", "XMP CreateDate"),
    ):
        m = re.search(pat, xmp_text, re.IGNORECASE)
        if m:
            cre_val = _format_timestamp(m.group(1))
            cre_src = label
            break

    return mod_val, mod_src, cre_val, cre_src


def _format_timestamp(raw: str) -> str:
    s = raw.strip()
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d"):
        try:
            dt = datetime.strptime(s[:19], fmt)
            return dt.strftime("%d %B %Y %H:%M:%S").lstrip("0")
        except ValueError:
            continue
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        try:
            dt = datetime.strptime(s[:10], "%Y-%m-%d")
            return dt.strftime("%d %B %Y").lstrip("0")
        except ValueError:
            pass
    return s
