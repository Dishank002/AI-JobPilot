"""Gemini-powered form & Naukri chatbot question solver grounded in profile.json."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from pydantic import BaseModel, Field

from config import Config

try:
    from google import genai
    from google.genai import types
except ImportError:  # pragma: no cover
    genai = None
    types = None


class FieldAnswer(BaseModel):
    """Single answered form field."""

    field_id: str
    answer: str = Field(description="Exact text value or exact option label to fill/select.")


class FormBatchResponse(BaseModel):
    """Structured response for a modal step's form fields."""

    answers: list[FieldAnswer]


class ChatbotAnswerResponse(BaseModel):
    """Structured response for Naukri screening chatbot prompt."""

    answer: str = Field(description="Concise reply to type or select.")
    selected_option: str | None = Field(
        default=None,
        description="Exact option string if options were provided and one matches.",
    )


def _get_gemini_client() -> Any | None:
    api_key = os.environ.get("GEMINI_API_KEY", Config.GEMINI_API_KEY).strip()
    if not api_key or api_key == "your_gemini_api_key_here" or genai is None:
        return None
    return genai.Client(api_key=api_key)


def _norm(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _pick_best_option(desired: str, options: list[str]) -> str | None:
    """Match desired answer against available dropdown/radio options cleanly."""
    if not options:
        return None
    d_norm = _norm(desired)
    for opt in options:
        if _norm(opt) == d_norm:
            return opt
    for opt in options:
        o_norm = _norm(opt)
        if d_norm and (d_norm in o_norm or o_norm in d_norm):
            return opt
    return None


def _rule_based_answer(
    label: str,
    field_type: str,
    options: list[str],
    profile: dict[str, Any],
) -> str | None:
    """Deterministic lookup against profile.json and custom hr_qa before calling LLM."""
    q = _norm(label)
    cand = profile.get("candidate", {})

    # 1. Exact/substring match in custom HR Q&A bank
    for item in profile.get("hr_qa", []):
        hq = _norm(item.get("question"))
        ans = str(item.get("answer", "")).strip()
        if hq and ans and (hq in q or q in hq):
            if options:
                matched = _pick_best_option(ans, options)
                if matched:
                    return matched
            else:
                return ans

    # 2. Direct candidate profile mappings
    direct_rules: list[tuple[tuple[str, ...], str]] = [
        (("first name",), str(cand.get("first_name", ""))),
        (("last name", "surname"), str(cand.get("last_name", ""))),
        (("full name", "your name"), str(cand.get("full_name", ""))),
        (("email",), str(cand.get("email", ""))),
        (("phone", "mobile", "contact number"), str(cand.get("phone", ""))),
        (("country code",), str(cand.get("phone_country_code", "+91"))),
        (("city", "location", "current location"), str(cand.get("city", ""))),
        (("linkedin",), str(cand.get("linkedin_url", ""))),
        (("github",), str(cand.get("github_url", ""))),
        (("portfolio", "website"), str(cand.get("portfolio_url", ""))),
        (("current ctc", "current salary", "current compensation"), str(cand.get("current_ctc_lpa", ""))),
        (("expected ctc", "expected salary", "desired salary"), str(cand.get("expected_ctc_lpa", ""))),
        (("notice period", "how soon can you join"), str(cand.get("notice_period_days", ""))),
        (("total experience", "years of experience", "overall experience"), str(cand.get("years_of_experience", ""))),
        (("require sponsorship", "visa sponsorship", "need sponsorship"), "No"),
        (("authorized to work", "legally authorized", "eligible to work"), "Yes"),
        (("willing to relocate", "relocate", "commute"), "Yes" if cand.get("willing_to_relocate", True) else "No"),
    ]

    for keywords, value in direct_rules:
        if not value:
            continue
        if any(kw in q for kw in keywords):
            if options:
                matched = _pick_best_option(value, options)
                if matched:
                    return matched
            elif field_type == "number":
                nums = re.findall(r"\d+(?:\.\d+)?", value)
                if nums:
                    return nums[0]
            else:
                return value

    return None


def solve_form_fields(
    fields: list[dict[str, Any]],
    job_context: dict[str, str],
    profile: dict[str, Any],
) -> dict[str, str]:
    """
    Solve screening form fields using deterministic profile rules + Gemini structured output.
    Returns mapping { field_id: answer_string }.
    """
    resolved: dict[str, str] = {}
    unresolved: list[dict[str, Any]] = []

    for field in fields:
        fid = str(field["field_id"])
        label = str(field.get("label", ""))
        ftype = str(field.get("field_type", "text"))
        options = [str(o) for o in field.get("options", []) if str(o).strip()]

        fast = _rule_based_answer(label, ftype, options, profile)
        if fast is not None:
            resolved[fid] = fast
        else:
            unresolved.append(field)

    if not unresolved:
        return resolved

    client = _get_gemini_client()
    if client is not None and types is not None:
        try:
            prompt = f"""You are filling out a job application screening form on behalf of the candidate.
Answer each unresolved field accurately, concisely, and strictly grounded in the candidate profile below.

TARGET JOB:
Title: {job_context.get('title', '')}
Company: {job_context.get('company', '')}

CANDIDATE PROFILE:
{json.dumps(profile.get('candidate', {}), indent=2)}

HR Q&A REFERENCE:
{json.dumps(profile.get('hr_qa', []), indent=2)}

FORM FIELDS TO ANSWER:
{json.dumps(unresolved, indent=2)}

RULES:
1. If `options` is non-empty, `answer` MUST be copied verbatim from one of the strings in `options`.
2. If `field_type` is "number", return ONLY a plain integer or decimal number (e.g., "5", "30").
3. Never leave a required field blank. If the question asks about years of experience with a skill listed in the profile, give a realistic integer <= total years_of_experience; if unfamiliar, give "1" or "0".
"""
            model_name = os.environ.get("GEMINI_MODEL", Config.GEMINI_MODEL)
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    response_mime_type="application/json",
                    response_schema=FormBatchResponse,
                ),
            )
            parsed = response.parsed
            if parsed is None and getattr(response, "text", None):
                parsed = FormBatchResponse(**json.loads(response.text))
            if parsed is not None:
                field_map = {str(f["field_id"]): f for f in unresolved}
                for item in parsed.answers:
                    fid = str(item.field_id)
                    raw_ans = str(item.answer).strip()
                    fmeta = field_map.get(fid, {})
                    opts = [str(o) for o in fmeta.get("options", []) if str(o).strip()]
                    if opts:
                        matched = _pick_best_option(raw_ans, opts)
                        resolved[fid] = matched if matched else opts[0]
                    else:
                        resolved[fid] = raw_ans
        except Exception:
            pass

    # Deterministic fallback for anything still unanswered
    cand = profile.get("candidate", {})
    for field in unresolved:
        fid = str(field["field_id"])
        if fid in resolved and resolved[fid]:
            continue
        ftype = str(field.get("field_type", "text"))
        options = [str(o) for o in field.get("options", []) if str(o).strip()]
        if options:
            yes_opt = _pick_best_option("Yes", options)
            resolved[fid] = yes_opt if yes_opt else options[0]
        elif ftype == "number":
            resolved[fid] = str(cand.get("years_of_experience", 2))
        else:
            resolved[fid] = "Yes"

    return resolved


