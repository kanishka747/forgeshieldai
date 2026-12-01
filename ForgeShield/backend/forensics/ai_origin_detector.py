"""
ForgeShield AI — Phase 4: Layered AI-Generated Image Origin Detector
====================================================================
Priority hierarchy:
  Priority 1: C2PA provenance verification (`c2pa_verifier.py`)
  Priority 2: Supported SynthID watermark verification hook (if available)
  Priority 3: Optional OpenAI Content Provenance API (`openai_provenance.py`)
  Priority 4: Local signal / heuristic inspection (only as non-definitive signal)

Strict epistemic honesty rules:
  • NEVER invent model signatures or pretend to have a universal watermark detector.
  • NEVER use pixel classifiers to claim an exact generating LLM/model name.
  • Report exact provider/model ONLY when backed by cryptographically valid
    provenance (trusted C2PA or verified provenance check) or verified watermark.
  • Otherwise report strictly conservative assessments:
      "Verified AI-generated" | "Likely AI-generated" |
      "AI-origin evidence detected" | "Model unidentified" | "Inconclusive"
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any

from forensics.c2pa_verifier import verify_c2pa_provenance
from forensics.openai_provenance import check_openai_provenance
from forensics.synthetic_image_detector import analyze_synthetic_image

logger = logging.getLogger(__name__)


def _infer_provider_from_verified_claim(signer: str | None, model_info: str | None) -> str | None:
    text = f"{signer or ''} {model_info or ''}".lower()
    if not text.strip():
        return None
    if any(k in text for k in ("openai", "dall-e", "dall·e", "chatgpt", "sora")):
        return "OpenAI"
    if any(k in text for k in ("google", "imagen", "gemini", "deepmind")):
        return "Google"
    if any(k in text for k in ("adobe", "firefly")):
        return "Adobe"
    if "midjourney" in text:
        return "Midjourney"
    if any(k in text for k in ("stability", "stable diffusion", "flux")):
        return "Stability / Diffusion"
    return signer or None


def detect_ai_image_origin(
    file_path: Path | str,
    doc_type: str = "unknown",
    c2pa_result: dict[str, Any] | None = None,
    external_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Run layered Priority 1..4 AI image origin analysis on an image or PDF (scanning embedded sub-images).
    """
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return _inconclusive_result("Target file unavailable for AI-origin detection.")

    ext = path.suffix.lower()
    evidence: list[str] = []
    limitations: list[str] = []

    # ── Priority 1: C2PA Content Provenance Verification ───────────────
    c2pa_res = c2pa_result if c2pa_result is not None else verify_c2pa_provenance(path)
    if c2pa_res.get("c2pa_present"):
        if c2pa_res.get("trust_status") == "trusted" and c2pa_res.get("validation_status") == "valid":
            if c2pa_res.get("ai_generation_action"):
                provider = _infer_provider_from_verified_claim(
                    c2pa_res.get("signer_or_issuer"),
                    c2pa_res.get("model_information_if_present"),
                )
                return {
                    "assessment": "Verified AI-generated",
                    "status": "verified_ai_generated",
                    "provider": provider or c2pa_res.get("signer_or_issuer"),
                    "model": c2pa_res.get("model_information_if_present") or "Disclosed via C2PA",
                    "provenance_verified": True,
                    "confidence": "high",
                    "detection_tier": "Priority 1: C2PA Content Provenance",
                    "synthid_status": "not_checked_not_needed",
                    "c2pa_result": c2pa_res,
                    "external_verification": external_result or check_openai_provenance(path),
                    "evidence": list(dict.fromkeys(c2pa_res.get("evidence", []))),
                    "limitations": [
                        "Verified via embedded C2PA Content Credentials signature and certificate chain."
                    ],
                }
            # Valid trusted non-AI provenance (e.g. camera/capture or verified edit)
            evidence.extend(c2pa_res.get("evidence", []))
        elif c2pa_res.get("validation_status") in ("invalid", "valid_signature_untrusted_cert", "unverified"):
            # Do NOT trust unverified or invalid provenance claims!
            evidence.append(
                f"C2PA manifest present but validation_status='{c2pa_res.get('validation_status')}', trust_status='{c2pa_res.get('trust_status')}' — provenance claim NOT trusted."
            )
            limitations.append("Unverified or invalid C2PA manifest cannot establish provider or model provenance.")

    # ── Priority 2: SynthID Verification Hook ─────────────────────────
    # Note: Public offline Google SynthID cryptographic watermark verification keys are not bundled.
    # Never fabricate SynthID matches.
    synthid_status = "unavailable_offline"
    limitations.append(
        "Google SynthID cryptographic watermark verification is not available offline without an authorized verifier service."
    )

    # ── Priority 3: Optional OpenAI Content Provenance API ────────────
    ext_res = external_result if external_result is not None else check_openai_provenance(path)
    if ext_res.get("checked") and ext_res.get("status") == "completed":
        val_state = str(ext_res.get("validation_state") or "").lower()
        outcome = str(ext_res.get("c2pa_outcome") or ext_res.get("synthid_outcome") or "").lower()
        if val_state in ("valid", "verified") or "ai" in outcome or "verified" in outcome:
            return {
                "assessment": "Verified AI-generated",
                "status": "verified_ai_generated",
                "provider": ext_res.get("issuer") or "OpenAI",
                "model": ext_res.get("model") or "Verified via OpenAI Provenance API",
                "provenance_verified": True,
                "confidence": "high",
                "detection_tier": "Priority 3: OpenAI Content Provenance API",
                "synthid_status": ext_res.get("synthid_outcome") or synthid_status,
                "c2pa_result": c2pa_res,
                "external_verification": ext_res,
                "evidence": [
                    f"External OpenAI provenance verification succeeded (issuer={ext_res.get('issuer')}, model={ext_res.get('model')})."
                ],
                "limitations": [
                    "External API covers supported OpenAI provenance signals and does not certify other AI vendors."
                ],
            }

    # ── Priority 4: Local Non-Definitive Image Signals ────────────────
    if ext == ".pdf":
        pdf_scan = _scan_pdf_embedded_images_origin(path)
        evidence.extend(pdf_scan["evidence"])
        limitations.extend(pdf_scan["limitations"])
        prob = pdf_scan["max_probability"]
        if pdf_scan["has_verified_ai_c2pa"]:
            return {
                "assessment": "Verified AI-generated",
                "status": "verified_ai_generated",
                "provider": pdf_scan["verified_provider"],
                "model": pdf_scan["verified_model"],
                "provenance_verified": True,
                "confidence": "high",
                "detection_tier": "Priority 1: Embedded Image C2PA Provenance",
                "synthid_status": synthid_status,
                "c2pa_result": c2pa_res,
                "external_verification": ext_res,
                "evidence": list(dict.fromkeys(evidence)),
                "limitations": list(dict.fromkeys(limitations)),
            }
        if prob >= 0.75:
            assessment = "Likely AI-generated"
            status = "likely_ai_generated"
            conf = "medium"
        elif prob >= 0.50:
            assessment = "AI-origin evidence detected"
            status = "ai_evidence_detected"
            conf = "low"
        else:
            assessment = "Inconclusive"
            status = "inconclusive"
            conf = "none"

        return {
            "assessment": assessment,
            "status": status,
            "provider": None,
            "model": "Model unidentified" if status != "inconclusive" else None,
            "provenance_verified": False,
            "confidence": conf,
            "detection_tier": "Priority 4: Local Embedded Image Forensics",
            "synthid_status": synthid_status,
            "c2pa_result": c2pa_res,
            "external_verification": ext_res,
            "evidence": list(dict.fromkeys(evidence)),
            "limitations": list(dict.fromkeys(limitations)),
        }

    if ext in {".jpg", ".jpeg", ".png", ".tiff", ".tif", ".bmp", ".webp"}:
        photo_id_types = {"aadhaar_card", "pan_card", "driving_license"}
        syn = analyze_synthetic_image(
            image_path=path,
            is_full_page_scan=(doc_type not in photo_id_types and doc_type != "image"),
        )
        # Note: even if doc_type == "unknown", run heuristic signal inspection ONLY when explicitly an image upload
        if syn.get("skipped_full_page") and doc_type == "unknown":
            syn = analyze_synthetic_image(image_path=path, is_full_page_scan=False)

        prob = float(syn.get("synthetic_image_probability", 0.0))
        sigs = list(syn.get("signals", []))
        evidence.extend(sigs)

        # IMPORTANT: Do NOT trust unsigned PNG metadata text chunks or pixel heuristics to certify exact model/LLM identity!
        if sigs and syn.get("generator_detected"):
            limitations.append(
                "Detected unverified metadata chunk hints; without cryptographic C2PA/watermark provenance, metadata alone cannot conclusively prove generating model."
            )

        if prob >= 0.75:
            assessment = "Likely AI-generated"
            status = "likely_ai_generated"
            conf = "medium"
        elif prob >= 0.50:
            assessment = "AI-origin evidence detected"
            status = "ai_evidence_detected"
            conf = "low"
        else:
            assessment = "Inconclusive"
            status = "inconclusive"
            conf = "none"

        limitations.append(
            "Signal-level spectral/noise heuristics cannot reliably identify the specific generating model without verified provenance."
        )
        return {
            "assessment": assessment,
            "status": status,
            "provider": None,
            "model": "Model unidentified" if status != "inconclusive" else None,
            "provenance_verified": False,
            "confidence": conf,
            "detection_tier": "Priority 4: Local Signal Forensics",
            "synthid_status": synthid_status,
            "c2pa_result": c2pa_res,
            "external_verification": ext_res,
            "evidence": list(dict.fromkeys(evidence)) or ["No verifiable AI-origin provenance or strong synthesis signature detected."],
            "limitations": list(dict.fromkeys(limitations)),
        }

    return _inconclusive_result(f"Unsupported file format '{ext or 'none'}' for AI image origin inspection.")


