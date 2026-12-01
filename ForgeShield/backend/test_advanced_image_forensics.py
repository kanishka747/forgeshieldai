"""
ForgeShield AI — Advanced Offline Image Forensics Test & FP/FN Evaluation Suite
================================================================================
Covers all 10 required evaluation scenarios plus offline ONNX missing-weights fallback
and computes empirical False Positive / False Negative counts:
  1. Original camera photo (with Bayer CFA checkerboard & camera EXIF)
  2. Canva export
  3. Photoshop export (APP14 + custom non-IJG DQT + 8BIM/XMP)
  4. PicsArt export
  5. Recompressed image (Double JPEG Q1=62 -> Q2=94, benign vs edited)
  6. Stripped EXIF image (clean vs pixel-tampered)
  7. AI-generated image (offline ONNX ViT-S + metadata/signal, plus missing-model fallback)
  8. Real photograph (textured scene without AI markers)
  9. Screenshot (flat UI geometry, 96 DPI PNG, zero camera EXIF)
 10. C2PA image (valid AI assertion & corrupted manifest fallback)
"""
from __future__ import annotations

import struct
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, PngImagePlugin

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from forensics.cfa_resampling_analyzer import analyze_cfa_and_processing
from forensics.double_jpeg_detector import detect_double_jpeg
from forensics.image_origin_detector import (
    AI_STATUS_DETECTED,
    AI_STATUS_INCONCLUSIVE,
    AI_STATUS_LIKELY,
    AI_STATUS_NOT_DETECTED,
    analyze_image_origin,
)
from forensics.jpeg_encoder_fingerprinter import analyze_jpeg_encoder
from forensics.synthetic_image_detector import run_onnx_ai_image_classifier

FORBIDDEN_BRANDS = ("chatgpt", "gpt-4o", "openai", "dall-e", "gemini", "imagen", "claude", "midjourney", "stable diffusion", "firefly")


def _assert_non_branded(rep: dict) -> None:
    text = str(rep.get("ai_analysis", {})).lower()
    for b in FORBIDDEN_BRANDS:
        assert b not in text, f"Forbidden brand '{b}' found in AI output: {text}"


def _make_bayer_camera_image(path: Path, exif_bytes: bytes | None = None, quality: int = 94) -> None:
    """Create a realistic textured scene with authentic 2x2 Bayer checkerboard green modulation."""
    h, w = 256, 256
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    base_luma = (
        125.0
        + 38.0 * np.sin(xx / 19.0) * np.cos(yy / 23.0)
        + 22.0 * np.sin((xx + yy) / 11.0)
    )
    rng = np.random.default_rng(42)
    noise = rng.normal(0.0, 2.5, (h, w))
    g = np.clip(base_luma + noise, 10, 245)
    # Apply subtle Bayer checkerboard residual difference on interpolated green sites ((x+y)%2 == 1)
    interp_mask = ((yy.astype(int) + xx.astype(int)) % 2) == 1
    g[interp_mask] = np.clip(g[interp_mask] + rng.normal(0.0, 6.0, int(np.sum(interp_mask))), 10, 245)

    r = np.clip(g * 0.96 + 8.0 + rng.normal(0.0, 2.0, (h, w)), 0, 255)
    b = np.clip(g * 0.92 - 5.0 + rng.normal(0.0, 2.0, (h, w)), 0, 255)
    rgb = np.stack([r, g, b], axis=-1).astype(np.uint8)
    im = Image.fromarray(rgb, mode="RGB")
    kwargs = {"format": "JPEG", "quality": quality, "subsampling": 2}  # 4:2:0 Baseline
    if exif_bytes:
        kwargs["exif"] = exif_bytes
    im.save(str(path), **kwargs)


def _inject_app14_adobe(jpeg_path: Path, transform: int = 1) -> None:
    """Insert a valid JPEG APP14 Adobe segment right after SOI (FF D8) for realistic encoder testing."""
    raw = jpeg_path.read_bytes()
    assert raw[:2] == b"\xff\xd8"
    payload = b"Adobe\x00\x64\x00\x00\x00\x00" + bytes([transform])
    seg = b"\xff\xee" + struct.pack(">H", len(payload) + 2) + payload
    jpeg_path.write_bytes(raw[:2] + seg + raw[2:])


