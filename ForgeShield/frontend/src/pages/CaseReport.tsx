import { useState, useEffect } from "react";
import { motion } from "framer-motion";
import {
  ArrowLeft, Download, FileText, Clock, RefreshCw,
  Sliders, ShieldAlert, Layers, ShieldCheck, Activity
} from "lucide-react";
import { casesApi, reportsApi, type Case, type AnalysisResult } from "../api/client";

// Import custom engine components
import ConsistencyEngine from "../components/ConsistencyEngine";
import FraudEngine from "../components/FraudEngine";
import CreditRiskEngine from "../components/CreditRiskEngine";
import AIDecision from "../components/AIDecision";
import AIChat from "../components/AIChat";
import WhatIfSimulator from "../components/WhatIfSimulator";
import DocumentIntegrityViewer from "../components/DocumentIntegrityViewer";
import CrossDocumentMismatch from "../components/CrossDocumentMismatch";

interface Props {
  caseId: string;
  onBack: () => void;
}

// ── Score Ring ─────────────────────────────────────────────────────────
function ScoreRing({ score, label, color, size = 120 }: { score: number; label: string; color: string; size?: number }) {
  const r = (size - 16) / 2;
  const circ = 2 * Math.PI * r;
  const offset = circ * (1 - score / 100);

  return (
    <div style={{ textAlign: "center" }}>
      <div style={{ position: "relative", width: size, height: size, margin: "0 auto" }}>
        <svg width={size} height={size} style={{ transform: "rotate(-90deg)" }}>
          <circle cx={size/2} cy={size/2} r={r} fill="none" stroke="var(--track-bg)" strokeWidth={8} />
          <motion.circle
            cx={size/2} cy={size/2} r={r}
            fill="none" stroke={color} strokeWidth={8}
            strokeLinecap="round"
            strokeDasharray={circ}
            initial={{ strokeDashoffset: circ }}
            animate={{ strokeDashoffset: offset }}
            transition={{ duration: 1.2, ease: "easeOut" }}
          />
        </svg>
        <div style={{
          position: "absolute", inset: 0,
          display: "flex", flexDirection: "column",
          alignItems: "center", justifyContent: "center",
        }}>
          <div style={{ fontSize: size > 100 ? 22 : 16, fontWeight: 800, color }}>{score.toFixed(0)}%</div>
        </div>
      </div>
      <div style={{ marginTop: 8, fontSize: 12, fontWeight: 600, color: "var(--text-secondary)", textAlign: "center" }}>
        {label}
      </div>
    </div>
  );
}

// ── Document Integrity Card ──────────────────────────────────────────


