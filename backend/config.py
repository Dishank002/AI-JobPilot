"""Application configuration and storage path management."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional at import time
    load_dotenv = None


BASE_DIR = Path(__file__).resolve().parent
STORAGE_DIR = BASE_DIR / "storage"
OUTPUTS_DIR = STORAGE_DIR / "outputs"
SCREENSHOTS_DIR = STORAGE_DIR / "screenshots"
CHROME_PROFILE_DIR = STORAGE_DIR / "chrome_profile"

BASE_RESUME_TEX = STORAGE_DIR / "base_resume.tex"
BASE_RESUME_PDF = STORAGE_DIR / "base_resume.pdf"
PROFILE_JSON = STORAGE_DIR / "profile.json"
DATABASE_PATH = STORAGE_DIR / "jobs.db"

if load_dotenv is not None:
    env_file = BASE_DIR / ".env"
    if env_file.exists():
        load_dotenv(env_file)


def ensure_storage_dirs() -> None:
    """Create all local storage subdirectories if they do not exist."""
    for directory in (STORAGE_DIR, OUTPUTS_DIR, SCREENSHOTS_DIR, CHROME_PROFILE_DIR):
        directory.mkdir(parents=True, exist_ok=True)


def detect_pdflatex() -> str | None:
    """Locate pdflatex executable from env override, PATH, or common TeX install dirs."""
    configured = os.environ.get("PDFLATEX_PATH", "").strip()
    if configured:
        if os.path.isfile(configured):
            return configured
        found = shutil.which(configured)
        if found:
            return found

    found_in_path = shutil.which("pdflatex")
    if found_in_path:
        return found_in_path

    # Common Windows TeX distribution paths (MiKTeX / TeX Live)
    common_candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "MiKTeX" / "miktex" / "bin" / "x64" / "pdflatex.exe",
        Path("C:/Program Files/MiKTeX/miktex/bin/x64/pdflatex.exe"),
        Path("C:/texlive/2025/bin/windows/pdflatex.exe"),
        Path("C:/texlive/2024/bin/windows/pdflatex.exe"),
        Path("/usr/bin/pdflatex"),
        Path("/Library/TeX/texbin/pdflatex"),
    ]
    for candidate in common_candidates:
        if candidate and candidate.is_file():
            return str(candidate)
    return None


class Config:
    """Flask and agent configuration loaded from environment variables."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "local-job-agent-dev-key")
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{DATABASE_PATH.as_posix()}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "connect_args": {"check_same_thread": False, "timeout": 30},
    }

    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    PDFLATEX_PATH = detect_pdflatex()
    HOST = os.environ.get("HOST", "127.0.0.1")
    PORT = int(os.environ.get("PORT", "5000"))

    DEFAULT_DAILY_CAP = 20
    MAX_MODAL_STEPS = 8
