import { useState } from "react";
import {
  ShieldCheck,
  ShieldAlert,
  HelpCircle,
  FileEdit,
  Cpu,
  FileText,
  Award,
  ChevronDown,
  ChevronUp,
  Info,
  Globe,
} from "lucide-react";
import type { DigitalContentOriginReportData } from "../api/client";

interface Props {
  report?: DigitalContentOriginReportData;
  filename?: string;
}

function statusColors(status: string): { color: string; bg: string; label: string } {
  switch (status) {
    case "modified":
    case "verified_ai_generated":
    case "invalid":
      return {
        color: "var(--reject)",
        bg: "rgba(239, 68, 68, 0.10)",
        label: status.replace(/_/g, " ").toUpperCase(),
      };
    case "likely_ai_generated":
    case "ai_evidence_detected":
    case "possible_ai_assisted":
    case "valid_signature_untrusted_cert":
    case "unverified":
      return {
        color: "var(--hold)",
        bg: "rgba(245, 158, 11, 0.12)",
        label: status.replace(/_/g, " ").toUpperCase(),
      };
    case "no_modification_detected":
    case "no_strong_indicators":
    case "valid":
    case "trusted":
      return {
        color: "var(--approve)",
        bg: "rgba(16, 185, 129, 0.10)",
        label: status.replace(/_/g, " ").toUpperCase(),
      };
    default:
      return {
        color: "var(--text-secondary)",
        bg: "rgba(148, 163, 184, 0.12)",
        label: (status || "inconclusive").replace(/_/g, " ").toUpperCase(),
      };
  }
}

