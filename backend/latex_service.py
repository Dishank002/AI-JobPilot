"""Gemini structured LaTeX resume tailoring, pdflatex compilation, and auto-repair."""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from config import (
    BASE_RESUME_PDF,
    BASE_RESUME_TEX,
    Config,
    OUTPUTS_DIR,
    PROFILE_JSON,
    detect_pdflatex,
)

try:
    from google import genai
    from google.genai import types
except ImportError:  # pragma: no cover
    genai = None
    types = None


START_MARKER = "% === AI_EDIT_START ==="
END_MARKER = "% === AI_EDIT_END ==="
MARKER_PATTERN = re.compile(
    r"(%\s*===\s*AI_EDIT_START\s*===)(.*?)(%\s*===\s*AI_EDIT_END\s*===)",
    re.DOTALL,
)


class TailoredSectionsSchema(BaseModel):
    """Structured Gemini output for LaTeX editable blocks."""

    sections: list[str] = Field(
        description="Tailored LaTeX snippets matching the exact count and order of the input blocks."
    )
    match_summary: str = Field(
        description="1-2 sentence summary of ATS keywords and bullet adjustments made for this role."
    )


class RepairSectionsSchema(BaseModel):
    """Structured Gemini output when fixing pdflatex compilation errors."""

    sections: list[str] = Field(
        description="Repaired LaTeX snippets that compile cleanly under pdflatex."
    )


def _get_gemini_client() -> Any | None:
    api_key = os.environ.get("GEMINI_API_KEY", Config.GEMINI_API_KEY).strip()
    if not api_key or api_key == "your_gemini_api_key_here" or genai is None:
        return None
    return genai.Client(api_key=api_key)


def _slugify(text: str, max_len: int = 40) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", text or "job").strip("_").lower()
    return (cleaned[:max_len] or "job").strip("_")


def extract_editable_sections(tex_content: str) -> list[str]:
    """Extract all blocks enclosed between AI_EDIT_START and AI_EDIT_END markers."""
    return [match.group(2).strip() for match in MARKER_PATTERN.finditer(tex_content)]


def replace_editable_sections(tex_content: str, new_sections: list[str]) -> str:
    """Substitute marker blocks sequentially with tailored LaTeX snippets."""
    matches = list(MARKER_PATTERN.finditer(tex_content))
    if len(matches) != len(new_sections):
        raise ValueError(
            f"Section count mismatch: template has {len(matches)} editable blocks, "
            f"received {len(new_sections)}."
        )

    parts: list[str] = []
    last_idx = 0
    for idx, match in enumerate(matches):
        parts.append(tex_content[last_idx : match.start()])
        parts.append(f"{match.group(1)}\n{new_sections[idx].strip()}\n{match.group(3)}")
        last_idx = match.end()
    parts.append(tex_content[last_idx:])
    return "".join(parts)


def sanitize_latex_block(block: str) -> str:
    """Fix common unescaped LaTeX characters emitted by LLMs without breaking commands."""
    # Escape bare % when not preceded by backslash and not starting a comment line
    lines: list[str] = []
    for line in block.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("%"):
            lines.append(line)
            continue
        # Escape unescaped %, &, # that commonly break pdflatex in prose
        fixed = re.sub(r"(?<!\\)%", r"\\%", line)
        fixed = re.sub(r"(?<!\\)&", r"\\&", fixed)
        fixed = re.sub(r"(?<!\\)#", r"\\#", fixed)
        lines.append(fixed)
    return "\n".join(lines)


def _cleanup_aux_files(output_dir: Path, stem: str) -> None:
    for ext in (".aux", ".log", ".out", ".toc", ".fls", ".fdb_latexmk"):
        aux_path = output_dir / f"{stem}{ext}"
        if aux_path.exists():
            try:
                aux_path.unlink()
            except OSError:
                pass


