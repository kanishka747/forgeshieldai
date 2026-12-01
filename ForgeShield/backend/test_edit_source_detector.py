import shutil
import unittest
from pathlib import Path

from PIL import Image, PngImagePlugin

from forensics.edit_source_detector import detect_edit_source


class TestEditSourceDetector(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path("test_edit_attr_temp")
        self.tmp_dir.mkdir(exist_ok=True)

    def tearDown(self):
        if self.tmp_dir.exists():
            shutil.rmtree(self.tmp_dir)

    def test_photoshop_png_metadata(self):
        img_path = self.tmp_dir / "edited_ps.png"
        meta = PngImagePlugin.PngInfo()
        meta.add_text("Software", "Adobe Photoshop 25.0 (Windows)")
        Image.new("RGB", (100, 100), color=(240, 240, 240)).save(img_path, pnginfo=meta)

        res = detect_edit_source(img_path, ".png")
        self.assertTrue(res["edited_or_synthetic"])
        self.assertEqual(res["attributed_tool"], "Adobe Photoshop")
        self.assertFalse(res["is_ai_generated_or_edited"])
        self.assertGreaterEqual(res["confidence"], 0.90)

    def test_canva_xmp_detection(self):
        img_path = self.tmp_dir / "canva_doc.jpg"
        Image.new("RGB", (100, 100), color=(255, 255, 255)).save(img_path)
        raw = img_path.read_bytes() + b"<xmp:CreatorTool>Canva</xmp:CreatorTool>"
        img_path.write_bytes(raw)

        res = detect_edit_source(img_path, ".jpg")
        self.assertTrue(res["edited_or_synthetic"])
        self.assertEqual(res["attributed_tool"], "Canva")

    def test_stable_diffusion_png_parameters(self):
        img_path = self.tmp_dir / "sd_gen.png"
        meta = PngImagePlugin.PngInfo()
        meta.add_text("parameters", "official salary slip\nSteps: 30, Sampler: Euler a, CFG scale: 7, Seed: 12345")
        Image.new("RGB", (100, 100), color=(250, 250, 250)).save(img_path, pnginfo=meta)

        res = detect_edit_source(img_path, ".png")
        self.assertTrue(res["edited_or_synthetic"])
        self.assertTrue(res["is_ai_generated_or_edited"])
        self.assertIn("Stable Diffusion", res["attributed_tool"])

    def test_openai_c2pa_detection(self):
        img_path = self.tmp_dir / "chatgpt_edit.png"
        Image.new("RGB", (100, 100), color=(250, 250, 250)).save(img_path)
        raw = img_path.read_bytes() + b"c2pa.assertions OpenAI ChatGPT trainedAlgorithmicMedia"
        img_path.write_bytes(raw)

        res = detect_edit_source(img_path, ".png")
        self.assertTrue(res["edited_or_synthetic"])
        self.assertTrue(res["is_ai_generated_or_edited"])
        self.assertIn("OpenAI", res["attributed_tool"])

    def test_adobe_acrobat_pdf_attribution(self):
        pdf_path = Path("mock_data/samples/tampered_salary_slip.pdf")
        if not pdf_path.exists():
            self.skipTest("Sample PDF not generated")
        from forensics.pdf_forensics import analyze_pdf_metadata

        pdf_res = analyze_pdf_metadata(pdf_path)
        res = detect_edit_source(pdf_path, ".pdf", pdf_forensics=pdf_res)
        self.assertTrue(res["edited_or_synthetic"])
        self.assertEqual(res["attributed_tool"], "Adobe Acrobat")

    def test_stripped_metadata_behavioral_fallback(self):
        img_path = self.tmp_dir / "stripped.png"
        Image.new("RGB", (100, 100), color=(245, 245, 245)).save(img_path)
        res = detect_edit_source(
            img_path,
            ".png",
            tamper_result={"tampered": True, "clone_detected": True, "region_annotations": [{"label": "Amount"}]},
        )
        self.assertTrue(res["edited_or_synthetic"])
        self.assertEqual(res["tool_category"], "INFERRED_EDITOR")
        self.assertIn("Photoshop", res["attributed_tool"])


if __name__ == "__main__":
    unittest.main()
