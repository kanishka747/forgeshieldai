import { useState } from "react";
import { Image as ImageIcon, ShieldCheck, AlertTriangle, HelpCircle, Server, Sparkles } from "lucide-react";
import { forensicsApi, type ImageForensicsReport } from "../api/client";

interface Props {
  imageForensics?: ImageForensicsReport | null;
  filename?: string;
}

function editBadgeStyle(status: string) {
  if (status === "EDITED") return { color: "var(--hold)", bg: "rgba(245, 158, 11, 0.12)" };
  if (status === "NOT_DETECTED") return { color: "var(--approve)", bg: "rgba(16, 185, 129, 0.10)" };
  return { color: "var(--text-secondary)", bg: "rgba(148, 163, 184, 0.12)" };
}

function aiBadgeStyle(status: string) {
  if (status === "AI-GENERATED IMAGE DETECTED") return { color: "var(--reject)", bg: "rgba(239, 68, 68, 0.10)" };
  if (status === "LIKELY AI-GENERATED") return { color: "var(--hold)", bg: "rgba(245, 158, 11, 0.12)" };
  if (status === "NO AI-GENERATION EVIDENCE DETECTED") return { color: "var(--approve)", bg: "rgba(16, 185, 129, 0.10)" };
  return { color: "var(--text-secondary)", bg: "rgba(148, 163, 184, 0.12)" };
}