def compile_tex_to_pdf(tex_path: Path, pdflatex_path: str | None = None) -> tuple[bool, Path | None, str]:
    """Compile a .tex file with pdflatex. Returns (success, pdf_path, log_excerpt)."""
    compiler = pdflatex_path or detect_pdflatex()
    if not compiler:
        return False, None, "pdflatex executable not found on system."

    output_dir = tex_path.parent
    stem = tex_path.stem
    pdf_path = output_dir / f"{stem}.pdf"

    cmd = [
        compiler,
        "-interaction=nonstopmode",
        "-halt-on-error",
        f"-output-directory={output_dir}",
        str(tex_path),
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=35,
            cwd=str(output_dir),
        )
    except subprocess.TimeoutExpired:
        _cleanup_aux_files(output_dir, stem)
        return False, None, "pdflatex timed out after 35 seconds."
    except OSError as exc:
        return False, None, f"Failed to invoke pdflatex: {exc}"

    log_file = output_dir / f"{stem}.log"
    log_text = ""
    if log_file.exists():
        try:
            log_text = log_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    if not log_text:
        log_text = (proc.stdout or "") + "\n" + (proc.stderr or "")

    # Extract key error lines for repair prompt / diagnostics
    error_lines = [
        line for line in log_text.splitlines() if line.startswith("!") or "Emergency stop" in line or "Undefined control" in line
    ]
    excerpt = "\n".join(error_lines[:20]) if error_lines else "\n".join(log_text.splitlines()[-30:])

    success = proc.returncode == 0 and pdf_path.exists() and pdf_path.stat().st_size > 0
    _cleanup_aux_files(output_dir, stem)
    return success, (pdf_path if success else None), excerpt


def _write_minimal_fallback_pdf(target_path: Path, title_text: str = "Resume") -> Path:
    """Create a valid single-page PDF using pure Python if pdflatex is not installed."""
    safe_title = re.sub(r"[^a-zA-Z0-9 .,@+-]", " ", title_text)[:80]
    stream = f"BT /F1 14 Tf 72 740 Td ({safe_title}) Tj ET\n".encode("latin-1", errors="replace")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1") + stream + b"endstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(bytes(pdf))
    return target_path


def ensure_base_resume_pdf() -> tuple[bool, str]:
    """Compile base_resume.tex -> base_resume.pdf on boot if pdflatex exists."""
    if BASE_RESUME_TEX.exists():
        compiler = detect_pdflatex()
        if compiler:
            ok, pdf_path, err = compile_tex_to_pdf(BASE_RESUME_TEX, compiler)
            if ok and pdf_path:
                return True, f"Compiled base_resume.pdf using {compiler}"
            if BASE_RESUME_PDF.exists():
                return False, f"pdflatex error ({err}); keeping existing base_resume.pdf"
            _write_minimal_fallback_pdf(BASE_RESUME_PDF, "Candidate Base Resume (Fallback PDF)")
            return False, f"pdflatex failed ({err}); generated fallback base_resume.pdf"

    if not BASE_RESUME_PDF.exists():
        candidate_name = "Candidate Resume"
        if PROFILE_JSON.exists():
            try:
                profile = json.loads(PROFILE_JSON.read_text(encoding="utf-8"))
                candidate_name = profile.get("candidate", {}).get("full_name", candidate_name)
            except Exception:
                pass
        _write_minimal_fallback_pdf(BASE_RESUME_PDF, f"{candidate_name} - Resume")
        return False, "pdflatex not installed; created minimal fallback base_resume.pdf"
    return False, "pdflatex not installed; using existing base_resume.pdf"


