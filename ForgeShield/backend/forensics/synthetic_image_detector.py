"""
ForgeShield AI — Layer 7b: Synthetic & AI-Generated Image Detector
==================================================================
Detects AI-generated or AI-inpainted sub-images (embedded photos, signatures,
stamps, logos, and ID photos — NEVER full-page text scans) using:
  1. PNG text chunks (parameters, prompt, workflow), EXIF/XMP generator tags
     (DALL-E, Midjourney, Stable Diffusion, Gemini/Imagen, Firefly)
  2. Offline C2PA / JUMBF Content Credentials manifest parsing
  3. Signal forensics (scipy + OpenCV + NumPy):
       - 2D FFT spectral peak analysis for GAN/diffusion upsampling grids
       - High-pass noise-residual spatial uniformity (absence of sensor noise)
       - DCT AC coefficient distribution kurtosis anomaly
"""

from __future__ import annotations

import logging
import math
import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image
from scipy import fftpack, stats

from config import settings
from forensics.editor_fingerprint import load_signature_db

logger = logging.getLogger(__name__)

# Preprocessing parameters verified from buildborderless/CommunityForensics-DeepfakeDet-ViT
_CLIP_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
_CLIP_STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)
_ONNX_SESSION_CACHE: dict[str, Any] = {}


def _get_onnx_session(model_path: Path) -> Any:
    """Load local ONNX Runtime CPU session once per model path (zero network calls)."""
    key = str(model_path.resolve())
    if key in _ONNX_SESSION_CACHE:
        return _ONNX_SESSION_CACHE[key]
    import onnxruntime as ort

    sess_opts = ort.SessionOptions()
    sess_opts.inter_op_num_threads = 1
    sess_opts.intra_op_num_threads = 2
    session = ort.InferenceSession(key, sess_options=sess_opts, providers=["CPUExecutionProvider"])
    _ONNX_SESSION_CACHE[key] = session
    return session