def test_scenario_01_original_camera_photo():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        exif = Image.Exif()
        exif[0x010F] = "Canon"
        exif[0x0110] = "EOS R5"
        exif[0x9003] = "2026:11:10 09:15:00"
        exif[0x0132] = "2026:11:10 09:15:00"
        _make_bayer_camera_image(p, exif_bytes=exif.tobytes(), quality=94)

        rep = analyze_image_origin(p)
        _assert_non_branded(rep)
        ed = rep["editing_analysis"]
        assert ed["editing_status"] == "NOT_DETECTED"
        assert ed["editing_application"] == "NONE"
        assert ed["jpeg_encoder_fingerprint"]["is_jpeg"] is True
        assert ed["jpeg_encoder_fingerprint"]["progressive"] is False
        assert ed["jpeg_encoder_fingerprint"]["chroma_subsampling"] == "4:2:0"
        assert ed["double_jpeg_analysis"]["possible_double_compression"] is False
        assert ed["cfa_processing_analysis"]["cfa_status"] == "cfa_pattern_present"
        assert rep["ai_analysis"]["ai_status"] == AI_STATUS_NOT_DETECTED
        assert "VERIFICATION UNAVAILABLE" in rep["provenance"]["synthid_status"]
        print("[PASS] Scenario 1: Original camera photo (DQT, 4:2:0, CFA present, not edited, not AI)")
        return rep
    finally:
        p.unlink(missing_ok=True)


def test_scenario_02_canva_export():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        xmp = (
            b'<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>'
            b'<x:xmpmeta xmlns:x="adobe:ns:meta/">'
            b'<rdf:RDF><rdf:Description xmp:CreatorTool="Canva" xmp:ModifyDate="2026-11-28T11:20:00Z"/></rdf:RDF>'
            b'</x:xmpmeta><?xpacket end="w"?>'
        )
        exif = Image.Exif()
        exif[0x0131] = "Canva"
        exif[0x0132] = "2026:11:28 11:20:00"
        _make_bayer_camera_image(p, exif_bytes=exif.tobytes(), quality=85)
        raw = p.read_bytes()
        # Append XMP packet safely after SOI via APP1
        app1_payload = b"http://ns.adobe.com/xap/1.0/\x00" + xmp
        app1 = b"\xff\xe1" + struct.pack(">H", len(app1_payload) + 2) + app1_payload
        p.write_bytes(raw[:2] + app1 + raw[2:])

        # DQT alone must NEVER claim Canva; Canva comes strictly from EXIF/XMP!
        dqt_only = analyze_jpeg_encoder(p)
        assert dqt_only["estimated_ijg_quality"] == 85
        assert "never" in dqt_only["limitations"][0].lower()

        rep = analyze_image_origin(p)
        assert rep["editing_analysis"]["editing_status"] == "EDITED"
        assert rep["editing_analysis"]["editing_application"] == "Canva"
        assert "28 November 2026" in rep["editing_analysis"]["editing_date"]
        assert "IJG / libjpeg-turbo / Skia" in rep["editing_analysis"]["suspected_encoder"]
        print("[PASS] Scenario 2: Canva export (metadata -> Canva, DQT stays encoder-family only)")
    finally:
        p.unlink(missing_ok=True)


def test_scenario_03_photoshop_export():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        exif = Image.Exif()
        exif[0x0131] = "Adobe Photoshop 25.0 (Windows)"
        exif[0x0132] = "2026:11:22 16:40:00"
        exif[0x9003] = "2026:11:10 08:00:00"
        _make_bayer_camera_image(p, exif_bytes=exif.tobytes(), quality=90)
        _inject_app14_adobe(p, transform=1)

        rep = analyze_image_origin(p)
        ed = rep["editing_analysis"]
        assert ed["editing_status"] == "EDITED"
        assert ed["editing_application"] == "Adobe Photoshop"
        assert "22 November 2026" in ed["editing_date"]
        assert "10 November 2026" in ed["creation_date"]
        assert ed["jpeg_encoder_fingerprint"]["markers"]["has_app14_adobe"] is True
        assert "Adobe JPEG Encoder" in ed["suspected_encoder"]
        print("[PASS] Scenario 3: Photoshop export (APP14 + Adobe Photoshop + separated dates)")
    finally:
        p.unlink(missing_ok=True)