def _tailor_sections_with_gemini(
    sections: list[str],
    job_title: str,
    company: str,
    job_description: str,
    profile: dict[str, Any],
) -> tuple[list[str], str] | None:
    client = _get_gemini_client()
    if client is None or types is None:
        return None

    candidate = profile.get("candidate", {})
    prompt = f"""You are an expert ATS resume writer and LaTeX specialist.
Tailor ONLY the provided LaTeX resume blocks for the target job below.

TARGET ROLE: {job_title} at {company}
JOB DESCRIPTION:
{(job_description or '')[:5500]}

CANDIDATE FACTS (DO NOT invent companies, degrees, dates, or fake metrics):
{json.dumps(candidate, indent=2)}

EDITABLE LATEX BLOCKS ({len(sections)} blocks in order):
{json.dumps(sections, indent=2)}

RULES:
1. Return EXACTLY {len(sections)} LaTeX blocks in `sections`, preserving the LaTeX structure of each block (e.g., if a block uses \\begin{{itemize}} ... \\end{{itemize}}, keep it).
2. Incorporate relevant keywords from the job description truthfully using the candidate's real skills and experience.
3. Keep each block concise so the final resume stays 1 page.
4. Escape LaTeX special characters properly (\\%, \\&, \\#, \\_) and do NOT include ```latex fences or document preamble.
"""

    model_name = os.environ.get("GEMINI_MODEL", Config.GEMINI_MODEL)
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.3,
            response_mime_type="application/json",
            response_schema=TailoredSectionsSchema,
        ),
    )
    parsed = response.parsed
    if parsed is None and getattr(response, "text", None):
        data = json.loads(response.text)
        parsed = TailoredSectionsSchema(**data)
    if parsed is None or len(parsed.sections) != len(sections):
        return None
    sanitized = [sanitize_latex_block(sec) for sec in parsed.sections]
    return sanitized, parsed.match_summary


def _repair_sections_with_gemini(
    sections: list[str],
    compiler_error: str,
) -> list[str] | None:
    client = _get_gemini_client()
    if client is None or types is None:
        return None

    prompt = f"""Fix the LaTeX syntax errors in the following {len(sections)} LaTeX blocks so pdflatex compiles cleanly with zero errors.

PDFLATEX ERROR LOG:
{compiler_error[:2500]}

CURRENT BLOCKS:
{json.dumps(sections, indent=2)}

Return EXACTLY {len(sections)} valid LaTeX blocks in `sections` (no ```latex fences, balanced braces/environments, properly escaped %, &, #, _).
"""
    model_name = os.environ.get("GEMINI_MODEL", Config.GEMINI_MODEL)
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=RepairSectionsSchema,
        ),
    )
    parsed = response.parsed
    if parsed is None and getattr(response, "text", None):
        parsed = RepairSectionsSchema(**json.loads(response.text))
    if parsed is None or len(parsed.sections) != len(sections):
        return None
    return [sanitize_latex_block(sec) for sec in parsed.sections]


