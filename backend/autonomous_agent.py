"""Fault-tolerant Playwright Autonomous Job Application Worker & Manual Login Manager."""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from config import CHROME_PROFILE_DIR, Config, PROFILE_JSON, SCREENSHOTS_DIR
from latex_service import tailor_and_compile_resume
from models import (
    AgentLog,
    Job,
    db,
    get_today_applied_count,
    is_duplicate_job,
    local_today_str,
    normalize_job_url,
    normalize_text,
)
from question_solver import expand_related_designations, solve_chatbot_question, solve_form_fields

try:
    from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError, sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None
    PlaywrightTimeoutError = Exception
    Page = Any


# Global lock protecting ./storage/chrome_profile so Manual Login and Autopilot never collide.
browser_lock = threading.Lock()

CAPTCHA_HINTS = (
    "verify you are human",
    "security verification",
    "let's do a quick security check",
    "recaptcha",
    "hcaptcha",
    "cloudflare",
    "enter otp",
    "one-time password",
    "unusual activity",
    "puzzle",
)


def load_profile() -> dict[str, Any]:
    """Load candidate profile, filters, limits, and HR Q&A from storage/profile.json."""
    if not PROFILE_JSON.exists():
        return {"candidate": {}, "search_filters": {}, "safety_limits": {}, "hr_qa": []}
    return json.loads(PROFILE_JSON.read_text(encoding="utf-8"))


