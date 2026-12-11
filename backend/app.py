"""Flask REST API, live polling endpoints, file serving, and graceful shutdown."""

from __future__ import annotations

import atexit
import json
import os
import signal
from datetime import datetime
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, request, send_file
from flask_cors import CORS

from autonomous_agent import agent_controller, load_profile
from config import (
    BASE_RESUME_PDF,
    BASE_RESUME_TEX,
    Config,
    OUTPUTS_DIR,
    PROFILE_JSON,
    SCREENSHOTS_DIR,
    detect_pdflatex,
    ensure_storage_dirs,
)
from latex_service import compile_tex_to_pdf, ensure_base_resume_pdf, parse_profile_from_latex
from models import (
    AgentLog,
    Job,
    db,
    get_status_counts,
    get_today_applied_count,
    local_today_str,
)


def create_app() -> Flask:
    """Create and configure the Flask application and SQLite database."""
    ensure_storage_dirs()

    app = Flask(__name__)
    app.config.from_object(Config)
    CORS(app, resources={r"/api/*": {"origins": "*"}})

    db.init_app(app)
    with app.app_context():
        db.create_all()
        compiled, msg = ensure_base_resume_pdf()
        app.logger.info("Base resume init: %s (%s)", compiled, msg)

    agent_controller.init_app(app)

    # ------------------------------------------------------------------
    # Health & Polling Status
    # ------------------------------------------------------------------
    @app.get("/api/health")
    def health():
        pdflatex_bin = detect_pdflatex()
        api_key = os.environ.get("GEMINI_API_KEY", Config.GEMINI_API_KEY).strip()
        gemini_ready = bool(api_key and api_key != "your_gemini_api_key_here")
        return jsonify({
            "ok": True,
            "pdflatex_available": bool(pdflatex_bin),
            "pdflatex_path": pdflatex_bin,
            "gemini_configured": gemini_ready,
            "gemini_model": os.environ.get("GEMINI_MODEL", Config.GEMINI_MODEL),
            "base_pdf_exists": BASE_RESUME_PDF.exists(),
        })

    @app.get("/api/status")
    def status():
        agent_state = agent_controller.get_status()
        today_applied = get_today_applied_count()
        counts = get_status_counts()
        pdflatex_bin = detect_pdflatex()
        api_key = os.environ.get("GEMINI_API_KEY", Config.GEMINI_API_KEY).strip()
        gemini_ready = bool(api_key and api_key != "your_gemini_api_key_here")

        return jsonify({
            **agent_state,
            "today_applied": today_applied,
            "counts": counts,
            "pdflatex_available": bool(pdflatex_bin),
            "gemini_configured": gemini_ready,
        })

    # ------------------------------------------------------------------
    # Agent Control (Single-Lock Chrome Login & Autopilot)
    # ------------------------------------------------------------------
    @app.post("/api/agent/login")
    def open_login():
        payload = request.get_json(silent=True) or {}
        portal = str(payload.get("portal", "both")).lower()
        if portal not in ("linkedin", "naukri", "both"):
            return jsonify({"ok": False, "error": "Invalid portal selection."}), 400
        ok, message = agent_controller.open_manual_login(portal=portal)
        return jsonify({"ok": ok, "message": message}), (200 if ok else 409)

    @app.post("/api/agent/login/close")
    def close_login():
        ok, message = agent_controller.close_manual_login()
        return jsonify({"ok": ok, "message": message}), (200 if ok else 400)

    @app.post("/api/agent/reset-lock")
    def reset_lock():
        ok, message = agent_controller.force_reset_lock()
        return jsonify({"ok": ok, "message": message}), 200

    @app.post("/api/agent/start")
    def start_agent():
        payload = request.get_json(silent=True) or {}
        portals = payload.get("portals", ["linkedin", "naukri"])
        daily_cap = payload.get("daily_cap")
        designations = payload.get("designations")
        include_related = payload.get("include_related", True)
        if daily_cap is not None:
            try:
                daily_cap = max(1, min(100, int(daily_cap)))
            except (TypeError, ValueError):
                return jsonify({"ok": False, "error": "daily_cap must be an integer."}), 400
        if designations is not None:
            if not isinstance(designations, list):
                return jsonify({"ok": False, "error": "designations must be a list."}), 400
            designations = [str(d).strip() for d in designations if str(d).strip()][:3]

        ok, message = agent_controller.start(
            portals=portals,
            daily_cap=daily_cap,
            designations=designations,
            include_related=bool(include_related),
        )
        return jsonify({"ok": ok, "message": message}), (200 if ok else 409)

    @app.post("/api/agent/stop")
    def stop_agent():
        ok, message = agent_controller.stop()
        return jsonify({"ok": ok, "message": message}), (200 if ok else 400)

    # ------------------------------------------------------------------
    # Logs
    # ------------------------------------------------------------------
    @app.get("/api/logs")
    def get_logs():
        after_id = request.args.get("after_id", type=int)
        limit = min(request.args.get("limit", default=150, type=int), 500)
        query = AgentLog.query
        if after_id is not None:
            query = query.filter(AgentLog.id > after_id)
            logs = query.order_by(AgentLog.id.asc()).limit(limit).all()
        else:
            logs = list(reversed(query.order_by(AgentLog.id.desc()).limit(limit).all()))
        return jsonify({"logs": [entry.to_dict() for entry in logs]})

    @app.delete("/api/logs")
    def clear_logs():
        AgentLog.query.delete()
        db.session.commit()
        return jsonify({"ok": True})

    # ------------------------------------------------------------------
    # Jobs Board
    # ------------------------------------------------------------------
    @app.get("/api/jobs")
    def list_jobs():
        status_filter = (request.args.get("status") or "").strip().upper()
        portal_filter = (request.args.get("portal") or "").strip().lower()
        search = (request.args.get("search") or "").strip().lower()

        query = Job.query
        if status_filter and status_filter != "ALL":
            query = query.filter(Job.status == status_filter)
        if portal_filter and portal_filter != "all":
            query = query.filter(Job.portal == portal_filter)
        if search:
            like = f"%{search}%"
            query = query.filter(
                db.or_(
                    Job.company.ilike(like),
                    Job.title.ilike(like),
                    Job.location.ilike(like),
                )
            )

        jobs = query.order_by(Job.created_at.desc(), Job.id.desc()).limit(300).all()
        return jsonify({
            "jobs": [j.to_dict() for j in jobs],
            "counts": get_status_counts(),
            "today_applied": get_today_applied_count(),
        })

    @app.patch("/api/jobs/<int:job_id>")
    def update_job(job_id: int):
        job = db.session.get(Job, job_id)
        if job is None:
            return jsonify({"ok": False, "error": "Job not found."}), 404

        payload = request.get_json(silent=True) or {}
        if "status" in payload:
            new_status = str(payload["status"]).upper()
            if new_status not in ("APPLIED", "EXTERNAL_READY", "NEEDS_ATTENTION", "SKIPPED"):
                return jsonify({"ok": False, "error": "Invalid job status."}), 400
            job.status = new_status
            if new_status == "APPLIED" and not job.applied_at:
                job.applied_at = datetime.now()
                job.applied_date = local_today_str()
        if "notes" in payload:
            job.notes = str(payload["notes"])

        db.session.commit()
        return jsonify({"ok": True, "job": job.to_dict()})

    @app.delete("/api/jobs/<int:job_id>")
    def delete_job(job_id: int):
        job = db.session.get(Job, job_id)
        if job is None:
            return jsonify({"ok": False, "error": "Job not found."}), 404
        db.session.delete(job)
        db.session.commit()
        return jsonify({"ok": True})

    # ------------------------------------------------------------------
    # Safe Local File Serving (Tailored PDFs, TeX, Screenshots)
    # ------------------------------------------------------------------
    def _safe_resolve(base_dir: Path, filename: str) -> Path | None:
        safe_name = Path(filename).name
        if not safe_name or safe_name != filename:
            return None
        candidate = (base_dir / safe_name).resolve()
        if candidate.parent != base_dir.resolve() or not candidate.is_file():
            return None
        return candidate

    @app.get("/api/files/base_resume.pdf")
    def serve_base_pdf():
        if not BASE_RESUME_PDF.exists():
            ensure_base_resume_pdf()
        if not BASE_RESUME_PDF.exists():
            return jsonify({"error": "base_resume.pdf not found"}), 404
        return send_file(BASE_RESUME_PDF, mimetype="application/pdf")

    @app.get("/api/files/pdf/<path:filename>")
    def serve_pdf(filename: str):
        target = _safe_resolve(OUTPUTS_DIR, filename)
        if target is None:
            return jsonify({"error": "PDF not found"}), 404
        return send_file(target, mimetype="application/pdf")

    @app.get("/api/files/tex/<path:filename>")
    def serve_tex(filename: str):
        target = _safe_resolve(OUTPUTS_DIR, filename)
        if target is None:
            return jsonify({"error": "TeX file not found"}), 404
        return send_file(target, mimetype="text/plain; charset=utf-8")

    @app.get("/api/files/screenshot/<path:filename>")
    def serve_screenshot(filename: str):
        target = _safe_resolve(SCREENSHOTS_DIR, filename)
        if target is None:
            return jsonify({"error": "Screenshot not found"}), 404
        return send_file(target, mimetype="image/png")

    # ------------------------------------------------------------------
    # Profile & Base LaTeX Resume Editors
    # ------------------------------------------------------------------
    @app.get("/api/profile")
    def get_profile():
        return jsonify(load_profile())

    @app.put("/api/profile")
    def update_profile():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"ok": False, "error": "Profile payload must be a JSON object."}), 400
        PROFILE_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return jsonify({"ok": True, "profile": payload})

    @app.get("/api/resume")
    def get_resume():
        tex = BASE_RESUME_TEX.read_text(encoding="utf-8") if BASE_RESUME_TEX.exists() else ""
        return jsonify({
            "tex": tex,
            "base_pdf_exists": BASE_RESUME_PDF.exists(),
            "pdflatex_available": bool(detect_pdflatex()),
        })

    @app.put("/api/resume")
    def update_resume():
        payload = request.get_json(silent=True) or {}
        tex = payload.get("tex")
        if not isinstance(tex, str) or not tex.strip():
            return jsonify({"ok": False, "error": "LaTeX content cannot be empty."}), 400
        BASE_RESUME_TEX.write_text(tex, encoding="utf-8")
        return jsonify({"ok": True})

    @app.post("/api/resume/compile")
    def compile_resume():
        if not BASE_RESUME_TEX.exists():
            return jsonify({"ok": False, "error": "base_resume.tex does not exist."}), 404
        compiler = detect_pdflatex()
        if not compiler:
            return jsonify({
                "ok": False,
                "error": "pdflatex was not found on PATH or PDFLATEX_PATH. Install MiKTeX / TeX Live to compile LaTeX locally.",
            }), 400
        ok, pdf_path, log_excerpt = compile_tex_to_pdf(BASE_RESUME_TEX, compiler)
        return jsonify({
            "ok": ok,
            "pdf_url": "/api/files/base_resume.pdf" if ok and pdf_path else None,
            "log": log_excerpt,
        }), (200 if ok else 422)

    @app.post("/api/resume/parse")
    def parse_resume():
        payload = request.get_json(silent=True) or {}
        tex = payload.get("tex")
        use_ai = bool(payload.get("use_ai", False))
        if not isinstance(tex, str) or not tex.strip():
            tex = BASE_RESUME_TEX.read_text(encoding="utf-8") if BASE_RESUME_TEX.exists() else ""
        if not tex.strip():
            return jsonify({"ok": False, "error": "No LaTeX content to parse."}), 400
        extracted = parse_profile_from_latex(tex, use_ai=use_ai)
        return jsonify({"ok": True, "extracted": extracted})

    return app


app = create_app()


def _graceful_shutdown() -> None:
    agent_controller.shutdown()


def _signal_exit(*_args: Any) -> None:
    agent_controller.shutdown()
    raise SystemExit(0)


atexit.register(_graceful_shutdown)
for _sig in (signal.SIGINT, signal.SIGTERM):
    try:
        signal.signal(_sig, _signal_exit)
    except (ValueError, OSError):
        pass


if __name__ == "__main__":
    app.run(host=Config.HOST, port=Config.PORT, debug=False, use_reloader=False)