def tailor_and_compile_resume(
    job_title: str,
    company: str,
    job_description: str,
    profile: dict[str, Any],
) -> dict[str, Any]:
    """
    Tailor base_resume.tex for a specific job and compile to PDF with auto-repair.
    Always falls back cleanly to base_resume.pdf so the apply pipeline never stalls.
    """
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    if not BASE_RESUME_PDF.exists():
        ensure_base_resume_pdf()

    if not BASE_RESUME_TEX.exists():
        return {
            "tex_path": None,
            "pdf_path": str(BASE_RESUME_PDF),
            "tailored": False,
            "match_summary": "Used fallback base_resume.pdf (base_resume.tex missing).",
        }

    base_tex = BASE_RESUME_TEX.read_text(encoding="utf-8")
    original_sections = extract_editable_sections(base_tex)
    if not original_sections:
        return {
            "tex_path": None,
            "pdf_path": str(BASE_RESUME_PDF),
            "tailored": False,
            "match_summary": "No AI_EDIT_START/END markers found; using base_resume.pdf.",
        }

    tailored_sections = original_sections
    match_summary = "Baseline resume (Gemini API key not configured or skipped)."
    did_tailor = False

    try:
        result = _tailor_sections_with_gemini(
            original_sections, job_title, company, job_description, profile
        )
        if result is not None:
            tailored_sections, match_summary = result
            did_tailor = True
    except Exception as exc:
        match_summary = f"Gemini tailoring fallback ({exc}); used base resume."

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    slug = f"{_slugify(company, 22)}_{_slugify(job_title, 28)}_{stamp}"
    tex_out = OUTPUTS_DIR / f"{slug}.tex"

    try:
        assembled = replace_editable_sections(base_tex, tailored_sections)
        tex_out.write_text(assembled, encoding="utf-8")
    except Exception as exc:
        return {
            "tex_path": None,
            "pdf_path": str(BASE_RESUME_PDF),
            "tailored": False,
            "match_summary": f"Template assembly fallback ({exc}); used base_resume.pdf.",
        }

    compiler = detect_pdflatex()
    if not compiler:
        return {
            "tex_path": str(tex_out),
            "pdf_path": str(BASE_RESUME_PDF),
            "tailored": did_tailor,
            "match_summary": f"{match_summary} (pdflatex missing; uploaded base_resume.pdf)",
        }

    ok, pdf_path, err = compile_tex_to_pdf(tex_out, compiler)
    if ok and pdf_path:
        return {
            "tex_path": str(tex_out),
            "pdf_path": str(pdf_path),
            "tailored": did_tailor,
            "match_summary": match_summary,
        }

    # Auto-repair loop (up to 2 attempts)
    current_sections = tailored_sections
    for attempt in range(1, 3):
        try:
            repaired = _repair_sections_with_gemini(current_sections, err)
            if not repaired:
                break
            current_sections = repaired
            tex_out.write_text(replace_editable_sections(base_tex, current_sections), encoding="utf-8")
            ok, pdf_path, err = compile_tex_to_pdf(tex_out, compiler)
            if ok and pdf_path:
                return {
                    "tex_path": str(tex_out),
                    "pdf_path": str(pdf_path),
                    "tailored": did_tailor,
                    "match_summary": f"{match_summary} (auto-repaired LaTeX on attempt {attempt})",
                }
        except Exception:
            break

    # Final fallback to base_resume.pdf
    return {
        "tex_path": str(tex_out),
        "pdf_path": str(BASE_RESUME_PDF),
        "tailored": False,
        "match_summary": f"LaTeX compile failed after auto-repair; fell back to base_resume.pdf.",
    }


# ----------------------------------------------------------------------
# LaTeX -> Candidate Profile Autofill Parser
# ----------------------------------------------------------------------
class ParsedCandidateSchema(BaseModel):
    """Structured Gemini extraction of candidate fields from LaTeX."""

    full_name: str = ""
    email: str = ""
    phone: str = ""
    city: str = ""
    country: str = ""
    current_title: str = ""
    years_of_experience: float | None = None
    linkedin_url: str = ""
    github_url: str = ""
    portfolio_url: str = ""
    highest_education: str = ""
    university: str = ""
    graduation_year: int | None = None
    skills: list[str] = Field(default_factory=list)
    summary: str = ""