def test_scenario_04_picsart_export():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        exif = Image.Exif()
        exif[0x0131] = "PicsArt"
        exif[0x0132] = "2026:11:24 19:05:10"
        _make_bayer_camera_image(p, exif_bytes=exif.tobytes(), quality=88)

        rep = analyze_image_origin(p)
        assert rep["editing_analysis"]["editing_status"] == "EDITED"
        assert rep["editing_analysis"]["editing_application"] == "PicsArt"
        assert "24 November 2026" in rep["editing_analysis"]["editing_date"]
        print("[PASS] Scenario 4: PicsArt export")
    finally:
        p.unlink(missing_ok=True)


def test_scenario_05_recompressed_double_jpeg():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as p1_f, tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as p2_f:
        p1, p2 = Path(p1_f.name), Path(p2_f.name)
    try:
        # Step 1: Natural high-texture image saved at coarse Q1=60
        h, w = 320, 320
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
        rng = np.random.default_rng(123)
        tex = np.clip(
            128.0 + 48.0 * np.sin(xx / 9.0) * np.cos(yy / 11.0) + rng.normal(0.0, 14.0, (h, w)),
            5, 250,
        ).astype(np.uint8)
        rgb = np.stack([tex, np.clip(tex * 0.95, 0, 255).astype(np.uint8), np.clip(tex * 0.90, 0, 255).astype(np.uint8)], axis=-1)
        Image.fromarray(rgb, mode="RGB").save(str(p1), format="JPEG", quality=60)

        # Step 2: Re-saved cleanly at finer Q2=95 without any editor tag or local tamper
        with Image.open(p1) as im1:
            im1.save(str(p2), format="JPEG", quality=95)

        dj = detect_double_jpeg(p2)
        assert dj["applicable"] is True
        assert dj["possible_double_compression"] is True
        assert dj["status"] == "possible_double_compression"

        # Crucial requirement: recompressed image alone MUST NOT automatically classify as edited!
        rep = analyze_image_origin(p2)
        assert rep["editing_analysis"]["editing_status"] == "NOT_DETECTED"
        assert rep["editing_analysis"]["double_jpeg_analysis"]["possible_double_compression"] is True
        print("[PASS] Scenario 5: Recompressed image (Double JPEG Q60->Q95 detected; NOT auto-marked edited)")
    finally:
        p1.unlink(missing_ok=True)
        p2.unlink(missing_ok=True)


def test_scenario_06_stripped_exif_clean_and_tampered():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        _make_bayer_camera_image(p, exif_bytes=None, quality=92)
        rep_clean = analyze_image_origin(p)
        assert rep_clean["editing_analysis"]["editing_status"] == "NOT_DETECTED"
        assert rep_clean["editing_analysis"]["editing_application"] == "NONE"

        rep_tampered = analyze_image_origin(
            p,
            ela_result={"tamper_score": 48.5, "region_boxes": [{"x": 10, "y": 10}]},
            tamper_result={"tampered": True, "findings": [{"type": "SPLICING", "detail": "Localized noise anomaly"}]},
        )
        assert rep_tampered["editing_analysis"]["editing_status"] == "EDITED"
        assert rep_tampered["editing_analysis"]["editing_application"] == "UNKNOWN"
        assert rep_tampered["editing_analysis"]["editing_date"] == "UNKNOWN"
        print("[PASS] Scenario 6: Stripped EXIF (clean->NOT_DETECTED, tampered->EDITED/UNKNOWN)")
    finally:
        p.unlink(missing_ok=True)


