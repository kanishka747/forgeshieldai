"""
ForgeShield AI — Phase 3: C2PA Content Provenance Verification
==============================================================
Uses the official `c2pa-python` SDK (`c2pa.Reader`) to inspect embedded
C2PA Content Credentials manifests, digital signature validity, certificate
trust status, recorded actions, AI generation assertions, and ingredients.

Strict rules:
  • Never trusts invalid, tampered, or untrusted provenance manifests.
  • A missing manifest is NEVER interpreted as proof of human authorship.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_AI_DIGITAL_SOURCE_MARKERS = (
    "trainedalgorithmicmedia",
    "compositewithtrainedalgorithmicmedia",
    "algorithmicmedia",
    "trained_algorithmic_media",
)


def verify_c2pa_provenance(file_path: Path | str) -> dict[str, Any]:
    """
    Verify embedded C2PA Content Credentials on a PDF or image file.

    Returns exact Phase 3 schema:
      c2pa_present, validation_status, signer_or_issuer, recorded_actions,
      ai_generation_action, model_information_if_present,
      generated_timestamp_if_present, trust_status, evidence
    """
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return _not_present_result(
            evidence=[f"File unreadable or missing: {path.name}"],
            limitations=["C2PA inspection could not access the target file."],
        )

    try:
        import c2pa
    except ImportError:
        return {
            "c2pa_present": False,
            "validation_status": "sdk_unavailable",
            "signer_or_issuer": None,
            "recorded_actions": [],
            "ai_generation_action": False,
            "model_information_if_present": None,
            "generated_timestamp_if_present": None,
            "trust_status": "not_applicable",
            "evidence": ["c2pa-python library is not installed in the backend environment."],
            "ingredients": [],
            "limitations": [
                "Install c2pa-python to verify cryptographic C2PA manifests. Absence of C2PA never proves human creation."
            ],
        }

    ext = path.suffix.lower().lstrip(".")
    # Ensure format is supported by c2pa-python
    if not ext:
        return _not_present_result(
            evidence=["File lacks an extension for C2PA MIME mapping."],
            limitations=["Missing manifest does not indicate human authorship."],
        )

    try:
        with c2pa.Reader(str(path)) as reader:
            raw_json = reader.json()
            manifest_store = json.loads(raw_json) if raw_json else {}
            validation_state = None
            validation_results = {}
            is_valid_flag: bool | None = None

            try:
                validation_state = reader.get_validation_state()
            except Exception:
                pass
            try:
                validation_results = reader.get_validation_results() or {}
            except Exception:
                pass
            try:
                is_valid_flag = bool(reader.is_valid())
            except Exception:
                is_valid_flag = None

            return _parse_manifest_store(
                manifest_store,
                validation_state=validation_state,
                validation_results=validation_results,
                is_valid_flag=is_valid_flag,
            )

    except Exception as exc:
        msg = str(exc)
        low = msg.lower()
        # Distinguish "no manifest embedded" from "invalid/corrupted manifest"
        if any(
            k in low
            for k in (
                "manifestnotfound",
                "no manifest",
                "jumbf not found",
                "notfound",
                "c2pa data not found",
                "no active manifest",
            )
        ):
            return _not_present_result(
                evidence=["No embedded C2PA Content Credentials manifest found in file."],
                limitations=[
                    "A missing C2PA manifest does not prove human creation or absence of AI/tool editing."
                ],
            )
        if any(k in low for k in ("unsupported", "notsupported", "could not determine")):
            return _not_present_result(
                evidence=[f"Format '{ext}' is unsupported or lacks C2PA container ({msg[:120]})."],
                limitations=["A missing or unsupported C2PA container never proves human creation."],
            )

        # Corrupted / tampered / invalid credential claim
        logger.warning(f"C2PA verification error/invalid credential for {path.name}: {msg}")
        return {
            "c2pa_present": True if ("c2pa" in low or "jumbf" in low or "signature" in low or "claim" in low) else False,
            "validation_status": "invalid",
            "signer_or_issuer": None,
            "recorded_actions": [],
            "ai_generation_action": False,
            "model_information_if_present": None,
            "generated_timestamp_if_present": None,
            "trust_status": "invalid",
            "evidence": [f"C2PA manifest parsing/validation failed (never trusted): {msg[:180]}"],
            "ingredients": [],
            "limitations": [
                "Invalid or malformed C2PA credentials cannot verify provenance or authenticity."
            ],
        }


def _not_present_result(evidence: list[str], limitations: list[str]) -> dict[str, Any]:
    return {
        "c2pa_present": False,
        "validation_status": "not_present",
        "signer_or_issuer": None,
        "recorded_actions": [],
        "ai_generation_action": False,
        "model_information_if_present": None,
        "generated_timestamp_if_present": None,
        "trust_status": "not_applicable",
        "evidence": evidence,
        "ingredients": [],
        "limitations": limitations,
    }


def _parse_manifest_store(
    store: dict[str, Any],
    validation_state: Any,
    validation_results: dict[str, Any],
    is_valid_flag: bool | None,
) -> dict[str, Any]:
    active_id = store.get("active_manifest")
    manifests = store.get("manifests") or {}
    active = manifests.get(active_id) if active_id and active_id in manifests else (
        next(iter(manifests.values()), {}) if manifests else store
    )

    if not active:
        return _not_present_result(
            evidence=["No active C2PA manifest present."],
            limitations=["Absence of a C2PA manifest never proves human authorship."],
        )

    evidence: list[str] = ["Embedded C2PA manifest detected."]
    recorded_actions: list[dict[str, Any]] = []
    ingredients_out: list[str] = []
    ai_gen_action = False
    model_info: str | None = None

    sig_info = active.get("signature_info") or {}
    signer_or_issuer = sig_info.get("issuer") or sig_info.get("common_name") or None
    gen_timestamp = sig_info.get("time") or None

    # Model / generator metadata
    claim_gen_info = active.get("claim_generator_info") or []
    if isinstance(claim_gen_info, list) and claim_gen_info:
        parts = [f"{g.get('name', '')} {g.get('version', '')}".strip() for g in claim_gen_info if isinstance(g, dict)]
        model_info = ", ".join(p for p in parts if p) or None
    if not model_info and active.get("claim_generator"):
        model_info = str(active["claim_generator"])

    # Assertions: actions & AI digitalSourceType
    for assertion in active.get("assertions") or []:
        label = str(assertion.get("label", ""))
        data = assertion.get("data") or {}
        if "actions" in label and isinstance(data, dict):
            for act in data.get("actions") or []:
                if not isinstance(act, dict):
                    continue
                action_name = str(act.get("action", "unknown"))
                dst = str(act.get("digitalSourceType", ""))
                sw = act.get("softwareAgent")
                sw_str = sw.get("name") if isinstance(sw, dict) else (str(sw) if sw else None)
                recorded_actions.append({
                    "action": action_name,
                    "digital_source_type": dst or None,
                    "software_agent": sw_str,
                    "when": act.get("when"),
                })
                if any(marker in dst.lower() for marker in _AI_DIGITAL_SOURCE_MARKERS):
                    ai_gen_action = True
                    evidence.append(f"C2PA action '{action_name}' declares digitalSourceType='{dst}'.")
                if not model_info and sw_str:
                    model_info = sw_str
                if not gen_timestamp and act.get("when"):
                    gen_timestamp = str(act["when"])

    for ing in active.get("ingredients") or []:
        if isinstance(ing, dict):
            title = ing.get("title") or ing.get("dc:title") or ing.get("format") or "ingredient"
            ingredients_out.append(str(title))

    # Strict validation & trust check
    state_str = str(validation_state or store.get("validation_state") or "").lower()
    failure_codes: list[str] = []
    if isinstance(validation_results, dict):
        active_val = validation_results.get("activeManifest") or validation_results
        if isinstance(active_val, dict):
            for f_item in active_val.get("failure") or []:
                if isinstance(f_item, dict):
                    failure_codes.append(str(f_item.get("code") or f_item.get("explanation") or "validation_failure"))

    raw_validation_status = active.get("validation_status") or store.get("validation_status") or []
    has_untrusted = any(
        "untrusted" in str(x).lower() or "signingCredential.untrusted" in str(x)
        for x in (raw_validation_status if isinstance(raw_validation_status, list) else [])
    )

    if failure_codes or "invalid" in state_str or is_valid_flag is False:
        val_status = "invalid"
        trust_status = "invalid"
        evidence.append(
            f"C2PA cryptographic signature/hash validation FAILED ({', '.join(failure_codes[:3]) or 'invalid state'}). Do not trust this manifest."
        )
    elif has_untrusted or "untrusted" in state_str:
        val_status = "valid_signature_untrusted_cert"
        trust_status = "untrusted"
        evidence.append("C2PA signature is structurally intact, but signing certificate is NOT in a verified trust list.")
    elif "trusted" in state_str or state_str == "valid" or is_valid_flag is True:
        val_status = "valid"
        trust_status = "trusted"
        evidence.append("C2PA cryptographic signature and trust chain validated cleanly.")
    else:
        val_status = "unverified"
        trust_status = "untrusted"
        evidence.append("C2PA manifest could not be cryptographically trusted in offline mode.")

    if signer_or_issuer:
        evidence.append(f"C2PA signer/issuer: {signer_or_issuer}")
    if model_info:
        evidence.append(f"C2PA claim generator / model info: {model_info}")

    return {
        "c2pa_present": True,
        "validation_status": val_status,
        "signer_or_issuer": signer_or_issuer,
        "recorded_actions": recorded_actions,
        "ai_generation_action": ai_gen_action,
        "model_information_if_present": model_info,
        "generated_timestamp_if_present": gen_timestamp,
        "trust_status": trust_status,
        "evidence": list(dict.fromkeys(evidence)),
        "ingredients": ingredients_out,
        "limitations": [
            "Untrusted or self-signed certificates cannot confirm real-world issuer identity unless added to an organizational C2PA trust anchor list."
        ],
    }