export default function DigitalContentOriginReport({ report, filename }: Props) {
  const [showDetails, setShowDetails] = useState(false);

  if (!report) {
    return (
      <div
        className="card"
        data-testid="digital-content-origin-report"
        style={{
          padding: 16,
          background: "var(--bg-card)",
          border: "1px solid var(--border-subtle)",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, fontWeight: 800, letterSpacing: "0.04em", color: "var(--text-primary)" }}>
          <Award size={16} color="var(--cyan)" />
          DIGITAL CONTENT ORIGIN REPORT
        </div>
        <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 6 }}>
          Origin provenance telemetry is unavailable for {filename || "this document"}. Upload a live PDF or image to inspect modification, C2PA provenance, AI-image, and AI-text origin evidence.
        </div>
      </div>
    );
  }

  const mod = report.modification_analysis;
  const aiImg = report.ai_origin_analysis;
  const txt = report.text_analysis;
  const prov = report.provenance;
  const extVer = report.external_verification;

  const modBadge = statusColors(mod.status);
  const aiBadge = statusColors(aiImg.status);
  const txtBadge = statusColors(txt.status);
  const c2paBadge = statusColors(prov.validation_status);

  const isToolKnown = mod.suspected_tool && mod.suspected_tool !== "Unknown";

  return (
    <div
      className="card"
      data-testid="digital-content-origin-report"
      style={{
        padding: 18,
        background: "var(--bg-card)",
        border: "1px solid var(--border-subtle)",
        display: "flex",
        flexDirection: "column",
        gap: 14,
      }}
    >
      {/* Header */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 9 }}>
          <Award size={18} color="var(--cyan)" />
          <div>
            <div style={{ fontSize: 13.5, fontWeight: 800, letterSpacing: "0.04em", color: "var(--text-primary)" }}>
              DIGITAL CONTENT ORIGIN REPORT
            </div>
            <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
              Advisory provenance, editing tool, C2PA & AI-origin verification · {report.file_name || filename}
            </div>
          </div>
        </div>

        <span
          style={{
            fontSize: 10.5,
            fontWeight: 800,
            padding: "4px 10px",
            borderRadius: 999,
            background: "rgba(14, 165, 233, 0.12)",
            color: "var(--cyan)",
            border: "1px solid rgba(14, 165, 233, 0.35)",
          }}
        >
          ADVISORY ONLY · NO SCORE IMPACT
        </span>
      </div>

      {/* 4 Primary Assessment Cards (Covers Items 1–6) */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))", gap: 12 }}>
        {/* 1 & 2. File Modification & Editing Software Identification */}
        <div style={{ padding: 12, borderRadius: 8, background: "var(--bg-subtle)", border: "1px solid var(--border-subtle)", display: "flex", flexDirection: "column", gap: 6 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
            <span style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 11.5, fontWeight: 700, color: "var(--text-primary)" }}>
              <FileEdit size={14} color="var(--indigo-light)" /> Modification & Software
            </span>
            <span style={{ fontSize: 9.5, fontWeight: 800, padding: "2px 7px", borderRadius: 5, background: modBadge.bg, color: modBadge.color }}>
              {modBadge.label}
            </span>
          </div>
          <div style={{ fontSize: 12.5, fontWeight: 800, color: isToolKnown ? "var(--text-primary)" : "var(--text-muted)" }}>
            {isToolKnown ? mod.suspected_tool : "Unknown"}
            {isToolKnown && (
              <span style={{ marginLeft: 6, fontSize: 9.5, fontWeight: 700, padding: "1px 5px", borderRadius: 4, background: "rgba(245, 158, 11, 0.14)", color: "var(--hold)" }}>
                SUSPECTED ({mod.attribution_confidence.toUpperCase()})
              </span>
            )}
          </div>
          <div style={{ fontSize: 10.5, color: "var(--text-secondary)", lineHeight: 1.4 }}>
            Recorded Producer: {mod.metadata_producer || "Not recorded"}
            <br />
            Recorded Creator: {mod.metadata_creator || "Not recorded"}
          </div>
        </div>

        {/* 3 & 5. AI-Generated Image Detection & Provider/Model Identification */}
        <div style={{ padding: 12, borderRadius: 8, background: "var(--bg-subtle)", border: "1px solid var(--border-subtle)", display: "flex", flexDirection: "column", gap: 6 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
            <span style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 11.5, fontWeight: 700, color: "var(--text-primary)" }}>
              <Cpu size={14} color="var(--cyan)" /> AI Image Origin & Model
            </span>
            <span style={{ fontSize: 9.5, fontWeight: 800, padding: "2px 7px", borderRadius: 5, background: aiBadge.bg, color: aiBadge.color }}>
              {aiImg.assessment.toUpperCase()}
            </span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12.5, fontWeight: 800, color: "var(--text-primary)" }}>
            {aiImg.provenance_verified ? (
              <>
                <ShieldCheck size={14} color="var(--approve)" />
                <span>{aiImg.provider || "Verified Provider"} · {aiImg.model || "Verified Model"}</span>
              </>
            ) : (
              <>
                <HelpCircle size={14} color="var(--text-muted)" />
                <span style={{ color: "var(--text-secondary)" }}>{aiImg.model || "Inconclusive / Unidentified"}</span>
              </>
            )}
          </div>
          <div style={{ fontSize: 10.5, color: "var(--text-secondary)", lineHeight: 1.4 }}>
            Tier: {aiImg.detection_tier}
            <br />
            Provenance Verified: {aiImg.provenance_verified ? "Yes (Cryptographic)" : "No"} · Confidence: {aiImg.confidence}
          </div>
        </div>

        {/* 4. AI-Generated Text Analysis */}
        <div style={{ padding: 12, borderRadius: 8, background: "var(--bg-subtle)", border: "1px solid var(--border-subtle)", display: "flex", flexDirection: "column", gap: 6 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
            <span style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 11.5, fontWeight: 700, color: "var(--text-primary)" }}>
              <FileText size={14} color="var(--accent-gold, #f59e0b)" /> AI-Generated Text
            </span>
            <span style={{ fontSize: 9.5, fontWeight: 800, padding: "2px 7px", borderRadius: 5, background: txtBadge.bg, color: txtBadge.color }}>
              {txtBadge.label}
            </span>
          </div>
          <div style={{ fontSize: 12.5, fontWeight: 800, color: "var(--text-primary)" }}>
            {txt.confidence !== null && txt.confidence !== undefined
              ? `${Math.round(txt.confidence * 100)}% Signal Score`
              : "Inconclusive"}
          </div>
          <div style={{ fontSize: 10.5, color: "var(--text-secondary)", lineHeight: 1.4 }}>
            Assessment: {txt.text_ai_assessment.replace(/_/g, " ")}
            <br />
            Text Length: {txt.text_length} chars (style never proves specific LLM)
          </div>
        </div>

        {/* 6. C2PA Provenance Verification */}
        <div style={{ padding: 12, borderRadius: 8, background: "var(--bg-subtle)", border: "1px solid var(--border-subtle)", display: "flex", flexDirection: "column", gap: 6 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
            <span style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 11.5, fontWeight: 700, color: "var(--text-primary)" }}>
              {prov.trust_status === "trusted" ? (
                <ShieldCheck size={14} color="var(--approve)" />
              ) : prov.validation_status === "invalid" ? (
                <ShieldAlert size={14} color="var(--reject)" />
              ) : (
                <HelpCircle size={14} color="var(--text-muted)" />
              )}
              C2PA Content Credentials
            </span>
            <span style={{ fontSize: 9.5, fontWeight: 800, padding: "2px 7px", borderRadius: 5, background: c2paBadge.bg, color: c2paBadge.color }}>
              {c2paBadge.label}
            </span>
          </div>
          <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-primary)" }}>
            {prov.c2pa_present ? `Trust: ${prov.trust_status.toUpperCase()}` : "Manifest Not Present"}
          </div>
          <div style={{ fontSize: 10.5, color: "var(--text-secondary)", lineHeight: 1.4 }}>
            Issuer: {prov.signer_or_issuer || "None / Unverified"}
            <br />
            AI Generation Assertion: {prov.ai_generation_action ? "Yes" : "No"} · Actions: {prov.recorded_actions.length}
          </div>
        </div>
      </div>

      {/* Optional External Verification Status Line */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, padding: "8px 12px", borderRadius: 8, background: "var(--bg-subtle)", border: "1px solid var(--border-subtle)", fontSize: 11 }}>
        <span style={{ display: "flex", alignItems: "center", gap: 6, color: "var(--text-secondary)" }}>
          <Globe size={13} color="var(--text-muted)" />
          External Provenance Check ({extVer.provider}):{" "}
          <strong style={{ color: "var(--text-primary)" }}>{extVer.status.replace(/_/g, " ")}</strong>
          {extVer.note ? ` — ${extVer.note}` : ""}
        </span>

        <button
          type="button"
          onClick={() => setShowDetails((v) => !v)}
          style={{
            background: "transparent",
            border: "1px solid var(--border-subtle)",
            borderRadius: 6,
            padding: "4px 10px",
            color: "var(--indigo-light)",
            fontSize: 11,
            fontWeight: 700,
            cursor: "pointer",
            display: "inline-flex",
            alignItems: "center",
            gap: 5,
          }}
        >
          {showDetails ? "Hide Evidence & Limitations" : "View Evidence & Limitations"}
          {showDetails ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
        </button>
      </div>

      {/* Expandable Evidence & Limitations Drawer (Item 7 & 8) */}
      {showDetails && (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 12, paddingTop: 4 }}>
          <div style={{ padding: 12, borderRadius: 8, background: "var(--bg-subtle)", border: "1px solid var(--border-subtle)" }}>
            <div style={{ fontSize: 11, fontWeight: 800, color: "var(--text-primary)", marginBottom: 6 }}>
              FORENSIC EVIDENCE TRACE
            </div>
            <ul style={{ margin: "0 0 0 16px", padding: 0, display: "flex", flexDirection: "column", gap: 4, fontSize: 11, color: "var(--text-secondary)" }}>
              {[...mod.structural_change_evidence, ...mod.pixel_manipulation_evidence, ...mod.evidence, ...prov.evidence, ...aiImg.evidence, ...txt.evidence]
                .slice(0, 12)
                .map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
            </ul>
          </div>

          <div style={{ padding: 12, borderRadius: 8, background: "var(--bg-subtle)", border: "1px solid var(--border-subtle)" }}>
            <div style={{ fontSize: 11, fontWeight: 800, color: "var(--text-primary)", marginBottom: 6, display: "flex", alignItems: "center", gap: 5 }}>
              <Info size={13} color="var(--hold)" /> DOCUMENTED LIMITATIONS & CAVEATS
            </div>
            <ul style={{ margin: "0 0 0 16px", padding: 0, display: "flex", flexDirection: "column", gap: 4, fontSize: 11, color: "var(--text-muted)" }}>
              {report.limitations.slice(0, 8).map((lim, idx) => (
                <li key={idx}>{lim}</li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}