def _strip_latex(text: str) -> str:
    """Convert a LaTeX snippet into clean plain text."""
    s = text or ""
    s = re.sub(r"(?<!\\)%.*$", "", s, flags=re.MULTILINE)
    s = s.replace(r"\&", "&").replace(r"\%", "%").replace(r"\#", "#").replace(r"\_", "_")
    s = s.replace(r"\textbar", "|").replace("$|$", "|")
    # Remove icon/spacing commands without arguments
    s = re.sub(r"\\(?:fa[A-Za-z]+|scshape|bfseries|raggedright|raggedbottom|small|large|Large|LARGE|huge|Huge|bigskip|medskip|smallskip|item)\b", " ", s)
    s = re.sub(r"\\(?:vspace|hspace|addtolength)\*?\{[^}]*\}", " ", s)
    # Unwrap simple formatting macros like \textbf{...}, \underline{...}, \emph{...}, \textit{...}
    for _ in range(4):
        s_next = re.sub(r"\\(?:textbf|textit|emph|underline|textsc|textrm|texttt)\{([^{}]*)\}", r"\1", s)
        if s_next == s:
            break
        s = s_next
    s = re.sub(r"\\href\{[^}]*\}\{([^{}]*)\}", r"\1", s)
    s = s.replace("\\\\", " ").replace("~", " ")
    s = re.sub(r"[{}]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _extract_section_body(tex_content: str, section_names: tuple[str, ...]) -> str:
    pattern = re.compile(
        r"\\section\*?\{(" + "|".join(re.escape(n) for n in section_names) + r")\}(.*?)(?=\\section\*?\{|\\end\{document\}|\Z)",
        re.IGNORECASE | re.DOTALL,
    )
    m = pattern.search(tex_content)
    return m.group(2).strip() if m else ""


def _estimate_experience_years(exp_body: str) -> float | None:
    """Estimate total years of experience from Experience section date spans."""
    if not exp_body:
        return None
    months_map = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }
    now = datetime.now()
    span_re = re.compile(
        r"(?:(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+)?(20\d{2})\s*(?:--|–|-|to)\s*(?:(Present|Current)|(?:(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+)?(20\d{2}))",
        re.IGNORECASE,
    )
    total_months = 0
    for m in span_re.finditer(exp_body):
        sm = months_map.get((m.group(1) or "").lower()[:3], 1)
        sy = int(m.group(2))
        if m.group(3):
            em, ey = now.month, now.year
        else:
            em = months_map.get((m.group(4) or "").lower()[:3], 12)
            ey = int(m.group(5))
        diff = (ey - sy) * 12 + (em - sm) + 1
        if 0 < diff <= 240:
            total_months += diff
    if total_months <= 0:
        return None
    return round(total_months / 12.0, 1)


