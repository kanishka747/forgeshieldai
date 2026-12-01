/**
 * ForgeShield AI — API Client (Production v2)
 * All axios calls to the FastAPI backend.
 */

import axios from "axios";

const BASE_URL = "http://localhost:8000/api";

export const api = axios.create({
  baseURL: BASE_URL,
  timeout: 180_000, // 3 minutes for Ollama/heavy processing
});

// ── Types ──────────────────────────────────────────────────────────────

export interface Case {
  case_id: string;
  applicant_name: string;
  applicant_pan?: string;
  loan_type: string;
  loan_amount: number;
  branch: string;
  status: "PENDING" | "ANALYZING" | "ANALYZED" | "REVIEWED" | "ERROR";
  verdict: "APPROVE" | "HOLD" | "REJECT" | null;
  verdict_notes?: string;
  reviewed_by?: string;
  created_at: string;
  updated_at: string;
  documents: string[];
  analysis: AnalysisResult | null;
}

export interface Finding {
  type: string;
  severity: "HIGH" | "MEDIUM" | "LOW" | "INFO";
  detail: string;
  document?: string;
  confidence?: number;
  region_count?: number;
}

export interface RegionAnnotation {
  x: number;
  y: number;
  w: number;
  h: number;
  confidence: number;
  method: string;
  label: string;
  x_rel: number;
  y_rel: number;
  w_rel: number;
  h_rel: number;
}

export interface ManipulationRegion {
  document: string;
  label: string;
  method: string;
  confidence: number;
  coordinates: { x: number; y: number; w: number; h: number };
}

export interface TamperResult {
  tampered: boolean;
  tamper_score: number;
  tamper_penalty: number;
  findings: Finding[];
  tamper_visualization?: string | null;
  region_annotations: RegionAnnotation[];
  detector_results?: Record<string, any>;
  noise_inconsistency: number;
  clone_detected: boolean;
  text_alignment_clean: boolean;
}

export interface EditSourceAttribution {
  edited_or_synthetic: boolean;
  attributed_tool: string;
  tool_category: string;
  is_ai_generated_or_edited: boolean;
  confidence: number;
  detection_method: string;
  evidence_signals: string[];
  summary: string;
}

export interface Layer7Tool {
  tool: string;
  version?: string | null;
  category: string;
  confidence: number;
  evidence: string[];
}

export interface FontGlyphAnomaly {
  type: string;
  page: number;
  text: string;
  detail: string;
  confidence: number;
  method: string;
  label: string;
  x: number;
  y: number;
  w: number;
  h: number;
  x_rel: number;
  y_rel: number;
  w_rel: number;
  h_rel: number;
}

export interface Layer7Attribution {
  likely_tools: Layer7Tool[];
  llm_content_probability: number;
  synthetic_image_probability: number;
  context_flag: string;
  penalties?: {
    editor_attribution_penalty: number;
    generator_pdf_penalty: number;
    llm_content_penalty: number;
    synthetic_image_penalty: number;
    font_glyph_penalty: number;
  };
  font_glyph_anomalies?: FontGlyphAnomaly[];
  llm_stylometry?: {
    skipped: boolean;
    word_count: number;
    llm_content_probability: number;
    signals: string[];
    reason?: string;
  };
  synthetic_image_details?: {
    synthetic_image_probability: number;
    generator_detected?: string | null;
    signals: string[];
  };
}

export interface AttributionSummary {
  likely_tools: Layer7Tool[];
  max_llm_content_probability: number;
  max_synthetic_image_probability: number;
  context_flags: string[];
  total_font_glyph_anomalies: number;
  documents?: Array<{
    filename: string;
    doc_type: string;
    attribution: Layer7Attribution;
  }>;
}

