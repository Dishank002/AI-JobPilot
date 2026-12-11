# JobPilot AI — Autonomous Job Application & LaTeX Resume Tailoring Agent

A local-first, fault-tolerant job application agent built with **Python (Flask + SQLite)**, **React (Vite + Tailwind CSS)**, **Playwright (Persistent Chrome)**, and the **Google Gemini API (`google-genai`)**.

## Quick Start

### 1. Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Edit .env and set GEMINI_API_KEY=...
python app.py
```
The Flask API starts on `http://127.0.0.1:5000`, creates `storage/jobs.db`, and compiles `storage/base_resume.pdf` if `pdflatex` is available (or generates a safe fallback PDF).

### 2. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser.

## Reliability & Safety Guardrails
- **Single-Lock Persistent Chrome Profile:** `storage/chrome_profile` is protected by a global `threading.Lock()` so Manual Login and Autopilot never collide.
- **Smart Apply Routing:** LinkedIn Easy Apply and Naukri Direct Apply tailor & upload a fresh PDF, answer screening modals/chatbots via Gemini + `profile.json`, and log `APPLIED`. External company portals save `EXTERNAL_READY` with the tailored PDF and external URL without stalling the queue.
- **Watchdog Protection:** Modal flows > 8 steps, repeated Naukri chatbot questions, or CAPTCHA/OTP challenges capture a screenshot to `storage/screenshots/`, mark `NEEDS_ATTENTION`, close cleanly, and continue.
- **Deduplication & Daily Cap:** Enforces `(company, title)` and `job_url` deduplication plus a persistent daily cap (default 20/day) in SQLite.