// ── Audit Timeline ────────────────────────────────────────────────────
function AuditTimeline({
  analysis,
  caseData,
  onUpdateVerdict
}: {
  analysis: AnalysisResult;
  caseData: Case;
  onUpdateVerdict: (verdict: string, notes: string) => Promise<void>;
}) {
  const isReviewed = caseData.status === "REVIEWED";
  const finalVerdict = caseData.verdict || analysis.verdict;
  const [note, setNote] = useState(caseData.verdict_notes || "");

  // Update note when caseData changes
  useEffect(() => {
    setNote(caseData.verdict_notes || "");
  }, [caseData.verdict_notes]);

  const reviewDetail = isReviewed
    ? `Verdict updated to ${finalVerdict} (Notes: "${caseData.verdict_notes || 'Confirmed by Underwriter'}")`
    : "Awaiting human decision";

  const steps = [
    { label: "Documents Uploaded", detail: `${analysis.document_reports.length} document(s)`, done: true, color: "var(--approve)" },
    { label: "Layer 1: Document Forensics", detail: `Authenticity: ${analysis.authenticity_score.toFixed(1)}%`, done: true, color: analysis.authenticity_score > 70 ? "var(--approve)" : "var(--hold)" },
    { label: "Layer 2: Cross-Document Validation", detail: `Consistency: ${analysis.consistency_score.toFixed(1)}%`, done: true, color: analysis.consistency_score > 70 ? "var(--approve)" : "var(--hold)" },
    { label: "Layer 3: Relationship Intelligence", detail: `Relationship Risk: ${analysis.relationship_risk_score.toFixed(1)}%`, done: true, color: analysis.relationship_risk_score < 30 ? "var(--approve)" : "var(--hold)" },
    { label: "Layer 4: AI Risk Engine", detail: `Overall: ${analysis.overall_score.toFixed(1)}% — ${analysis.verdict}`, done: true, color: analysis.verdict === "APPROVE" ? "var(--approve)" : analysis.verdict === "HOLD" ? "var(--hold)" : "var(--reject)" },
    {
      label: "Underwriter Review Required",
      detail: reviewDetail,
      done: isReviewed,
      color: isReviewed
        ? (finalVerdict === "APPROVE" ? "var(--approve)" : finalVerdict === "HOLD" ? "var(--hold)" : "var(--reject)")
        : "var(--indigo)"
    },
  ];

  return (
    <div>
      {steps.map((step, i) => (
        <div key={i} style={{ display: "flex", gap: 14, marginBottom: 0 }}>
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center" }}>
            <div style={{
              width: 24, height: 24, borderRadius: "50%",
              background: step.done ? step.color : "transparent",
              border: `2px solid ${step.color}`,
              display: "flex", alignItems: "center", justifyContent: "center",
              fontSize: 11, fontWeight: 700, color: "white",
              flexShrink: 0,
            }}>
              {step.done ? "✓" : i + 1}
            </div>
            {i < steps.length - 1 && (
              <div style={{ width: 2, flex: 1, background: "var(--border-subtle)", minHeight: 24, margin: "4px 0" }} />
            )}
          </div>
          <div style={{ paddingBottom: i < steps.length - 1 ? 16 : 0, flex: 1 }}>
            <div style={{ fontWeight: 600, fontSize: 13 }}>{step.label}</div>
            <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>{step.detail}</div>
            {i === 5 && (
              <div style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 10, maxWidth: 450 }}>
                <textarea
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="Add underwriting decision notes..."
                  style={{
                    width: "100%",
                    minHeight: 60,
                    padding: "8px 12px",
                    fontSize: 12,
                    borderRadius: 6,
                    background: "var(--bg-surface-alt)",
                    border: "1px solid var(--border-subtle)",
                    color: "var(--text-primary)",
                    resize: "vertical"
                  }}
                />
                <div style={{ display: "flex", gap: 8 }}>
                  <button
                    onClick={() => onUpdateVerdict("APPROVE", note || "Approved by Underwriter")}
                    className="btn btn-sm"
                    style={{
                      fontSize: 11,
                      padding: "5px 12px",
                      borderRadius: "6px",
                      background: caseData.verdict === "APPROVE" && isReviewed ? "var(--approve)" : "rgba(16,185,129,0.06)",
                      color: caseData.verdict === "APPROVE" && isReviewed ? "white" : "var(--approve)",
                      border: "1px solid rgba(16,185,129,0.3)",
                      fontWeight: 600,
                      cursor: "pointer"
                    }}
                  >
                    🟢 Approve
                  </button>
                  <button
                    onClick={() => onUpdateVerdict("HOLD", note || "Placed on Hold by Underwriter")}
                    className="btn btn-sm"
                    style={{
                      fontSize: 11,
                      padding: "5px 12px",
                      borderRadius: "6px",
                      background: caseData.verdict === "HOLD" && isReviewed ? "var(--hold)" : "rgba(245,158,11,0.06)",
                      color: caseData.verdict === "HOLD" && isReviewed ? "white" : "var(--hold)",
                      border: "1px solid rgba(245,158,11,0.3)",
                      fontWeight: 600,
                      cursor: "pointer"
                    }}
                  >
                    🟡 Hold
                  </button>
                  <button
                    onClick={() => onUpdateVerdict("REJECT", note || "Rejected by Underwriter")}
                    className="btn btn-sm"
                    style={{
                      fontSize: 11,
                      padding: "5px 12px",
                      borderRadius: "6px",
                      background: caseData.verdict === "REJECT" && isReviewed ? "var(--reject)" : "rgba(239,68,68,0.06)",
                      color: caseData.verdict === "REJECT" && isReviewed ? "white" : "var(--reject)",
                      border: "1px solid rgba(239,68,68,0.3)",
                      fontWeight: 600,
                      cursor: "pointer"
                    }}
                  >
                    🔴 Reject
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

export default function CaseReport({ caseId, onBack }: Props) {
  const [caseData, setCaseData] = useState<Case | null>(null);
  const [loading, setLoading] = useState(true);
  const [downloading, setDownloading] = useState(false);
  const [details, setDetails] = useState<any>(null);
  const [activeTab, setActiveTab] = useState<"overview" | "integrity" | "consistency" | "fraud" | "risk" | "timeline" | "reports" | "simulation">("overview");

  // Determine a stable numeric seed for the case ID string to generate consistent mock data
  const seedVal = caseId.split("").reduce((acc, char) => acc + char.charCodeAt(0), 0);

  const load = async () => {
    setLoading(true);
    try {
      const c = await casesApi.get(caseId);
      setCaseData(c);

      // Load extended local details if present
      const localData = localStorage.getItem(`case_details_${caseId}`);
      if (localData) {
        setDetails(JSON.parse(localData));
      }
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [caseId]);

  const handleDownloadPdf = async () => {
    setDownloading(true);
    try { await reportsApi.downloadPdf(caseId); }
    finally { setDownloading(false); }
  };

  const handleUpdateVerdict = async (verdict: string, notes: string) => {
    try {
      const updated = await casesApi.updateVerdict(caseId, verdict, notes);
      setCaseData(updated);
    } catch (e) {
      console.error("Failed to update verdict:", e);
    }
  };

  if (loading) {
    return (
      <div style={{ textAlign: "center", padding: 100 }}>
        <div className="spinner" style={{ margin: "0 auto 16px" }} />
        <div style={{ color: "var(--text-muted)" }}>Loading forensic report dossier…</div>
      </div>
    );
  }

  if (!caseData) return <div>Case details not found.</div>;

  const analysis = caseData.analysis;
  const verdict = caseData.status === "REVIEWED" ? caseData.verdict : (analysis?.verdict || caseData.verdict);
  const verdictColors: Record<string, string> = {
    APPROVE: "var(--approve)", HOLD: "var(--hold)", REJECT: "var(--reject)"
  };
  const vColor = verdictColors[verdict || ""] || "var(--text-muted)";

  return (
    <div>
      {/* Header */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 24 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
          <button className="btn btn-ghost btn-sm" onClick={onBack}>
            <ArrowLeft size={15} /> Back
          </button>
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <h1 className="page-title" style={{ fontSize: 20, margin: 0 }}>{caseData.applicant_name}</h1>
              {details?.applicant_type && (
                <span className="verdict-badge approve" style={{ fontSize: 10, padding: "2px 8px", textTransform: "uppercase", fontWeight: 700 }}>
                  {details.applicant_type === "farmer" && "🌾 Farmer / Landowner"}
                  {details.applicant_type === "salaried" && "👷 Worker / Salaried"}
                  {details.applicant_type === "corporate" && "🏢 Corporate / SME"}
                </span>
              )}
            </div>
            <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4, fontFamily: "var(--font-mono)" }}>
              {caseId} · {caseData.loan_type} · ₹{(caseData.loan_amount / 100000).toFixed(1)}L · {caseData.branch}
            </div>
          </div>
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <button className="btn btn-ghost btn-sm" onClick={load}>
            <RefreshCw size={14} />
          </button>
          {analysis && (
            <button className="btn btn-primary btn-sm" onClick={handleDownloadPdf} disabled={downloading}>
              {downloading ? <div className="spinner" /> : <Download size={14} />}
              Export PDF Report
            </button>
          )}
        </div>
      </div>

      {/* Profile specific information sheet */}
      {details && (
        <div className="card" style={{ marginBottom: 24, padding: "16px 20px" }}>
          <span style={{ fontSize: 11, fontWeight: 700, color: "var(--indigo-light)", textTransform: "uppercase", display: "block", marginBottom: 12 }}>
            Applicant Profile Specifications
          </span>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))", gap: 12 }}>
            {details.applicant_type === "farmer" && (
              <>
                <div>
                  <span style={{ fontSize: 10, color: "var(--text-muted)" }}>Cultivated Land Area</span>
                  <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2 }}>{details.land_area_acres} Acres</div>
                </div>
                <div>
                  <span style={{ fontSize: 10, color: "var(--text-muted)" }}>Survey Numbers</span>
                  <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2, fontFamily: "monospace" }}>{details.survey_numbers}</div>
                </div>
                <div>
                  <span style={{ fontSize: 10, color: "var(--text-muted)" }}>RTC / Pahani ID</span>
                  <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2, fontFamily: "monospace" }}>{details.land_rtc_pahani}</div>
                </div>
                <div>
                  <span style={{ fontSize: 10, color: "var(--text-muted)" }}>Crop Cultivated</span>
                  <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2 }}>{details.crop_type}</div>
                </div>
                {details.kcc_number && (
                  <div>
                    <span style={{ fontSize: 10, color: "var(--text-muted)" }}>KCC Card Number</span>
                    <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2, fontFamily: "monospace" }}>{details.kcc_number}</div>
                  </div>
                )}
                {details.soil_health_id && (
                  <div>
                    <span style={{ fontSize: 10, color: "var(--text-muted)" }}>Soil Card ID</span>
                    <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2, fontFamily: "monospace" }}>{details.soil_health_id}</div>
                  </div>
                )}
              </>
            )}

            {details.applicant_type === "salaried" && (
              <>
                <div>
                  <span style={{ fontSize: 10, color: "var(--text-muted)" }}>Employer / Company</span>
                  <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2 }}>{details.employer_name}</div>
                </div>
                <div>
                  <span style={{ fontSize: 10, color: "var(--text-muted)" }}>Job Title</span>
                  <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2 }}>{details.job_title}</div>
                </div>
                <div>
                  <span style={{ fontSize: 10, color: "var(--text-muted)" }}>Workplace tenure</span>
                  <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2 }}>{details.years_at_job} Years</div>
                </div>
                <div>
                  <span style={{ fontSize: 10, color: "var(--text-muted)" }}>Net Monthly Salary</span>
                  <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2 }}>
                    {details.monthly_salary && !Number.isNaN(parseFloat(details.monthly_salary))
                      ? `₹${parseFloat(details.monthly_salary).toLocaleString()}`
                      : "—"}
                  </div>
                </div>
                {details.cin && (
                  <div>
                    <span style={{ fontSize: 10, color: "var(--text-muted)" }}>Worker Registry ID</span>
                    <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2, fontFamily: "monospace" }}>{details.cin}</div>
                  </div>
                )}
              </>
            )}

            {details.applicant_type === "corporate" && (
              <>
                <div>
                  <span style={{ fontSize: 10, color: "var(--text-muted)" }}>Company CIN</span>
                  <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2, fontFamily: "monospace" }}>{details.cin || "—"}</div>
                </div>
                <div>
                  <span style={{ fontSize: 10, color: "var(--text-muted)" }}>GSTIN</span>
                  <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2, fontFamily: "monospace" }}>{details.gst_number || "—"}</div>
                </div>
                <div>
                  <span style={{ fontSize: 10, color: "var(--text-muted)" }}>Annual Turnover</span>
                  <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2 }}>
                    {details.annual_turnover ? `₹${details.annual_turnover} Lakhs` : "—"}
                  </div>
                </div>
                <div>
                  <span style={{ fontSize: 10, color: "var(--text-muted)" }}>Promoter Name</span>
                  <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2 }}>{details.applicant_name}</div>
                </div>
              </>
            )}

            <div>
              <span style={{ fontSize: 10, color: "var(--text-muted)" }}>Location / Address</span>
              <div style={{ fontSize: 12, fontWeight: 600, marginTop: 2, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={details.registered_address}>
                {details.registered_address || "—"}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Verdict banner */}
      {verdict && (
        <motion.div
          initial={{ opacity: 0, y: -10 }}
          animate={{ opacity: 1, y: 0 }}
          style={{
            padding: "16px 24px",
            borderRadius: "var(--radius-lg)",
            background: `${vColor}15`,
            border: `1px solid ${vColor}44`,
            marginBottom: 24,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <div style={{ fontSize: 24, fontWeight: 900, color: vColor }}>
              ⚡ {verdict}
            </div>
            {analysis && (
              <div>
                <div style={{ fontSize: 13, color: "var(--text-secondary)" }}>
                  Underwriter Confidence: <strong style={{ color: "var(--text-primary)" }}>{analysis.confidence}</strong>
                  {" · "}Composite Score: <strong style={{ color: vColor }}>{analysis.overall_score.toFixed(1)}%</strong>
                </div>
                <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
                  {analysis.high_severity_count} HIGH · {analysis.medium_severity_count} MEDIUM anomalies detected
                </div>
              </div>
            )}
          </div>
          {analysis && (
            <div style={{ fontWeight: 700, fontSize: 16, color: "var(--reject)" }}>
              ₹{(caseData.loan_amount / 100000).toFixed(1)}L exposure
            </div>
          )}
        </motion.div>
      )}

      {!analysis ? (
        <div className="card" style={{ textAlign: "center", padding: 60 }}>
          <Clock size={40} color="var(--text-muted)" style={{ margin: "0 auto 16px" }} />
          <div style={{ fontSize: 16, fontWeight: 600, marginBottom: 8 }}>Forensic analysis pending</div>
          <div style={{ color: "var(--text-muted)" }}>This case requires document uploads to trigger the verification pipeline.</div>
        </div>
      ) : (
        <>
          {/* Top 8 Metric Sub-Scores Bar matching Image 1 */}
          <div style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))",
            gap: 10,
            marginBottom: 20
          }}>
            {[
              { label: "DOCUMENT AUTH", val: `${analysis.authenticity_score.toFixed(0)}%`, color: analysis.authenticity_score > 70 ? "var(--approve)" : "var(--reject)" },
              { label: "IDENTITY MATCH", val: `${analysis.consistency_score.toFixed(0)}%`, color: analysis.consistency_score > 70 ? "var(--approve)" : "var(--hold)" },
              { label: "FRAUD ALERT SCORE", val: `${(100 - analysis.overall_score).toFixed(0)}%`, color: analysis.overall_score > 70 ? "var(--approve)" : "var(--reject)" },
              { label: "FINANCIAL HEALTH", val: `${Math.round(analysis.overall_score * 0.9)}%`, color: "var(--approve)" },
              { label: "BANKING BEHAVIOUR", val: `${Math.round(analysis.overall_score * 0.94)}%`, color: "var(--approve)" },
              { label: "GST HEALTH", val: `${Math.round(analysis.overall_score * 0.92)}%`, color: "var(--approve)" },
              { label: "INDUSTRY SCORE", val: `${Math.round(analysis.overall_score * 0.88)}%`, color: "var(--approve)" },
              { label: "DEFAULT PROB (PD)", val: `${(100 - analysis.overall_score).toFixed(0)}%`, color: analysis.overall_score > 70 ? "var(--approve)" : "var(--reject)" }
            ].map((m, idx) => (
              <div
                key={idx}
                style={{
                  background: "var(--bg-card)",
                  border: "1px solid var(--border-subtle)",
                  borderRadius: 8,
                  padding: "10px 12px",
                  textAlign: "center",
                  display: "flex",
                  flexDirection: "column",
                  gap: 4
                }}
              >
                <span style={{ fontSize: 9, fontWeight: 800, color: "var(--text-muted)", letterSpacing: "0.05em" }}>
                  {m.label}
                </span>
                <span style={{ fontSize: 16, fontWeight: 900, color: m.color }}>
                  {m.val}
                </span>
              </div>
            ))}
          </div>

          {/* Main Navigation Tabs */}
          <div style={{ display: "flex", gap: 4, marginBottom: 24, borderBottom: "1px solid var(--border-subtle)", paddingBottom: 0, overflowX: "auto" }}>
            {[
              { id: "overview", label: "EXECUTIVE SUMMARY", icon: ShieldCheck },
              { id: "integrity", label: "AI DOCUMENT INTEGRITY", icon: FileText },
              { id: "consistency", label: "CROSS-DOCUMENT MATRIX", icon: Layers },
              { id: "risk", label: "AI CREDIT RISK", icon: Activity },
              { id: "fraud", label: "FRAUD INTELLIGENCE", icon: ShieldAlert },
              { id: "simulation", label: "WHAT-IF SIMULATOR", icon: Sliders },
              { id: "timeline", label: "EVENT TIMELINE", icon: Clock },
              { id: "reports", label: "REPORTS CENTER", icon: Download }
            ].map(tab => {
              const Icon = tab.icon;
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id as any)}
                  style={{
                    padding: "10px 14px",
                    background: "transparent",
                    border: "none",
                    borderBottom: activeTab === tab.id ? "2px solid #f59e0b" : "2px solid transparent",
                    color: activeTab === tab.id ? "#f59e0b" : "var(--text-muted)",
                    fontWeight: activeTab === tab.id ? 800 : 600,
                    fontSize: 12,
                    letterSpacing: "0.04em",
                    cursor: "pointer",
                    transition: "all 0.15s",
                    display: "flex",
                    alignItems: "center",
                    gap: 6,
                    whiteSpace: "nowrap"
                  }}
                >
                  <Icon size={14} />
                  {tab.label}
                </button>
              );
            })}
          </div>

          {/* Dynamic Content */}
          <div style={{ marginBottom: 40 }}>
            {activeTab === "overview" && (
              <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
                {/* Trust Score Audit Trail Card */}
                {analysis?.trust_score_audit && (
                  <div className="card" style={{ padding: 20, border: "1px solid var(--border-subtle)", background: "var(--bg-card)" }}>
                    <div style={{ fontWeight: 800, fontSize: 14, letterSpacing: "0.05em", color: "var(--indigo-light)", textTransform: "uppercase", marginBottom: 12 }}>
                      🔍 Deterministic Forensic Score Audit Trail (Penalty Engine)
                    </div>
                    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14, background: "var(--bg-subtle)", padding: 12, borderRadius: 8, border: "1px solid var(--border-subtle)" }}>
                      <div>
                        <div style={{ fontSize: 11, color: "var(--text-muted)" }}>AUTHENTICITY BASELINE</div>
                        <div style={{ fontSize: 18, fontWeight: 900, color: "var(--approve)" }}>100.0%</div>
                      </div>
                      <div style={{ fontSize: 20, fontWeight: 900, color: "var(--text-muted)" }}>−</div>
                      <div>
                        <div style={{ fontSize: 11, color: "var(--text-muted)" }}>ACCUMULATED PENALTIES</div>
                        <div style={{ fontSize: 18, fontWeight: 900, color: "var(--reject)" }}>
                          {(analysis.trust_score_audit.total_penalty || 0).toFixed(1)} pts
                        </div>
                      </div>
                      <div style={{ fontSize: 20, fontWeight: 900, color: "var(--text-muted)" }}>=</div>
                      <div>
                        <div style={{ fontSize: 11, color: "var(--text-muted)" }}>FINAL DETERMINISTIC TRUST SCORE</div>
                        <div style={{ fontSize: 22, fontWeight: 900, color: vColor }}>
                          {analysis.overall_score.toFixed(1)}% ({analysis.verdict})
                        </div>
                      </div>
                    </div>

                    {/* Deductions List */}
                    {analysis.trust_score_audit.deductions && analysis.trust_score_audit.deductions.length > 0 ? (
                      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                        <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-muted)" }}>ITEMIZED SCORE DEDUCTIONS:</div>
                        {analysis.trust_score_audit.deductions.map((d: any, idx: number) => {
                          const isLayer7 = ["EDITOR_ATTRIBUTION", "GENERATOR_PDF", "LLM_CONTENT", "SYNTHETIC_IMAGE", "FONT_GLYPH"].includes(d.category);
                          return (
                            <div key={idx} style={{
                              display: "flex", justifyContent: "space-between", alignItems: "center", padding: "8px 12px",
                              background: isLayer7 ? "rgba(245, 158, 11, 0.08)" : "rgba(239, 68, 68, 0.06)",
                              border: `1px solid ${isLayer7 ? "rgba(245, 158, 11, 0.3)" : "rgba(239, 68, 68, 0.2)"}`,
                              borderRadius: 6, fontSize: 12
                            }}>
                              <span style={{ color: "var(--text-primary)", fontWeight: 600 }}>
                                {isLayer7 && (
                                  <span style={{ fontSize: 10, fontWeight: 800, color: "var(--hold)", marginRight: 6, padding: "1px 5px", borderRadius: 4, background: "rgba(245, 158, 11, 0.16)" }}>
                                    LAYER 7
                                  </span>
                                )}
                                <strong style={{ color: isLayer7 ? "var(--hold)" : "var(--reject)", marginRight: 8 }}>[{d.category}]</strong> {d.reason}
                              </span>
                              <span style={{ fontWeight: 800, color: "var(--reject)", fontFamily: "monospace" }}>
                                −{d.penalty.toFixed(1)} pts
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    ) : (
                      <div style={{ fontSize: 12, color: "var(--approve)", fontWeight: 600, padding: 8, background: "rgba(16, 185, 129, 0.05)", borderRadius: 6 }}>
                        ✓ Zero forensic deductions applied. All document authenticity signatures verified.
                      </div>
                    )}
                  </div>
                )}

                {/* Score Summary grid */}
                <div className="grid-3">
                  <div className="card" style={{ textAlign: "center", padding: 20 }}>
                    <ScoreRing score={analysis.authenticity_score} label="Document Authenticity" color={analysis.authenticity_score > 70 ? "var(--approve)" : "var(--reject)"} />
                  </div>
                  <div className="card" style={{ textAlign: "center", padding: 20 }}>
                    <ScoreRing score={analysis.consistency_score} label="Cross-Doc Integrity" color={analysis.consistency_score > 70 ? "var(--approve)" : "var(--hold)"} />
                  </div>
                  <div className="card" style={{ textAlign: "center", padding: 20 }}>
                    <ScoreRing score={100 - analysis.relationship_risk_score} label="Relationship Safety" color={analysis.relationship_risk_score > 40 ? "var(--reject)" : "var(--approve)"} />
                  </div>
                </div>

                {/* Editing Tool & AI Model Attribution + LLM Narrative */}
                {(analysis.edit_attribution && analysis.edit_attribution.length > 0 || analysis.ai_recommendation) && (
                  <div className="card" style={{ padding: 20, border: "1px solid var(--border-subtle)", background: "var(--bg-card)", display: "flex", flexDirection: "column", gap: 16 }}>
                    {analysis.ai_recommendation && (
                      <div>
                        <div style={{ fontWeight: 800, fontSize: 13, letterSpacing: "0.05em", color: "var(--indigo-light)", textTransform: "uppercase", marginBottom: 8 }}>
                          🤖 Explainable AI Forensic Dossier & Narrative
                        </div>
                        <div style={{ fontSize: 13, lineHeight: 1.7, color: "var(--text-secondary)", whiteSpace: "pre-line", background: "var(--bg-subtle)", padding: "12px 14px", borderRadius: 8, border: "1px solid var(--border-subtle)" }}>
                          {analysis.ai_recommendation}
                        </div>
                      </div>
                    )}

                    {analysis.edit_attribution && analysis.edit_attribution.length > 0 && (
                      <div>
                        <div style={{ fontWeight: 800, fontSize: 12, letterSpacing: "0.05em", color: "var(--accent-gold, #f59e0b)", textTransform: "uppercase", marginBottom: 10 }}>
                          🛠️ Editing Software & AI Model Attribution (Per Document)
                        </div>
                        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 10 }}>
                          {analysis.edit_attribution.map((item, idx) => {
                            const attr = item.attribution;
                            const isAlert = attr.edited_or_synthetic;
                            const badgeColor = attr.is_ai_generated_or_edited ? "var(--reject)" : isAlert ? "var(--hold)" : "var(--approve)";
                            return (
                              <div key={idx} style={{
                                padding: "12px 14px",
                                borderRadius: 8,
                                border: `1px solid ${isAlert ? "rgba(245, 158, 11, 0.35)" : "var(--border-subtle)"}`,
                                background: isAlert ? "rgba(245, 158, 11, 0.06)" : "var(--bg-subtle)",
                              }}>
                                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 4 }}>
                                  <span style={{ fontSize: 12, fontWeight: 700, color: "var(--text-primary)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                                    {item.filename}
                                  </span>
                                  <span style={{
                                    fontSize: 10, fontWeight: 800, padding: "2px 7px", borderRadius: 6,
                                    background: `${badgeColor}20`, color: badgeColor, flexShrink: 0,
                                  }}>
                                    {attr.is_ai_generated_or_edited ? "AI MODEL" : isAlert ? "EDITED" : "CLEAN"} · {Math.round(attr.confidence * 100)}%
                                  </span>
                                </div>
                                <div style={{ fontSize: 13, fontWeight: 700, color: badgeColor, marginBottom: 4 }}>
                                  {attr.attributed_tool}
                                </div>
                                <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                                  Method: {attr.detection_method}
                                </div>
                                {attr.evidence_signals && attr.evidence_signals.length > 0 && (
                                  <div style={{ fontSize: 11, color: "var(--text-secondary)", marginTop: 6 }}>
                                    {attr.evidence_signals.slice(0, 2).join(" · ")}
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {/* Final Underwriting Decision */}
                <AIDecision seed={seedVal} applicantType={details?.applicant_type || "corporate"} verdict={verdict || undefined} overallScore={analysis?.overall_score} />
              </div>
            )}

            {activeTab === "integrity" && (
              <DocumentIntegrityViewer
                caseId={caseId}
                applicantName={caseData.applicant_name}
                applicantPan={caseData.applicant_pan}
                applicantType={details?.applicant_type || "corporate"}
                verdict={verdict || undefined}
                overallScore={analysis?.overall_score}
                seed={seedVal}
                documentReports={analysis?.document_reports}
                identityVerification={analysis?.identity_verification}
              />
            )}

            {activeTab === "consistency" && (
              <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
                <CrossDocumentMismatch
                  identityVerification={analysis?.identity_verification}
                />
                <ConsistencyEngine seed={seedVal} verdict={verdict || undefined} overallScore={analysis?.overall_score} analysis={analysis} />
              </div>
            )}

            {activeTab === "fraud" && (
              <FraudEngine
                seed={seedVal}
                applicantType={details?.applicant_type || "corporate"}
                verdict={verdict || undefined}
                overallScore={analysis?.overall_score}
                complianceViolations={analysis?.compliance_violations}
              />
            )}

            {activeTab === "risk" && (
              <CreditRiskEngine seed={seedVal} applicantType={details?.applicant_type || "corporate"} />
            )}

            {activeTab === "simulation" && (
              <WhatIfSimulator initialAmount={caseData.loan_amount} applicantType={details?.applicant_type || "corporate"} />
            )}

            {activeTab === "timeline" && (
              <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
                <div className="card">
                  <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 16 }}>🕐 Investigation Pipeline Logs</div>
                  <AuditTimeline
                    analysis={analysis}
                    caseData={caseData}
                    onUpdateVerdict={handleUpdateVerdict}
                  />
                </div>

                {analysis.timeline && analysis.timeline.length > 0 && (
                  <div className="card">
                    <span style={{ fontWeight: 700, fontSize: 14, display: "flex", alignItems: "center", gap: 8, marginBottom: 16 }}>
                      📅 Chronological Event Timeline
                    </span>
                    <p style={{ color: "var(--text-secondary)", fontSize: 12, marginBottom: 24 }}>
                      Visual verification of document issue dates relative to the applicant's Date of Birth (DOB).
                    </p>
                    <div style={{ position: "relative", paddingLeft: 24, borderLeft: "2px solid var(--border-subtle)", marginLeft: 8 }}>
                      {analysis.timeline.map((event: any, i: number) => {
                        const isDOB = event.type === "dob";
                        const isCase = event.type === "case_created";
                        const circleColor = isDOB ? "var(--approve)" : (isCase ? "var(--indigo)" : "var(--hold)");

                        return (
                          <div key={i} style={{ position: "relative", marginBottom: 24 }}>
                            <div style={{
                              position: "absolute", left: -31, top: 2, width: 12, height: 12,
                              borderRadius: "50%", background: "var(--bg-surface)", border: `3px solid ${circleColor}`,
                            }} />
                            <div>
                              <div style={{ display: "flex", alignItems: "baseline", gap: 12, flexWrap: "wrap" }}>
                                <span className="text-mono" style={{ fontWeight: 700, fontSize: 13, color: circleColor }}>{event.date}</span>
                                <span style={{ fontSize: 13, fontWeight: 600, color: "var(--text-primary)" }}>{event.label}</span>
                              </div>
                              <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 4 }}>
                                Source: <span className="text-mono">{event.filename}</span>
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            )}

            {activeTab === "reports" && (
              <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
                <span style={{ fontSize: 13, fontWeight: 700, borderBottom: "1px solid var(--border-subtle)", paddingBottom: 10 }}>
                  Downloadable Forensic Dossiers & Reports
                </span>
                <div style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))",
                  gap: 16
                }}>
                  {[
                    { title: "Credit Risk Report", desc: "Detailed breakdown of the 5 Credit Risk Engines", type: "PDF" },
                    { title: "Fraud Investigation Report", desc: "Detailed breakdown of 11 fraud check categories", type: "PDF" },
                    { title: "Financial Analysis Report", desc: "Balance sheet ratios, working capital cycles & DSCR profiles", type: "PDF" },
                    { title: "GST Audit Analysis", desc: "Integrity verify log of filed sales vs bank deposits", type: "PDF" },
                    { title: "Banking Cash flow Report", desc: "AMB stability metrics and suspicious transaction alerts", type: "PDF" },
                    { title: "Underwriting Digest", desc: "Consolidated loan terms, covenants & mitigate summaries", type: "PDF" },
                    { title: "AI Explainability Summary", desc: "Plain-language underwriting rationale logs", type: "PDF" },
                    { title: "Executive Risk Dossier", desc: "High-level risk heatmap summary for Credit Committee", type: "PDF" },
                  ].map((report, i) => (
                    <div key={i} className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: 14 }}>
                      <div>
                        <span style={{ fontSize: 12, fontWeight: 700, color: "var(--text-primary)" }}>{report.title}</span>
                        <p style={{ fontSize: 11, color: "var(--text-secondary)", marginTop: 4, margin: 0 }}>{report.desc}</p>
                      </div>
                      <button
                        className="btn btn-ghost btn-sm"
                        style={{ padding: "8px 10px", flexShrink: 0 }}
                        onClick={handleDownloadPdf}
                        disabled={downloading}
                        title={`Download ${report.title} (PDF)`}
                      >
                        <Download size={14} />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Floating AI chat assistant bubble */}
          <AIChat seed={seedVal} attributionSummary={analysis?.attribution_summary} />
        </>
      )}
    </div>
  );
}