export interface DigitalContentOriginReportData {
  file_name: string;
  advisory_only: boolean;
  modification_analysis: {
    status: string;
    suspected_tool: string;
    metadata_creator?: string | null;
    metadata_producer?: string | null;
    creation_timestamp?: string | null;
    modification_timestamp?: string | null;
    attribution_confidence: string;
    structural_change_evidence: string[];
    pixel_manipulation_evidence: string[];
    evidence: string[];
    limitations: string[];
  };
  ai_origin_analysis: {
    status: string;
    assessment: string;
    provider?: string | null;
    model?: string | null;
    provenance_verified: boolean;
    confidence: string;
    detection_tier: string;
    synthid_status: string;
    evidence: string[];
    limitations: string[];
  };
  text_analysis: {
    status: string;
    text_ai_assessment: string;
    confidence?: number | null;
    detector_name: string;
    text_length: number;
    evidence: string[];
    limitations: string[];
  };
  provenance: {
    c2pa_present: boolean;
    validation_status: string;
    trust_status: string;
    signer_or_issuer?: string | null;
    recorded_actions: Array<Record<string, unknown>>;
    ai_generation_action: boolean;
    model_information_if_present?: string | null;
    generated_timestamp_if_present?: string | null;
    ingredients: string[];
    evidence: string[];
    limitations: string[];
  };
  external_verification: {
    enabled: boolean;
    checked: boolean;
    provider: string;
    status: string;
    c2pa_outcome?: string | null;
    validation_state?: string | null;
    issuer?: string | null;
    model?: string | null;
    generated_timestamp?: string | null;
    synthid_outcome?: string | null;
    note: string;
    error?: string | null;
  };
  limitations: string[];
}

export interface ImageForensicsReport {
  file_name: string;
  simulated_demo: boolean;
  demo_banner?: string | null;
  editing_analysis: {
    editing_status: string;
    editing_detected: string;
    editing_application: string;
    suspected_encoder?: string;
    editing_date: string;
    editing_date_source: string;
    creation_date: string;
    creation_date_source: string;
    evidence: string[];
    limitations: string[];
    modification_evidence?: {
      ela_tamper_score?: number | null;
      opencv_tamper_detected?: boolean | null;
      double_jpeg_status?: string;
      possible_double_compression?: boolean;
      cfa_status?: string;
      resampling_detected?: boolean;
      cropping_indicator?: boolean;
      screenshot_likely?: boolean;
    };
    jpeg_encoder_fingerprint?: {
      is_jpeg?: boolean;
      status?: string;
      chroma_subsampling?: string;
      progressive?: boolean | null;
      dqt_table_count?: number;
      estimated_ijg_quality?: number | null;
      possible_encoder_families?: Array<{
        family: string;
        confidence: string;
        basis?: string;
      }>;
    };
    double_jpeg_analysis?: {
      applicable?: boolean;
      status?: string;
      possible_double_compression?: boolean;
      confidence?: string;
      supporting_evidence?: string[];
    };
    cfa_processing_analysis?: {
      supporting_only?: boolean;
      cfa_status?: string;
      cfa_checkerboard_ratio?: number;
      resampling_detected?: boolean;
      cropping_indicator?: boolean;
      screenshot_likely?: boolean;
      indicators?: string[];
    };
  };
  ai_analysis: {
    ai_generated: string;
    ai_status: string;
    confidence?: string;
    classifier_probability?: number | null;
    onnx_classifier?: {
      available?: boolean;
      status?: string;
      model_name?: string;
      ai_probability?: number | null;
      confidence?: string;
    };
    detection_method: string;
    evidence: string[];
    limitations: string[];
  };
  provenance?: {
    c2pa_present: boolean;
    c2pa_validation_status: string;
    c2pa_trust_status: string;
    c2pa_ai_asserted: boolean;
    synthid?: {
      status: string;
      detail: string;
      independent_from_onnx?: boolean;
    };
    synthid_status: string;
    external_verification_status: string;
    onnx_model_status: string;
  };
  final_report?: {
    verified_provenance: Record<string, unknown>;
    ai_classifier_assessment: Record<string, unknown>;
    editing_evidence: Record<string, unknown>;
    suspected_encoder: string;
    suspected_editing_application: string;
    available_timestamps: Record<string, string>;
    unknown_or_inconclusive_findings: string[];
  };
  service_status: {
    local_detection: string;
    external_verification: string;
    demo_mode: string;
    onnx_classifier?: string;
    c2pa_verification?: string;
    synthid_verification?: string;
  };
}

