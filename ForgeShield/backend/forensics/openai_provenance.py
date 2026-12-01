"""
ForgeShield AI — Phase 5: Optional OpenAI Content Provenance Integration
======================================================================
Optional external adapter for OpenAI Content Provenance checks:
  POST /v1/content_provenance_checks

Strict Safeguards:
  • Disabled by default (`OPENAI_PROVENANCE_ENABLED=false`).
  • API key read strictly from environment / backend settings (`OPENAI_API_KEY`).
  • Never exposes API keys to logs, API responses, or frontend payloads.
  • Never sends documents externally unless explicitly enabled AND API key is set.
  • Handles HTTP timeouts, rate limits (429), and errors gracefully without
    blocking the offline forensic pipeline.
  • Remember: this API checks supported OpenAI provenance signals only — not all AI models.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from config import settings

logger = logging.getLogger(__name__)


def check_openai_provenance(file_path: Path | str) -> dict[str, Any]:
    """
    Optionally check a file via OpenAI Content Provenance API when explicitly enabled.
    Returns an isolated `external_verification` record.
    """
    enabled = bool(getattr(settings, "OPENAI_PROVENANCE_ENABLED", False))
    api_key = str(getattr(settings, "OPENAI_API_KEY", "") or "").strip()

    if not enabled:
        return {
            "enabled": False,
            "checked": False,
            "provider": "openai_content_provenance",
            "status": "disabled",
            "c2pa_outcome": None,
            "validation_state": None,
            "issuer": None,
            "model": None,
            "generated_timestamp": None,
            "synthid_outcome": None,
            "note": "External provenance verification is disabled (OPENAI_PROVENANCE_ENABLED=false). Offline analysis ran cleanly.",
            "error": None,
        }

    if not api_key:
        return {
            "enabled": True,
            "checked": False,
            "provider": "openai_content_provenance",
            "status": "skipped_missing_api_key",
            "c2pa_outcome": None,
            "validation_state": None,
            "issuer": None,
            "model": None,
            "generated_timestamp": None,
            "synthid_outcome": None,
            "note": "OPENAI_PROVENANCE_ENABLED=true but OPENAI_API_KEY is not configured in environment.",
            "error": "missing_api_key",
        }

    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return {
            "enabled": True,
            "checked": False,
            "provider": "openai_content_provenance",
            "status": "error",
            "c2pa_outcome": None,
            "validation_state": None,
            "issuer": None,
            "model": None,
            "generated_timestamp": None,
            "synthid_outcome": None,
            "note": "Target file missing or unreadable for provenance check.",
            "error": "file_not_found",
        }

    endpoint = str(
        getattr(settings, "OPENAI_PROVENANCE_URL", "https://api.openai.com/v1/content_provenance_checks")
    )
    timeout = float(getattr(settings, "OPENAI_PROVENANCE_TIMEOUT", 15))

    try:
        # Prefer official OpenAI Python SDK if installed & supports provenance method;
        # otherwise use documented HTTP POST with Bearer auth cleanly via httpx.
        raw_payload = _post_via_sdk_or_httpx(path, endpoint, api_key, timeout)
        return _parse_openai_response(raw_payload)
    except Exception as exc:
        err_str = str(exc)
        status = "rate_limited" if "429" in err_str else "api_error"
        logger.warning(f"Optional OpenAI provenance check failed cleanly ({status}): {err_str[:160]}")
        return {
            "enabled": True,
            "checked": True,
            "provider": "openai_content_provenance",
            "status": status,
            "c2pa_outcome": None,
            "validation_state": "error",
            "issuer": None,
            "model": None,
            "generated_timestamp": None,
            "synthid_outcome": None,
            "note": (
                "External OpenAI provenance check encountered a rate limit or network/API error; "
                "offline forensic analysis continued normally."
            ),
            "error": status,
        }


def _post_via_sdk_or_httpx(path: Path, endpoint: str, api_key: str, timeout: float) -> dict[str, Any]:
    # Try official openai SDK first if available
    try:
        import openai  # type: ignore

        client = openai.OpenAI(api_key=api_key, timeout=timeout)
        if hasattr(client, "content_provenance_checks") and hasattr(client.content_provenance_checks, "create"):
            with path.open("rb") as fh:
                res = client.content_provenance_checks.create(file=fh)
            return res.model_dump() if hasattr(res, "model_dump") else dict(res)
    except ImportError:
        pass

    import httpx

    with path.open("rb") as fh:
        files = {"file": (path.name, fh, "application/octet-stream")}
        headers = {"Authorization": f"Bearer {api_key}"}
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(endpoint, headers=headers, files=files)
            if resp.status_code == 429:
                raise RuntimeError("429 Rate Limit Exceeded")
            resp.raise_for_status()
            return resp.json()


def _parse_openai_response(data: dict[str, Any]) -> dict[str, Any]:
    c2pa_block = data.get("c2pa") or {}
    synthid_block = data.get("synthid") or {}

    return {
        "enabled": True,
        "checked": True,
        "provider": "openai_content_provenance",
        "status": "completed",
        "c2pa_outcome": c2pa_block.get("outcome") or data.get("c2pa_outcome") or data.get("status"),
        "validation_state": c2pa_block.get("validation_state") or data.get("validation_state"),
        "issuer": c2pa_block.get("issuer") or data.get("issuer"),
        "model": c2pa_block.get("model") or data.get("model"),
        "generated_timestamp": c2pa_block.get("generated_timestamp") or data.get("generated_timestamp"),
        "synthid_outcome": synthid_block.get("outcome") or data.get("synthid_outcome"),
        "note": "Checked supported OpenAI provenance signals only (does not cover non-OpenAI generators).",
        "error": None,
    }
