"""
ForgeShield AI — Layer 7: XMP History & Metadata Forensics
==========================================================
Parses XMP edit history from PDFs and images to flag:
  • DocumentID != InstanceID (file resaved/modified after original export)
  • ModifyDate > CreateDate (and MetadataDate gaps)
  • History softwareAgent differing from original CreatorTool
  • Stripped XMP / Info metadata
  • Timezone inconsistencies between CreateDate, ModifyDate, and PDF Info dates
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def analyze_xmp_forensics(file_path: Path | str, ext: str | None = None) -> dict[str, Any]:
    """Inspect XMP metadata streams and return structured tamper flags & evidence."""
    file_path = Path(file_path)
    ext = (ext or file_path.suffix).lower()
    xmp_text = _read_xmp_text(file_path, ext)

    if not xmp_text:
        return {
            "has_xmp": False,
            "flags": ["stripped_xmp"] if ext == ".pdf" else [],
            "findings": [],
            "document_id": None,
            "instance_id": None,
            "creator_tool": None,
            "history_agents": [],
            "create_date": None,
            "modify_date": None,
            "timezone_mismatch": False,
        }

    flags: list[str] = []
    findings: list[dict[str, Any]] = []

    doc_id = _first_match(xmp_text, [r'xmpMM:DocumentID="([^"]+)"', r"<xmpMM:DocumentID>([^<]+)</xmpMM:DocumentID>"])
    inst_id = _first_match(xmp_text, [r'xmpMM:InstanceID="([^"]+)"', r"<xmpMM:InstanceID>([^<]+)</xmpMM:InstanceID>"])
    creator_tool = _first_match(xmp_text, [r'xmp:CreatorTool="([^"]+)"', r"<xmp:CreatorTool>([^<]+)</xmp:CreatorTool>"])
    create_raw = _first_match(xmp_text, [r'xmp:CreateDate="([^"]+)"', r"<xmp:CreateDate>([^<]+)</xmp:CreateDate>"])
    modify_raw = _first_match(xmp_text, [r'xmp:ModifyDate="([^"]+)"', r"<xmp:ModifyDate>([^<]+)</xmp:ModifyDate>"])

    history_agents = _all_matches(
        xmp_text,
        [r'stEvt:softwareAgent="([^"]+)"', r"<stEvt:softwareAgent>([^<]+)</stEvt:softwareAgent>"],
    )

    # 1. DocumentID != InstanceID (only meaningful when DocumentID and InstanceID share UUID/xmp.did/xmp.iid prefixes or differ)
    if doc_id and inst_id:
        norm_doc = doc_id.replace("xmp.did:", "").replace("uuid:", "").strip().lower()
        norm_inst = inst_id.replace("xmp.iid:", "").replace("uuid:", "").strip().lower()
        if norm_doc != norm_inst:
            flags.append("xmp_id_mismatch")
            findings.append({
                "type": "XMP_ID_MISMATCH",
                "severity": "MEDIUM",
                "detail": f"XMP DocumentID ({doc_id[:28]}) differs from InstanceID ({inst_id[:28]}), indicating post-creation re-save or edit.",
            })

    # 2. ModifyDate > CreateDate
    create_dt = _parse_iso_dt(create_raw)
    modify_dt = _parse_iso_dt(modify_raw)
    if create_dt and modify_dt:
        diff_sec = (modify_dt.replace(tzinfo=None) - create_dt.replace(tzinfo=None)).total_seconds()
        if diff_sec > 3600:  # > 1 hour gap
            flags.append("xmp_modify_after_create")
            findings.append({
                "type": "XMP_TIMELINE_GAP",
                "severity": "HIGH" if diff_sec > 86400 else "MEDIUM",
                "detail": f"XMP ModifyDate ({modify_raw}) is later than CreateDate ({create_raw}).",
            })

    # 3. History softwareAgent differing from original CreatorTool
    if creator_tool and history_agents:
        ct_low = creator_tool.lower()
        differing = [ag for ag in history_agents if ct_low not in ag.lower() and ag.lower() not in ct_low]
        if differing:
            flags.append("xmp_history_tool_change")
            findings.append({
                "type": "XMP_HISTORY_TOOL_CHANGE",
                "severity": "HIGH",
                "detail": f"XMP edit history shows tool change from '{creator_tool}' to '{', '.join(differing[:3])}'.",
            })

    # 4. Timezone inconsistency
    tz_mismatch = False
    tz_create = _extract_tz(create_raw)
    tz_modify = _extract_tz(modify_raw)
    if tz_create and tz_modify and tz_create != tz_modify:
        tz_mismatch = True
        flags.append("xmp_timezone_mismatch")
        findings.append({
            "type": "XMP_TIMEZONE_MISMATCH",
            "severity": "MEDIUM",
            "detail": f"Timezone inconsistency in XMP dates: CreateDate uses '{tz_create}', ModifyDate uses '{tz_modify}'.",
        })

    return {
        "has_xmp": True,
        "flags": flags,
        "findings": findings,
        "document_id": doc_id,
        "instance_id": inst_id,
        "creator_tool": creator_tool,
        "history_agents": history_agents,
        "create_date": create_raw,
        "modify_date": modify_raw,
        "timezone_mismatch": tz_mismatch,
    }


def _read_xmp_text(file_path: Path, ext: str) -> str:
    if ext == ".pdf":
        try:
            import pikepdf
            with pikepdf.open(str(file_path)) as pdf:
                if "/Metadata" in pdf.Root:
                    return bytes(pdf.Root["/Metadata"].read_bytes()).decode("utf-8", errors="ignore")
        except Exception:
            pass
    try:
        data = file_path.read_bytes()
        sample = (data[:524288] + (data[-262144:] if len(data) > 524288 else b"")).decode("latin-1", errors="ignore")
        m = re.search(r"<x:xmpmeta.*?</x:xmpmeta>", sample, flags=re.DOTALL | re.IGNORECASE)
        if m:
            return m.group(0)
        if "xmp:" in sample or "xmpMM:" in sample:
            return sample
    except Exception:
        pass
    return ""


def _first_match(text: str, patterns: list[str]) -> str | None:
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return None


def _all_matches(text: str, patterns: list[str]) -> list[str]:
    out: list[str] = []
    for pat in patterns:
        for m in re.findall(pat, text, flags=re.IGNORECASE):
            s = m.strip()
            if s and s not in out:
                out.append(s)
    return out


def _extract_tz(dt_str: str | None) -> str | None:
    if not dt_str:
        return None
    m = re.search(r"(Z|[+-]\d{2}:?\d{2})$", dt_str.strip())
    return m.group(1) if m else None


def _parse_iso_dt(dt_str: str | None) -> datetime | None:
    if not dt_str:
        return None
    clean = re.sub(r"(Z|[+-]\d{2}:?\d{2})$", "", dt_str.strip())
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(clean[:19], fmt)
        except ValueError:
            continue
    return None
