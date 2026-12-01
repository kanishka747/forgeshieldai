import { useState } from "react";
import { Cpu, FileWarning, Sparkles, Image as ImageIcon, ShieldCheck, ChevronDown, ChevronUp, Info } from "lucide-react";
import type { Layer7Attribution } from "../api/client";

interface Props {
  attribution?: Layer7Attribution;
  filename?: string;
}

const CONTEXT_BADGE_MAP: Record<string, { label: string; color: string; bg: string }> = {
  SUSPICIOUS_CONSUMER_EDITOR_ON_OFFICIAL_DOC: {
    label: "Suspicious Consumer Editor on Official Doc",
    color: "var(--reject)",
    bg: "rgba(239, 68, 68, 0.10)",
  },
  SUSPICIOUS_PROGRAMMATIC_GENERATOR: {
    label: "Programmatic PDF Generator on Enterprise Doc",
    color: "var(--reject)",
    bg: "rgba(239, 68, 68, 0.10)",
  },
  HIGH_SYNTHETIC_IMAGE_PROBABILITY: {
    label: "High Synthetic / AI-Generated Image Signal",
    color: "var(--reject)",
    bg: "rgba(239, 68, 68, 0.10)",
  },
  MEDIUM_SYNTHETIC_IMAGE_PROBABILITY: {
    label: "Moderate Synthetic Image Signal",
    color: "var(--hold)",
    bg: "rgba(245, 158, 11, 0.12)",
  },
  HIGH_LLM_CONTENT_PROBABILITY: {
    label: "High Probabilistic LLM-Style Text Detected",
    color: "var(--hold)",
    bg: "rgba(245, 158, 11, 0.12)",
  },
  MEDIUM_LLM_CONTENT_PROBABILITY: {
    label: "Moderate Probabilistic LLM-Style Text",
    color: "var(--hold)",
    bg: "rgba(245, 158, 11, 0.12)",
  },
  FONT_GLYPH_ANOMALY_DETECTED: {
    label: "Font/Glyph & Invisible Text Anomaly",
    color: "var(--reject)",
    bg: "rgba(239, 68, 68, 0.10)",
  },
  MODERATE_EDITOR_CONTEXT: {
    label: "Moderate Editor Signal",
    color: "var(--hold)",
    bg: "rgba(245, 158, 11, 0.12)",
  },
  WEB_PRINT_EXPORT_MODERATE: {
    label: "Web / Canvas Export Detected",
    color: "var(--hold)",
    bg: "rgba(245, 158, 11, 0.12)",
  },
  OFFICIAL_ORIGIN_BENIGN_RESAVE: {
    label: "Official Institution Origin (Benign Re-save)",
    color: "var(--approve)",
    bg: "rgba(16, 185, 129, 0.10)",
  },
  INFORMATIONAL_CONTEXT: {
    label: "Informational Only (Expected User-Authored Doc)",
    color: "var(--cyan)",
    bg: "rgba(14, 165, 233, 0.10)",
  },
  INFORMATIONAL_LLM_STYLE: {
    label: "Informational Only (LLM-Style Narrative)",
    color: "var(--cyan)",
    bg: "rgba(14, 165, 233, 0.10)",
  },
  CLEAN_BASELINE: {
    label: "Clean Baseline (No Attribution Anomalies)",
    color: "var(--approve)",
    bg: "rgba(16, 185, 129, 0.10)",
  },
};

function probColor(p: number): string {
  if (p >= 0.75) return "var(--reject)";
  if (p >= 0.55) return "var(--hold)";
  return "var(--approve)";
}