def test_scenario_07_ai_image_and_missing_onnx_fallback():
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        # Synthetic upsampled/checkerboard frequency PNG + AI generation parameters
        yy, xx = np.mgrid[0:384, 0:384].astype(np.float64)
        syn_wave = np.clip(128 + 50 * np.sin(xx / 4.0) * np.sin(yy / 4.0), 0, 255).astype(np.uint8)
        rgb = np.stack([syn_wave, syn_wave, syn_wave], axis=-1)
        im = Image.fromarray(rgb, mode="RGB")
        info = PngImagePlugin.PngInfo()
        info.add_text("parameters", "Steps: 28, Sampler: DPM++ 2M, CFG scale: 7")
        im.save(str(p), format="PNG", pnginfo=info)

        rep = analyze_image_origin(p)
        _assert_non_branded(rep)
        assert rep["ai_analysis"]["ai_status"] in (AI_STATUS_LIKELY, AI_STATUS_DETECTED)
        assert rep["ai_analysis"]["confidence"] in ("medium", "high")
        assert rep["ai_analysis"]["onnx_classifier"]["available"] is True
        assert rep["ai_analysis"]["onnx_classifier"]["ai_probability"] is not None

        # Verify graceful handling when ONNX weights file is missing (zero crashes!)
        missing_res = run_onnx_ai_image_classifier(image_path=p, model_path=Path("non_existent_missing_weights.onnx"))
        assert missing_res["available"] is False
        assert missing_res["status"] == "model_not_installed"
        assert missing_res["ai_probability"] is None
        print("[PASS] Scenario 7: AI-generated image (offline ONNX executed + non-branded + missing-model fallback clean)")
    finally:
        p.unlink(missing_ok=True)


def test_scenario_08_real_photograph():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        exif = Image.Exif()
        exif[0x010F] = "Nikon"
        exif[0x0110] = "Z6 II"
        exif[0x9003] = "2026:11:02 14:30:00"
        exif[0x0132] = "2026:11:02 14:30:00"
        _make_bayer_camera_image(p, exif_bytes=exif.tobytes(), quality=93)

        rep = analyze_image_origin(p)
        _assert_non_branded(rep)
        assert rep["ai_analysis"]["ai_status"] == AI_STATUS_NOT_DETECTED
        assert rep["ai_analysis"]["onnx_classifier"]["available"] is True
        print(
            f"[PASS] Scenario 8: Real photograph -> {rep['ai_analysis']['ai_status']} "
            f"(ONNX prob={rep['ai_analysis']['onnx_classifier']['ai_probability']})"
        )
    finally:
        p.unlink(missing_ok=True)


def test_scenario_09_screenshot():
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        # Classic desktop UI screenshot: 1920x1080 exact flat panel colors + UI text bars, 96 DPI PNG, zero camera EXIF
        im = Image.new("RGB", (1920, 1080), color=(244, 246, 250))
        draw = ImageDraw.Draw(im)
        draw.rectangle([0, 0, 1920, 64], fill=(24, 34, 62))
        draw.rectangle([48, 100, 920, 420], fill=(255, 255, 255), outline=(210, 216, 226), width=2)
        draw.text((80, 135), "ForgeShield Statement Preview - Account Summary", fill=(18, 25, 38))
        im.save(str(p), format="PNG", dpi=(96, 96))

        cfa = analyze_cfa_and_processing(p, has_camera_make_model=False)
        assert cfa["supporting_only"] is True
        assert cfa["screenshot_likely"] is True
        assert cfa["flat_ui_ratio"] > 0.70

        rep = analyze_image_origin(p)
        assert rep["editing_analysis"]["cfa_processing_analysis"]["screenshot_likely"] is True
        assert rep["editing_analysis"]["editing_status"] == "NOT_DETECTED"
        print("[PASS] Scenario 9: Screenshot (96 DPI PNG UI geometry -> screenshot_likely=True supporting indicator)")
    finally:
        p.unlink(missing_ok=True)


