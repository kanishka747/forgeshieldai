"""
ForgeShield AI — Image Editing & Binary AI-Generated Detection Test Suite
===========================================================================
Covers all 10 required Feature 6 scenarios + Demo Mode isolation + API endpoints:
  1. Original photograph from a camera
  2. Image edited using Canva
  3. Image edited using Photoshop
  4. Image edited using PicsArt
  5. Image with removed metadata
  6. AI-generated image with verifiable provenance
  7. AI-generated image without provenance
  8. Image with unknown editing application
  9. Detection service unavailable (external server failure fallback)
 10. Corrupted image
 + Demo Mode separation and FastAPI analyze/scan-document/demo endpoints.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, PngImagePlugin
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import settings
from forensics.image_origin_detector import (
    AI_STATUS_DETECTED,
    AI_STATUS_INCONCLUSIVE,
    AI_STATUS_LIKELY,
    AI_STATUS_NOT_DETECTED,
    analyze_image_origin,
    get_demo_image_forensics_report,
)
from main import app

FORBIDDEN_MODEL_BRANDS = ("chatgpt", "gemini", "claude", "midjourney", "dall-e", "dall·e", "stable diffusion", "firefly")


def _assert_no_llm_brand(rep: dict):
    blob = str(rep["ai_analysis"]).lower()
    for brand in FORBIDDEN_MODEL_BRANDS:
        assert brand not in blob, f"Forbidden specific model/brand '{brand}' leaked in ai_analysis: {rep['ai_analysis']}"


def _noisy_camera_image(path: Path, exif_bytes: bytes | None = None):
    rng = np.random.default_rng(7)
    arr = rng.integers(80, 175, (256, 256, 3), dtype=np.uint8)
    im = Image.fromarray(arr, mode="RGB")
    if exif_bytes:
        im.save(str(path), format="JPEG", quality=92, exif=exif_bytes)
    else:
        im.save(str(path), format="JPEG", quality=92)


def test_01_original_camera_photo():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        exif = Image.Exif()
        exif[0x010F] = "Canon"
        exif[0x0110] = "Canon EOS R6"
        exif[0x9003] = "2026:11:15 10:22:00"  # DateTimeOriginal
        exif[0x0132] = "2026:11:15 10:22:00"  # DateTime matches capture
        _noisy_camera_image(p, exif_bytes=exif.tobytes())

        rep = analyze_image_origin(p)
        _assert_no_llm_brand(rep)
        assert rep["editing_analysis"]["editing_status"] == "NOT_DETECTED", rep
        assert rep["editing_analysis"]["editing_detected"] == "No"
        assert rep["editing_analysis"]["editing_date"] != "15 November 2026 10:22:00"  # Capture date never confused with edit date
        assert rep["ai_analysis"]["ai_status"] == AI_STATUS_NOT_DETECTED
        assert rep["service_status"]["demo_mode"] == "Off"
        print("[PASS] Case 1: Original camera photograph")
    finally:
        p.unlink(missing_ok=True)


def test_02_image_edited_canva():
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        im = Image.new("RGB", (200, 200), color=(210, 230, 245))
        info = PngImagePlugin.PngInfo()
        info.add_text("Software", "Canva")
        info.add_text("XML:com.adobe.xmp", '<x:xmpmeta><xmp:CreatorTool>Canva</xmp:CreatorTool><xmp:ModifyDate>2026-11-28T14:00:00Z</xmp:ModifyDate></x:xmpmeta>')
        im.save(str(p), format="PNG", pnginfo=info)

        rep = analyze_image_origin(p)
        _assert_no_llm_brand(rep)
        assert rep["editing_analysis"]["editing_status"] == "EDITED"
        assert rep["editing_analysis"]["editing_application"] == "Canva"
        assert "28 November 2026" in rep["editing_analysis"]["editing_date"]
        assert "XMP ModifyDate" in rep["editing_analysis"]["editing_date_source"]
        print("[PASS] Case 2: Canva edited image")
    finally:
        p.unlink(missing_ok=True)


def test_03_image_edited_photoshop():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        exif = Image.Exif()
        exif[0x0131] = "Adobe Photoshop 25.4 (Windows)"
        exif[0x9003] = "2026:10:01 08:00:00"
        exif[0x0132] = "2026:11:10 19:30:00"
        _noisy_camera_image(p, exif_bytes=exif.tobytes())

        rep = analyze_image_origin(p)
        assert rep["editing_analysis"]["editing_status"] == "EDITED"
        assert rep["editing_analysis"]["editing_application"] == "Adobe Photoshop"
        assert "10 November 2026" in rep["editing_analysis"]["editing_date"]
        assert rep["editing_analysis"]["editing_date_source"] == "EXIF DateTime"
        print("[PASS] Case 3: Adobe Photoshop edited image")
    finally:
        p.unlink(missing_ok=True)


def test_04_image_edited_picsart():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        exif = Image.Exif()
        exif[0x0131] = "PicsArt"
        exif[0x0132] = "2026:11:25 16:05:11"
        _noisy_camera_image(p, exif_bytes=exif.tobytes())

        rep = analyze_image_origin(p)
        assert rep["editing_analysis"]["editing_status"] == "EDITED"
        assert rep["editing_analysis"]["editing_application"] == "PicsArt"
        assert "25 November 2026" in rep["editing_analysis"]["editing_date"]
        print("[PASS] Case 4: PicsArt edited image")
    finally:
        p.unlink(missing_ok=True)


def test_05_image_with_removed_metadata_and_tamper():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        _noisy_camera_image(p, exif_bytes=None)
        fake_ela = {"tamper_score": 45.0, "region_boxes": [{"x": 10, "y": 10, "w": 40, "h": 40}]}

        rep = analyze_image_origin(p, ela_result=fake_ela)
        assert rep["editing_analysis"]["editing_status"] == "EDITED"
        assert rep["editing_analysis"]["editing_application"] == "UNKNOWN"
        assert rep["editing_analysis"]["editing_date"] == "UNKNOWN"
        print("[PASS] Case 5: Stripped metadata with modification trace -> EDITED / UNKNOWN")
    finally:
        p.unlink(missing_ok=True)


def test_06_ai_image_with_verifiable_provenance():
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        Image.new("RGB", (128, 128), color=(90, 120, 150)).save(str(p))
        mock_c2pa = {
            "c2pa_present": True,
            "validation_status": "valid",
            "trust_status": "trusted",
            "signer_or_issuer": "Trusted CA",
            "ai_generation_action": True,
        }
        with patch("forensics.image_origin_detector.verify_c2pa_provenance", return_value=mock_c2pa):
            rep = analyze_image_origin(p)
        _assert_no_llm_brand(rep)
        assert rep["ai_analysis"]["ai_status"] == AI_STATUS_DETECTED
        assert rep["ai_analysis"]["ai_generated"] == "Detected"
        print("[PASS] Case 6: AI image with verifiable C2PA provenance (no brand claimed)")
    finally:
        p.unlink(missing_ok=True)


def test_07_ai_image_without_provenance():
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        im = Image.new("RGB", (256, 256), color=(110, 130, 170))
        info = PngImagePlugin.PngInfo()
        info.add_text("parameters", "Steps: 30, Sampler: Euler a, CFG scale: 7")
        im.save(str(p), format="PNG", pnginfo=info)

        rep = analyze_image_origin(p)
        _assert_no_llm_brand(rep)
        assert rep["ai_analysis"]["ai_status"] in (AI_STATUS_LIKELY, AI_STATUS_INCONCLUSIVE)
        assert rep["ai_analysis"]["ai_generated"] in ("Likely", "Inconclusive")
        print("[PASS] Case 7: AI image without provenance -> Likely/Inconclusive without model name")
    finally:
        p.unlink(missing_ok=True)


def test_08_unknown_editing_application():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        exif = Image.Exif()
        exif[0x0131] = "CustomInhouseResizer 0.9"
        _noisy_camera_image(p, exif_bytes=exif.tobytes())
        fake_tamper = {"tampered": True, "findings": [{"type": "COPY_MOVE", "detail": "Duplicate patch found."}]}

        rep = analyze_image_origin(p, tamper_result=fake_tamper)
        assert rep["editing_analysis"]["editing_status"] == "EDITED"
        assert rep["editing_analysis"]["editing_application"] == "UNKNOWN"
        print("[PASS] Case 8: Unknown editing app -> EDITED / UNKNOWN")
    finally:
        p.unlink(missing_ok=True)


def test_09_detection_service_unavailable():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        _noisy_camera_image(p)
        with patch("forensics.image_origin_detector.check_openai_provenance", return_value={
            "enabled": True,
            "checked": True,
            "status": "api_error",
            "error": "api_error",
        }):
            rep = analyze_image_origin(p)
        _assert_no_llm_brand(rep)
        assert rep["service_status"]["local_detection"] == "Available"
        assert rep["service_status"]["external_verification"] == "Unavailable"
        assert rep["ai_analysis"]["ai_status"] == AI_STATUS_INCONCLUSIVE
        print("[PASS] Case 9: External service unavailable -> graceful fallback to INCONCLUSIVE")
    finally:
        p.unlink(missing_ok=True)


def test_10_corrupted_image():
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        p.write_bytes(b"CORRUPTED_NOT_A_JPEG_FILE_12345")
        rep = analyze_image_origin(p)
        assert rep["editing_analysis"]["editing_status"] == "INCONCLUSIVE"
        assert rep["ai_analysis"]["ai_status"] == AI_STATUS_INCONCLUSIVE
        assert rep["service_status"]["local_detection"] == "Unavailable"
        print("[PASS] Case 10: Corrupted image handled gracefully as INCONCLUSIVE")
    finally:
        p.unlink(missing_ok=True)


def test_demo_isolation_and_api_integration():
    assert settings.IMAGE_FORENSICS_DEMO_MODE is False
    demo = get_demo_image_forensics_report()
    assert demo["simulated_demo"] is True
    assert "SIMULATED DEMO RESULT" in demo["demo_banner"]
    assert demo["editing_analysis"]["editing_application"] == "Canva"

    client = TestClient(app)
    r_demo = client.get("/api/forensics/image-forensics-demo")
    assert r_demo.status_code == 200 and r_demo.json()["simulated_demo"] is True

    # Real upload via Quick Doc Scanner returns image_forensics with simulated_demo=False
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        p = Path(tmp.name)
    try:
        im = Image.new("RGB", (200, 200), color=(225, 225, 225))
        info = PngImagePlugin.PngInfo()
        info.add_text("Software", "Canva")
        im.save(str(p), format="PNG", pnginfo=info)

        with open(p, "rb") as fh:
            r_scan = client.post("/api/forensics/scan-document", files=[("files", ("canva_test.png", fh, "image/png"))])
        assert r_scan.status_code == 200, r_scan.text
        img_for = r_scan.json()["documents"][0]["image_forensics"]
        assert img_for["simulated_demo"] is False
        assert img_for["editing_analysis"]["editing_application"] == "Canva"
        print("[PASS] Demo mode isolation & /api/forensics/scan-document image_forensics verified")
    finally:
        p.unlink(missing_ok=True)


if __name__ == "__main__":
    test_01_original_camera_photo()
    test_02_image_edited_canva()
    test_03_image_edited_photoshop()
    test_04_image_edited_picsart()
    test_05_image_with_removed_metadata_and_tamper()
    test_06_ai_image_with_verifiable_provenance()
    test_07_ai_image_without_provenance()
    test_08_unknown_editing_application()
    test_09_detection_service_unavailable()
    test_10_corrupted_image()
    test_demo_isolation_and_api_integration()
    print("\nALL 10 DIGITAL IMAGE FORENSICS TESTS + DEMO ISOLATION PASSED.")
