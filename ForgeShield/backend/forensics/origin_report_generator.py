"""
ForgeShield AI — Phase 7: Digital Content Origin Report Generator
=================================================================
Combines findings from:
  • editing_tool_detector.py
  • c2pa_verifier.py
  • ai_origin_detector.py
  • ai_text_detector.py
  • existing PDF & image forensics

Produces a strict Pydantic-validated per-document Digital Content Origin Report
without modifying any existing risk scores, thresholds, or hard-floor verdicts.
All outputs are strictly advisory and informational.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from forensics.ai_origin_detector import detect_ai_image_origin
from forensics.ai_text_detector import analyze_ai_generated_text
from forensics.c2pa_verifier import verify_c2pa_provenance
from forensics.editing_tool_detector import detect_editing_tool

logger = logging.getLogger(__name__)


class ModificationAnalysis(BaseModel):
    status: str  # "modified" | "unmodified_or_no_signs" | "inconclusive"
    suspected_tool: str = "Unknown"
    metadata_creator: str | None = None
    metadata_producer: str | None = None
    creation_timestamp: str | None = None
    modification_timestamp: str | None = None
    attribution_confidence: str = "none"
    structural_change_evidence: list[str] = Field(default_factory=list)
    pixel_manipulation_evidence: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class AIOriginAnalysis(BaseModel):
    status: str  # "verified_ai_generated" | "likely_ai_generated" | "ai_evidence_detected" | "inconclusive"
    assessment: str = "Inconclusive"
    provider: str | None = None
    model: str | None = None
    provenance_verified: bool = False
    confidence: str = "none"
    detection_tier: str = "None"
    synthid_status: str = "unavailable_offline"
    evidence: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class TextOriginAnalysis(BaseModel):
    status: str  # "possible_ai_assisted" | "inconclusive" | "no_strong_indicators"
    text_ai_assessment: str = "inconclusive"
    confidence: float | None = None
    detector_name: str = "ForgeShield-Offline-Text-Stylometry-v1"
    text_length: int = 0
    evidence: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ProvenanceSummary(BaseModel):
    c2pa_present: bool = False
    validation_status: str = "not_present"
    trust_status: str = "not_applicable"
    signer_or_issuer: str | None = None
    recorded_actions: list[dict[str, Any]] = Field(default_factory=list)
    ai_generation_action: bool = False
    model_information_if_present: str | None = None
    generated_timestamp_if_present: str | None = None
    ingredients: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ExternalVerificationSummary(BaseModel):
    enabled: bool = False
    checked: bool = False
    provider: str = "openai_content_provenance"
    status: str = "disabled"
    c2pa_outcome: str | None = None
    validation_state: str | None = None
    issuer: str | None = None
    model: str | None = None
    generated_timestamp: str | None = None
    synthid_outcome: str | None = None
    note: str = ""
    error: str | None = None


class DigitalContentOriginReport(BaseModel):
    file_name: str
    advisory_only: bool = True
    modification_analysis: ModificationAnalysis
    ai_origin_analysis: AIOriginAnalysis
    text_analysis: TextOriginAnalysis
    provenance: ProvenanceSummary
    external_verification: ExternalVerificationSummary
    limitations: list[str] = Field(default_factory=list)


class CaseOriginDocumentItem(BaseModel):
    filename: str
    doc_type: str
    origin_report: DigitalContentOriginReport


class CaseOriginReportResponse(BaseModel):
    case_id: str
    advisory_only: bool = True
    modified_files_count: int = 0
    verified_c2pa_count: int = 0
    ai_origin_flagged_count: int = 0
    documents: list[CaseOriginDocumentItem] = Field(default_factory=list)


def generate_digital_origin_report(
    file_path: Path | str,
    original_filename: str | None = None,
    doc_type: str = "unknown",
    extracted_text: str | None = None,
    pdf_forensics: dict[str, Any] | None = None,
    ela_result: dict[str, Any] | None = None,
    tamper_result: dict[str, Any] | None = None,
) -> DigitalContentOriginReport:
    """
    Generate a complete advisory Digital Content Origin Report for one document.
    """
    path = Path(file_path)
    display_name = original_filename or path.name

    edit_res = detect_editing_tool(
        path,
        pdf_forensics=pdf_forensics,
        ela_result=ela_result,
        tamper_result=tamper_result,
    )
    c2pa_res = verify_c2pa_provenance(path)
    ai_img_res = detect_ai_image_origin(path, doc_type=doc_type, c2pa_result=c2pa_res)
    text_res = analyze_ai_generated_text(extracted_text)

    if not path.exists() or not path.is_file():
        mod_status = "inconclusive"
    elif edit_res.get("modification_detected"):
        mod_status = "modified"
    else:
        mod_status = "no_modification_detected"

    mod_analysis = ModificationAnalysis(
        status=mod_status,
        suspected_tool=edit_res.get("suspected_editing_tool", "Unknown"),
        metadata_creator=edit_res.get("metadata_creator"),
        metadata_producer=edit_res.get("metadata_producer"),
        creation_timestamp=edit_res.get("creation_timestamp"),
        modification_timestamp=edit_res.get("modification_timestamp"),
        attribution_confidence=edit_res.get("attribution_confidence", "none"),
        structural_change_evidence=edit_res.get("structural_change_evidence", []),
        pixel_manipulation_evidence=edit_res.get("pixel_manipulation_evidence", []),
        evidence=edit_res.get("evidence", []),
        limitations=edit_res.get("limitations", []),
    )

    ai_origin = AIOriginAnalysis(
        status=ai_img_res.get("status", "inconclusive"),
        assessment=ai_img_res.get("assessment", "Inconclusive"),
        provider=ai_img_res.get("provider"),
        model=ai_img_res.get("model"),
        provenance_verified=bool(ai_img_res.get("provenance_verified", False)),
        confidence=ai_img_res.get("confidence", "none"),
        detection_tier=ai_img_res.get("detection_tier", "None"),
        synthid_status=ai_img_res.get("synthid_status", "unavailable_offline"),
        evidence=ai_img_res.get("evidence", []),
        limitations=ai_img_res.get("limitations", []),
    )

    text_analysis = TextOriginAnalysis(
        status=text_res.get("status", "inconclusive"),
        text_ai_assessment=text_res.get("text_ai_assessment", "inconclusive"),
        confidence=text_res.get("confidence"),
        detector_name=text_res.get("detector_name", "ForgeShield-Offline-Text-Stylometry-v1"),
        text_length=int(text_res.get("text_length", 0)),
        evidence=text_res.get("evidence", []),
        limitations=text_res.get("limitations", []),
    )

    provenance = ProvenanceSummary(
        c2pa_present=bool(c2pa_res.get("c2pa_present", False)),
        validation_status=c2pa_res.get("validation_status", "not_present"),
        trust_status=c2pa_res.get("trust_status", "not_applicable"),
        signer_or_issuer=c2pa_res.get("signer_or_issuer"),
        recorded_actions=c2pa_res.get("recorded_actions", []),
        ai_generation_action=bool(c2pa_res.get("ai_generation_action", False)),
        model_information_if_present=c2pa_res.get("model_information_if_present"),
        generated_timestamp_if_present=c2pa_res.get("generated_timestamp_if_present"),
        ingredients=c2pa_res.get("ingredients", []),
        evidence=c2pa_res.get("evidence", []),
        limitations=c2pa_res.get("limitations", []),
    )

    ext_raw = ai_img_res.get("external_verification") or {
        "enabled": False,
        "checked": False,
        "provider": "openai_content_provenance",
        "status": "disabled",
        "note": "External provenance check disabled.",
    }
    ext_summary = ExternalVerificationSummary(**ext_raw)

    combined_limitations = list(
        dict.fromkeys(
            ["Advisory Digital Content Origin findings do not alter existing risk scores, penalties, or verdicts."]
            + mod_analysis.limitations
            + provenance.limitations
            + ai_origin.limitations
            + text_analysis.limitations
        )
    )

    return DigitalContentOriginReport(
        file_name=display_name,
        advisory_only=True,
        modification_analysis=mod_analysis,
        ai_origin_analysis=ai_origin,
        text_analysis=text_analysis,
        provenance=provenance,
        external_verification=ext_summary,
        limitations=combined_limitations,
    )
