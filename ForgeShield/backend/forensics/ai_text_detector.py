"""
ForgeShield AI — Phase 6: AI-Generated PDF Text Analysis
======================================================
Analyzes OCR / digital PDF text separately from image-origin detection.

Strict scientific honesty rules:
  • Never claims specific authorship ("ChatGPT", "Gemini", "Claude") from stylometry alone.
  • Never treats AI-text detection as definitive proof of fraud or non-human writing.
  • Explicitly documents text-length bounds, detector methodology, and false-positive risks.
"""

from __future__ import annotations

import logging
from typing import Any

from config import settings
from forensics.llm_text_detector import detect_llm_text

logger = logging.getLogger(__name__)


def analyze_ai_generated_text(text: str | None) -> dict[str, Any]:
    """
    Analyze extracted PDF/OCR text for statistical AI-style writing signals.

    Returns exact Phase 6 schema:
      text_ai_assessment, confidence, detector_name, text_length,
      limitations, evidence
    """
    clean_text = (text or "").strip()
    text_length = len(clean_text)

    limitations = [
        "Statistical/stylometric text indicators are probabilistic and never definitive proof of AI authorship.",
        "Specific LLM model attribution (e.g., ChatGPT, Gemini, Claude) cannot be established from writing style alone.",
        "Formal financial/business templates or non-native structured prose may elevate stylometric similarity.",
    ]

    if not clean_text:
        return {
            "text_ai_assessment": "inconclusive",
            "status": "inconclusive",
            "confidence": None,
            "detector_name": "ForgeShield-Offline-Text-Stylometry-v1",
            "text_length": 0,
            "limitations": limitations + ["No text extracted from document."],
            "evidence": ["Document yielded 0 characters of extractable text."],
        }

    stylometry = detect_llm_text(clean_text)
    word_count = int(stylometry.get("word_count", 0))
    prob = float(stylometry.get("llm_content_probability", 0.0))
    signals = list(stylometry.get("signals", []))

    min_words = int(getattr(settings, "LLM_TEXT_MIN_WORDS", 120))
    if stylometry.get("skipped") or word_count < min_words:
        return {
            "text_ai_assessment": "inconclusive",
            "status": "inconclusive",
            "confidence": None,
            "detector_name": "ForgeShield-Offline-Text-Stylometry-v1",
            "text_length": text_length,
            "limitations": limitations + [
                f"Text has {word_count} words (below {min_words}-word minimum threshold for reliable statistical text analysis)."
            ],
            "evidence": [f"Skipped statistical text scoring due to short length ({word_count} words)."],
        }

    if prob >= 0.75:
        assessment = "possible_ai_assisted_text"
        status = "possible_ai_assisted"
        conf = round(prob, 3)
    elif prob >= 0.50:
        assessment = "elevated_uniform_stylometry"
        status = "inconclusive"
        conf = round(prob, 3)
    else:
        assessment = "no_strong_ai_style_indicators"
        status = "no_strong_indicators"
        conf = round(1.0 - prob, 3)

    return {
        "text_ai_assessment": assessment,
        "status": status,
        "confidence": conf,
        "detector_name": "ForgeShield-Offline-Text-Stylometry-v1 (offline heuristic; no external LLM attribution)",
        "text_length": text_length,
        "limitations": limitations,
        "evidence": signals or [f"Analyzed {word_count} words ({text_length} characters); low artificial stylometric signal (score={prob:.2f})."],
    }
