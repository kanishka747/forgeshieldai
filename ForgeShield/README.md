# ForgeShield AI — Quick Start Guide

## Setup

### 1. Backend Setup
```powershell
cd "e:\Canara Hack\ForgeShield\backend"
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m spacy download en_core_web_sm    # optional, improves NER
```

### 2. Generate Mock Demo Data
```powershell
# (while venv is active)
python mock_data\generate_samples.py
```

### 3. Start Backend
```powershell
# (while venv is active)
uvicorn main:app --reload --port 8000
```

### 4. Start Frontend
```powershell
cd "e:\Canara Hack\ForgeShield\frontend"
npm run dev
```

### 5. Access the App
- **Frontend**: http://localhost:5173
- **Backend API Docs**: http://localhost:8000/docs
- **Health Check**: http://localhost:8000/api/health

---

## Demo Flow (Hackathon)

1. Open http://localhost:5173
2. Click **New Case**
3. Fill in: Applicant = "Rajesh Kumar", Loan = ₹45,00,000 (4500000), Home Loan
4. Upload from `backend/mock_data/samples/`:
   - `tampered_salary_slip.pdf` → type: **Salary Slip**
   - `bank_statement.pdf` → type: **Bank Statement**
   - `land_record.pdf` → type: **Land Record**
5. Click **Run ForgeShield Analysis**
6. Watch the 5-layer analysis progress (Ollama gemma4 runs last)
7. See HOLD verdict with:
   - ELA heatmap (if image)
   - Income inconsistency flagged
   - Adobe Acrobat metadata flag
   - AI recommendation
8. Download PDF forensic report
9. View Relationship Graph
10. View Executive Analytics

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| `Ollama not running` | Run `ollama serve` in a separate terminal |
| `gemma4 model not found` | Run `ollama pull gemma4` |
| `tesseract not found` | Install from https://github.com/UB-Mannheim/tesseract/wiki |
| `CORS error` | Ensure backend is on port 8000 |
| `fpdf2 missing` | `pip install fpdf2` |


---

## Layer 7: Editor & Generator Attribution (Deterministic & Offline)

ForgeShield AI includes **Layer 7: Attribution Layer** between Layers 1–6 and the deterministic Pure-Penalty Risk Scorer:

```mermaid
flowchart LR
    Docs["Uploaded Docs (PDF / Image / DOCX)"] --> L16["Layers 1–6: PDF, ELA/CNN, OCR, Cross-Doc, Benford, Graph"]
    L16 --> L7a["Layer 7a: Editor Fingerprint & XMP Forensics + Programmatic PDF + Font/Glyph Consistency"]
    L16 --> L7b["Layer 7b: Synthetic Image Detector (PNG chunks, Offline C2PA, FFT/Noise/DCT on Sub-images)"]
    L16 --> L7c["Layer 7c: Offline LLM Text Stylometry (>=120 words, distilgpt2 off by default)"]
    L7a --> L7d["Layer 7d: Context-Aware Attribution Fusion (attribution_policy.yaml)"]
    L7b --> L7d
    L7c --> L7d
    L7d --> Scorer["Pure-Penalty Risk Scorer + Hard-Floor Rules 1–9"]
    Scorer --> LLM["Explain-Only Local Ollama Narrative (Read-Only Attribution Guardrail)"]
```

### Key Endpoints & Modules
- **Modules (`backend/forensics/`)**: `editor_fingerprint.py`, `xmp_forensics.py`, `synthetic_image_detector.py`, `llm_text_detector.py`, `generator_pdf_signatures.py`, `font_glyph_consistency.py`, `attribution_engine.py`
- **Extendable Signature DB & Policy**: `backend/forensics/data/editor_signatures.json`, `backend/forensics/data/attribution_policy.yaml`
- **Attribution Telemetry Endpoint**: `GET /api/forensics/attribution/{case_id}`

