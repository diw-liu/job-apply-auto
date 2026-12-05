# Local RAG Job Application Autofiller

Personal, human-in-the-loop job application autofiller (Manifest V3 Chrome Extension + FastAPI + SQLite/`sqlite-vec` + `all-MiniLM-L6-v2`).

## Key Guardrails
- **Human-in-the-loop**: Highlights confident fills in green (`exact`, `rag_match`) and uncertain/generated fields in yellow (`needs_review`, `draft`). Never clicks final Submit automatically.
- **Compliance hard-stop**: Work authorization, visa sponsorship, and EEO fields resolve strictly from `data/facts.yaml` with canonical synonym matching—never guessed via RAG or LLM.
- **Self-learning memory**: User answers and edits captured on form submit, wizard step transitions, or via the popup **Save Edits to Memory** button are embedded locally and upserted into `data/qa_memory.db`.

## Setup

1. **Create personal profile files** (gitignored):
   ```bash
   cp data/facts.example.yaml data/facts.yaml
   cp data/resume.example.yaml data/resume.yaml
   ```
   Edit `data/facts.yaml` and `data/resume.yaml` with your real details.

2. **Start the local backend** (`http://localhost:8000`):
   ```bash
   .venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
   ```
   Optional Tier 3 LLM drafting (disabled by default):
   - Ollama: `AUTOFILL_LLM_PROVIDER=ollama AUTOFILL_OLLAMA_MODEL=llama3.2`
   - Gemini: `AUTOFILL_LLM_PROVIDER=gemini AUTOFILL_GEMINI_API_KEY=...`

3. **Build and load the Chrome Extension**:
   ```bash
   npm --prefix extension run typecheck
   npm --prefix extension run build
   ```
   Open `chrome://extensions`, enable **Developer mode**, click **Load unpacked**, and select `extension/dist`.

## Verification

- **Backend pytest suite**:
  ```bash
  HF_HUB_OFFLINE=1 .venv/bin/pytest -v
  ```
- **Extension typecheck & build**:
  ```bash
  npm --prefix extension run typecheck && npm --prefix extension run build
  ```
- **Playwright E2E (`tests/mock_ats.html` + live MV3 extension + live backend)**:
  ```bash
  npm run test:e2e
  ```