export interface DocumentReport {
  filename: string;
  type: string;
  authenticity_score: number;
  ela_result?: {
    tamper_score: number;
    mean_diff: number;
    heatmap_b64: string;
    suspicious_regions: string[];
  };
  pdf_forensics?: {
    authenticity_score: number;
    flags: string[];
    findings: Finding[];
    metadata: Record<string, any>;
  };
  tamper_result?: TamperResult;
  edit_source_attribution?: EditSourceAttribution;
  attribution?: Layer7Attribution;
  digital_origin_report?: DigitalContentOriginReportData | null;
  image_forensics?: ImageForensicsReport | null;
  extracted_fields: Record<string, any>;
}

export interface TrustScoreAudit {
  base_score: number;
  deductions: Array<{ category: string; reason: string; penalty: number }>;
  total_penalty: number;
  final_score: number;
  verdict: string;
  verdict_reason: string;
}

export interface MatrixEntry {
  field: string;
  sourceA: string;
  valueA: string;
  sourceB: string;
  valueB: string;
  match: boolean;
  similarity?: number;
}

export interface IdentityVerificationResult {
  critical_identity_mismatch: boolean;
  identity_penalty: number;
  matched_fields: MatrixEntry[];
  mismatched_fields: MatrixEntry[];
  field_comparison_matrix: MatrixEntry[];
  findings: Finding[];
  identity_summary: string;
  sources_compared: string[];
}

export interface CaseStats {
  total_cases: number;
  approved: number;
  held: number;
  rejected: number;
  pending: number;
  total_loan_at_risk: number;
  fraud_detection_rate: number;
}

export interface GSTVerificationResult {
  gstin: string;
  valid_format: boolean;
  status: string;
  legal_name: string | null;
  trade_name: string | null;
  state: string | null;
  registration_date: string | null;
  taxpayer_type: string | null;
  annual_turnover: number | null;
  findings: Finding[];
  flags: string[];
  gst_risk_score: number;
}

export interface FraudRing {
  ring_id: string;
  ring_type: string;
  ring_type_label: string;
  shared_entity: string;
  description: string;
  severity: "HIGH" | "MEDIUM";
  case_count: number;
  cases: { case_id: string; applicant_name: string; loan_amount: number; loan_type: string; verdict: string }[];
  total_loan_exposure: number;
  detected_at: string;
}

export interface FraudRingsResponse {
  fraud_rings: FraudRing[];
  total_rings_detected: number;
  high_severity: number;
  medium_severity: number;
  generated_at: string;
}

export interface GeoStateData {
  state: string;
  total_cases: number;
  approved: number;
  hold: number;
  rejected: number;
  pending: number;
  high_severity_findings: number;
  total_loan_amount: number;
  fraud_rate_pct: number;
  risk_score: number;
  risk_level: "HIGH" | "MEDIUM" | "LOW";
  top_fraud_types: { type: string; count: number }[];
  loan_at_risk: number;
}

export interface GeoHeatmapResponse {
  states: GeoStateData[];
  total_states: number;
  national_fraud_rate: number;
  total_loan_at_risk: number;
  generated_at: string;
}

export interface AnalysisResult {
  case_id: string;
  analyzed_at: string;
  elapsed_ms: number;
  applicant_name: string;
  loan_amount: number;
  loan_type: string;
  branch: string;
  authenticity_score: number;
  consistency_score: number;
  identity_score: number;
  financial_score: number;
  ocr_confidence: number;
  relationship_risk_score: number;
  overall_score: number;
  verdict: "APPROVE" | "HOLD" | "REJECT";
  verdict_color: string;
  confidence: "HIGH" | "MEDIUM" | "LOW";
  score_breakdown: Record<string, any>;
  trust_score_audit?: TrustScoreAudit;
  all_findings: Finding[];
  high_severity_count: number;
  medium_severity_count: number;
  manipulation_summary?: ManipulationRegion[];
  identity_verification?: IdentityVerificationResult;
  tamper_detection?: {
    any_tampered: boolean;
    total_tamper_penalty: number;
    clone_detected: boolean;
    tamper_visualizations: Array<{
      filename: string;
      visualization_b64: string;
      region_annotations: RegionAnnotation[];
      tamper_score: number;
    }>;
  };
  ai_recommendation: string;
  edit_attribution?: Array<{
    filename: string;
    doc_type: string;
    attribution: EditSourceAttribution;
  }>;
  attribution_summary?: AttributionSummary;
  digital_origin_summary?: {
    case_id: string;
    advisory_only: boolean;
    modified_files_count: number;
    verified_c2pa_count: number;
    ai_origin_flagged_count: number;
    documents: Array<{
      filename: string;
      doc_type: string;
      origin_report: DigitalContentOriginReportData;
    }>;
  };
  document_reports: DocumentReport[];
  graph_data: any;
  consistency_matrix?: any[];
  compliance_violations?: any[];
  timeline?: Array<{
    date: string;
    label: string;
    type: string;
    filename: string;
  }>;
}