def _scan_pdf_embedded_images_origin(pdf_path: Path, max_images: int = 8) -> dict[str, Any]:
    """Extract embedded images from PDF pages and run Priority 1 + Priority 4 checks."""
    evidence: list[str] = []
    limitations: list[str] = []
    max_prob = 0.0
    scanned = 0
    has_verified_ai_c2pa = False
    verified_provider: str | None = None
    verified_model: str | None = None

    try:
        import fitz

        doc = fitz.open(str(pdf_path))
        with tempfile.TemporaryDirectory() as tmpdir:
            for page_idx in range(min(4, len(doc))):
                page = doc[page_idx]
                for img_info in page.get_images(full=True):
                    if scanned >= max_images:
                        break
                    xref = img_info[0]
                    pix = doc.extract_image(xref)
                    if not pix or not pix.get("image"):
                        continue
                    ext = pix.get("ext", "png")
                    w, h = pix.get("width", 0), pix.get("height", 0)
                    if w < 64 or h < 64:
                        continue
                    scanned += 1
                    tmp_file = Path(tmpdir) / f"emb_{page_idx}_{xref}.{ext}"
                    tmp_file.write_bytes(pix["image"])

                    c2pa_sub = verify_c2pa_provenance(tmp_file)
                    if c2pa_sub.get("trust_status") == "trusted" and c2pa_sub.get("ai_generation_action"):
                        has_verified_ai_c2pa = True
                        verified_provider = _infer_provider_from_verified_claim(
                            c2pa_sub.get("signer_or_issuer"),
                            c2pa_sub.get("model_information_if_present"),
                        )
                        verified_model = c2pa_sub.get("model_information_if_present") or "Disclosed via C2PA"
                        evidence.append(f"Embedded image (p.{page_idx+1}, {w}x{h}) carries verified AI C2PA provenance.")

                    syn_sub = analyze_synthetic_image(image_path=tmp_file, is_full_page_scan=False)
                    sub_prob = float(syn_sub.get("synthetic_image_probability", 0.0))
                    if sub_prob > max_prob:
                        max_prob = sub_prob
                    for s in syn_sub.get("signals", []):
                        evidence.append(f"Embedded image p.{page_idx+1} ({w}x{h}): {s}")
        doc.close()
    except Exception as exc:
        limitations.append(f"PDF embedded image extraction warning: {exc}")

    if scanned == 0:
        evidence.append("No embedded raster images (>= 64x64 px) found inside PDF pages.")
    else:
        evidence.insert(0, f"Scanned {scanned} embedded raster image(s) (>= 64x64 px) extracted from PDF pages.")
    limitations.append(
        "Unverified signal checks on PDF-embedded images cannot identify specific providers or models without C2PA/watermark provenance."
    )
    return {
        "scanned_count": scanned,
        "max_probability": max_prob,
        "has_verified_ai_c2pa": has_verified_ai_c2pa,
        "verified_provider": verified_provider,
        "verified_model": verified_model,
        "evidence": evidence,
        "limitations": limitations,
    }


def _inconclusive_result(reason: str) -> dict[str, Any]:
    return {
        "assessment": "Inconclusive",
        "status": "inconclusive",
        "provider": None,
        "model": None,
        "provenance_verified": False,
        "confidence": "none",
        "detection_tier": "None",
        "synthid_status": "unavailable_offline",
        "c2pa_result": None,
        "external_verification": None,
        "evidence": [reason],
        "limitations": ["Origin attribution cannot be established from unavailable or unsupported media."],
    }
