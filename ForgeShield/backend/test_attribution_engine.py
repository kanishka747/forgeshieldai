"""
ForgeShield AI — Layer 7: Editor & Generator Attribution Test Suite
===================================================================
Covers all 6 core scenarios + hard-floor scoring rules + live API endpoints:
  1. Adobe-edited salary slip PDF (flagged: Adobe Acrobat + font/glyph anomaly + XMP history)
  2. Canva-exported bank statement PDF (flagged: Canva + SUSPICIOUS_CONSUMER_EDITOR_ON_OFFICIAL_DOC)
  3. ReportLab-generated salary slip (flagged: ReportLab + generator_pdf_penalty)
  4. ChatGPT-style >=120-word text (flagged: LLM stylometry high probability + context awareness)
  5. Untouched genuine salary slip (ZERO new Layer 7 penalty)
  6. Acrobat-resaved official bank PDF with no other anomaly (stays APPROVE-eligible >= 75)
  7. Synthetic AI image generator tags + ID photo cap rule (<= 40) + single-signal non-reject rule
  8. FastAPI TestClient verification of /api/forensics/analyze/{case_id} and /api/forensics/attribution/{case_id}
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
from pathlib import Path

import fitz
from PIL import Image, PngImagePlugin
from fastapi.testclient import TestClient

# Ensure backend root is importable
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ai_engine.risk_scorer import compute_overall_risk
from forensics.attribution_engine import fuse_attribution
from forensics.editor_fingerprint import scan_editor_fingerprints
from forensics.font_glyph_consistency import analyze_font_glyph_consistency
from forensics.generator_pdf_signatures import detect_programmatic_pdf_generator
from forensics.llm_text_detector import detect_llm_text
from forensics.pdf_forensics import analyze_pdf_metadata
from forensics.synthetic_image_detector import analyze_synthetic_image
from forensics.xmp_forensics import analyze_xmp_forensics
from main import app

SAMPLES_DIR = BACKEND_DIR / "mock_data" / "samples"


def _run_layer7_on_pdf(pdf_path: Path, doc_type: str, ocr_text: str | None = None) -> dict:
    pdf_for = analyze_pdf_metadata(pdf_path)
    fp = scan_editor_fingerprints(pdf_path)
    xmp = analyze_xmp_forensics(pdf_path)
    gen = detect_programmatic_pdf_generator(
        pdf_path,
        doc_type=doc_type,
        pdf_forensics=pdf_for,
        fingerprint_result=fp,
    )
    glyph = analyze_font_glyph_consistency(pdf_path)

    if ocr_text is None:
        doc = fitz.open(str(pdf_path))
        ocr_text = "\n".join(page.get_text("text") for page in doc)
        doc.close()

    llm = detect_llm_text(ocr_text)
    return fuse_attribution(
        doc_type=doc_type,
        ext=".pdf",
        fingerprint_res=fp,
        xmp_res=xmp,
        generator_res=gen,
        font_glyph_res=glyph,
        synthetic_res={},
        llm_text_res=llm,
        pdf_forensics=pdf_for,
        tamper_result={},
    )


def test_1_adobe_edited_salary_slip():
    sample = SAMPLES_DIR / "adobe_edited_salary_slip.pdf"
    assert sample.exists(), f"Missing generated sample: {sample}"
    l7 = _run_layer7_on_pdf(sample, doc_type="salary_slip")
    tool_names = [t["tool"] for t in l7["likely_tools"]]
    assert any("Adobe" in name or "Acrobat" in name for name in tool_names), f"Expected Adobe tool, got {l7}"
    assert l7["penalties"]["editor_attribution_penalty"] >= 25.0, f"Expected >= 25 penalty, got {l7['penalties']}"
    assert l7["penalties"]["font_glyph_penalty"] >= 15.0, f"Expected font_glyph_penalty >= 15, got {l7['penalties']}"
    assert len(l7["font_glyph_anomalies"]) >= 1, "Expected font/glyph anomaly coordinates for overlay"
    assert l7["context_flag"] == "SUSPICIOUS_CONSUMER_EDITOR_ON_OFFICIAL_DOC"
    print("[PASS] Test 1: Adobe-edited salary slip flagged (Acrobat + font/glyph + XMP)")


def test_2_canva_bank_statement():
    sample = SAMPLES_DIR / "canva_bank_statement.pdf"
    assert sample.exists(), f"Missing generated sample: {sample}"
    l7 = _run_layer7_on_pdf(sample, doc_type="bank_statement")
    tool_names = [t["tool"] for t in l7["likely_tools"]]
    assert any("Canva" in name for name in tool_names), f"Expected Canva tool, got {l7}"
    assert l7["penalties"]["editor_attribution_penalty"] >= 25.0
    assert l7["context_flag"] == "SUSPICIOUS_CONSUMER_EDITOR_ON_OFFICIAL_DOC"
    print("[PASS] Test 2: Canva-exported bank statement flagged")


def test_3_reportlab_salary_slip():
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((50, 60), "SALARY SLIP FOR JUNE 2025 - PAYROLL STATEMENT", fontsize=11)
        page.insert_text((50, 85), "Employee: Amit Verma   Gross Salary: Rs. 95,000", fontsize=10)
        doc.set_metadata({
            "creator": "ReportLab PDF Library - www.reportlab.com",
            "producer": "ReportLab PDF Library - (opensource)",
        })
        doc.save(str(tmp_path))
        doc.close()

        l7 = _run_layer7_on_pdf(tmp_path, doc_type="salary_slip")
        tool_names = [t["tool"] for t in l7["likely_tools"]]
        assert any("ReportLab" in name for name in tool_names), f"Expected ReportLab, got {l7}"
        assert l7["penalties"]["generator_pdf_penalty"] >= 20.0
        assert l7["context_flag"] == "SUSPICIOUS_PROGRAMMATIC_GENERATOR"
        print("[PASS] Test 3: ReportLab programmatic salary slip flagged")
    finally:
        tmp_path.unlink(missing_ok=True)


def test_4_chatgpt_llm_text():
    sample = SAMPLES_DIR / "llm_written_business_plan.pdf"
    assert sample.exists(), f"Missing generated sample: {sample}"
    # Informational on business_plan -> 0 penalty even when LLM probability is high
    l7_info = _run_layer7_on_pdf(sample, doc_type="business_plan")
    assert l7_info["llm_content_probability"] >= 0.60, f"Expected >= 0.60 LLM prob, got {l7_info}"
    assert l7_info["penalties"]["llm_content_penalty"] == 0.0, "Business plan must stay informational only"
    assert l7_info["context_flag"] in ("INFORMATIONAL_CONTEXT", "INFORMATIONAL_LLM_STYLE")

    # Same LLM prose inside a salary_slip -> penalized
    l7_susp = _run_layer7_on_pdf(sample, doc_type="salary_slip")
    assert l7_susp["llm_content_probability"] >= 0.80, f"Expected >= 0.80 LLM prob, got {l7_susp['llm_content_probability']}"
    assert l7_susp["penalties"]["llm_content_penalty"] >= 20.0
    print("[PASS] Test 4: ChatGPT-style >=120-word text flagged & context-gated")


def test_5_untouched_genuine_salary_slip():
    sample = SAMPLES_DIR / "genuine_salary_slip.pdf"
    assert sample.exists(), f"Missing genuine sample: {sample}"
    l7 = _run_layer7_on_pdf(sample, doc_type="salary_slip")
    p = l7["penalties"]
    total_l7 = sum(p.values())
    assert total_l7 == 0.0, f"Genuine salary slip should receive ZERO Layer 7 penalty, got {l7}"
    assert l7["context_flag"] == "CLEAN_BASELINE"
    print("[PASS] Test 5: Untouched genuine salary slip receives ZERO Layer 7 penalty")


def test_6_acrobat_resaved_official_bank_pdf():
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((50, 60), "CANARA BANK CORE BANKING STATEMENT", fontname="cour", fontsize=10)
        page.insert_text((50, 82), "Account Number: 3891245670   Branch: Bengaluru MG Road", fontname="cour", fontsize=10)
        page.insert_text((50, 104), "Closing Balance: Rs. 1,42,500.00", fontname="cour", fontsize=10)
        # Official bank origin (Finacle/Oracle) saved cleanly via Acrobat without any XMP/glyph tampering
        doc.set_metadata({
            "creator": "Canara Bank Finacle CBS Exporter",
            "producer": "Adobe Acrobat 22.0",
            "creationDate": "D:20250701120000+05'30'",
            "modDate": "D:20250701120000+05'30'",
        })
        doc.save(str(tmp_path))
        doc.close()

        l7 = _run_layer7_on_pdf(tmp_path, doc_type="bank_statement")
        assert l7["context_flag"] == "OFFICIAL_ORIGIN_BENIGN_RESAVE", f"Expected benign official resave, got {l7}"
        assert sum(l7["penalties"].values()) == 0.0

        score_res = compute_overall_risk(
            authenticity_score=95.0,
            consistency_score=100.0,
            identity_score=100.0,
            financial_score=100.0,
            relationship_risk_score=0.0,
            ocr_confidence=95.0,
            editor_attribution_penalty=l7["penalties"]["editor_attribution_penalty"],
            generator_pdf_penalty=l7["penalties"]["generator_pdf_penalty"],
            llm_content_penalty=l7["penalties"]["llm_content_penalty"],
            synthetic_image_penalty=l7["penalties"]["synthetic_image_penalty"],
            font_glyph_penalty=l7["penalties"]["font_glyph_penalty"],
        )
        assert score_res["overall_score"] >= 75.0 and score_res["verdict"] == "APPROVE", score_res
        print("[PASS] Test 6: Official bank PDF benignly re-saved stays APPROVE-eligible")
    finally:
        tmp_path.unlink(missing_ok=True)


def test_7_synthetic_image_and_hard_floor_rules():
    # PNG with Stable Diffusion generation parameters
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        img = Image.new("RGB", (256, 256), color=(110, 140, 180))
        info = PngImagePlugin.PngInfo()
        info.add_text("parameters", "portrait of smiling applicant, Steps: 30, Sampler: DPM++ 2M Karras, Seed: 42")
        img.save(str(tmp_path), pnginfo=info)

        syn = analyze_synthetic_image(str(tmp_path), is_full_page_scan=False)
        assert syn["synthetic_image_probability"] >= 0.75, syn
        assert "Stable Diffusion" in (syn["generator_detected"] or ""), syn

        base_clean = dict(
            authenticity_score=95.0,
            consistency_score=100.0,
            identity_score=100.0,
            financial_score=100.0,
            relationship_risk_score=0.0,
            ocr_confidence=95.0,
        )

        # Rule 7: synthetic_image_penalty >= 30 on ID photo caps score <= 40
        cap7 = compute_overall_risk(**base_clean, synthetic_image_penalty=30.0, synthetic_on_id_photo=True)
        assert cap7["overall_score"] <= 40.0 and cap7["verdict"] == "REJECT", cap7

        # Rule 8: editor_attribution_penalty >= 25 AND font_glyph_penalty > 0 caps score <= 45
        cap8 = compute_overall_risk(**base_clean, editor_attribution_penalty=25.0, font_glyph_penalty=15.0)
        assert cap8["overall_score"] <= 45.0, cap8

        # Rule 9: Single attribution signal alone (editor or LLM text) must NEVER force REJECT (<45)
        single_ed = compute_overall_risk(**base_clean, editor_attribution_penalty=25.0)
        assert single_ed["overall_score"] >= 45.0 and single_ed["verdict"] != "REJECT", single_ed
        single_llm = compute_overall_risk(**base_clean, llm_content_penalty=20.0)
        assert single_llm["overall_score"] >= 45.0 and single_llm["verdict"] != "REJECT", single_llm
        print("[PASS] Test 7: Synthetic image ID cap + Hard-Floor Rules 7, 8, 9 verified")
    finally:
        tmp_path.unlink(missing_ok=True)


def test_8_api_analyze_and_attribution_endpoint():
    client = TestClient(app)
    case_res = client.post("/api/cases/", json={
        "applicant_name": "Rajesh Kumar",
        "applicant_pan": "ABCDE1234F",
        "loan_amount": 500000,
        "loan_type": "Personal Loan",
        "applicant_type": "salaried",
    })
    assert case_res.status_code in (200, 201), case_res.text
    case_json = case_res.json()
    case_id = case_json.get("case_id") or case_json["id"]

    sample = SAMPLES_DIR / "adobe_edited_salary_slip.pdf"
    with sample.open("rb") as fh:
        ana_res = client.post(
            f"/api/forensics/analyze/{case_id}",
            files=[("files", ("adobe_edited_salary_slip.pdf", fh, "application/pdf"))],
            data={"doc_types": "salary_slip"},
        )
    assert ana_res.status_code == 200, ana_res.text
    payload = ana_res.json()
    assert "attribution_summary" in payload
    assert "attribution" in payload["document_reports"][0]
    assert any("Adobe" in t["tool"] for t in payload["document_reports"][0]["attribution"]["likely_tools"])

    attr_res = client.get(f"/api/forensics/attribution/{case_id}")
    assert attr_res.status_code == 200, attr_res.text
    attr_json = attr_res.json()
    assert attr_json["case_id"] == case_id
    assert len(attr_json["documents"]) == 1

    pdf_res = client.get(f"/api/reports/{case_id}/pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers.get("content-type") == "application/pdf"

    # Cleanup test case
    client.delete(f"/api/cases/{case_id}")
    print("[PASS] Test 8: /analyze, /attribution/{case_id}, and /reports/{case_id}/pdf verified")


if __name__ == "__main__":
    test_1_adobe_edited_salary_slip()
    test_2_canva_bank_statement()
    test_3_reportlab_salary_slip()
    test_4_chatgpt_llm_text()
    test_5_untouched_genuine_salary_slip()
    test_6_acrobat_resaved_official_bank_pdf()
    test_7_synthetic_image_and_hard_floor_rules()
    test_8_api_analyze_and_attribution_endpoint()
    print("\nALL 8 LAYER 7 ATTRIBUTION TESTS PASSED.")