def _preprocess_vit_s_384(pil_rgb: Image.Image) -> np.ndarray:
    """
    Exact preprocessing per CommunityForensics-DeepfakeDet-ViT / GPTTrace docs:
      1. Resize shortest edge to 440 (Bicubic)
      2. Center-crop 384x384
      3. Scale [0, 1], normalize with CLIP mean/std, output NCHW float32
    """
    w, h = pil_rgb.size
    short = max(1, min(w, h))
    scale = 440.0 / float(short)
    new_w = max(384, int(round(w * scale)))
    new_h = max(384, int(round(h * scale)))
    resized = pil_rgb.resize((new_w, new_h), Image.Resampling.BICUBIC)

    left = max(0, (new_w - 384) // 2)
    top = max(0, (new_h - 384) // 2)
    cropped = resized.crop((left, top, left + 384, top + 384))

    arr = np.asarray(cropped, dtype=np.float32) / 255.0
    arr = (arr - _CLIP_MEAN) / _CLIP_STD
    nchw = np.transpose(arr, (2, 0, 1))[None, :, :, :]
    return np.ascontiguousarray(nchw, dtype=np.float32)


def run_onnx_ai_image_classifier(
    image_path: Path | None = None,
    image_array: np.ndarray | None = None,
    model_path: Path | None = None,
) -> dict[str, Any]:
    """
    Offline ONNX Runtime inference for binary AI-generated image likelihood.
    Never downloads weights at runtime and never names a specific LLM/AI platform.
    Handles disabled config or missing local model files gracefully.
    """
    target_model = Path(model_path or settings.AI_IMAGE_ONNX_MODEL_PATH)
    model_label = "CommunityForensics ViT-S ONNX (INT8, Local Offline)"

    if not settings.ENABLE_ONNX_AI_DETECTOR:
        return {
            "available": False,
            "model_name": model_label,
            "model_path": str(target_model),
            "ai_probability": None,
            "raw_logit": None,
            "confidence": "none",
            "status": "disabled",
            "evidence": [],
            "limitations": ["Local ONNX AI-image detector is disabled via configuration (ENABLE_ONNX_AI_DETECTOR=false)."],
        }

    if not target_model.exists() or not target_model.is_file():
        return {
            "available": False,
            "model_name": model_label,
            "model_path": str(target_model),
            "ai_probability": None,
            "raw_logit": None,
            "confidence": "none",
            "status": "model_not_installed",
            "evidence": [],
            "limitations": [
                f"Local ONNX weights not found at '{target_model}'. Run 'python scripts/download_ai_image_model.py' during setup to enable offline neural inference."
            ],
        }

    try:
        if image_path is not None and Path(image_path).exists():
            with Image.open(image_path) as im:
                pil_rgb = im.convert("RGB")
        elif image_array is not None and image_array.size > 0:
            rgb_arr = cv2.cvtColor(image_array, cv2.COLOR_BGR2RGB) if len(image_array.shape) == 3 else cv2.cvtColor(image_array, cv2.COLOR_GRAY2RGB)
            pil_rgb = Image.fromarray(rgb_arr.astype(np.uint8))
        else:
            return {
                "available": False,
                "model_name": model_label,
                "model_path": str(target_model),
                "ai_probability": None,
                "raw_logit": None,
                "confidence": "none",
                "status": "no_input_image",
                "evidence": [],
                "limitations": ["No valid image pixels provided to ONNX classifier."],
            }

        w_px, h_px = pil_rgb.size
        if min(w_px, h_px) < 32:
            return {
                "available": False,
                "model_name": model_label,
                "model_path": str(target_model),
                "ai_probability": None,
                "raw_logit": None,
                "confidence": "none",
                "status": "inconclusive_out_of_domain",
                "evidence": [],
                "limitations": [f"Image dimensions ({w_px}x{h_px}) are below 32x32 px (out-of-domain); classifier safely returned inconclusive."],
            }

        tensor = _preprocess_vit_s_384(pil_rgb)
        session = _get_onnx_session(target_model)
        input_name = session.get_inputs()[0].name
        outputs = session.run(None, {input_name: tensor})
        logit = float(np.asarray(outputs[0]).reshape(-1)[0])
        # Clamp exponent for numerical safety
        logit_clamped = max(-30.0, min(30.0, logit))
        prob = round(1.0 / (1.0 + math.exp(-logit_clamped)), 4)

        if prob > 0.77:
            conf = "high" if prob >= 0.85 else "medium"
            band_status = "likely_ai_generated"
            ev_msg = f"Offline ViT-S ONNX classifier score={prob:.1%} (> 0.77 threshold, confidence={conf}): likely AI-generated indicator (not proven AI origin)."
        elif prob >= 0.50:
            conf = "low"
            band_status = "inconclusive_band"
            ev_msg = f"Offline ViT-S ONNX classifier score={prob:.1%} falls within 0.50-0.77 INCONCLUSIVE band under initial project policy."
        else:
            conf = "medium" if prob <= 0.20 else "low"
            band_status = "no_positive_detection"
            ev_msg = f"Offline ViT-S ONNX classifier score={prob:.1%} (< 0.50 threshold): no positive AI classifier detection (does not prove human creation)."

        return {
            "available": True,
            "model_name": model_label,
            "model_path": str(target_model),
            "ai_probability": prob,
            "raw_logit": round(logit, 4),
            "confidence": conf,
            "status": band_status,
            "evidence": [ev_msg],
            "limitations": [
                "Thresholds (0.50-0.77 inconclusive, >0.77 likely AI-generated) must be calibrated on representative domain validation data; external benchmark AUCs do not directly transfer.",
                "Does not identify specific AI platforms or LLM models; scores < 0.50 do not prove human creation.",
            ],
        }
    except Exception as exc:
        logger.warning(f"Offline ONNX AI-image inference unavailable/failed: {exc}")
        return {
            "available": False,
            "model_name": model_label,
            "model_path": str(target_model),
            "ai_probability": None,
            "raw_logit": None,
            "confidence": "none",
            "status": "inference_error",
            "evidence": [],
            "limitations": [f"Offline ONNX model error ({exc.__class__.__name__}); fell back to deterministic spectral/noise/DCT heuristics."],
        }


def analyze_synthetic_image(
    image_path: Path | None = None,
    image_array: np.ndarray | None = None,
    is_full_page_scan: bool = False,
) -> dict[str, Any]:
    """
    Analyze a photo/stamp/logo/ID image for AI generation or synthesis.
    When `is_full_page_scan=True`, signal-level FFT/noise checks are skipped
    so clean scanned text documents do not trigger false positives.
    """
    if is_full_page_scan:
        return {
            "synthetic_image_probability": 0.0,
            "generator_detected": None,
            "c2pa_present": False,
            "c2pa_ai_asserted": False,
            "signals": [],
            "skipped_full_page": True,
        }

    signals: list[str] = []
    generator_detected: str | None = None
    c2pa_present = False
    c2pa_ai_asserted = False
    meta_prob = 0.0

    if image_path is not None:
        image_path = Path(image_path)

    # ── 1. Metadata, PNG Chunks & Offline C2PA Inspection ─────────────
    if image_path and image_path.exists():
        meta_res = _inspect_ai_metadata_and_c2pa(image_path)
        generator_detected = meta_res["generator"]
        c2pa_present = meta_res["c2pa_present"]
        c2pa_ai_asserted = meta_res["c2pa_ai_asserted"]
        signals.extend(meta_res["signals"])
        if generator_detected:
            meta_prob = 0.94
        elif c2pa_ai_asserted:
            meta_prob = 0.90

    # ── 2. Signal Forensics (FFT + Noise Uniformity + DCT Kurtosis) ───
    img = image_array
    if img is None and image_path and image_path.exists():
        img = cv2.imread(str(image_path))

    signal_prob = 0.0
    spectral_score = 0.0
    noise_uniformity_score = 0.0
    dct_score = 0.0

    if img is not None and img.size > 0 and min(img.shape[:2]) >= 64:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if len(img.shape) == 3 else img

        # Skip nearly blank / solid-color patches
        if float(np.std(gray)) > 8.0:
            spectral_score = _fft_spectral_peak_score(gray)
            noise_uniformity_score = _noise_residual_uniformity(gray)
            dct_score = _dct_distribution_anomaly(gray)

            if spectral_score >= 0.60:
                signals.append(f"2D FFT detected periodic upsampling peaks (score={spectral_score:.2f})")
            if noise_uniformity_score >= 0.65:
                signals.append(f"Noise residual lacks natural camera PRNU variance (score={noise_uniformity_score:.2f})")
            if dct_score >= 0.60:
                signals.append(f"DCT AC coefficient distribution deviates from natural sensor capture (score={dct_score:.2f})")

            # Require multiple corroborating signal cues to avoid false positives
            raw_sig = 0.40 * spectral_score + 0.35 * noise_uniformity_score + 0.25 * dct_score
            active_cues = sum(1 for s in (spectral_score, noise_uniformity_score, dct_score) if s >= 0.60)
            signal_prob = raw_sig if active_cues >= 2 else raw_sig * 0.55

    onnx_result = run_onnx_ai_image_classifier(image_path=image_path, image_array=img)
    onnx_contrib = 0.0
    if onnx_result.get("available") and onnx_result.get("ai_probability") is not None:
        onnx_prob = float(onnx_result["ai_probability"])
        if onnx_prob > 0.77:
            onnx_contrib = min(0.95, 0.85 * onnx_prob + 0.15 * signal_prob)
            signals.extend(onnx_result.get("evidence", []))

    final_prob = round(min(0.99, max(meta_prob, signal_prob, onnx_contrib)), 3)

    return {
        "synthetic_image_probability": final_prob,
        "generator_detected": generator_detected,
        "c2pa_present": c2pa_present,
        "c2pa_ai_asserted": c2pa_ai_asserted,
        "spectral_score": round(spectral_score, 3),
        "noise_uniformity_score": round(noise_uniformity_score, 3),
        "dct_anomaly_score": round(dct_score, 3),
        "onnx_available": bool(onnx_result.get("available")),
        "onnx_probability": onnx_result.get("ai_probability"),
        "onnx_result": onnx_result,
        "signals": signals[:6],
        "skipped_full_page": False,
    }


def extract_and_scan_pdf_subimages(pdf_path: Path, max_images: int = 8) -> dict[str, Any]:
    """
    Extract embedded raster sub-images (photos, stamps, logos, signatures) from a PDF
    using PyMuPDF and scan each for synthetic/AI generation markers.
    Full-page background scans (covering >80% of page area) are skipped.
    """
    best_prob = 0.0
    best_generator: str | None = None
    all_signals: list[str] = []
    scanned_count = 0

    try:
        import fitz

        doc = fitz.open(str(pdf_path))
        for pno in range(min(3, len(doc))):
            page = doc[pno]
            page_area = max(1.0, page.rect.width * page.rect.height)
            for img_info in page.get_images(full=True):
                if scanned_count >= max_images:
                    break
                xref = img_info[0]
                rects = page.get_image_rects(xref)
                if rects:
                    r = rects[0]
                    # Skip full-page raster scans
                    if (r.width * r.height) / page_area > 0.78:
                        continue
                extracted = doc.extract_image(xref)
                img_bytes = extracted.get("image")
                if not img_bytes:
                    continue
                arr = np.frombuffer(img_bytes, dtype=np.uint8)
                cv_img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if cv_img is None or min(cv_img.shape[:2]) < 64:
                    continue
                scanned_count += 1
                res = analyze_synthetic_image(image_array=cv_img, is_full_page_scan=False)
                if res["synthetic_image_probability"] > best_prob:
                    best_prob = res["synthetic_image_probability"]
                    best_generator = res["generator_detected"]
                all_signals.extend(res["signals"])
    except Exception as e:
        logger.debug(f"PDF embedded sub-image scan skipped for {pdf_path.name}: {e}")

    return {
        "synthetic_image_probability": round(best_prob, 3),
        "generator_detected": best_generator,
        "embedded_images_scanned": scanned_count,
        "signals": list(dict.fromkeys(all_signals))[:6],
    }


def _inspect_ai_metadata_and_c2pa(image_path: Path) -> dict[str, Any]:
    db = load_signature_db()
    corpus_parts: list[str] = []
    signals: list[str] = []
    c2pa_present = False
    c2pa_ai_asserted = False

    # Optional offline c2pa-python check
    try:
        import c2pa  # type: ignore

        reader = c2pa.Reader.from_file(str(image_path))
        manifest_json = reader.json()
        if manifest_json:
            c2pa_present = True
            corpus_parts.append(manifest_json)
            if "trainedalgorithmicmedia" in manifest_json.lower():
                c2pa_ai_asserted = True
                signals.append("C2PA Content Credentials assert trainedAlgorithmicMedia")
    except Exception:
        pass

    # PNG chunks / PIL info
    try:
        with Image.open(image_path) as img:
            for k, v in (img.info or {}).items():
                if k.lower() in ("icc_profile", "dpi", "exif"):
                    continue
                s = v.decode("utf-8", errors="ignore") if isinstance(v, bytes) else str(v)
                if s:
                    corpus_parts.append(f"{k}: {s[:400]}")
                    if k.lower() in ("parameters", "prompt", "workflow"):
                        signals.append(f"PNG '{k}' AI generation metadata chunk found")
    except Exception:
        pass

    # Raw byte XMP/JUMBF/C2PA fallback scan
    try:
        raw = image_path.read_bytes()
        sample = (raw[:524288] + (raw[-262144:] if len(raw) > 524288 else b"")).decode("latin-1", errors="ignore")
        corpus_parts.append(sample)
        if "c2pa" in sample.lower() or "jumb" in sample.lower():
            c2pa_present = True
            if "trainedalgorithmicmedia" in sample.lower():
                c2pa_ai_asserted = True
                signals.append("Offline JUMBF/C2PA binary marker: trainedAlgorithmicMedia")
    except Exception:
        pass

    corpus_low = " ".join(corpus_parts).lower()
    generator = None

    if re.search(r"steps:\s*\d+.*?(sampler|cfg scale):", corpus_low, re.DOTALL):
        generator = "Stable Diffusion / Automatic1111"
        signals.append("Detected Stable Diffusion Steps/Sampler PNG parameter block")
    else:
        for rule in db.get("ai_image_generators", []):
            for pat in rule.get("patterns", []):
                if pat.lower() in corpus_low:
                    generator = rule["tool"]
                    signals.append(f"Matched AI image generator signature: '{pat}'")
                    break
            if generator:
                break

    if not generator and c2pa_ai_asserted:
        generator = "C2PA Algorithmic Media Generator"

    return {
        "generator": generator,
        "c2pa_present": c2pa_present,
        "c2pa_ai_asserted": c2pa_ai_asserted,
        "signals": signals,
    }


def _fft_spectral_peak_score(gray: np.ndarray) -> float:
    """Detect periodic high-frequency spikes from transposed-conv / upsampling."""
    f = np.fft.fft2(gray.astype(np.float32))
    fshift = np.fft.fftshift(f)
    mag = np.log1p(np.abs(fshift))
    h, w = mag.shape
    cy, cx = h // 2, w // 2
    # Mask out DC and low-frequency center
    r_mask = max(6, min(h, w) // 10)
    y_idx, x_idx = np.ogrid[:h, :w]
    high_freq = mag[((y_idx - cy) ** 2 + (x_idx - cx) ** 2) > (r_mask ** 2)]
    if high_freq.size == 0:
        return 0.0
    mean_v = float(np.mean(high_freq))
    std_v = float(np.std(high_freq)) + 1e-6
    z_max = float((np.max(high_freq) - mean_v) / std_v)
    # Natural camera images rarely exceed isolated z > 7 in high-freq spectrum
    return float(np.clip((z_max - 4.5) / 5.5, 0.0, 1.0))


def _noise_residual_uniformity(gray: np.ndarray) -> float:
    """Measure absence/over-uniformity of camera-sensor high-pass noise across blocks."""
    blur = cv2.GaussianBlur(gray.astype(np.float32), (3, 3), 0)
    residual = gray.astype(np.float32) - blur
    h, w = residual.shape
    bh, bw = max(16, h // 4), max(16, w // 4)
    block_stds = []
    for y in range(0, h - bh + 1, bh):
        for x in range(0, w - bw + 1, bw):
            block_stds.append(float(np.std(residual[y:y + bh, x:x + bw])))
    if len(block_stds) < 4:
        return 0.0
    cv_noise = float(np.std(block_stds) / (np.mean(block_stds) + 1e-6))
    # Synthetic images often have abnormally low or flat residual variance across blocks
    mean_noise = float(np.mean(block_stds))
    if mean_noise < 0.8 and cv_noise < 0.18:
        return 0.80
    return float(np.clip((0.25 - cv_noise) / 0.25, 0.0, 1.0)) * 0.7


def _dct_distribution_anomaly(gray: np.ndarray) -> float:
    """Check kurtosis of 2D DCT AC coefficients (synthetic images often show over-peaked AC)."""
    resized = cv2.resize(gray.astype(np.float32), (128, 128))
    dct = fftpack.dct(fftpack.dct(resized.T, norm="ortho").T, norm="ortho")
    ac = dct.flatten()[1:]
    kurt = float(stats.kurtosis(ac, fisher=True))
    # Extreme leptokurtosis or near-Gaussian AC behavior
    if kurt > 120.0:
        return float(np.clip((kurt - 120.0) / 180.0, 0.0, 1.0))
    return 0.0