class AgentController:
    """Singleton controller managing Manual Login browser sessions and Autopilot worker threads."""

    def __init__(self) -> None:
        self.app = None
        self._state_lock = threading.Lock()

        self.is_running: bool = False
        self.manual_login_active: bool = False
        self.active_portal: str | None = None
        self.current_task: str = "Idle"
        self.daily_cap_override: int | None = None
        self.designations_override: list[str] | None = None
        self.include_related_roles: bool = True

        self._stop_event = threading.Event()
        self._login_stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._login_thread: threading.Thread | None = None
        self._pending_login_urls: list[str] = []
        self._login_chrome_exe: str | None = None

    def init_app(self, flask_app: Any) -> None:
        self.app = flask_app

    def log(self, message: str, level: str = "INFO", portal: str | None = None, job_id: int | None = None) -> None:
        """Persist a structured log entry into SQLite for live UI polling."""
        if self.app is None:
            return
        try:
            with self.app.app_context():
                entry = AgentLog(
                    level=level,
                    portal=portal,
                    message=message,
                    job_id=job_id,
                    created_at=datetime.now(),
                )
                db.session.add(entry)
                db.session.commit()
        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass

    def get_status(self) -> dict[str, Any]:
        """Return live agent state for header bar & AutopilotControl."""
        with self._state_lock:
            self._reconcile_stale_locks()
        profile = load_profile()
        default_cap = int(profile.get("safety_limits", {}).get("daily_cap", Config.DEFAULT_DAILY_CAP))
        effective_cap = self.daily_cap_override if self.daily_cap_override is not None else default_cap
        return {
            "is_running": self.is_running,
            "manual_login_active": self.manual_login_active,
            "browser_locked": browser_lock.locked(),
            "active_portal": self.active_portal,
            "current_task": self.current_task,
            "daily_cap": effective_cap,
        }

    def _reconcile_stale_locks(self) -> None:
        """Self-heal flags and global lock if a background browser thread exited unexpectedly."""
        login_alive = bool(self._login_thread and self._login_thread.is_alive())
        worker_alive = bool(self._worker_thread and self._worker_thread.is_alive())

        if self.manual_login_active and not login_alive:
            self.manual_login_active = False
            if not worker_alive:
                self.current_task = "Idle"
        if self.is_running and not worker_alive:
            self.is_running = False
            self.active_portal = None
            if not login_alive:
                self.current_task = "Idle"

        if not login_alive and not worker_alive and browser_lock.locked():
            try:
                browser_lock.release()
            except RuntimeError:
                pass

    @staticmethod
    def _portal_urls(portal: str) -> list[str]:
        urls = []
        if portal in ("linkedin", "both"):
            urls.append("https://www.linkedin.com/login")
        if portal in ("naukri", "both"):
            urls.append("https://www.naukri.com/nlogin/login")
        return urls or ["https://www.linkedin.com/login"]

    # ------------------------------------------------------------------
    # Manual Login Browser (Single-Lock Protected)
    # ------------------------------------------------------------------
    def open_manual_login(self, portal: str = "both") -> tuple[bool, str]:
        with self._state_lock:
            self._reconcile_stale_locks()
            if self.is_running:
                return False, "Stop the Autopilot worker before opening the Manual Login browser."

            urls = self._portal_urls(portal)

            # If the Manual Login browser is already open, open the requested portal(s)
            # as new tab(s) in the same persistent Chrome session instead of erroring.
            if self.manual_login_active:
                if self._login_chrome_exe:
                    try:
                        subprocess.Popen(
                            [self._login_chrome_exe, f"--user-data-dir={CHROME_PROFILE_DIR}", *urls]
                        )
                        self.log(f"Opened new login tab(s) for {portal} in active Chrome session.", "INFO", portal=portal)
                        return True, f"Opened new {portal} tab(s) in Chrome."
                    except Exception as exc:
                        return False, f"Failed to open new tab in Chrome: {exc}"
                self._pending_login_urls.extend(urls)
                self.log(f"Queued new login tab(s) for {portal} in active session.", "INFO", portal=portal)
                return True, f"Opening new {portal} tab(s) in Chrome."

            if browser_lock.locked():
                return False, "Chrome profile is locked by another operation. Click Reset Lock or wait a moment."
            if sync_playwright is None and not self._find_chrome_executable():
                return False, "Neither Chrome nor Playwright is available."

            acquired = browser_lock.acquire(blocking=False)
            if not acquired:
                return False, "Could not acquire browser profile lock."

            self.manual_login_active = True
            self.current_task = f"Manual Login ({portal})"
            self._login_stop_event.clear()
            self._pending_login_urls.clear()

            self._login_thread = threading.Thread(
                target=self._run_manual_login,
                args=(portal,),
                name="manual-login-browser",
                daemon=True,
            )
            self._login_thread.start()
            return True, f"Opened persistent Chrome window for {portal} login."

    def close_manual_login(self) -> tuple[bool, str]:
        self._reconcile_stale_locks()
        if not self.manual_login_active and not browser_lock.locked():
            return False, "Manual Login browser is not active."
        self._login_stop_event.set()
        if self._login_thread and self._login_thread.is_alive():
            self._login_thread.join(timeout=8)
        self._reconcile_stale_locks()
        return True, "Manual Login browser closed."

    def force_reset_lock(self) -> tuple[bool, str]:
        """Force-clear stuck manual login / lock state when Chrome was closed externally."""
        self._login_stop_event.set()
        self._stop_event.set()
        if self._login_thread and self._login_thread.is_alive():
            self._login_thread.join(timeout=3)
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=3)

        with self._state_lock:
            self.manual_login_active = False
            self.is_running = False
            self.active_portal = None
            self.current_task = "Idle"
            if browser_lock.locked():
                try:
                    browser_lock.release()
                except RuntimeError:
                    pass
        self._cleanup_profile_lockfiles()
        self.log("Browser profile lock force-reset by user.", "WARNING")
        return True, "Browser lock reset. You can open the login browser now."

    def _find_chrome_executable(self) -> str | None:
        """Locate system Google Chrome executable for CDP-free manual login."""
        candidates = [
            shutil.which("chrome"),
            shutil.which("google-chrome"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            str(Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe"),
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ]
        for path in candidates:
            if path and Path(path).is_file():
                return str(path)
        return None

    def _run_manual_login(self, portal: str) -> None:
        self.log(f"Opening persistent Chrome session for manual login ({portal})...", "INFO", portal=portal)
        urls = self._portal_urls(portal)

        chrome_exe = self._find_chrome_executable()
        try:
            if chrome_exe:
                self._login_chrome_exe = chrome_exe
                CHROME_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
                self._cleanup_profile_lockfiles()
                cmd = [
                    chrome_exe,
                    f"--user-data-dir={CHROME_PROFILE_DIR}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-background-mode",
                    "--start-maximized",
                    *urls,
                ]
                proc = subprocess.Popen(cmd)
                self.log(
                    "Manual login Chrome opened. Sign in to LinkedIn, Naukri, or either account — session is saved automatically to chrome_profile.",
                    "SUCCESS",
                )
                try:
                    while proc.poll() is None and not self._login_stop_event.is_set():
                        self._login_stop_event.wait(0.4)
                finally:
                    if proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=4)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait(timeout=2)
                return

            # Fallback to Playwright persistent context if Chrome executable wasn't found directly
            with sync_playwright() as p:
                context = self._launch_browser_context(p)
                context_closed = threading.Event()
                try:
                    context.on("close", lambda *_: context_closed.set())
                except Exception:
                    pass
                try:
                    page = context.pages[0] if context.pages else context.new_page()
                    page.goto(urls[0], wait_until="domcontentloaded", timeout=30000)
                    for extra_url in urls[1:]:
                        extra_page = context.new_page()
                        extra_page.goto(extra_url, wait_until="domcontentloaded", timeout=30000)

                    self.log(
                        "Manual login browser is open. Sign in to LinkedIn, Naukri, or either account — session is saved automatically.",
                        "SUCCESS",
                    )

                    while not self._login_stop_event.is_set() and not context_closed.is_set():
                        while self._pending_login_urls:
                            next_url = self._pending_login_urls.pop(0)
                            try:
                                new_tab = context.new_page()
                                new_tab.goto(next_url, wait_until="domcontentloaded", timeout=30000)
                            except Exception:
                                pass

                        try:
                            pages = [pg for pg in context.pages if not pg.is_closed()]
                        except Exception:
                            break
                        if not pages:
                            break
                        try:
                            pages[0].wait_for_timeout(250)
                        except Exception:
                            if context_closed.is_set():
                                break
                            try:
                                if not any(not pg.is_closed() for pg in context.pages):
                                    break
                            except Exception:
                                break
                            time.sleep(0.1)
                finally:
                    try:
                        if not context_closed.is_set():
                            context.close()
                    except Exception:
                        pass
        except Exception as exc:
            self.log(f"Manual login browser error: {exc}", "ERROR")
        finally:
            self._login_chrome_exe = None
            self._pending_login_urls.clear()
            self._cleanup_profile_lockfiles()
            self.manual_login_active = False
            self.current_task = "Idle"
            if browser_lock.locked():
                try:
                    browser_lock.release()
                except RuntimeError:
                    pass
            self.log("Manual login session closed and Chrome profile lock released.", "INFO")

    # ------------------------------------------------------------------
    # Autopilot Worker Lifecycle
    # ------------------------------------------------------------------
    def start(
        self,
        portals: list[str] | None = None,
        daily_cap: int | None = None,
        designations: list[str] | None = None,
        include_related: bool = True,
    ) -> tuple[bool, str]:
        with self._state_lock:
            self._reconcile_stale_locks()
            if self.is_running:
                return False, "Autopilot is already running."
            if self.manual_login_active or browser_lock.locked():
                return False, "Manual Login browser is currently open. Close it first so the Chrome profile does not collide."
            if sync_playwright is None:
                return False, "Playwright is not installed."

            selected_portals = [p for p in (portals or ["linkedin", "naukri"]) if p in ("linkedin", "naukri")]
            if not selected_portals:
                return False, "Select at least one portal (LinkedIn or Naukri)."

            cleaned_designations = [d.strip() for d in (designations or []) if d and d.strip()][:3]
            if cleaned_designations:
                try:
                    prof = load_profile()
                    sf = prof.setdefault("search_filters", {})
                    sf["designations"] = cleaned_designations
                    sf["keywords"] = cleaned_designations[0]
                    sf["include_related_roles"] = bool(include_related)
                    PROFILE_JSON.write_text(json.dumps(prof, indent=2), encoding="utf-8")
                except Exception:
                    pass

            acquired = browser_lock.acquire(blocking=False)
            if not acquired:
                return False, "Could not acquire Chrome profile lock."

            self.is_running = True
            self.daily_cap_override = daily_cap
            self.designations_override = cleaned_designations or None
            self.include_related_roles = bool(include_related)
            self._stop_event.clear()
            self.current_task = "Starting Autopilot..."

            self._worker_thread = threading.Thread(
                target=self._run_autopilot,
                args=(selected_portals, daily_cap),
                name="autopilot-worker",
                daemon=True,
            )
            self._worker_thread.start()
            return True, f"Autopilot started for: {', '.join(selected_portals)}"

    def stop(self) -> tuple[bool, str]:
        if not self.is_running and not self.manual_login_active:
            return False, "Agent is already idle."
        if self.manual_login_active:
            self._login_stop_event.set()
        if self.is_running:
            self._stop_event.set()
            self.current_task = "Stopping gracefully..."
            self.log("Stop requested — finishing current step and closing browser cleanly.", "WARNING")
        return True, "Stop signal sent."

    def shutdown(self) -> None:
        """Called during Flask exit / SIGINT / SIGTERM to ensure clean teardown."""
        self._stop_event.set()
        self._login_stop_event.set()
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=8)
        if self._login_thread and self._login_thread.is_alive():
            self._login_thread.join(timeout=5)

    # ------------------------------------------------------------------
    # Browser & Utility Helpers
    # ------------------------------------------------------------------
    def _cleanup_profile_lockfiles(self) -> None:
        for lock_name in ("SingletonLock", "SingletonCookie", "SingletonSocket", "lockfile"):
            lock_path = CHROME_PROFILE_DIR / lock_name
            if lock_path.exists():
                try:
                    lock_path.unlink()
                except OSError:
                    pass

    def _launch_browser_context(self, playwright_inst: Any):
        CHROME_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        self._cleanup_profile_lockfiles()
        return playwright_inst.chromium.launch_persistent_context(
            user_data_dir=str(CHROME_PROFILE_DIR),
            headless=False,
            channel="chrome",
            chromium_sandbox=True,
            ignore_default_args=["--enable-automation", "--no-sandbox"],
            no_viewport=True,
            args=[
                "--start-maximized",
                "--disable-blink-features=AutomationControlled",
            ],
        )

    def _sleep_interruptible(self, seconds: float) -> bool:
        """Sleep in 0.5s slices so Stop takes effect quickly. Returns False if stopped."""
        deadline = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < deadline:
            if self._stop_event.is_set():
                return False
            time.sleep(min(0.5, max(0.05, deadline - time.monotonic())))
        return not self._stop_event.is_set()

    def _human_click_delay(self, profile: dict[str, Any]) -> bool:
        limits = profile.get("safety_limits", {})
        lo = float(limits.get("min_click_delay_sec", 1))
        hi = float(limits.get("max_click_delay_sec", 3))
        return self._sleep_interruptible(random.uniform(lo, max(lo, hi)))

    def _human_app_delay(self, profile: dict[str, Any]) -> bool:
        limits = profile.get("safety_limits", {})
        lo = float(limits.get("min_delay_between_apps_sec", 8))
        hi = float(limits.get("max_delay_between_apps_sec", 20))
        delay = random.uniform(lo, max(lo, hi))
        self.log(f"Cooldown delay: waiting {delay:.1f}s before next application...", "INFO")
        return self._sleep_interruptible(delay)

    def _capture_screenshot(self, page: Page, prefix: str) -> str | None:
        try:
            SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
            safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", prefix).strip("_")[:45] or "shot"
            filename = f"{safe}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            out_path = SCREENSHOTS_DIR / filename
            page.screenshot(path=str(out_path), full_page=False)
            return str(out_path)
        except Exception:
            return None

    def _has_captcha_or_otp(self, page: Page) -> str | None:
        """Detect anti-bot CAPTCHAs or OTP gates on the current page."""
        try:
            iframe_hit = page.locator(
                "iframe[src*='recaptcha'], iframe[src*='hcaptcha'], iframe[src*='turnstile'], iframe[src*='captcha']"
            ).count()
            if iframe_hit > 0:
                return "CAPTCHA challenge iframe detected"

            body_text = (page.inner_text("body") or "").lower()
            for hint in CAPTCHA_HINTS:
                if hint in body_text:
                    return f"Security/OTP/CAPTCHA prompt detected ('{hint}')"
        except Exception:
            pass
        return None

    def _record_job(
        self,
        *,
        portal: str,
        job_url: str,
        company: str,
        title: str,
        location: str,
        status: str,
        job_description: str = "",
        external_url: str | None = None,
        tailored_tex_path: str | None = None,
        tailored_pdf_path: str | None = None,
        screenshot_path: str | None = None,
        match_summary: str = "",
        notes: str = "",
    ) -> int | None:
        """Persist job outcome to SQLite safely and return the Job row ID."""
        norm_url = normalize_job_url(job_url)
        if not norm_url:
            return None
        with self.app.app_context():
            existing = is_duplicate_job(norm_url, company, title)
            if existing is not None:
                return existing.id

            now = datetime.now()
            job = Job(
                portal=portal,
                job_url=norm_url,
                external_url=external_url,
                company=company.strip() or "Unknown Company",
                title=title.strip() or "Unknown Role",
                company_norm=normalize_text(company),
                title_norm=normalize_text(title),
                location=location.strip(),
                job_description=job_description[:12000],
                status=status,
                tailored_tex_path=tailored_tex_path,
                tailored_pdf_path=tailored_pdf_path,
                screenshot_path=screenshot_path,
                match_summary=match_summary,
                notes=notes,
                applied_date=local_today_str() if status == "APPLIED" else None,
                applied_at=now if status == "APPLIED" else None,
                created_at=now,
                updated_at=now,
            )
            db.session.add(job)
            db.session.commit()
            return job.id

    def _is_blacklisted(self, company: str, profile: dict[str, Any]) -> bool:
        blacklist = profile.get("search_filters", {}).get("blacklist_companies", [])
        c_norm = normalize_text(company)
        return any(normalize_text(b) and normalize_text(b) in c_norm for b in blacklist)

    def _check_daily_cap_reached(self, daily_cap: int) -> bool:
        with self.app.app_context():
            return get_today_applied_count() >= daily_cap

    # ------------------------------------------------------------------
    # Main Autopilot Loop
    # ------------------------------------------------------------------
    def _run_autopilot(self, portals: list[str], daily_cap_override: int | None) -> None:
        profile = load_profile()
        daily_cap = int(
            daily_cap_override
            if daily_cap_override is not None
            else profile.get("safety_limits", {}).get("daily_cap", Config.DEFAULT_DAILY_CAP)
        )
        self.log(f"Autopilot started (Portals: {', '.join(portals)}, Daily Cap: {daily_cap}).", "INFO")

        try:
            if self._check_daily_cap_reached(daily_cap):
                self.log(f"Daily cap of {daily_cap} applications already reached for today. Stopping.", "WARNING")
                return

            with sync_playwright() as p:
                context = self._launch_browser_context(p)
                try:
                    for portal in portals:
                        if self._stop_event.is_set() or self._check_daily_cap_reached(daily_cap):
                            break
                        self.active_portal = portal
                        profile = load_profile()  # Refresh profile before each portal
                        if portal == "linkedin":
                            self._run_linkedin(context, profile, daily_cap)
                        elif portal == "naukri":
                            self._run_naukri(context, profile, daily_cap)
                finally:
                    try:
                        context.close()
                    except Exception:
                        pass
        except Exception as exc:
            self.log(f"Autopilot fatal error: {exc}", "ERROR")
        finally:
            self.is_running = False
            self.active_portal = None
            self.current_task = "Idle"
            if browser_lock.locked():
                try:
                    browser_lock.release()
                except RuntimeError:
                    pass
            self.log("Autopilot stopped cleanly and Chrome profile lock released.", "INFO")

    def _get_search_queries(self, profile: dict[str, Any]) -> list[str]:
        filters = profile.get("search_filters", {})
        base = self.designations_override or filters.get("designations") or []
        if not base:
            kw = str(filters.get("keywords") or "Software Developer").strip()
            base = [kw] if kw else ["Software Developer"]
        base = [str(d).strip() for d in base if str(d).strip()][:3]
        include_related = (
            self.include_related_roles
            if self.designations_override is not None
            else bool(filters.get("include_related_roles", True))
        )
        if include_related:
            return expand_related_designations(base, profile, max_queries=6)
        return base

    # ------------------------------------------------------------------
    # LinkedIn Runner
    # ------------------------------------------------------------------
    def _run_linkedin(self, context: Any, profile: dict[str, Any], daily_cap: int) -> None:
        self.current_task = "Scanning LinkedIn Jobs..."
        filters = profile.get("search_filters", {})
        search_queries = self._get_search_queries(profile)
        locations = (filters.get("locations") or ["India"])[:5]
        max_jobs = int(filters.get("max_jobs_per_portal", 15))
        max_steps = int(profile.get("safety_limits", {}).get("max_modal_steps", Config.MAX_MODAL_STEPS))

        work_modes = [m.lower() for m in (filters.get("work_modes") or [])]
        if not work_modes and filters.get("remote_only"):
            work_modes = ["remote"]
        wt_map = {"onsite": "1", "remote": "2", "hybrid": "3"}
        wt_codes = [wt_map[m] for m in work_modes if m in wt_map]

        page = context.pages[0] if context.pages else context.new_page()
        processed_total = 0

        search_pairs = [(q, loc) for q in search_queries for loc in locations]
        for keywords, location in search_pairs:
            if self._stop_event.is_set() or processed_total >= max_jobs or self._check_daily_cap_reached(daily_cap):
                break

            search_url = (
                f"https://www.linkedin.com/jobs/search/?keywords={quote_plus(keywords)}"
                f"&location={quote_plus(location)}"
            )
            if filters.get("easy_apply_only"):
                search_url += "&f_AL=true"
            if wt_codes and len(wt_codes) < 3:
                search_url += f"&f_WT={','.join(wt_codes)}"

            self.log(f"Navigating to LinkedIn search: {keywords} ({location})", "INFO", portal="linkedin")
            try:
                page.goto(search_url, wait_until="domcontentloaded", timeout=35000)
            except Exception as exc:
                self.log(f"Failed to load LinkedIn Jobs ({keywords} / {location}): {exc}", "ERROR", portal="linkedin")
                continue

            if not self._sleep_interruptible(2.0):
                return

            # Verify session is authenticated
            current_url = page.url.lower()
            if any(tok in current_url for tok in ("/login", "/uas/login", "/checkpoint", "authwall")):
                shot = self._capture_screenshot(page, "linkedin_login_required")
                self.log(
                    f"LinkedIn requires manual sign-in or security verification (screenshot: {Path(shot).name if shot else 'n/a'}). Use 'Open Login Browser' first.",
                    "WARNING",
                    portal="linkedin",
                )
                return

            captcha_reason = self._has_captcha_or_otp(page)
            if captcha_reason:
                self._capture_screenshot(page, "linkedin_captcha")
                self.log(f"LinkedIn halted: {captcha_reason}", "WARNING", portal="linkedin")
                return

            card_wait_selector = (
                "li.scaffold-layout__list-item, div[data-job-id], li[data-occludable-job-id], "
                "li.jobs-search-results__list-item, div.job-card-container, a[href*='/jobs/view/']"
            )
            try:
                page.wait_for_selector(card_wait_selector, timeout=12000)
            except Exception:
                pass

            # Gently scroll list container so Ember renders job cards
            try:
                list_pane = page.locator("div.jobs-search-results-list, ul.scaffold-layout__list-container").first
                if list_pane.count() > 0:
                    list_pane.evaluate("el => { el.scrollTop = 400; el.scrollTop = 0; }")
                    self._sleep_interruptible(1.0)
            except Exception:
                pass

            card_selectors = [
                "li.scaffold-layout__list-item[data-occludable-job-id]",
                "li.scaffold-layout__list-item",
                "div.job-card-container[data-job-id]",
                "div[data-job-id]",
                "li.jobs-search-results__list-item",
                "div.job-card-container",
                "li[data-occludable-job-id]",
            ]
            cards = None
            for sel in card_selectors:
                loc = page.locator(sel)
                if loc.count() > 0:
                    cards = loc
                    break

            if cards is None or cards.count() == 0:
                shot = self._capture_screenshot(page, "linkedin_no_cards")
                self.log(
                    f"No LinkedIn job cards found for '{keywords}' in {location} (url: {page.url}, shot: {Path(shot).name if shot else 'n/a'}).",
                    "WARNING",
                    portal="linkedin",
                )
                continue

            total_cards = min(cards.count(), max_jobs * 2)
            for idx in range(total_cards):
                if self._stop_event.is_set() or processed_total >= max_jobs:
                    break
                if self._check_daily_cap_reached(daily_cap):
                    self.log(f"Daily cap ({daily_cap}) reached — stopping LinkedIn queue.", "WARNING", portal="linkedin")
                    return

                card = cards.nth(idx)
                try:
                    card.scroll_into_view_if_needed(timeout=4000)
                except Exception:
                    pass

                # Extract card metadata safely across old & new LinkedIn DOMs
                title = self._first_text(
                    card,
                    [
                        "a.job-card-list__title--link span[aria-hidden='true']",
                        "a.job-card-list__title--link",
                        "a.job-card-list__title",
                        ".artdeco-entity-lockup__title a",
                        ".artdeco-entity-lockup__title",
                        "strong",
                    ],
                ) or "Unknown Role"
                company = self._first_text(
                    card,
                    [
                        ".artdeco-entity-lockup__subtitle span",
                        ".job-card-container__primary-description",
                        ".artdeco-entity-lockup__subtitle",
                    ],
                ) or "Unknown Company"
                loc_text = self._first_text(
                    card,
                    [
                        ".job-card-container__metadata-wrapper li",
                        ".artdeco-entity-lockup__caption span",
                        ".artdeco-entity-lockup__caption",
                    ],
                ) or location

                href = ""
                try:
                    link_el = card.locator("a[href*='/jobs/view/']").first
                    if link_el.count() > 0:
                        href = link_el.get_attribute("href") or ""
                except Exception:
                    pass
                if href.startswith("/"):
                    href = f"https://www.linkedin.com{href}"
                if not href:
                    try:
                        jid = card.get_attribute("data-occludable-job-id") or card.get_attribute("data-job-id") or ""
                        if jid and jid.strip().isdigit():
                            href = f"https://www.linkedin.com/jobs/view/{jid.strip()}/"
                    except Exception:
                        pass

                if self._is_blacklisted(company, profile):
                    self.log(f"Skipping blacklisted company: {company} ({title})", "INFO", portal="linkedin")
                    if href:
                        self._record_job(
                            portal="linkedin",
                            job_url=href,
                            company=company,
                            title=title,
                            location=loc_text,
                            status="SKIPPED",
                            notes="Company is on blacklist.",
                        )
                    continue

                if href:
                    with self.app.app_context():
                        if is_duplicate_job(href, company, title):
                            continue

                # Click card to load full details pane
                try:
                    click_target = card.locator("a[href*='/jobs/view/']").first
                    if click_target.count() > 0:
                        click_target.click(timeout=5000)
                    else:
                        card.click(timeout=5000)
                except Exception:
                    continue

                try:
                    page.wait_for_selector(
                        "button.jobs-apply-button, button[aria-label*='Easy Apply'], a.jobs-apply-button, div.jobs-description__content",
                        timeout=4500,
                    )
                except Exception:
                    pass

                if not self._human_click_delay(profile):
                    return

                job_url = normalize_job_url(href or page.url)
                with self.app.app_context():
                    if is_duplicate_job(job_url, company, title):
                        continue

                jd_text = self._first_text(
                    page,
                    ["div.jobs-description__content", "div#job-details", "article.jobs-description__container"],
                ) or ""

                # Check if already applied on LinkedIn
                if page.locator("span.artdeco-inline-feedback__message:has-text('Applied'), .jobs-s-apply__application-link").count() > 0:
                    self._record_job(
                        portal="linkedin",
                        job_url=job_url,
                        company=company,
                        title=title,
                        location=loc_text,
                        status="SKIPPED",
                        job_description=jd_text,
                        notes="Already applied previously on LinkedIn.",
                    )
                    continue

                apply_btn = page.locator(
                    "button.jobs-apply-button, button[aria-label*='Easy Apply'], a.jobs-apply-button, a[aria-label*='Apply']"
                ).first
                if apply_btn.count() == 0:
                    self._record_job(
                        portal="linkedin",
                        job_url=job_url,
                        company=company,
                        title=title,
                        location=loc_text,
                        status="SKIPPED",
                        job_description=jd_text,
                        notes="No Apply button found on listing.",
                    )
                    continue

                btn_text = ((apply_btn.inner_text() or "") + " " + (apply_btn.get_attribute("aria-label") or "")).strip()
                is_easy_apply = "easy apply" in btn_text.lower()
                processed_total += 1

                self.current_task = f"Tailoring resume for {company} — {title}"
                self.log(f"Tailoring LaTeX resume for {title} at {company}...", "INFO", portal="linkedin")
                resume_res = tailor_and_compile_resume(title, company, jd_text, profile)
                pdf_path = resume_res["pdf_path"]
                tex_path = resume_res["tex_path"]
                match_summary = resume_res["match_summary"]

                if not is_easy_apply:
                    # External Company Portal routing -> save EXTERNAL_READY and move on immediately
                    external_url = job_url
                    try:
                        with context.expect_page(timeout=6000) as popup_info:
                            apply_btn.click()
                        ext_page = popup_info.value
                        ext_page.wait_for_load_state("domcontentloaded", timeout=8000)
                        external_url = ext_page.url or job_url
                        ext_page.close()
                    except Exception:
                        pass

                    job_id = self._record_job(
                        portal="linkedin",
                        job_url=job_url,
                        external_url=external_url,
                        company=company,
                        title=title,
                        location=loc_text,
                        status="EXTERNAL_READY",
                        job_description=jd_text,
                        tailored_tex_path=tex_path,
                        tailored_pdf_path=pdf_path,
                        match_summary=match_summary,
                        notes="External company application portal detected; tailored PDF ready.",
                    )
                    self.log(
                        f"EXTERNAL_READY: {title} at {company} -> saved external URL & tailored PDF.",
                        "SUCCESS",
                        portal="linkedin",
                        job_id=job_id,
                    )
                    continue

                # LinkedIn Easy Apply Flow
                self.current_task = f"Easy Applying: {company} — {title}"
                try:
                    apply_btn.click()
                except Exception as exc:
                    shot = self._capture_screenshot(page, f"linkedin_open_err_{company}")
                    self._record_job(
                        portal="linkedin",
                        job_url=job_url,
                        company=company,
                        title=title,
                        location=loc_text,
                        status="NEEDS_ATTENTION",
                        job_description=jd_text,
                        tailored_tex_path=tex_path,
                        tailored_pdf_path=pdf_path,
                        screenshot_path=shot,
                        match_summary=match_summary,
                        notes=f"Could not open Easy Apply modal: {exc}",
                    )
                    continue

                if not self._human_click_delay(profile):
                    return

                outcome, reason, shot = self._process_linkedin_easy_apply_modal(
                    page=page,
                    pdf_path=pdf_path,
                    job_context={"title": title, "company": company},
                    profile=profile,
                    max_steps=max_steps,
                )

                job_id = self._record_job(
                    portal="linkedin",
                    job_url=job_url,
                    company=company,
                    title=title,
                    location=loc_text,
                    status=outcome,
                    job_description=jd_text,
                    tailored_tex_path=tex_path,
                    tailored_pdf_path=pdf_path,
                    screenshot_path=shot,
                    match_summary=match_summary,
                    notes=reason,
                )
                level = "SUCCESS" if outcome == "APPLIED" else "WARNING"
                self.log(f"{outcome}: {title} at {company} ({reason})", level, portal="linkedin", job_id=job_id)

                if outcome == "APPLIED":
                    if not self._human_app_delay(profile):
                        return

    def _process_linkedin_easy_apply_modal(
        self,
        *,
        page: Page,
        pdf_path: str,
        job_context: dict[str, str],
        profile: dict[str, Any],
        max_steps: int,
    ) -> tuple[str, str, str | None]:
        """Step through LinkedIn Easy Apply (1-click or multi-step modal) with watchdogs."""
        modal = page.locator("div.jobs-easy-apply-modal, div[role='dialog'].artdeco-modal").first
        try:
            modal.wait_for(state="visible", timeout=2500)
        except Exception:
            pass

        last_signature = ""
        stalled_count = 0

        for step in range(1, max_steps + 1):
            if self._stop_event.is_set():
                self._dismiss_linkedin_modal(page)
                return "NEEDS_ATTENTION", "Stopped by user mid-application.", None

            captcha_reason = self._has_captcha_or_otp(page)
            if captcha_reason:
                shot = self._capture_screenshot(page, f"linkedin_captcha_{job_context['company']}")
                self._dismiss_linkedin_modal(page)
                return "NEEDS_ATTENTION", captcha_reason, shot

            body_lower = (page.inner_text("body") or "").lower()
            if any(ok in body_lower for ok in ("application sent", "your application was sent")):
                shot = self._capture_screenshot(page, f"linkedin_applied_{job_context['company']}")
                self._dismiss_post_apply_dialog(page)
                return "APPLIED", f"Submitted Easy Apply in {step - 1 or 1} step(s).", shot

            if modal.count() == 0:
                break

            # Upload tailored resume PDF if file input is present
            try:
                file_inputs = modal.locator("input[type='file']")
                if file_inputs.count() > 0 and Path(pdf_path).exists():
                    file_inputs.first.set_input_files(pdf_path)
                    self._sleep_interruptible(1.0)
            except Exception:
                pass

            # Extract & solve visible form fields
            fields = self._extract_modal_fields(modal)
            if fields:
                answers = solve_form_fields(fields, job_context, profile)
                self._fill_modal_fields(modal, fields, answers, profile)

            # Check for Submit vs Review vs Next
            submit_btn = modal.locator(
                "button[aria-label*='Submit application'], button:has-text('Submit application'), button:has-text('Submit')"
            ).first
            if submit_btn.count() > 0 and submit_btn.is_visible():
                if not self._human_click_delay(profile):
                    self._dismiss_linkedin_modal(page)
                    return "NEEDS_ATTENTION", "Stopped before submit.", None
                submit_btn.click()
                self._sleep_interruptible(2.5)
                shot = self._capture_screenshot(page, f"linkedin_applied_{job_context['company']}")
                self._dismiss_post_apply_dialog(page)
                return "APPLIED", f"Submitted Easy Apply in {step} step(s).", shot

            next_btn = modal.locator(
                "button[aria-label*='Continue to next step'], button[aria-label*='Review your application'], button:has-text('Next'), button:has-text('Review')"
            ).first
            if next_btn.count() > 0 and next_btn.is_visible():
                sig = f"{step}:{len(fields)}:{(modal.inner_text() or '')[:120]}"
                if sig == last_signature:
                    stalled_count += 1
                else:
                    stalled_count = 0
                    last_signature = sig

                if stalled_count >= 2:
                    shot = self._capture_screenshot(page, f"linkedin_stalled_{job_context['company']}")
                    self._dismiss_linkedin_modal(page)
                    return "NEEDS_ATTENTION", "Form validation stalled on the same modal step.", shot

                if not self._human_click_delay(profile):
                    self._dismiss_linkedin_modal(page)
                    return "NEEDS_ATTENTION", "Stopped mid-modal.", None
                next_btn.click()
                self._sleep_interruptible(1.5)
            else:
                break

        # Watchdog: exceeded 8 steps or unknown modal state
        shot = self._capture_screenshot(page, f"linkedin_watchdog_{job_context['company']}")
        self._dismiss_linkedin_modal(page)
        return "NEEDS_ATTENTION", f"Watchdog triggered: Easy Apply exceeded {max_steps} steps or stalled.", shot

    def _dismiss_linkedin_modal(self, page: Page) -> None:
        try:
            dismiss = page.locator("button[aria-label='Dismiss']").first
            if dismiss.count() > 0 and dismiss.is_visible():
                dismiss.click()
                time.sleep(0.7)
            discard = page.locator("button[data-control-name='discard_application_confirm_btn'], button:has-text('Discard')").first
            if discard.count() > 0 and discard.is_visible():
                discard.click()
                time.sleep(0.5)
        except Exception:
            pass

    def _dismiss_post_apply_dialog(self, page: Page) -> None:
        try:
            done_btn = page.locator("button[aria-label='Dismiss'], button:has-text('Done')").first
            if done_btn.count() > 0 and done_btn.is_visible():
                done_btn.click()
        except Exception:
            pass

    def _extract_modal_fields(self, container: Any) -> list[dict[str, Any]]:
        """Extract visible text, number, textarea, select, and radio group fields inside a modal."""
        fields: list[dict[str, Any]] = []
        try:
            # Standard inputs & textareas
            inputs = container.locator("input:not([type='hidden']):not([type='file']):not([type='radio']):not([type='checkbox']), textarea")
            for i in range(min(inputs.count(), 25)):
                el = inputs.nth(i)
                if not el.is_visible():
                    continue
                val = (el.input_value() or "").strip()
                if val:
                    continue
                el_id = el.get_attribute("id") or f"input_{i}"
                label = self._resolve_field_label(container, el, el_id)
                input_type = (el.get_attribute("type") or "text").lower()
                ftype = "number" if input_type == "number" or "numeric" in (el.get_attribute("inputmode") or "") else "text"
                fields.append({
                    "field_id": f"inp_{i}",
                    "dom_index": i,
                    "kind": "input",
                    "field_type": ftype,
                    "label": label,
                    "options": [],
                })

            # Select dropdowns
            selects = container.locator("select")
            for i in range(min(selects.count(), 15)):
                el = selects.nth(i)
                if not el.is_visible():
                    continue
                el_id = el.get_attribute("id") or f"select_{i}"
                label = self._resolve_field_label(container, el, el_id)
                opts = []
                opt_locs = el.locator("option")
                for j in range(opt_locs.count()):
                    txt = (opt_locs.nth(j).inner_text() or "").strip()
                    if txt and "select an option" not in txt.lower():
                        opts.append(txt)
                if opts:
                    fields.append({
                        "field_id": f"sel_{i}",
                        "dom_index": i,
                        "kind": "select",
                        "field_type": "select",
                        "label": label,
                        "options": opts,
                    })

            # Radio fieldsets
            fieldsets = container.locator("fieldset")
            for i in range(min(fieldsets.count(), 15)):
                fs = fieldsets.nth(i)
                if not fs.is_visible():
                    continue
                if fs.locator("input[type='radio']:checked").count() > 0:
                    continue
                legend = self._first_text(fs, ["legend", "span.fb-dash-form-element__label", "span"]) or f"Choice {i}"
                radio_labels = []
                lbls = fs.locator("label")
                for j in range(lbls.count()):
                    txt = (lbls.nth(j).inner_text() or "").strip()
                    if txt:
                        radio_labels.append(txt)
                if radio_labels:
                    fields.append({
                        "field_id": f"rad_{i}",
                        "dom_index": i,
                        "kind": "radio",
                        "field_type": "radio",
                        "label": legend,
                        "options": radio_labels,
                    })
        except Exception:
            pass
        return fields

    def _fill_modal_fields(
        self,
        container: Any,
        fields: list[dict[str, Any]],
        answers: dict[str, str],
        profile: dict[str, Any],
    ) -> None:
        inputs = container.locator("input:not([type='hidden']):not([type='file']):not([type='radio']):not([type='checkbox']), textarea")
        selects = container.locator("select")
        fieldsets = container.locator("fieldset")

        for f in fields:
            ans = answers.get(f["field_id"])
            if not ans:
                continue
            try:
                kind = f["kind"]
                idx = int(f["dom_index"])
                if kind == "input":
                    inputs.nth(idx).fill(str(ans))
                elif kind == "select":
                    selects.nth(idx).select_option(label=str(ans))
                elif kind == "radio":
                    fs = fieldsets.nth(idx)
                    lbl = fs.locator("label", has_text=str(ans)).first
                    if lbl.count() > 0:
                        lbl.click()
                self._sleep_interruptible(0.4)
            except Exception:
                continue

    # ------------------------------------------------------------------
    # Naukri Runner
    # ------------------------------------------------------------------
    def _run_naukri(self, context: Any, profile: dict[str, Any], daily_cap: int) -> None:
        self.current_task = "Scanning Naukri Jobs..."
        filters = profile.get("search_filters", {})
        search_queries = self._get_search_queries(profile)
        locations = (filters.get("locations") or ["Bengaluru"])[:5]
        max_jobs = int(filters.get("max_jobs_per_portal", 15))
        max_steps = int(profile.get("safety_limits", {}).get("max_modal_steps", Config.MAX_MODAL_STEPS))

        work_modes = [m.lower() for m in (filters.get("work_modes") or [])]
        if not work_modes and filters.get("remote_only"):
            work_modes = ["remote"]
        wfh_map = {"onsite": "0", "remote": "2", "hybrid": "3"}
        wfh_codes = [wfh_map[m] for m in work_modes if m in wfh_map]

        page = context.pages[0] if context.pages else context.new_page()
        processed_total = 0

        search_pairs = [(q, loc) for q in search_queries for loc in locations]
        for keywords, location in search_pairs:
            if self._stop_event.is_set() or processed_total >= max_jobs or self._check_daily_cap_reached(daily_cap):
                break

            kw_slug = re.sub(r"[^a-zA-Z0-9]+", "-", keywords.lower()).strip("-") or "software-engineer"
            loc_slug = re.sub(r"[^a-zA-Z0-9]+", "-", location.lower()).strip("-")
            search_url = f"https://www.naukri.com/{kw_slug}-jobs" + (f"-in-{loc_slug}" if loc_slug else "")
            if wfh_codes and len(wfh_codes) < 3:
                search_url += "?" + "&".join(f"wfhType={c}" for c in wfh_codes)

            self.log(f"Navigating to Naukri search: {search_url}", "INFO", portal="naukri")
            try:
                page.goto(search_url, wait_until="domcontentloaded", timeout=35000)
            except Exception as exc:
                self.log(f"Failed to load Naukri search ({location}): {exc}", "ERROR", portal="naukri")
                continue

            if not self._sleep_interruptible(3.0):
                return

            captcha_reason = self._has_captcha_or_otp(page)
            if captcha_reason:
                self._capture_screenshot(page, "naukri_captcha")
                self.log(f"Naukri halted: {captcha_reason}", "WARNING", portal="naukri")
                return

            cards = page.locator("div.srp-jobtuple-wrapper, article.jobTuple")
            if cards.count() == 0:
                self.log(f"No Naukri job cards detected for {location}.", "WARNING", portal="naukri")
                continue

            for idx in range(min(cards.count(), max_jobs * 2)):
                if self._stop_event.is_set() or processed_total >= max_jobs:
                    break
                if self._check_daily_cap_reached(daily_cap):
                    self.log(f"Daily cap ({daily_cap}) reached — stopping Naukri queue.", "WARNING", portal="naukri")
                    return

                card = cards.nth(idx)
                title_link = card.locator("a.title").first
                if title_link.count() == 0:
                    continue

                title = (title_link.inner_text() or "").strip()
                href = title_link.get_attribute("href") or ""
                company = self._first_text(card, ["a.comp-name", ".comp-dtls-wrap a", ".subTitle"]) or "Unknown Company"
                loc_text = self._first_text(card, [".locWdth", ".loc-wrap span"]) or location

                if not href:
                    continue
                job_url = normalize_job_url(href)

                if self._is_blacklisted(company, profile):
                    self._record_job(
                        portal="naukri",
                        job_url=job_url,
                        company=company,
                        title=title,
                        location=loc_text,
                        status="SKIPPED",
                        notes="Company is on blacklist.",
                    )
                    continue

                with self.app.app_context():
                    if is_duplicate_job(job_url, company, title):
                        continue

                processed_total += 1
                detail_page = context.new_page()
                try:
                    detail_page.goto(href, wait_until="domcontentloaded", timeout=30000)
                    if not self._human_click_delay(profile):
                        return

                    jd_text = self._first_text(
                        detail_page,
                        ["div.styles_JDC__dang-inner-html__h0K4t", "section.job-desc", "div.dang-inner-html"],
                    ) or ""

                    # Check login prompt
                    if "nlogin" in detail_page.url.lower():
                        self._capture_screenshot(detail_page, "naukri_login_required")
                        self.log("Naukri requires sign-in. Open Login Browser to authenticate.", "WARNING", portal="naukri")
                        return

                    if detail_page.locator("span:has-text('Applied')").count() > 0 and detail_page.locator("button:has-text('Apply')").count() == 0:
                        self._record_job(
                            portal="naukri",
                            job_url=job_url,
                            company=company,
                            title=title,
                            location=loc_text,
                            status="SKIPPED",
                            job_description=jd_text,
                            notes="Already applied on Naukri.",
                        )
                        continue

                    ext_btn = detail_page.locator("button:has-text('Apply on company site'), a:has-text('Apply on company site')").first
                    direct_btn = detail_page.locator("button#apply-button, button:has-text('Apply')").first

                    if ext_btn.count() == 0 and direct_btn.count() == 0:
                        self._record_job(
                            portal="naukri",
                            job_url=job_url,
                            company=company,
                            title=title,
                            location=loc_text,
                            status="SKIPPED",
                            job_description=jd_text,
                            notes="No Apply button found on Naukri listing.",
                        )
                        continue

                    self.current_task = f"Tailoring resume for {company} — {title}"
                    self.log(f"Tailoring LaTeX resume for {title} at {company}...", "INFO", portal="naukri")
                    resume_res = tailor_and_compile_resume(title, company, jd_text, profile)
                    pdf_path = resume_res["pdf_path"]
                    tex_path = resume_res["tex_path"]
                    match_summary = resume_res["match_summary"]

                    if ext_btn.count() > 0:
                        external_url = job_url
                        try:
                            with context.expect_page(timeout=6000) as popup_info:
                                ext_btn.click()
                            ext_tab = popup_info.value
                            ext_tab.wait_for_load_state("domcontentloaded", timeout=8000)
                            external_url = ext_tab.url or job_url
                            ext_tab.close()
                        except Exception:
                            pass

                        job_id = self._record_job(
                            portal="naukri",
                            job_url=job_url,
                            external_url=external_url,
                            company=company,
                            title=title,
                            location=loc_text,
                            status="EXTERNAL_READY",
                            job_description=jd_text,
                            tailored_tex_path=tex_path,
                            tailored_pdf_path=pdf_path,
                            match_summary=match_summary,
                            notes="Apply on company site detected; tailored PDF ready.",
                        )
                        self.log(
                            f"EXTERNAL_READY: {title} at {company} -> saved external URL & tailored PDF.",
                            "SUCCESS",
                            portal="naukri",
                            job_id=job_id,
                        )
                        continue

                    # Naukri Direct Apply + Slide-out Chatbot Handler
                    self.current_task = f"Naukri Apply: {company} — {title}"
                    try:
                        upload_inp = detail_page.locator("input[type='file']").first
                        if upload_inp.count() > 0 and Path(pdf_path).exists():
                            upload_inp.set_input_files(pdf_path)
                            self._sleep_interruptible(1.0)
                    except Exception:
                        pass

                    direct_btn.click()
                    if not self._sleep_interruptible(2.0):
                        return

                    outcome, reason, shot = self._process_naukri_chatbot(
                        page=detail_page,
                        pdf_path=pdf_path,
                        job_context={"title": title, "company": company},
                        profile=profile,
                        max_steps=max_steps,
                    )
                    job_id = self._record_job(
                        portal="naukri",
                        job_url=job_url,
                        company=company,
                        title=title,
                        location=loc_text,
                        status=outcome,
                        job_description=jd_text,
                        tailored_tex_path=tex_path,
                        tailored_pdf_path=pdf_path,
                        screenshot_path=shot,
                        match_summary=match_summary,
                        notes=reason,
                    )
                    level = "SUCCESS" if outcome == "APPLIED" else "WARNING"
                    self.log(f"{outcome}: {title} at {company} ({reason})", level, portal="naukri", job_id=job_id)

                    if outcome == "APPLIED":
                        if not self._human_app_delay(profile):
                            return

                except Exception as exc:
                    shot = self._capture_screenshot(detail_page, f"naukri_err_{company}")
                    self.log(f"Naukri error on {title} at {company}: {exc}", "ERROR", portal="naukri")
                    self._record_job(
                        portal="naukri",
                        job_url=job_url,
                        company=company,
                        title=title,
                        location=loc_text,
                        status="NEEDS_ATTENTION",
                        screenshot_path=shot,
                        notes=f"Exception during Naukri apply: {exc}",
                    )
                finally:
                    try:
                        detail_page.close()
                    except Exception:
                        pass

    def _process_naukri_chatbot(
        self,
        *,
        page: Page,
        pdf_path: str,
        job_context: dict[str, str],
        profile: dict[str, Any],
        max_steps: int,
    ) -> tuple[str, str, str | None]:
        """Handle Naukri's slide-out screening chatbot with repeat-question & CAPTCHA watchdogs."""
        seen_questions: dict[str, int] = {}
        last_question: str | None = None
        history: list[dict[str, str]] = []

        for step in range(1, max_steps + 1):
            if self._stop_event.is_set():
                return "NEEDS_ATTENTION", "Stopped by user during Naukri chatbot.", None

            captcha_reason = self._has_captcha_or_otp(page)
            if captcha_reason:
                shot = self._capture_screenshot(page, f"naukri_captcha_{job_context['company']}")
                return "NEEDS_ATTENTION", captcha_reason, shot

            body_lower = (page.inner_text("body") or "").lower()
            url_lower = (page.url or "").lower()
            is_naukri_confirmed = (
                "saveapply" in url_lower
                or "/myapply/" in url_lower
                or bool(re.search(r"\bapplied to\s+[\"']?", body_lower))
                or any(
                    ok in body_lower
                    for ok in (
                        "applied successfully",
                        "application sent",
                        "you have successfully applied",
                        "start your interview preparation",
                    )
                )
            )
            if is_naukri_confirmed:
                shot = self._capture_screenshot(page, f"naukri_applied_{job_context['company']}")
                return "APPLIED", f"Naukri application confirmed in {step - 1} chatbot step(s).", shot

            # Check if chatbot drawer is open (wait briefly on step 1 for drawer/redirect)
            drawer = page.locator("div.chatbot_Drawer, div[id*='chatbot'], div.apply-message-container").first
            if step == 1 and (drawer.count() == 0 or not drawer.is_visible()):
                self._sleep_interruptible(1.5)
                url_lower = (page.url or "").lower()
                body_lower = (page.inner_text("body") or "").lower()
                if "saveapply" in url_lower or "/myapply/" in url_lower or re.search(r"\bapplied to\s+[\"']?", body_lower):
                    shot = self._capture_screenshot(page, f"naukri_applied_{job_context['company']}")
                    return "APPLIED", "Naukri direct application confirmed.", shot

            if drawer.count() == 0 or not drawer.is_visible():
                # No chatbot opened; confirm whether apply succeeded
                if page.locator("span:has-text('Applied')").count() > 0:
                    shot = self._capture_screenshot(page, f"naukri_applied_{job_context['company']}")
                    return "APPLIED", "Naukri direct application confirmed.", shot
                break

            # Upload PDF inside chatbot if requested
            try:
                f_inp = drawer.locator("input[type='file']").first
                if f_inp.count() > 0 and Path(pdf_path).exists():
                    f_inp.set_input_files(pdf_path)
                    self._sleep_interruptible(1.0)
            except Exception:
                pass

            # Extract latest bot question
            bot_msgs = drawer.locator(".botMsg, .chatbot_MessageContainer .botItem, div[class*='bot'] span")
            question_text = ""
            if bot_msgs.count() > 0:
                question_text = (bot_msgs.last.inner_text() or "").strip()

            q_norm = normalize_text(question_text)
            if q_norm:
                seen_questions[q_norm] = seen_questions.get(q_norm, 0) + 1
                if q_norm == last_question or seen_questions[q_norm] >= 2:
                    shot = self._capture_screenshot(page, f"naukri_repeat_q_{job_context['company']}")
                    return (
                        "NEEDS_ATTENTION",
                        f"Watchdog triggered: Naukri chatbot repeated question '{question_text[:80]}'.",
                        shot,
                    )
                last_question = q_norm

            # Extract clickable option chips/radios if present
            options: list[str] = []
            opt_els = drawer.locator(".ssrc__radio-btn-container label, .chatbot_Chip, button[class*='chip'], .singleselect-radiobutton label")
            for i in range(min(opt_els.count(), 12)):
                txt = (opt_els.nth(i).inner_text() or "").strip()
                if txt:
                    options.append(txt)

            if not question_text and not options:
                break

            reply = solve_chatbot_question(question_text, options, history, job_context, profile)
            answer_text = reply.get("answer") or "Yes"
            selected_opt = reply.get("selected_option")

            if not self._human_click_delay(profile):
                return "NEEDS_ATTENTION", "Stopped mid-chatbot.", None

            if selected_opt and options:
                try:
                    opt_els.filter(has_text=selected_opt).first.click()
                except Exception:
                    opt_els.first.click()
            else:
                text_box = drawer.locator("div.textArea[contenteditable='true'], input[type='text'], textarea").first
                if text_box.count() > 0:
                    text_box.fill(answer_text)
                    save_btn = drawer.locator("div.sendMsg, button:has-text('Save'), button:has-text('Send')").first
                    if save_btn.count() > 0:
                        save_btn.click()
                    else:
                        text_box.press("Enter")

            history.append({"question": question_text, "answer": answer_text})
            self._sleep_interruptible(1.8)

        shot = self._capture_screenshot(page, f"naukri_watchdog_{job_context['company']}")
        return "NEEDS_ATTENTION", f"Watchdog triggered: Naukri chatbot exceeded {max_steps} steps or did not confirm.", shot

    # ------------------------------------------------------------------
    # DOM Extraction Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _first_text(root: Any, selectors: list[str]) -> str:
        for sel in selectors:
            try:
                loc = root.locator(sel).first
                if loc.count() > 0:
                    txt = (loc.inner_text() or "").strip()
                    if txt:
                        return txt
            except Exception:
                continue
        return ""

    @staticmethod
    def _resolve_field_label(container: Any, element: Any, el_id: str) -> str:
        try:
            lbl = container.locator(f"label[for='{el_id}']").first
            if lbl.count() > 0:
                txt = (lbl.inner_text() or "").strip()
                if txt:
                    return txt
        except Exception:
            pass
        for attr in ("aria-label", "placeholder", "name"):
            try:
                val = element.get_attribute(attr)
                if val and val.strip():
                    return val.strip()
            except Exception:
                pass
        return el_id


agent_controller = AgentController()
