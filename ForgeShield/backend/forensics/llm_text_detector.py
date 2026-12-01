"""
ForgeShield AI — Layer 7c: LLM-Generated Text Detector
======================================================
Deterministic stylometry on extracted/OCR text (skipped when word_count < LLM_TEXT_MIN_WORDS).
Signals analyzed:
  • Sentence-length burstiness (low variance = uniform LLM cadence)
  • Type-token ratio (lexical diversity)
  • N-gram structural repetition
  • Transition-phrase density ("furthermore", "moreover", "in conclusion", etc.)
  • Em-dash ("—") density
  • Uniform list / markdown heading formatting
  • Leftover LLM artifacts ("**", "###", "As an AI", "Here is", "[Your Name]", "[Insert Date]")
  • Optional local perplexity hook behind ENABLE_PERPLEXITY=False (bundled distilgpt2)

Output is strictly probabilistic (0.0 - 1.0).
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from typing import Any

import numpy as np

from config import settings

logger = logging.getLogger(__name__)

TRANSITION_PHRASES = [
    "furthermore", "moreover", "additionally", "in conclusion", "in summary",
    "consequently", "notably", "importantly", "it is worth noting", "that being said",
    "on the other hand", "by leveraging", "robust framework", "comprehensive strategy",
    "streamline operations", "pivotal role", "seamless integration", "in today's",
]

LLM_ARTIFACTS = [
    (r"\*\*[^*\n]{2,60}\*\*", "Markdown bold formatting (**...**)"),
    (r"(?m)^#{1,4}\s+\w+", "Markdown heading syntax (###)"),
    (r"\bas an ai\b|\bas a language model\b", "Self-referential AI disclaimer ('As an AI')"),
    (r"(?im)^here is (?:a|an|the)\b", "Conversational LLM preamble ('Here is...')"),
    (r"\[(?:your name|insert date|company name|applicant name|amount|address|signature)\]", "Unfilled template placeholder ([Your Name] / [Insert Date])"),
]


def detect_llm_text(text: str) -> dict[str, Any]:
    """
    Analyze extracted text for probabilistic LLM authorship indicators.
    Skips analysis when word count < settings.LLM_TEXT_MIN_WORDS (default 120).
    """
    min_words = getattr(settings, "LLM_TEXT_MIN_WORDS", 120)
    words = re.findall(r"\b[A-Za-z0-9']+\b", text or "")
    word_count = len(words)

    if word_count < min_words:
        return {
            "skipped": True,
            "reason": f"Insufficient text length ({word_count} words < {min_words} minimum)",
            "word_count": word_count,
            "llm_content_probability": 0.0,
            "signals": [],
            "features": {},
            "perplexity": None,
        }

    signals: list[str] = []
    score = 0.0

    # 1. Sentence-length burstiness (coefficient of variation)
    sentences = [s.strip() for s in re.split(r"[.!?]+", text) if len(s.strip().split()) >= 3]
    sent_lengths = [len(s.split()) for s in sentences]
    burstiness = 0.0
    if len(sent_lengths) >= 4:
        mean_len = float(np.mean(sent_lengths))
        std_len = float(np.std(sent_lengths))
        burstiness = std_len / (mean_len + 1e-6)
        if burstiness < 0.30 and mean_len >= 10:
            score += 0.18
            signals.append(f"Low sentence-length burstiness (CV={burstiness:.2f}, uniform cadence)")

    # 2. Type-token ratio (TTR)
    lower_words = [w.lower() for w in words]
    ttr = len(set(lower_words)) / max(1, word_count)
    if 0.42 <= ttr <= 0.62 and word_count >= 150:
        score += 0.08

    # 3. 3-gram structural repetition
    trigrams = [tuple(lower_words[i:i + 3]) for i in range(max(0, len(lower_words) - 2))]
    tri_counts = Counter(trigrams)
    repeated_trigrams = sum(c - 1 for c in tri_counts.values() if c >= 3)
    rep_ratio = repeated_trigrams / max(1, len(trigrams))
    if rep_ratio > 0.03:
        score += 0.14
        signals.append(f"Elevated 3-gram structural repetition ({rep_ratio * 100:.1f}%)")

    # 4. Transition-phrase density (per 100 words)
    text_low = text.lower()
    trans_hits = sum(text_low.count(p) for p in TRANSITION_PHRASES)
    trans_density = (trans_hits / word_count) * 100.0
    if trans_density >= 1.2 or trans_hits >= 4:
        contrib = min(0.28, 0.12 + trans_hits * 0.03)
        score += contrib
        signals.append(f"High formal transition-phrase density ({trans_hits} markers, {trans_density:.2f}/100w)")

    # 5. Em-dash density
    em_dashes = text.count("—") + text.count("--")
    if em_dashes >= 3:
        score += min(0.14, 0.05 + em_dashes * 0.02)
        signals.append(f"Elevated em-dash frequency ({em_dashes} occurrences)")

    # 6. Uniform numbered/bullet list structure
    list_lines = re.findall(r"(?m)^\s*(?:\d+\.|[-*•])\s+.+$", text)
    if len(list_lines) >= 4:
        lengths = [len(l.split()) for l in list_lines]
        if float(np.std(lengths)) / (float(np.mean(lengths)) + 1e-6) < 0.38:
            score += 0.12
            signals.append(f"Uniformly structured list items ({len(list_lines)} items)")

    # 7. Leftover LLM artifacts (high-signal deterministic markers)
    artifact_hits = 0
    for pat, label in LLM_ARTIFACTS:
        if re.search(pat, text):
            artifact_hits += 1
            score += 0.22
            signals.append(f"Leftover LLM artifact: {label}")

    # 8. Optional local perplexity scorer (disabled by default)
    perplexity_val: float | None = None
    if getattr(settings, "ENABLE_PERPLEXITY", False):
        perplexity_val = _compute_local_perplexity(text)
        if perplexity_val is not None and perplexity_val < 22.0:
            score += 0.18
            signals.append(f"Low local distilgpt2 perplexity ({perplexity_val:.1f})")

    prob = round(float(min(0.98, max(0.0, score))), 3)

    return {
        "skipped": False,
        "word_count": word_count,
        "llm_content_probability": prob,
        "signals": signals[:8],
        "features": {
            "sentence_burstiness": round(burstiness, 3),
            "type_token_ratio": round(ttr, 3),
            "trigram_repetition": round(rep_ratio, 4),
            "transition_hits": trans_hits,
            "em_dashes": em_dashes,
            "uniform_list_lines": len(list_lines),
            "artifact_hits": artifact_hits,
        },
        "perplexity": perplexity_val,
    }


def _compute_local_perplexity(text: str) -> float | None:
    """Optional offline perplexity using locally cached distilgpt2 only."""
    try:
        import math
        import torch  # type: ignore
        from transformers import AutoModelForCausalLM, AutoTokenizer  # type: ignore

        tok = AutoTokenizer.from_pretrained("distilgpt2", local_files_only=True)
        model = AutoModelForCausalLM.from_pretrained("distilgpt2", local_files_only=True)
        enc = tok(text[:1500], return_tensors="pt", truncation=True, max_length=512)
        with torch.no_grad():
            loss = model(**enc, labels=enc["input_ids"]).loss
        return round(float(math.exp(loss.item())), 2)
    except Exception as e:
        logger.debug(f"Local perplexity scorer unavailable/skipped: {e}")
        return None