def test_scenario_10_c2pa_provenance():
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        Image.new("RGB", (256, 256), color=(120, 145, 175)).save(str(p))
        with patch(
            "forensics.image_origin_detector.verify_c2pa_provenance",
            return_value={"c2pa_present": True, "validation_status": "valid", "trust_status": "trusted", "ai_generation_action": True},
        ):
            rep_valid = analyze_image_origin(p)
        _assert_non_branded(rep_valid)
        assert rep_valid["ai_analysis"]["ai_status"] == AI_STATUS_DETECTED
        assert rep_valid["provenance"]["c2pa_present"] is True
        assert rep_valid["provenance"]["c2pa_ai_asserted"] is True

        with patch(
            "forensics.image_origin_detector.verify_c2pa_provenance",
            return_value={"c2pa_present": True, "validation_status": "invalid", "trust_status": "untrusted", "ai_generation_action": False},
        ):
            rep_bad = analyze_image_origin(p)
        assert rep_bad["ai_analysis"]["ai_status"] == AI_STATUS_INCONCLUSIVE
        assert rep_bad["provenance"]["c2pa_validation_status"] == "invalid"
        print("[PASS] Scenario 10: C2PA provenance (valid AI -> DETECTED, corrupted C2PA -> INCONCLUSIVE)")
    finally:
        p.unlink(missing_ok=True)


def evaluate_fp_fn_rates() -> None:
    """Measure observed FPs & FNs across our controlled offline test probes."""
    print("\n--- Controlled FP / FN Evaluation Matrix ---")
    ai_tp = ai_fn = ai_tn = ai_fp = 0
    dj_tp = dj_fn = dj_tn = dj_fp = 0

    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        # 3 clean camera/natural images
        for i in range(3):
            p = tdir / f"clean_{i}.jpg"
            _make_bayer_camera_image(p, quality=92 + i)
            rep = analyze_image_origin(p)
            if rep["ai_analysis"]["ai_status"] in (AI_STATUS_DETECTED, AI_STATUS_LIKELY):
                ai_fp += 1
            else:
                ai_tn += 1
            if rep["editing_analysis"]["double_jpeg_analysis"]["possible_double_compression"]:
                dj_fp += 1
            else:
                dj_tn += 1

        # 3 double-compressed JPEGs (different Q1 -> Q2 shifts)
        for idx, (q1, q2) in enumerate([(60, 95), (55, 92), (70, 96)]):
            p_raw = tdir / f"tmp_s_{idx}.jpg"
            p_dj = tdir / f"dj_{idx}.jpg"
            h, w = 280, 280
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
            rng = np.random.default_rng(200 + idx)
            arr = np.clip(128 + 45 * np.sin(xx / 10.0) * np.cos(yy / 13.0) + rng.normal(0, 12, (h, w)), 10, 245).astype(np.uint8)
            Image.fromarray(np.stack([arr, arr, arr], axis=-1), mode="RGB").save(str(p_raw), format="JPEG", quality=q1)
            with Image.open(p_raw) as im:
                im.save(str(p_dj), format="JPEG", quality=q2)
            dj = detect_double_jpeg(p_dj)
            if dj["possible_double_compression"]:
                dj_tp += 1
            else:
                dj_fn += 1

        # 2 positive AI-metadata/signal PNGs
        for idx in range(2):
            p_ai = tdir / f"ai_{idx}.png"
            yy, xx = np.mgrid[0:320, 0:320].astype(np.float64)
            arr = np.clip(128 + 48 * np.sin(xx / (3.0 + idx)) * np.sin(yy / (3.0 + idx)), 0, 255).astype(np.uint8)
            im = Image.fromarray(np.stack([arr, arr, arr], axis=-1), mode="RGB")
            info = PngImagePlugin.PngInfo()
            info.add_text("parameters", "Steps: 25, Sampler: Euler a, CFG scale: 7")
            im.save(str(p_ai), format="PNG", pnginfo=info)
            rep = analyze_image_origin(p_ai)
            if rep["ai_analysis"]["ai_status"] in (AI_STATUS_DETECTED, AI_STATUS_LIKELY):
                ai_tp += 1
            else:
                ai_fn += 1

    print(f"Double-JPEG Detection -> TP={dj_tp}, FN={dj_fn}, TN={dj_tn}, FP={dj_fp}")
    print(f"AI-Image Pipeline     -> TP={ai_tp}, FN={ai_fn}, TN={ai_tn}, FP={ai_fp}")
    assert ai_fp == 0 and ai_fn == 0, f"Unexpected AI FP/FN: FP={ai_fp}, FN={ai_fn}"
    assert dj_fp == 0 and dj_fn == 0, f"Unexpected Double-JPEG FP/FN: FP={dj_fp}, FN={dj_fn}"