def solve_chatbot_question(
    question_text: str,
    options: list[str],
    history: list[dict[str, str]],
    job_context: dict[str, str],
    profile: dict[str, Any],
) -> dict[str, str | None]:
    """Answer a Naukri slide-out screening chatbot prompt."""
    clean_opts = [o.strip() for o in options if o and o.strip()]
    fast = _rule_based_answer(question_text, "text", clean_opts, profile)
    if fast is not None:
        return {
            "answer": fast,
            "selected_option": fast if clean_opts else None,
        }

    client = _get_gemini_client()
    if client is not None and types is not None:
        try:
            prompt = f"""You are answering a recruiter screening chatbot on Naukri.com for the candidate.

JOB: {job_context.get('title', '')} at {job_context.get('company', '')}
CANDIDATE PROFILE:
{json.dumps(profile.get('candidate', {}), indent=2)}
HR Q&A:
{json.dumps(profile.get('hr_qa', []), indent=2)}
RECENT CHAT HISTORY:
{json.dumps(history[-6:], indent=2)}

CURRENT QUESTION: {question_text}
CLICKABLE OPTIONS (if any): {json.dumps(clean_opts)}

RULES:
- Be concise (1 sentence max or a plain number/Yes/No).
- If CLICKABLE OPTIONS is non-empty, set `selected_option` to the exact matching option string and `answer` to the same value.
"""
            model_name = os.environ.get("GEMINI_MODEL", Config.GEMINI_MODEL)
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    response_mime_type="application/json",
                    response_schema=ChatbotAnswerResponse,
                ),
            )
            parsed = response.parsed
            if parsed is None and getattr(response, "text", None):
                parsed = ChatbotAnswerResponse(**json.loads(response.text))
            if parsed is not None:
                selected = parsed.selected_option
                if clean_opts:
                    selected = _pick_best_option(selected or parsed.answer, clean_opts) or clean_opts[0]
                return {
                    "answer": selected or parsed.answer.strip(),
                    "selected_option": selected,
                }
        except Exception:
            pass

    if clean_opts:
        yes_opt = _pick_best_option("Yes", clean_opts) or clean_opts[0]
        return {"answer": yes_opt, "selected_option": yes_opt}
    return {"answer": str(profile.get("candidate", {}).get("years_of_experience", "3")), "selected_option": None}