export default function DigitalImageForensicsPanel({ imageForensics, filename }: Props) {
  const [demoModeOn, setDemoModeOn] = useState(false);
  const [demoReport, setDemoReport] = useState<ImageForensicsReport | null>(null);
  const [loadingDemo, setLoadingDemo] = useState(false);

  const toggleDemoMode = async () => {
    const next = !demoModeOn;
    setDemoModeOn(next);
    if (next && !demoReport) {
      setLoadingDemo(true);
      try {
        const res = await forensicsApi.imageForensicsDemo();
        setDemoReport(res);
      } catch {
        setDemoReport({
          file_name: "demo_sample_document.jpg",
          simulated_demo: true,
          demo_banner: "SIMULATED DEMO RESULT — NOT ACTUAL FORENSIC DETECTION.",
          editing_analysis: {
            editing_status: "EDITED",
            editing_detected: "Yes",
            editing_application: "Canva",
            editing_date: "28 November 2026",
            editing_date_source: "Simulated Demo Fixture",
            creation_date: "20 November 2026",
            creation_date_source: "Simulated Demo Fixture",
            evidence: ["Software metadata indicates Canva.", "Modification traces detected."],
            limitations: ["SIMULATED DEMO RESULT — NOT ACTUAL FORENSIC DETECTION."],
          },
          ai_analysis: {
            ai_generated: "Detected",
            ai_status: "AI-GENERATED IMAGE DETECTED",
            detection_method: "Simulated Demo Fixture",
            evidence: ["Simulated verifiable AI provenance assertion (model withheld by policy)."],
            limitations: ["SIMULATED DEMO RESULT — NOT ACTUAL FORENSIC DETECTION."],
          },
          service_status: {
            local_detection: "Available",
            external_verification: "Disabled",
            demo_mode: "On",
          },
        });
      } finally {
        setLoadingDemo(false);
      }
    }
  };

  // Never mix simulated demo data with real uploaded-file data
  const activeReport = demoModeOn ? demoReport : imageForensics;

  return (
    <div
      className="card"
      data-testid="digital-image-forensics-panel"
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
          <ImageIcon size={18} color="var(--indigo-light)" />
          <div>
            <div style={{ fontSize: 13.5, fontWeight: 800, letterSpacing: "0.04em", color: "var(--text-primary)" }}>
              DIGITAL IMAGE FORENSICS
            </div>
            <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
              Image editing software, timestamp source & non-branded AI-image detection {filename ? `· ${filename}` : ""}
            </div>
          </div>
        </div>

        <button
          type="button"
          onClick={toggleDemoMode}
          disabled={loadingDemo}
          style={{
            padding: "5px 11px",
            borderRadius: 999,
            fontSize: 11,
            fontWeight: 700,
            cursor: "pointer",
            border: `1px solid ${demoModeOn ? "var(--hold)" : "var(--border-subtle)"}`,
            background: demoModeOn ? "rgba(245, 158, 11, 0.14)" : "var(--bg-subtle)",
            color: demoModeOn ? "var(--hold)" : "var(--text-secondary)",
            display: "inline-flex",
            alignItems: "center",
            gap: 6,
          }}
        >
          <Sparkles size={12} />
          Demo Mode: {demoModeOn ? "On" : "Off"}
        </button>
      </div>

      {/* Explicit Simulated Demo Banner */}
      {demoModeOn && (
        <div
          style={{
            padding: "9px 12px",
            borderRadius: 8,
            background: "rgba(245, 158, 11, 0.14)",
            border: "1px solid rgba(245, 158, 11, 0.45)",
            color: "var(--hold)",
            fontSize: 11.5,
            fontWeight: 800,
            letterSpacing: "0.03em",
            display: "flex",
            alignItems: "center",
            gap: 8,
          }}
        >
          <AlertTriangle size={15} />
          SIMULATED DEMO RESULT — NOT ACTUAL FORENSIC DETECTION.
        </div>
      )}

      {!activeReport ? (
        <div style={{ padding: 14, borderRadius: 8, background: "var(--bg-subtle)", border: "1px solid var(--border-subtle)", fontSize: 12, color: "var(--text-muted)" }}>
          Raster image forensics applies directly to uploaded image files (.jpg, .png, .tiff, .bmp). Upload an image file to view EXIF/XMP editing app, edit timestamp, and AI-image verification, or toggle Demo Mode above.
        </div>
      ) : (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 12 }}>
          {/* A. IMAGE EDITING ANALYSIS */}
          <div style={{ padding: 13, borderRadius: 8, background: "var(--bg-subtle)", border: "1px solid var(--border-subtle)", display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
              <span style={{ fontSize: 11, fontWeight: 800, color: "var(--text-secondary)", letterSpacing: "0.04em" }}>
                A. IMAGE EDITING ANALYSIS
              </span>
              <span
                style={{
                  fontSize: 10,
                  fontWeight: 800,
                  padding: "2px 7px",
                  borderRadius: 5,
                  background: editBadgeStyle(activeReport.editing_analysis.editing_status).bg,
                  color: editBadgeStyle(activeReport.editing_analysis.editing_status).color,
                }}
              >
                {activeReport.editing_analysis.editing_status}
              </span>
            </div>

            <div style={{ fontSize: 12, display: "flex", flexDirection: "column", gap: 4, color: "var(--text-primary)" }}>
              <div>
                <span style={{ color: "var(--text-muted)" }}>Editing detected:</span>{" "}
                <strong>{activeReport.editing_analysis.editing_detected}</strong>
              </div>
              <div>
                <span style={{ color: "var(--text-muted)" }}>Application:</span>{" "}
                <strong>{activeReport.editing_analysis.editing_application}</strong>
              </div>
              {activeReport.editing_analysis.suspected_encoder && (
                <div>
                  <span style={{ color: "var(--text-muted)" }}>Suspected encoder:</span>{" "}
                  <strong style={{ fontSize: 11 }}>{activeReport.editing_analysis.suspected_encoder}</strong>
                </div>
              )}
              <div>
                <span style={{ color: "var(--text-muted)" }}>Editing date:</span>{" "}
                <strong>{activeReport.editing_analysis.editing_date}</strong>
              </div>
              <div style={{ fontSize: 10.5, color: "var(--text-muted)" }}>
                Date source: {activeReport.editing_analysis.editing_date_source}
              </div>
              {activeReport.editing_analysis.jpeg_encoder_fingerprint?.is_jpeg && (
                <div style={{ fontSize: 10.5, color: "var(--text-muted)" }}>
                  JPEG profile:{" "}
                  {activeReport.editing_analysis.jpeg_encoder_fingerprint.progressive ? "Progressive" : "Baseline"}
                  {" · "}
                  {activeReport.editing_analysis.jpeg_encoder_fingerprint.chroma_subsampling || "unknown"}
                  {activeReport.editing_analysis.jpeg_encoder_fingerprint.estimated_ijg_quality != null
                    ? ` · Q≈${activeReport.editing_analysis.jpeg_encoder_fingerprint.estimated_ijg_quality}`
                    : ""}
                  {activeReport.editing_analysis.double_jpeg_analysis?.status
                    ? ` · Double-JPEG: ${activeReport.editing_analysis.double_jpeg_analysis.status}`
                    : ""}
                </div>
              )}
              {activeReport.editing_analysis.cfa_processing_analysis && (
                <div style={{ fontSize: 10.5, color: "var(--text-muted)" }}>
                  Processing cues: CFA={activeReport.editing_analysis.cfa_processing_analysis.cfa_status || "unknown"}
                  {activeReport.editing_analysis.cfa_processing_analysis.resampling_detected ? " · Resampling trace" : ""}
                  {activeReport.editing_analysis.cfa_processing_analysis.cropping_indicator ? " · Cropped MCU" : ""}
                  {activeReport.editing_analysis.cfa_processing_analysis.screenshot_likely ? " · Screenshot-like" : ""}
                </div>
              )}
            </div>

            <div style={{ borderTop: "1px solid var(--border-subtle)", paddingTop: 6 }}>
              <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", marginBottom: 4 }}>EVIDENCE DETAILS</div>
              <ul style={{ margin: "0 0 0 15px", padding: 0, fontSize: 11, color: "var(--text-secondary)", display: "flex", flexDirection: "column", gap: 3 }}>
                {activeReport.editing_analysis.evidence.slice(0, 4).map((ev, i) => (
                  <li key={i}>{ev}</li>
                ))}
              </ul>
            </div>
          </div>

          {/* B. AI IMAGE ANALYSIS */}
          <div style={{ padding: 13, borderRadius: 8, background: "var(--bg-subtle)", border: "1px solid var(--border-subtle)", display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
              <span style={{ fontSize: 11, fontWeight: 800, color: "var(--text-secondary)", letterSpacing: "0.04em" }}>
                B. AI IMAGE ANALYSIS
              </span>
              <span
                style={{
                  fontSize: 9.5,
                  fontWeight: 800,
                  padding: "2px 7px",
                  borderRadius: 5,
                  background: aiBadgeStyle(activeReport.ai_analysis.ai_status).bg,
                  color: aiBadgeStyle(activeReport.ai_analysis.ai_status).color,
                }}
              >
                {activeReport.ai_analysis.ai_generated.toUpperCase()}
              </span>
            </div>

            <div style={{ fontSize: 12, display: "flex", flexDirection: "column", gap: 4, color: "var(--text-primary)" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                {activeReport.ai_analysis.ai_generated === "Not detected" ? (
                  <ShieldCheck size={14} color="var(--approve)" />
                ) : activeReport.ai_analysis.ai_generated === "Inconclusive" ? (
                  <HelpCircle size={14} color="var(--text-muted)" />
                ) : (
                  <AlertTriangle size={14} color="var(--hold)" />
                )}
                <strong>{activeReport.ai_analysis.ai_status}</strong>
              </div>
              <div style={{ fontSize: 11 }}>
                <span style={{ color: "var(--text-muted)" }}>Detection method:</span>{" "}
                <span style={{ color: "var(--text-secondary)", fontWeight: 600 }}>
                  {activeReport.ai_analysis.detection_method}
                </span>
              </div>
              {(activeReport.ai_analysis.confidence || activeReport.ai_analysis.classifier_probability != null) && (
                <div style={{ fontSize: 11 }}>
                  <span style={{ color: "var(--text-muted)" }}>Confidence / likelihood:</span>{" "}
                  <strong>
                    {(activeReport.ai_analysis.confidence || "unknown").toUpperCase()}
                    {activeReport.ai_analysis.classifier_probability != null
                      ? ` (${Math.round(activeReport.ai_analysis.classifier_probability * 100)}%)`
                      : ""}
                  </strong>
                </div>
              )}
              {activeReport.ai_analysis.onnx_classifier && (
                <div style={{ fontSize: 10.5, color: "var(--text-muted)" }}>
                  ONNX ViT-S:{" "}
                  {activeReport.ai_analysis.onnx_classifier.available &&
                  activeReport.ai_analysis.onnx_classifier.ai_probability != null
                    ? `${Math.round(activeReport.ai_analysis.onnx_classifier.ai_probability * 100)}% (${activeReport.ai_analysis.onnx_classifier.confidence})`
                    : activeReport.ai_analysis.onnx_classifier.status || "unavailable"}
                </div>
              )}
            </div>

            <div style={{ borderTop: "1px solid var(--border-subtle)", paddingTop: 6 }}>
              <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", marginBottom: 4 }}>EVIDENCE DETAILS</div>
              <ul style={{ margin: "0 0 0 15px", padding: 0, fontSize: 11, color: "var(--text-secondary)", display: "flex", flexDirection: "column", gap: 3 }}>
                {activeReport.ai_analysis.evidence.slice(0, 4).map((ev, i) => (
                  <li key={i}>{ev}</li>
                ))}
              </ul>
            </div>
          </div>

          {/* C. SERVICE STATUS */}
          <div style={{ padding: 13, borderRadius: 8, background: "var(--bg-subtle)", border: "1px solid var(--border-subtle)", display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 11, fontWeight: 800, color: "var(--text-secondary)", letterSpacing: "0.04em" }}>
              <Server size={13} color="var(--cyan)" />
              C. SERVICE STATUS
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 7, fontSize: 12 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span style={{ color: "var(--text-muted)" }}>Local detection</span>
                <span
                  style={{
                    fontWeight: 700,
                    color: activeReport.service_status.local_detection === "Available" ? "var(--approve)" : "var(--reject)",
                  }}
                >
                  {activeReport.service_status.local_detection}
                </span>
              </div>

              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span style={{ color: "var(--text-muted)" }}>External verification</span>
                <span
                  style={{
                    fontWeight: 700,
                    color:
                      activeReport.service_status.external_verification === "Available"
                        ? "var(--approve)"
                        : activeReport.service_status.external_verification === "Unavailable"
                        ? "var(--hold)"
                        : "var(--text-secondary)",
                  }}
                >
                  {activeReport.service_status.external_verification}
                </span>
              </div>

              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span style={{ color: "var(--text-muted)" }}>ONNX offline model</span>
                <span style={{ fontWeight: 700, color: activeReport.service_status.onnx_classifier === "Available" ? "var(--approve)" : "var(--text-secondary)" }}>
                  {activeReport.service_status.onnx_classifier || activeReport.provenance?.onnx_model_status || "Unavailable"}
                </span>
              </div>

              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span style={{ color: "var(--text-muted)" }}>C2PA credentials</span>
                <span style={{ fontWeight: 700, color: "var(--text-secondary)", fontSize: 11 }}>
                  {activeReport.provenance?.c2pa_present ? `Present (${activeReport.provenance.c2pa_validation_status})` : "Absent"}
                </span>
              </div>

              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span style={{ color: "var(--text-muted)" }}>SynthID watermark</span>
                <span style={{ fontWeight: 700, color: "var(--text-secondary)", fontSize: 10.5 }}>
                  {activeReport.provenance?.synthid?.status || activeReport.service_status.synthid_verification || "VERIFICATION UNAVAILABLE"}
                </span>
              </div>

              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span style={{ color: "var(--text-muted)" }}>Demo mode</span>
                <span style={{ fontWeight: 700, color: demoModeOn ? "var(--hold)" : "var(--text-secondary)" }}>
                  {demoModeOn ? "On" : activeReport.service_status.demo_mode}
                </span>
              </div>
            </div>

            {activeReport.final_report?.unknown_or_inconclusive_findings &&
              activeReport.final_report.unknown_or_inconclusive_findings.length > 0 && (
                <div style={{ borderTop: "1px solid var(--border-subtle)", paddingTop: 6 }}>
                  <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", marginBottom: 3 }}>
                    UNKNOWN / INCONCLUSIVE
                  </div>
                  <ul style={{ margin: "0 0 0 14px", padding: 0, fontSize: 10.5, color: "var(--text-secondary)" }}>
                    {activeReport.final_report.unknown_or_inconclusive_findings.slice(0, 3).map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}

            {activeReport.ai_analysis.limitations.length > 0 && (
              <div style={{ borderTop: "1px solid var(--border-subtle)", paddingTop: 6, fontSize: 10.5, color: "var(--text-muted)", lineHeight: 1.4 }}>
                {activeReport.ai_analysis.limitations[0]}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
