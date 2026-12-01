"""
ForgeShield AI — Layer 7d: Attribution Fusion Engine
====================================================
Fuses outputs from:
  • editor_fingerprint.py
  • xmp_forensics.py
  • synthetic_image_detector.py
  • llm_text_detector.py
  • generator_pdf_signatures.py
  • font_glyph_consistency.py
against the context-aware policy (attribution_policy.yaml).

Outputs the structured attribution object:
  {
    "likely_tools": [{"tool": "Adobe Acrobat", "confidence": 0.87, "evidence": [...]}],
    "llm_content_probability": 0.0-1.0,
    "synthetic_image_probability": 0.0-1.0,
    "context_flag": "...",
    ... (detailed sub-results & calibrated penalties)
  }
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from config import settings

logger = logging.getLogger(__name__)

_DEFAULT_POLICY_PATH = Path(__file__).parent / "data" / "attribution_policy.yaml"


def load_attribution_policy() -> dict[str, Any]:
    path = Path(getattr(settings, "ATTRIBUTION_POLICY", _DEFAULT_POLICY_PATH))
    if not path.exists():
        path = _DEFAULT_POLICY_PATH
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as e:
        logger.warning(f"Failed loading attribution policy YAML: {e}")
        return {}


def fuse_attribution(
    doc_type: str,
    ext: str,
    fingerprint_res: dict[str, Any] | None = None,
    xmp_res: dict[str, Any] | None = None,
    generator_res: dict[str, Any] | None = None,
    font_glyph_res: dict[str, Any] | None = None,
    synthetic_res: dict[str, Any] | None = None,
    llm_text_res: dict[str, Any] | None = None,
    pdf_forensics: dict[str, Any] | None = None,
    tamper_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fuse all Layer 7 signals with document-type context policy."""
    policy = load_attribution_policy()
    doc_policies = policy.get("document_policies", {})
    doc_policy = doc_policies.get(doc_type, doc_policies.get("unknown", {}))
    whitelist = [w.lower() for w in policy.get("official_producer_whitelist", [])]

    fingerprint_res = fingerprint_res or {}
    xmp_res = xmp_res or {}
    generator_res = generator_res or {}
    font_glyph_res = font_glyph_res or {}
    synthetic_res = synthetic_res or {}
    llm_text_res = llm_text_res or {}
    pdf_forensics = pdf_forensics or {}
    tamper_result = tamper_result or {}

    # ── 1. Assemble likely_tools ──────────────────────────────────────
    likely_tools: list[dict[str, Any]] = []
    seen: set[str] = set()

    for t in fingerprint_res.get("detected_tools", []):
        ev = list(t.get("evidence", []))
        if xmp_res.get("findings"):
            ev.extend([f["detail"] for f in xmp_res["findings"][:2]])
        likely_tools.append({
            "tool": t["tool"],
            "version": t.get("version"),
            "category": t.get("category", "consumer_editor"),
            "confidence": round(float(t.get("confidence", 0.85)), 2),
            "evidence": ev[:6],
        })
        seen.add(t["tool"])

    if synthetic_res.get("generator_detected") and synthetic_res["generator_detected"] not in seen:
        likely_tools.append({
            "tool": synthetic_res["generator_detected"],
            "version": None,
            "category": "ai_image_generator",
            "confidence": round(float(synthetic_res.get("synthetic_image_probability", 0.90)), 2),
            "evidence": list(synthetic_res.get("signals", []))[:6],
        })
        seen.add(synthetic_res["generator_detected"])

    for g in generator_res.get("generators", []):
        if g["tool"] not in seen:
            likely_tools.append({
                "tool": g["tool"],
                "version": None,
                "category": "programmatic_generator",
                "confidence": round(float(g.get("confidence", 0.90)), 2),
                "evidence": [g.get("evidence", "Generator signature")],
            })
            seen.add(g["tool"])

    # ── 2. Check Official Producer Whitelist & Clean Re-save Guard ────
    raw_corpus = " ".join(
        [str(s) for s in fingerprint_res.get("raw_signals", [])]
        + [str((pdf_forensics.get("metadata") or {}).get("creator") or "")]
        + [str((pdf_forensics.get("metadata") or {}).get("producer") or "")]
    ).lower()
    has_official_whitelist = any(w in raw_corpus for w in whitelist)

    pdf_flags = set(pdf_forensics.get("flags", []) or [])
    xmp_flags = set(xmp_res.get("flags", []) or [])
    has_corroborating_anomaly = bool(
        tamper_result.get("tampered")
        or font_glyph_res.get("has_anomalies")
        or ("incremental_update" in pdf_flags)
        or ("xobject_overlay" in pdf_flags)
        or ("late_modification" in pdf_flags)
        or ("font_inconsistency" in pdf_flags)
        or ("xmp_history_tool_change" in xmp_flags)
    )

    # ── 3. Policy Evaluation & Calibrated Layer 7 Penalties ───────────
    llm_prob = round(float(llm_text_res.get("llm_content_probability", 0.0)), 3)
    synth_prob = round(float(synthetic_res.get("synthetic_image_probability", 0.0)), 3)

    editor_policy = doc_policy.get("consumer_editor", "MODERATE")
    gen_policy = doc_policy.get("programmatic_generator", "MODERATE")
    llm_policy = doc_policy.get("llm_text", "LOW_SIGNAL")
    synth_policy = doc_policy.get("synthetic_image", "SUSPICIOUS")
    is_photo_id = bool(doc_policy.get("is_photo_id", False))

    has_consumer_editor = any(t.get("category") in ("consumer_editor", "web_canvas") for t in likely_tools)
    is_only_skia = all(t.get("category") == "web_canvas" for t in likely_tools) and bool(likely_tools)

    editor_penalty = 0.0
    generator_penalty = 0.0
    llm_penalty = 0.0
    synthetic_penalty = 0.0
    font_glyph_penalty = 0.0
    context_flag = "CLEAN_BASELINE"

    if has_consumer_editor:
        if has_official_whitelist and not has_corroborating_anomaly:
            # Legitimately re-saved official bank/payroll PDF with no other anomaly
            editor_penalty = 0.0
            context_flag = "OFFICIAL_ORIGIN_BENIGN_RESAVE"
        elif editor_policy == "INFORMATIONAL":
            editor_penalty = 0.0
            context_flag = "INFORMATIONAL_CONTEXT"
        elif is_only_skia and not has_corroborating_anomaly:
            editor_penalty = 12.0 if editor_policy == "SUSPICIOUS" else 0.0
            context_flag = "WEB_PRINT_EXPORT_MODERATE"
        elif editor_policy == "SUSPICIOUS":
            editor_penalty = 25.0
            context_flag = "SUSPICIOUS_CONSUMER_EDITOR_ON_OFFICIAL_DOC"
        else:
            editor_penalty = 12.0
            context_flag = "MODERATE_EDITOR_CONTEXT"

    if generator_res.get("flagged") and gen_policy in ("SUSPICIOUS", "MODERATE"):
        generator_penalty = 20.0 if gen_policy == "SUSPICIOUS" else 10.0
        if context_flag == "CLEAN_BASELINE":
            context_flag = "SUSPICIOUS_PROGRAMMATIC_GENERATOR"

    if llm_policy not in ("N/A", "INFORMATIONAL", "LOW_SIGNAL"):
        if llm_prob >= getattr(settings, "LLM_TEXT_HIGH_THRESHOLD", 0.80):
            llm_penalty = 20.0
            if context_flag == "CLEAN_BASELINE":
                context_flag = "HIGH_LLM_CONTENT_PROBABILITY"
        elif llm_prob >= getattr(settings, "LLM_TEXT_MEDIUM_THRESHOLD", 0.60):
            llm_penalty = 10.0
            if context_flag == "CLEAN_BASELINE":
                context_flag = "MEDIUM_LLM_CONTENT_PROBABILITY"
    elif llm_prob >= getattr(settings, "LLM_TEXT_MEDIUM_THRESHOLD", 0.60) and context_flag == "CLEAN_BASELINE":
        context_flag = "INFORMATIONAL_LLM_STYLE"

    if synth_policy != "INFORMATIONAL":
        if synth_prob >= getattr(settings, "SYNTHETIC_IMAGE_HIGH", 0.75):
            synthetic_penalty = 30.0
            context_flag = "HIGH_SYNTHETIC_IMAGE_PROBABILITY"
        elif synth_prob >= getattr(settings, "SYNTHETIC_IMAGE_MEDIUM", 0.55):
            synthetic_penalty = 15.0
            if context_flag == "CLEAN_BASELINE":
                context_flag = "MEDIUM_SYNTHETIC_IMAGE_PROBABILITY"

    if font_glyph_res.get("has_anomalies"):
        font_glyph_penalty = 15.0
        if context_flag == "CLEAN_BASELINE":
            context_flag = "FONT_GLYPH_ANOMALY_DETECTED"

    # Combine signature fingerprint for Fraud DNA / Graph
    primary_sig = likely_tools[0]["tool"] if likely_tools else ""
    font_fp = font_glyph_res.get("font_fingerprint") or fingerprint_res.get("font_subset_fingerprint", "")

    return {
        "likely_tools": likely_tools,
        "llm_content_probability": llm_prob,
        "synthetic_image_probability": synth_prob,
        "context_flag": context_flag,
        "doc_type": doc_type,
        "is_photo_id": is_photo_id,
        "has_official_whitelist": has_official_whitelist,
        "has_corroborating_anomaly": has_corroborating_anomaly,
        "penalties": {
            "editor_attribution_penalty": editor_penalty,
            "generator_pdf_penalty": generator_penalty,
            "llm_content_penalty": llm_penalty,
            "synthetic_image_penalty": synthetic_penalty,
            "font_glyph_penalty": font_glyph_penalty,
        },
        "xmp_forensics": xmp_res,
        "generator_pdf": generator_res,
        "font_glyph_anomalies": font_glyph_res.get("anomalies", []),
        "llm_stylometry": llm_text_res,
        "synthetic_image_details": synthetic_res,
        "editor_signature_key": primary_sig,
        "font_subset_fingerprint": font_fp,
    }