def parse_profile_from_latex(tex_content: str, use_ai: bool = False) -> dict[str, Any]:
    """Extract structured candidate profile fields from a LaTeX resume."""
    extracted: dict[str, Any] = {}
    body = tex_content.split(r"\begin{document}", 1)[-1]

    # 1. Name from header or % Author comment
    name_match = re.search(r"\{\\(?:Huge|LARGE|Large)\s+(?:\\scshape|\\textbf)\s*\{?([^}\\]+)\}?\s*\}", body)
    if not name_match:
        name_match = re.search(r"%\s*Author:\s*(.+)", tex_content, re.IGNORECASE)
    if name_match:
        full_name = _strip_latex(name_match.group(1))
        if full_name:
            extracted["full_name"] = full_name
            parts = full_name.split()
            extracted["first_name"] = parts[0]
            if len(parts) > 1:
                extracted["last_name"] = " ".join(parts[1:])

    # 2. Headline / current_title
    title_match = re.search(r"\{\\(?:Large|large)\s+\\textbf\{([^}]+)\}\}", body)
    if title_match:
        extracted["current_title"] = _strip_latex(title_match.group(1))

    # 3. Email
    email_match = re.search(r"(?:mailto:)?([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})", body)
    if email_match:
        extracted["email"] = email_match.group(1).strip()

    # 4. Phone & country code
    phone_match = re.search(r"(?:\\faPhone[^\d+]*|\b)(\+\d{1,3}[-\s]?\d[\d\s-]{7,13})", body)
    if phone_match:
        phone_val = re.sub(r"\s+", " ", phone_match.group(1)).strip()
        extracted["phone"] = phone_val
        cc_match = re.match(r"(\+\d{1,3})", phone_val)
        if cc_match:
            extracted["phone_country_code"] = cc_match.group(1)
            if cc_match.group(1) == "+91":
                extracted["country"] = "India"

    # 5. URLs (LinkedIn, GitHub, Portfolio)
    for url_match in re.finditer(r"\\href\{(https?://[^}]+)\}", body):
        url = url_match.group(1).strip()
        lower = url.lower()
        if "linkedin.com" in lower and "linkedin_url" not in extracted:
            extracted["linkedin_url"] = url
        elif "github.com" in lower and "github_url" not in extracted:
            extracted["github_url"] = url
        elif "mailto:" not in lower and "portfolio_url" not in extracted:
            extracted["portfolio_url"] = url

    # 6. Summary
    summary_body = _extract_section_body(body, ("Summary", "Profile", "Objective", "About"))
    if summary_body:
        extracted["summary"] = _strip_latex(summary_body)

    # 7. Skills
    skills_body = _extract_section_body(body, ("Skills", "Technical Skills", "Core Skills"))
    if skills_body:
        # Replace category labels like \textbf{Programming Languages:} with separator so lines don't merge
        cleaned_skills = re.sub(r"\\textbf\{[^}]*:\}", ",", skills_body)
        cleaned_skills = cleaned_skills.replace(r"\vspace{4pt}", ",")
        plain_skills = _strip_latex(cleaned_skills)
        # Split on comma or bullet/bar, clean parenthetical/extra spaces
        raw_items = re.split(r"[,|\n•]+", plain_skills)
        seen: set[str] = set()
        skills_list: list[str] = []
        for item in raw_items:
            tok = item.strip(" .:-")
            if tok and len(tok) <= 45 and tok.lower() not in seen:
                seen.add(tok.lower())
                skills_list.append(tok)
        if skills_list:
            extracted["skills"] = skills_list

    # 8. Experience (current title fallback + years)
    exp_body = _extract_section_body(body, ("Experience", "Professional Experience", "Work Experience"))
    if exp_body:
        yrs = _estimate_experience_years(exp_body)
        if yrs is not None:
            extracted["years_of_experience"] = yrs
        if "current_title" not in extracted:
            sub_m = re.search(r"\\resumeSubheading\s*\{([^}]+)\}", exp_body)
            if sub_m:
                extracted["current_title"] = _strip_latex(sub_m.group(1))

    # 9. Education
    edu_body = _extract_section_body(body, ("Education", "Academic Background"))
    if edu_body:
        edu_sub = re.search(
            r"\\resumeSubheading\s*\{([^}]*)\}\s*\{([^}]*)\}\s*\{([^}]*)\}\s*\{([^}]*)\}",
            edu_body,
            re.DOTALL,
        )
        if edu_sub:
            deg = _strip_latex(edu_sub.group(1))
            date_txt = _strip_latex(edu_sub.group(2))
            univ = _strip_latex(edu_sub.group(3))
            if deg:
                extracted["highest_education"] = deg
            if univ:
                extracted["university"] = univ
            yr_m = re.search(r"(20\d{2}|19\d{2})", date_txt)
            if yr_m:
                extracted["graduation_year"] = int(yr_m.group(1))
        else:
            plain_edu = _strip_latex(edu_body)
            yr_m = re.search(r"(20\d{2}|19\d{2})", plain_edu)
            if yr_m:
                extracted["graduation_year"] = int(yr_m.group(1))

    # 10. Optional Gemini enrichment for custom LaTeX layouts
    if use_ai:
        client = _get_gemini_client()
        if client is not None and types is not None:
            try:
                prompt = f"""Extract structured candidate profile fields from this LaTeX resume.
Only extract facts explicitly present in the resume; leave missing fields empty or null.

LATEX RESUME:
{tex_content[:9000]}
"""
                model_name = os.environ.get("GEMINI_MODEL", Config.GEMINI_MODEL)
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.0,
                        response_mime_type="application/json",
                        response_schema=ParsedCandidateSchema,
                    ),
                )
                parsed = response.parsed
                if parsed is None and getattr(response, "text", None):
                    parsed = ParsedCandidateSchema(**json.loads(response.text))
                if parsed is not None:
                    ai_data = parsed.model_dump()
                    for k, v in ai_data.items():
                        if v not in (None, "", []):
                            if k not in extracted or (k == "city" and not extracted.get("city")):
                                extracted[k] = v
            except Exception:
                pass

    return extracted