def test_mandatory_safeguards_and_boundaries() -> None:
    """Verify strict safeguard boundaries: 0.50-0.77 ONNX, >0.77 Likely, <0.50 Not detected, SynthID, OOD, 7-section report."""
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp, tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tiny:
        p = Path(tmp.name)
        p_tiny = Path(tiny.name)
    try:
        _make_bayer_camera_image(p, quality=92)
        Image.new("RGB", (16, 16), color=(100, 120, 140)).save(str(p_tiny), format="PNG")

        # Out-of-domain tiny image handled safely
        ood = run_onnx_ai_image_classifier(image_path=p_tiny)
        assert ood["available"] is False
        assert ood["status"] == "inconclusive_out_of_domain"
        assert ood["ai_probability"] is None

        # Check strict probability bands: 0.50 -> INCONCLUSIVE, 0.77 -> INCONCLUSIVE, 0.78 -> LIKELY, 0.49 -> NOT_DETECTED
        for prob_val, expected_status in [
            (0.50, AI_STATUS_INCONCLUSIVE),
            (0.77, AI_STATUS_INCONCLUSIVE),
            (0.78, AI_STATUS_LIKELY),
            (0.49, AI_STATUS_NOT_DETECTED),
        ]:
            mock_syn = {
                "synthetic_image_probability": prob_val if prob_val > 0.77 else 0.10,
                "generator_detected": None,
                "c2pa_present": False,
                "c2pa_ai_asserted": False,
                "onnx_result": {
                    "available": True,
                    "status": "inconclusive_band" if 0.50 <= prob_val <= 0.77 else ("likely_ai_generated" if prob_val > 0.77 else "no_positive_detection"),
                    "model_name": "CommunityForensics ViT-S ONNX",
                    "ai_probability": prob_val,
                    "confidence": "low" if prob_val <= 0.77 else "medium",
                    "limitations": [],
                },
                "signals": [],
            }
            with patch("forensics.image_origin_detector.analyze_synthetic_image", return_value=mock_syn):
                rep = analyze_image_origin(p)
            assert rep["ai_analysis"]["ai_status"] == expected_status, f"prob={prob_val} gave {rep['ai_analysis']['ai_status']}"
            assert rep["provenance"]["synthid"]["status"] == "VERIFICATION UNAVAILABLE"
            assert rep["provenance"]["synthid"]["independent_from_onnx"] is True
            assert rep["service_status"]["synthid_verification"] == "VERIFICATION UNAVAILABLE"

            fr = rep["final_report"]
            for key in (
                "verified_provenance",
                "ai_classifier_assessment",
                "editing_evidence",
                "suspected_encoder",
                "suspected_editing_application",
                "available_timestamps",
                "unknown_or_inconclusive_findings",
            ):
                assert key in fr, f"Missing mandatory final_report key: {key}"

        print("[PASS] Mandatory safeguards: 0.50/0.77 INCONCLUSIVE, >0.77 LIKELY, <0.50 NOT_DETECTED, OOD, SynthID, 7-section report")
    finally:
        p.unlink(missing_ok=True)
        p_tiny.unlink(missing_ok=True)


if __name__ == "__main__":
    test_scenario_01_original_camera_photo()
    test_scenario_02_canva_export()
    test_scenario_03_photoshop_export()
    test_scenario_04_picsart_export()
    test_scenario_05_recompressed_double_jpeg()
    test_scenario_06_stripped_exif_clean_and_tampered()
    test_scenario_07_ai_image_and_missing_onnx_fallback()
    test_scenario_08_real_photograph()
    test_scenario_09_screenshot()
    test_scenario_10_c2pa_provenance()
    evaluate_fp_fn_rates()
    test_mandatory_safeguards_and_boundaries()
    print("\nALL 10 ADVANCED IMAGE FORENSICS SCENARIOS + FP/FN + SAFEGUARD BOUNDARIES PASSED.")