### Known Limitations
1. **Metadata Stripping & Print-to-PDF Evasion**: Re-printing a document through OS virtual print drivers (`Microsoft Print to PDF` / CUPS) or re-scanning strips XMP/Info edit history and flattens per-span font subsets; detection then relies on image/visual ELA and cross-document contradictions.
2. **Probabilistic Stylometry Uncertainty**: Short documents (`< 120` words by default) are skipped, and structured business templates or non-native formal phrasing can elevate AI-style indicators — therefore attribution is strictly probabilistic and never alters a verdict alone without hard corroborating evidence.
3. **Low-Resolution & Embedded Sub-Image Heuristic Bounds**: Synthetic image FFT/noise/DCT heuristics run only on extracted embedded photos, signatures, stamps, or ID crops (`>= 64px`) and avoid full-page scans to prevent scan-noise false positives; heavily recompressed WhatsApp thumbnails reduce spectral separability.


---

## Digital Content Origin & C2PA Provenance Upgrade (Advisory Only)

### New Forensic Modules (`backend/forensics/`)
- `editing_tool_detector.py` + `data/editing_tool_signatures.json` — Evidence-based PDF & raster editing software identification (`Adobe Acrobat`, `Adobe Photoshop`, `Canva`, `Foxit PDF Editor`, `iLovePDF`, `Smallpdf`, `LibreOffice`, `GIMP`, `Snapseed`, `PicsArt`, optional `ExifTool`). Separates recorded Producer/Creator metadata from structural/pixel alteration evidence; returns `"Unknown"` when unverified.
- `c2pa_verifier.py` — Official `c2pa-python` Content Credentials manifest, signature, certificate trust, recorded actions, and `ai_generation_action` inspection. Never trusts invalid manifests and never interprets missing manifests as proof of human origin.
- `openai_provenance.py` — Strictly opt-in adapter for `POST /v1/content_provenance_checks` (`OPENAI_PROVENANCE_ENABLED=false` by default; `OPENAI_API_KEY` backend env only).
- `ai_origin_detector.py` — Layered Priority 1 (`c2pa_verifier`), Priority 2 (SynthID hook — reports `unavailable_offline` without fabricating detections), Priority 3 (optional OpenAI Provenance), Priority 4 (non-definitive local signals without claiming specific models from pixels alone).
- `ai_text_detector.py` — Non-definitive statistical text analysis (`text_ai_assessment`, `confidence`, `detector_name`, `text_length`, `limitations`, `evidence`); never asserts ChatGPT/Gemini/Claude authorship from style alone.
- `origin_report_generator.py` — Pydantic `DigitalContentOriginReport` builder powering `GET /api/forensics/{case_id}/origin-report`, PDF advisory dossier summary, and `DigitalContentOriginReport.tsx` UI panel. Zero impact on `risk_scorer.py` penalties, hard floors, or verdicts.

### Installation & Environment Configuration
```powershell
cd ForgeShield\backend
.\venv\Scripts\pip.exe install -r requirements.txt
copy .env.example .env
# Optional external provenance verification (disabled by default):
# OPENAI_PROVENANCE_ENABLED=true
# OPENAI_API_KEY=sk-...
# Optional CLI tool: install ExifTool on PATH for extended metadata tags.
```

### Documented Forensics Limitations
1. **Metadata Stripping & Re-encoding**: Social messaging apps, OS print drivers, and explicit sanitizers strip EXIF/XMP/Info tags; tool identification honestly returns `"Unknown"` when metadata and structural markers are absent.
2. **Missing C2PA & Unavailable Offline SynthID**: Absence of a C2PA manifest does not prove human creation or absence of AI generation. Offline SynthID cryptographic verification requires authorized Google verifier access not bundled offline, and optional OpenAI provenance covers only supported OpenAI provenance signals.
3. **Stylometric Uncertainty**: Automated text stylometry cannot prove AI authorship or distinguish specific LLMs (`ChatGPT`, `Gemini`, `Claude`) and is skipped on short text below `LLM_TEXT_MIN_WORDS` (`120` words).