export default function EditorAttributionPanel({ attribution, filename }: Props) {
  const [expandedToolIdx, setExpandedToolIdx] = useState<number | null>(0);

  if (!attribution) {
    return (
      <div
        className="card"
        style={{
          padding: 16,
          background: "var(--bg-card)",
          border: "1px solid var(--border-subtle)",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, fontWeight: 700, color: "var(--text-primary)" }}>
          <Cpu size={16} color="var(--indigo-light)" />
          Layer 7: Editor & Generator Attribution
        </div>
        <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 6 }}>
          Attribution telemetry not available for {filename || "this document"} (upload a live PDF or image to inspect Layer 7 metadata, glyph, and synthetic signals).
        </div>
      </div>
    );
  }

  const tools = attribution.likely_tools || [];
  const llmPct = Math.round((attribution.llm_content_probability || 0) * 100);
  const synPct = Math.round((attribution.synthetic_image_probability || 0) * 100);
  const badge = CONTEXT_BADGE_MAP[attribution.context_flag] || {
    label: attribution.context_flag || "Evaluated",
    color: "var(--indigo-light)",
    bg: "rgba(99, 102, 241, 0.10)",
  };
  const glyphCount = attribution.font_glyph_anomalies?.length || 0;
  const stylometry = attribution.llm_stylometry;
  const synDetails = attribution.synthetic_image_details;

  return (
    <div
      className="card"
      data-testid="editor-attribution-panel"
      style={{
        padding: 18,
        background: "var(--bg-card)",
        border: "1px solid var(--border-subtle)",
        display: "flex",
        flexDirection: "column",
        gap: 14,
      }}
    >
      {/* Header + Context Flag */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Cpu size={17} color="var(--indigo-light)" />
          <div>
            <div style={{ fontSize: 13, fontWeight: 800, color: "var(--text-primary)" }}>
              Layer 7: Editor & Generator Attribution
            </div>
            <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
              Deterministic metadata, font-glyph, stylometry & sub-image forensics {filename ? `· ${filename}` : ""}
            </div>
          </div>
        </div>

        <span
          style={{
            fontSize: 11,
            fontWeight: 700,
            padding: "4px 10px",
            borderRadius: 999,
            background: badge.bg,
            color: badge.color,
            border: `1px solid ${badge.color}40`,
          }}
        >
          {badge.label}
        </span>
      </div>

      {/* Dual Probabilistic Gauges */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
        {/* LLM Content Gauge */}
        <div style={{ padding: 12, borderRadius: 8, background: "var(--bg-subtle)", border: "1px solid var(--border-subtle)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
            <span style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12, fontWeight: 700, color: "var(--text-primary)" }}>
              <Sparkles size={14} color="var(--accent-gold, #f59e0b)" />
              LLM-Content Probability
            </span>
            <span style={{ fontSize: 13, fontWeight: 800, fontFamily: "monospace", color: probColor(attribution.llm_content_probability) }}>
              {llmPct}%
            </span>
          </div>
          <div style={{ height: 7, borderRadius: 4, background: "rgba(148, 163, 184, 0.18)", overflow: "hidden" }}>
            <div
              style={{
                width: `${Math.max(llmPct, 2)}%`,
                height: "100%",
                background: probColor(attribution.llm_content_probability),
                transition: "width 0.3s ease",
              }}
            />
          </div>
          <div style={{ fontSize: 10.5, color: "var(--text-muted)", marginTop: 6 }}>
            {stylometry?.skipped
              ? `Skipped (${stylometry.word_count} words < 120-word minimum)`
              : `${stylometry?.word_count || 0} words analyzed · probabilistic stylometry indicator`}
          </div>
        </div>

        {/* Synthetic Image Gauge */}
        <div style={{ padding: 12, borderRadius: 8, background: "var(--bg-subtle)", border: "1px solid var(--border-subtle)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
            <span style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12, fontWeight: 700, color: "var(--text-primary)" }}>
              <ImageIcon size={14} color="var(--cyan)" />
              Synthetic Image Probability
            </span>
            <span style={{ fontSize: 13, fontWeight: 800, fontFamily: "monospace", color: probColor(attribution.synthetic_image_probability) }}>
              {synPct}%
            </span>
          </div>
          <div style={{ height: 7, borderRadius: 4, background: "rgba(148, 163, 184, 0.18)", overflow: "hidden" }}>
            <div
              style={{
                width: `${Math.max(synPct, 2)}%`,
                height: "100%",
                background: probColor(attribution.synthetic_image_probability),
                transition: "width 0.3s ease",
              }}
            />
          </div>
          <div style={{ fontSize: 10.5, color: "var(--text-muted)", marginTop: 6 }}>
            {synDetails?.generator_detected
              ? `Generator signature: ${synDetails.generator_detected}`
              : "FFT / noise-residual / C2PA sub-image check"}
          </div>
        </div>
      </div>

      {/* Detected Editing Tools & Programmatic Generators */}
      <div>
        <div style={{ fontSize: 11.5, fontWeight: 700, color: "var(--text-secondary)", marginBottom: 8, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <span>DETECTED TOOLS & GENERATORS ({tools.length})</span>
          {glyphCount > 0 && (
            <span style={{ color: "var(--reject)", fontWeight: 800, display: "inline-flex", alignItems: "center", gap: 4 }}>
              <FileWarning size={13} /> {glyphCount} Font/Glyph Anomal{glyphCount === 1 ? "y" : "ies"}
            </span>
          )}
        </div>

        {tools.length === 0 ? (
          <div style={{ padding: 12, borderRadius: 8, background: "rgba(16, 185, 129, 0.06)", border: "1px solid rgba(16, 185, 129, 0.25)", display: "flex", alignItems: "center", gap: 8, fontSize: 12, color: "var(--approve)", fontWeight: 600 }}>
            <ShieldCheck size={16} />
            No third-party consumer editors or suspicious generators fingerprinted in document streams.
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {tools.map((tool, idx) => {
              const pct = Math.round((tool.confidence || 0) * 100);
              const isOpen = expandedToolIdx === idx;
              const barColor =
                tool.category === "official_producer"
                  ? "var(--approve)"
                  : pct >= 75
                  ? "var(--reject)"
                  : "var(--hold)";
              return (
                <div
                  key={`${tool.tool}-${idx}`}
                  style={{
                    borderRadius: 8,
                    background: "var(--bg-subtle)",
                    border: "1px solid var(--border-subtle)",
                    padding: "10px 12px",
                  }}
                >
                  <div
                    onClick={() => setExpandedToolIdx(isOpen ? null : idx)}
                    style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, cursor: "pointer" }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                      <span style={{ fontSize: 12.5, fontWeight: 800, color: "var(--text-primary)" }}>
                        {tool.tool}{tool.version ? ` v${tool.version}` : ""}
                      </span>
                      <span style={{ fontSize: 10, fontWeight: 700, padding: "2px 7px", borderRadius: 4, background: "rgba(148, 163, 184, 0.14)", color: "var(--text-secondary)", textTransform: "uppercase" }}>
                        {tool.category.replace(/_/g, " ")}
                      </span>
                    </div>

                    <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 150, justifyContent: "flex-end" }}>
                      <div style={{ width: 80, height: 6, borderRadius: 3, background: "rgba(148, 163, 184, 0.2)", overflow: "hidden" }}>
                        <div style={{ width: `${pct}%`, height: "100%", background: barColor }} />
                      </div>
                      <span style={{ fontSize: 11.5, fontWeight: 800, fontFamily: "monospace", color: barColor }}>
                        {pct}%
                      </span>
                      {isOpen ? <ChevronUp size={14} color="var(--text-muted)" /> : <ChevronDown size={14} color="var(--text-muted)" />}
                    </div>
                  </div>

                  {isOpen && tool.evidence && tool.evidence.length > 0 && (
                    <ul style={{ margin: "8px 0 0 16px", padding: 0, display: "flex", flexDirection: "column", gap: 4 }}>
                      {tool.evidence.map((ev, eIdx) => (
                        <li key={eIdx} style={{ fontSize: 11, color: "var(--text-secondary)", lineHeight: 1.4 }}>
                          {ev}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Advisory Disclaimer */}
      <div style={{ display: "flex", alignItems: "flex-start", gap: 6, fontSize: 11, color: "var(--text-muted)", borderTop: "1px solid var(--border-subtle)", paddingTop: 10 }}>
        <Info size={13} style={{ flexShrink: 0, marginTop: 2 }} />
        <span>
          Attribution findings are probabilistic indicators and do not by themselves prove forgery. Verify flagged financial or ID records directly with the issuing institution.
        </span>
      </div>
    </div>
  );
}
