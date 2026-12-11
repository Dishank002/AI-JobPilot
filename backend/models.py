"""SQLite database models and query helpers for jobs and agent logs."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func

db = SQLAlchemy()


def local_today_str() -> str:
    """Return local calendar date string YYYY-MM-DD for persistent daily cap checks."""
    return datetime.now().strftime("%Y-%m-%d")


def normalize_text(value: str | None) -> str:
    """Normalize text for case-insensitive deduplication."""
    return " ".join((value or "").strip().lower().split())


def normalize_job_url(url: str | None) -> str:
    """Strip volatile tracking fragments/query noise while preserving canonical job identity."""
    raw = (url or "").strip()
    if not raw:
        return ""
    # Strip URL fragment
    raw = raw.split("#", 1)[0]
    # LinkedIn job URLs typically carry ?refId=...&trackingId=...; keep base /jobs/view/<id>/
    if "linkedin.com/jobs/view/" in raw:
        base = raw.split("?", 1)[0].rstrip("/")
        return base
    # Naukri job URLs carry ?src=...&xp=...; keep canonical path
    if "naukri.com/job-listings-" in raw:
        return raw.split("?", 1)[0].rstrip("/")
    return raw.rstrip("/")


class Job(db.Model):
    """Represents a discovered or processed job application across portals."""

    __tablename__ = "jobs"

    id = db.Column(db.Integer, primary_key=True)
    portal = db.Column(db.String(32), nullable=False, index=True)  # "linkedin" | "naukri"
    job_url = db.Column(db.String(1024), nullable=False, unique=True, index=True)
    external_url = db.Column(db.String(1024), nullable=True)
    company = db.Column(db.String(256), nullable=False, index=True)
    title = db.Column(db.String(256), nullable=False, index=True)
    company_norm = db.Column(db.String(256), nullable=False, index=True)
    title_norm = db.Column(db.String(256), nullable=False, index=True)
    location = db.Column(db.String(256), nullable=True)
    job_description = db.Column(db.Text, nullable=True)

    # APPLIED | EXTERNAL_READY | NEEDS_ATTENTION | SKIPPED
    status = db.Column(db.String(32), nullable=False, index=True)
    tailored_tex_path = db.Column(db.String(512), nullable=True)
    tailored_pdf_path = db.Column(db.String(512), nullable=True)
    screenshot_path = db.Column(db.String(512), nullable=True)
    match_summary = db.Column(db.Text, nullable=True)
    notes = db.Column(db.Text, nullable=True)

    applied_date = db.Column(db.String(16), nullable=True, index=True)
    applied_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

    def to_dict(self) -> dict[str, Any]:
        """Serialize job record with safe relative filenames for frontend file endpoints."""
        pdf_name = Path(self.tailored_pdf_path).name if self.tailored_pdf_path else None
        tex_name = Path(self.tailored_tex_path).name if self.tailored_tex_path else None
        shot_name = Path(self.screenshot_path).name if self.screenshot_path else None
        is_base_pdf = bool(self.tailored_pdf_path and Path(self.tailored_pdf_path).name == "base_resume.pdf")

        return {
            "id": self.id,
            "portal": self.portal,
            "job_url": self.job_url,
            "external_url": self.external_url,
            "company": self.company,
            "title": self.title,
            "location": self.location or "",
            "job_description": self.job_description or "",
            "status": self.status,
            "pdf_filename": pdf_name,
            "pdf_url": (
                "/api/files/base_resume.pdf" if is_base_pdf else (f"/api/files/pdf/{pdf_name}" if pdf_name else None)
            ),
            "tex_filename": tex_name,
            "tex_url": f"/api/files/tex/{tex_name}" if tex_name else None,
            "screenshot_filename": shot_name,
            "screenshot_url": f"/api/files/screenshot/{shot_name}" if shot_name else None,
            "match_summary": self.match_summary or "",
            "notes": self.notes or "",
            "applied_date": self.applied_date,
            "applied_at": self.applied_at.isoformat() if self.applied_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class AgentLog(db.Model):
    """Structured execution log streamed to the React Autopilot Console."""

    __tablename__ = "agent_logs"

    id = db.Column(db.Integer, primary_key=True)
    level = db.Column(db.String(16), nullable=False, default="INFO")  # INFO | SUCCESS | WARNING | ERROR
    portal = db.Column(db.String(32), nullable=True)
    message = db.Column(db.Text, nullable=False)
    job_id = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "level": self.level,
            "portal": self.portal,
            "message": self.message,
            "job_id": self.job_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


def is_duplicate_job(job_url: str, company: str, title: str) -> Job | None:
    """Return existing Job if either canonical URL or normalized (company, title) was already seen."""
    norm_url = normalize_job_url(job_url)
    if norm_url:
        by_url = Job.query.filter_by(job_url=norm_url).first()
        if by_url is not None:
            return by_url

    c_norm = normalize_text(company)
    t_norm = normalize_text(title)
    if c_norm and t_norm:
        by_pair = Job.query.filter_by(company_norm=c_norm, title_norm=t_norm).first()
        if by_pair is not None:
            return by_pair

    return None


def get_today_applied_count() -> int:
    """Count applications successfully submitted today (local calendar day)."""
    today = local_today_str()
    return int(
        db.session.query(func.count(Job.id))
        .filter(Job.status == "APPLIED", Job.applied_date == today)
        .scalar()
        or 0
    )


def get_status_counts() -> dict[str, int]:
    """Return aggregate counts per job status for dashboard badges."""
    rows = db.session.query(Job.status, func.count(Job.id)).group_by(Job.status).all()
    counts = {
        "ALL": 0,
        "APPLIED": 0,
        "EXTERNAL_READY": 0,
        "NEEDS_ATTENTION": 0,
        "SKIPPED": 0,
    }
    for status, count in rows:
        counts[status] = int(count)
        counts["ALL"] += int(count)
    return counts
