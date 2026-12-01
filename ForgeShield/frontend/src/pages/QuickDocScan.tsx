import { useState, useCallback } from "react";
import {
  Upload,
  FileText,
  Image as ImageIcon,
  ScanSearch,
  Trash2,
  Loader2,
  CheckCircle,
  AlertTriangle,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { forensicsApi, type QuickScanDocumentResult, type QuickScanResponse } from "../api/client";
import ForensicOverlay from "../components/ForensicOverlay";
import EditorAttributionPanel from "../components/EditorAttributionPanel";
import DigitalContentOriginReport from "../components/DigitalContentOriginReport";
import DigitalImageForensicsPanel from "../components/DigitalImageForensicsPanel";

interface SelectedFile {
  id: string;
  file: File;
  docType: string;
}

const DOC_TYPE_OPTIONS = [
  { value: "unknown", label: "Auto-detect Type" },
  { value: "salary_slip", label: "Salary Slip" },
  { value: "bank_statement", label: "Bank Statement" },
  { value: "pan_card", label: "PAN Card" },
  { value: "aadhaar_card", label: "Aadhaar Card" },
  { value: "itr", label: "ITR / Form 16" },
  { value: "land_record", label: "Land Record / Deed" },
  { value: "business_plan", label: "Business Plan / Letter" },
];

export default function QuickDocScan() {
  const [selectedFiles, setSelectedFiles] = useState<SelectedFile[]>([]);
  const [dragOver, setDragOver] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState<string>("");
  const [result, setResult] = useState<QuickScanResponse | null>(null);
  const [activeDocIdx, setActiveDocIdx] = useState(0);

  const addFiles = useCallback((incoming: FileList | null) => {
    if (!incoming) return;
    const valid: SelectedFile[] = [];
    Array.from(incoming).forEach((file) => {
      const ext = file.name.split(".").pop()?.toLowerCase() || "";
      if (["pdf", "jpg", "jpeg", "png", "tiff", "bmp"].includes(ext)) {
        valid.push({
          id: `${file.name}-${file.size}-${Math.random().toString(36).slice(2, 7)}`,
          file,
          docType: "unknown",
        });
      }
    });
    if (valid.length === 0) {
      setError("Please upload valid PDF or image files (.pdf, .jpg, .png, .tiff, .bmp).");
      return;
    }
    setError("");
    setSelectedFiles((prev) => [...prev, ...valid]);
  }, []);

  const handleScan = async () => {
    if (selectedFiles.length === 0) return;
    setScanning(true);
    setError("");
    try {
      const data = await forensicsApi.scanDocument(
        selectedFiles.map((s) => s.file),
        selectedFiles.map((s) => s.docType)
      );
      setResult(data);
      setActiveDocIdx(0);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } }; message?: string })?.response?.data?.detail ||
        (err as { message?: string })?.message ||
        "Document scan failed.";
      setError(msg);
    } finally {
      setScanning(false);
    }
  };

  const activeDoc: QuickScanDocumentResult | undefined = result?.documents?.[activeDocIdx];

  const statusColor = (status: QuickScanDocumentResult["status"]) => {
    if (status === "AUTHENTIC") return "var(--approve)";
    if (status === "SUSPICIOUS") return "var(--hold)";
    return "var(--reject)";
  };

  return (
    <div>
      <div style={{ marginBottom: 24 }}>
        <h1 className="page-title">
          Quick <span className="gradient-text">Document Forensics</span>
        </h1>
        <p style={{ color: "var(--text-secondary)", marginTop: 6 }}>
          Inspect any standalone PDF or image for font/glyph edits, ELA heatmaps, pixel splicing, metadata history, and AI-origin provenance — no loan form or KYC pack required.
        </p>
      </div>

      {/* Upload Card */}
      <div className="card" style={{ marginBottom: 22 }}>
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            addFiles(e.dataTransfer.files);
          }}
          style={{
            border: `2px dashed ${dragOver ? "var(--indigo)" : "var(--border-subtle)"}`,
            background: dragOver ? "rgba(99,102,241,0.06)" : "var(--bg-subtle)",
            borderRadius: 12,
            padding: "28px 20px",
            textAlign: "center",
            transition: "all 0.2s ease",
          }}
        >
          <Upload size={28} color="var(--indigo-light)" style={{ margin: "0 auto 10px" }} />
          <div style={{ fontSize: 14, fontWeight: 700, color: "var(--text-primary)" }}>
            Drop any PDF or Image here to run instant forensic inspection
          </div>
          <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4, marginBottom: 14 }}>
            Supports PDF, JPG, PNG, TIFF, BMP · Runs ELA heatmaps, font-glyph scanner, XMP & C2PA checks offline
          </div>

          <label
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 8,
              padding: "9px 18px",
              borderRadius: 8,
              background: "linear-gradient(135deg, var(--indigo), var(--cyan-dark))",
              color: "white",
              fontSize: 13,
              fontWeight: 700,
              cursor: "pointer",
            }}
          >
            <ScanSearch size={15} /> Browse Files
            <input
              type="file"
              multiple
              accept=".pdf,.jpg,.jpeg,.png,.tiff,.bmp"
              style={{ display: "none" }}
              onChange={(e) => addFiles(e.target.files)}
            />
          </label>
        </div>

        {/* Selected Files Queue */}
        {selectedFiles.length > 0 && (
          <div style={{ marginTop: 16, display: "flex", flexDirection: "column", gap: 8 }}>
            {selectedFiles.map((item) => {
              const isPdf = item.file.name.toLowerCase().endsWith(".pdf");
              return (
                <div
                  key={item.id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 12,
                    padding: "10px 14px",
                    borderRadius: 8,
                    background: "var(--bg-subtle)",
                    border: "1px solid var(--border-subtle)",
                    flexWrap: "wrap",
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 200 }}>
                    {isPdf ? <FileText size={16} color="var(--indigo-light)" /> : <ImageIcon size={16} color="var(--cyan)" />}
                    <div>
                      <div style={{ fontSize: 13, fontWeight: 700, color: "var(--text-primary)" }}>{item.file.name}</div>
                      <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                        {(item.file.size / 1024).toFixed(1)} KB
                      </div>
                    </div>
                  </div>

                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <select
                      value={item.docType}
                      onChange={(e) =>
                        setSelectedFiles((prev) =>
                          prev.map((f) => (f.id === item.id ? { ...f, docType: e.target.value } : f))
                        )
                      }
                      style={{
                        padding: "6px 10px",
                        borderRadius: 6,
                        border: "1px solid var(--border-subtle)",
                        background: "var(--bg-card)",
                        color: "var(--text-primary)",
                        fontSize: 12,
                      }}
                    >
                      {DOC_TYPE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>

                    <button
                      type="button"
                      onClick={() => setSelectedFiles((prev) => prev.filter((f) => f.id !== item.id))}
                      style={{
                        background: "transparent",
                        border: "1px solid var(--border-subtle)",
                        borderRadius: 6,
                        padding: 6,
                        color: "var(--reject)",
                        cursor: "pointer",
                      }}
                      title="Remove file"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              );
            })}

            <div style={{ display: "flex", justifyContent: "flex-end", gap: 10, marginTop: 8 }}>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => {
                  setSelectedFiles([]);
                  setResult(null);
                }}
              >
                Clear All
              </button>
              <button
                type="button"
                disabled={scanning}
                onClick={handleScan}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 8,
                  padding: "10px 20px",
                  borderRadius: 8,
                  border: "none",
                  background: "linear-gradient(135deg, var(--indigo), var(--cyan-dark))",
                  color: "white",
                  fontSize: 13,
                  fontWeight: 700,
                  cursor: scanning ? "wait" : "pointer",
                }}
              >
                {scanning ? <Loader2 size={15} className="spin" /> : <Sparkles size={15} />}
                {scanning ? "Scanning Document Forensics…" : `Run Document Forensics (${selectedFiles.length})`}
              </button>
            </div>
          </div>
        )}

        {error && (
          <div style={{ marginTop: 12, padding: 12, borderRadius: 8, background: "rgba(239,68,68,0.1)", border: "1px solid rgba(239,68,68,0.3)", color: "var(--reject)", fontSize: 12.5 }}>
            {error}
          </div>
        )}
      </div>

      {/* Results Area */}
      {result && activeDoc && (
        <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
          {/* Document Selector Pills if multiple files */}
          {result.documents.length > 1 && (
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {result.documents.map((doc, idx) => (
                <button
                  key={`${doc.filename}-${idx}`}
                  type="button"
                  onClick={() => setActiveDocIdx(idx)}
                  style={{
                    padding: "7px 14px",
                    borderRadius: 8,
                    border: `1px solid ${activeDocIdx === idx ? "var(--indigo)" : "var(--border-subtle)"}`,
                    background: activeDocIdx === idx ? "rgba(99,102,241,0.14)" : "var(--bg-card)",
                    color: "var(--text-primary)",
                    fontSize: 12,
                    fontWeight: 700,
                    cursor: "pointer",
                  }}
                >
                  {doc.filename} · {doc.authenticity_score.toFixed(0)}%
                </button>
              ))}
            </div>
          )}

          {/* Top Integrity Banner */}
          <div
            className="card"
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: 16,
              borderLeft: `4px solid ${statusColor(activeDoc.status)}`,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              {activeDoc.status === "AUTHENTIC" ? (
                <CheckCircle size={26} color="var(--approve)" />
              ) : activeDoc.status === "SUSPICIOUS" ? (
                <AlertTriangle size={26} color="var(--hold)" />
              ) : (
                <ShieldAlert size={26} color="var(--reject)" />
              )}
              <div>
                <div style={{ fontSize: 16, fontWeight: 800, color: "var(--text-primary)" }}>
                  {activeDoc.filename}
                </div>
                <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 2 }}>
                  Scan ID: <span className="text-mono">{result.scan_id}</span> · Mode: Standalone Document Integrity (no loan rules applied)
                </div>
              </div>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
              <div style={{ textAlign: "right" }}>
                <div style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 700 }}>DOCUMENT SCORE</div>
                <div style={{ fontSize: 26, fontWeight: 900, color: statusColor(activeDoc.status) }}>
                  {activeDoc.authenticity_score.toFixed(1)}%
                </div>
              </div>
              <span
                style={{
                  padding: "6px 14px",
                  borderRadius: 999,
                  fontSize: 12,
                  fontWeight: 800,
                  background: `${statusColor(activeDoc.status)}20`,
                  color: statusColor(activeDoc.status),
                  border: `1px solid ${statusColor(activeDoc.status)}50`,
                }}
              >
                {activeDoc.status}
              </span>
            </div>
          </div>

          {/* Telemetry Quick Metrics */}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 12 }}>
            <div className="card" style={{ padding: 14 }}>
              <div style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 700 }}>ELA HEATMAP SCORE</div>
              <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4 }}>
                {activeDoc.ela_result ? `${activeDoc.ela_result.tamper_score.toFixed(1)}%` : "N/A"}
              </div>
              <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                Mean pixel diff: {activeDoc.ela_result ? activeDoc.ela_result.mean_diff.toFixed(2) : "—"}
              </div>
            </div>

            <div className="card" style={{ padding: 14 }}>
              <div style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 700 }}>FONT / GLYPH ANOMALIES</div>
              <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4, color: (activeDoc.attribution?.font_glyph_anomalies?.length || 0) > 0 ? "var(--reject)" : "var(--approve)" }}>
                {activeDoc.attribution?.font_glyph_anomalies?.length || 0}
              </div>
              <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                Mid-line font/size jumps & hidden text
              </div>
            </div>

            <div className="card" style={{ padding: 14 }}>
              <div style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 700 }}>PDF STRUCTURE / %%EOF</div>
              <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4 }}>
                {activeDoc.pdf_forensics ? `${activeDoc.pdf_forensics.authenticity_score.toFixed(0)}%` : "Image"}
              </div>
              <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                {activeDoc.pdf_forensics?.metadata?.fonts?.length
                  ? `${activeDoc.pdf_forensics.metadata.fonts.length} font family(s)`
                  : activeDoc.is_digital_pdf
                  ? "Digital vector PDF"
                  : "Raster / Image"}
              </div>
            </div>

            <div className="card" style={{ padding: 14 }}>
              <div style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 700 }}>ANOMALIES FLAGGED</div>
              <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4, color: activeDoc.findings.length > 0 ? "var(--hold)" : "var(--approve)" }}>
                {activeDoc.findings.length}
              </div>
              <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                {activeDoc.findings.length === 0 ? "Clean forensic baseline" : "Review itemized evidence below"}
              </div>
            </div>
          </div>

          {/* Heatmaps, Bounding Boxes & Font/Glyph Overlay */}
          <div className="card">
            <div style={{ fontSize: 14, fontWeight: 800, color: "var(--text-primary)", marginBottom: 12 }}>
              Visual Heatmaps, Bounding Boxes & Font/Glyph Overlay
            </div>
            <ForensicOverlay
              docReport={{
                filename: activeDoc.filename,
                type: activeDoc.type,
                authenticity_score: activeDoc.authenticity_score,
                ela_result: activeDoc.ela_result,
                pdf_forensics: activeDoc.pdf_forensics,
                tamper_result: activeDoc.tamper_result,
                attribution: activeDoc.attribution,
                extracted_fields: activeDoc.extracted_fields,
              }}
              fontGlyphAnomalies={activeDoc.attribution?.font_glyph_anomalies}
            />
          </div>

          {/* Itemized Forensic Findings */}
          {activeDoc.findings.length > 0 && (
            <div className="card">
              <div style={{ fontSize: 14, fontWeight: 800, color: "var(--text-primary)", marginBottom: 12 }}>
                Detected Anomalies ({activeDoc.findings.length})
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {activeDoc.findings.map((f, idx) => (
                  <div
                    key={idx}
                    style={{
                      padding: "10px 14px",
                      borderRadius: 8,
                      borderLeft: `4px solid ${f.severity === "HIGH" ? "var(--reject)" : "var(--hold)"}`,
                      background: "var(--bg-subtle)",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5, fontWeight: 800 }}>
                      <span style={{ color: f.severity === "HIGH" ? "var(--reject)" : "var(--hold)" }}>
                        [{f.severity}] {f.type.replace(/_/g, " ")}
                      </span>
                      {f.source && <span style={{ color: "var(--text-muted)" }}>{f.source}</span>}
                    </div>
                    <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 4 }}>{f.detail}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Layer 7 & Advisory Digital Content Origin Report */}
          <EditorAttributionPanel attribution={activeDoc.attribution} filename={activeDoc.filename} />
          <DigitalContentOriginReport report={activeDoc.digital_origin_report ?? undefined} filename={activeDoc.filename} />
          <DigitalImageForensicsPanel imageForensics={activeDoc.image_forensics} filename={activeDoc.filename} />
        </div>
      )}
    </div>
  );
}