class RelatedRolesResponse(BaseModel):
    """Structured related job title expansions for search queries."""

    queries: list[str] = Field(
        description="List of related job title search strings, keeping the original designations first."
    )


_ROLE_FAMILY_FALLBACK: dict[str, list[str]] = {
    "software developer": ["Software Engineer", "Backend Developer", "Full Stack Developer"],
    "software engineer": ["Software Developer", "Backend Engineer", "Full Stack Engineer"],
    "python developer": ["Python Engineer", "Backend Python Developer", "FastAPI Developer"],
    "ai engineer": ["Machine Learning Engineer", "Generative AI Engineer", "LLM Engineer"],
    "ml engineer": ["Machine Learning Engineer", "AI Engineer", "Data Scientist"],
    "machine learning engineer": ["AI Engineer", "Deep Learning Engineer", "Data Scientist"],
    "full stack developer": ["Full Stack Engineer", "Software Developer", "React Node Developer"],
    "frontend developer": ["React Developer", "UI Developer", "Frontend Engineer"],
    "backend developer": ["Backend Engineer", "Software Engineer", "API Developer"],
    "data scientist": ["Machine Learning Engineer", "AI Engineer", "Data Analyst"],
}


def expand_related_designations(
    designations: list[str],
    profile: dict[str, Any],
    max_queries: int = 6,
) -> list[str]:
    """Expand up to 3 user designations into original + related job search queries."""
    cleaned = [d.strip() for d in designations if d and d.strip()][:3]
    if not cleaned:
        fallback_kw = str(profile.get("search_filters", {}).get("keywords") or "Software Developer").strip()
        cleaned = [fallback_kw]

    results: list[str] = []
    seen: set[str] = set()

    def _add(q: str) -> None:
        t = " ".join(q.strip().split())
        if t and t.lower() not in seen and len(results) < max_queries:
            seen.add(t.lower())
            results.append(t)

    for d in cleaned:
        _add(d)

    client = _get_gemini_client()
    if client is not None and types is not None:
        try:
            prompt = f"""Generate closely related job search designations for a candidate targeting these roles:
{json.dumps(cleaned)}

Candidate Skills: {json.dumps((profile.get('candidate', {}).get('skills') or [])[:15])}

Return up to {max_queries} concise job title search queries (including the exact originals first) so job portals return relevant related roles as well (e.g., for "Python Developer" include "Backend Engineer" or "AI Engineer" if aligned with skills).
"""
            model_name = os.environ.get("GEMINI_MODEL", Config.GEMINI_MODEL)
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.2,
                    response_mime_type="application/json",
                    response_schema=RelatedRolesResponse,
                ),
            )
            parsed = response.parsed
            if parsed is None and getattr(response, "text", None):
                parsed = RelatedRolesResponse(**json.loads(response.text))
            if parsed is not None:
                for q in parsed.queries:
                    _add(q)
                return results
        except Exception:
            pass

    for d in cleaned:
        for related in _ROLE_FAMILY_FALLBACK.get(d.lower(), []):
            _add(related)
        if "developer" in d.lower():
            _add(d.lower().replace("developer", "engineer").title())
        elif "engineer" in d.lower():
            _add(d.lower().replace("engineer", "developer").title())

    return results