// ── API Functions ──────────────────────────────────────────────────────

export const casesApi = {
  list: () => api.get<Case[]>("/cases/").then((r) => r.data),
  get: (id: string) => api.get<Case>(`/cases/${id}`).then((r) => r.data),
  create: (data: any) => api.post<Case>("/cases/", data).then((r) => r.data),
  updateVerdict: (id: string, verdict: string, notes?: string) =>
    api.patch<Case>(`/cases/${id}/verdict`, { verdict, notes }).then((r) => r.data),
  delete: (id: string) => api.delete(`/cases/${id}`),
  stats: () => api.get("/cases/stats/summary").then((r) => r.data),
};

export interface QuickScanDocumentResult {
  filename: string;
  type: string;
  status: "AUTHENTIC" | "SUSPICIOUS" | "TAMPERED";
  authenticity_score: number;
  is_digital_pdf: boolean;
  ela_result?: DocumentReport["ela_result"];
  pdf_forensics?: DocumentReport["pdf_forensics"];
  tamper_result?: TamperResult;
  attribution?: Layer7Attribution;
  digital_origin_report?: DigitalContentOriginReportData | null;
  image_forensics?: ImageForensicsReport | null;
  findings: Array<{
    type: string;
    severity: string;
    source?: string;
    detail: string;
  }>;
  extracted_fields: Record<string, any>;
}

export interface QuickScanResponse {
  scan_id: string;
  scanned_at: string;
  document_count: number;
  documents: QuickScanDocumentResult[];
}

export const forensicsApi = {
  analyze: (caseId: string, files: File[], docTypes: string[]) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    form.append("doc_types", docTypes.join(","));
    return api
      .post<AnalysisResult>(`/forensics/analyze/${caseId}`, form, {
        headers: { "Content-Type": "multipart/form-data" },
      })
      .then((r) => r.data);
  },
  scanDocument: (files: File[], docTypes: string[] = []) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    form.append("doc_types", docTypes.join(","));
    return api
      .post<QuickScanResponse>("/forensics/scan-document", form, {
        headers: { "Content-Type": "multipart/form-data" },
      })
      .then((r) => r.data);
  },
  attribution: (caseId: string): Promise<{ case_id: string; attribution_summary: AttributionSummary; documents: Array<{ filename: string; doc_type: string; attribution: Layer7Attribution }> }> =>
    api.get(`/forensics/attribution/${caseId}`).then((r) => r.data),
  originReport: (caseId: string) =>
    api.get(`/forensics/${caseId}/origin-report`).then((r) => r.data),
  imageForensicsDemo: (): Promise<ImageForensicsReport> =>
    api.get("/forensics/image-forensics-demo").then((r) => r.data),
  ollamaStatus: () => api.get("/forensics/ollama-status").then((r) => r.data),
};

export const reportsApi = {
  downloadPdf: (caseId: string) =>
    api
      .get(`/reports/${caseId}/pdf`, { responseType: "blob" })
      .then((r) => {
        const url = URL.createObjectURL(r.data);
        const a = document.createElement("a");
        a.href = url;
        a.download = `ForgeShield_Report_${caseId.replace(/\//g, "_")}.pdf`;
        a.click();
        URL.revokeObjectURL(url);
      }),
};

export const intelligenceApi = {
  fraudRings: () => api.get<FraudRingsResponse>("/intelligence/fraud-rings").then((r) => r.data),
  geoHeatmap: () => api.get<GeoHeatmapResponse>("/intelligence/geo-heatmap").then((r) => r.data),
};
