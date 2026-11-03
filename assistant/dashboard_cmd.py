"""`dashboard` — publish a private, password-protected copy of your tracker to Vercel.

What goes up: companies, roles, statuses, dates, deadlines, fit scores, account status and email to-dos.
What NEVER goes up: your profile (address, phone, visa, demographics), resumes, transcript, cover letters,
email bodies, learned answers. Nothing here is ever committed to GitHub — the site is built in
.dashboard_build/ (git-ignored) and sent straight from your Mac to Vercel.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from rich.console import Console

from . import paths
from .tracker import Tracker, to_date

console = Console()
SITE_SRC = paths.ROOT / "dashboard"
BUILD = paths.ROOT / ".dashboard_build"
PROJECT = "job-dashboard"
NODE_BIN = Path.home() / ".local" / "node" / "bin"
OPEN = ("Prepared", "Submitted", "Interview", "Offer", "Rejected", "Skipped")


def _d(v):
    d = to_date(v)
    return d.isoformat() if d else None


def _held(r) -> bool:
    return str(r.get("Notes") or "").upper().startswith(("ON HOLD", "TO DO"))


def export(today: date | None = None) -> dict:
    """Everything the dashboard shows — job-search facts only, no personal details."""
    from .daily_cmd import remember_email_actions
    today = today or date.today()
    t = Tracker(paths.TRACKER)
    rows = list(t.job_rows())
    acc = t.accounts()
    threshold = int(paths.load_settings().get("fit_score_to_tailor", 60))

    def job(r):
        key = str(r.get("Account Key") or "").strip()
        status = str(r["Status"] or "")
        return {
            "company": str(r["Company"] or ""), "role": str(r["Role"] or ""), "country": r["_tab"],
            "type": str(r.get("Program Type") or ""), "location": str(r.get("Location") or ""),
            "link": str(r.get("Link") or ""), "fit": r.get("Fit Score") if isinstance(r.get("Fit Score"), (int, float)) else None,
            "status": status, "found": _d(r.get("Date Found")), "deadline": _d(r.get("Deadline")),
            "submitted": _d(r.get("Date Submitted")), "blockers": str(r.get("Blockers") or "None"),
            "portal": str(r.get("Portal") or ""), "notes": str(r.get("Notes") or "")[:220],
            "account": "none" if not key else ("have" if acc.get(key) else "create"), "on_hold": _held(r),
        }

    tracked = [job(r) for r in rows if str(r["Status"] or "") in OPEN]
    # Promising jobs not drafted yet: good fit, no blockers.
    found = [job(r) for r in rows if str(r["Status"] or "") == "Found"
             and str(r.get("Blockers") or "None") == "None"
             and isinstance(r.get("Fit Score"), (int, float)) and r["Fit Score"] >= threshold]
    found.sort(key=lambda j: -(j["fit"] or 0))

    todos = [{"n": a["n"], "company": a["company"], "what": a["what"], "due": a.get("due"),
              "email": a.get("email"), "overdue": a.get("overdue", False)} for a in remember_email_actions(today)]

    by_status = Counter(str(r["Status"] or "") for r in rows)
    by_country = {}
    for r in rows:
        by_country.setdefault(r["_tab"], Counter())[str(r["Status"] or "")] += 1
    accounts = [{"portal": k.split("|")[0].strip(), "key": k, "created": bool(v)} for k, v in sorted(acc.items())]
    return {
        "generated": datetime.now().isoformat(timespec="minutes"), "today": today.isoformat(),
        "counts": dict(by_status), "by_country": {k: dict(v) for k, v in by_country.items()},
        "jobs": tracked, "found": found[:300], "found_total": len(found),
        "todos": todos, "accounts": accounts,
    }


def _vercel_env() -> dict:
    env = dict(os.environ)
    env["PATH"] = f"{NODE_BIN}:{env.get('PATH', '')}"
    return env


def _vercel(args: list[str], cwd: Path, capture=True) -> subprocess.CompletedProcess:
    return subprocess.run(["vercel", *args], cwd=cwd, env=_vercel_env(), text=True,
                          capture_output=capture, timeout=600)


def build() -> Path:
    data = export()
    keep = BUILD / ".vercel"                      # remembers which Vercel project this is
    saved = None
    if keep.exists():
        saved = BUILD.parent / ".dashboard_vercel_link"
        shutil.rmtree(saved, ignore_errors=True)
        shutil.copytree(keep, saved)
    # Vercel writes a sign-in token to .env.local — never keep it in the folder that gets uploaded.
    shutil.rmtree(BUILD, ignore_errors=True)
    shutil.copytree(SITE_SRC, BUILD)
    if saved:
        shutil.copytree(saved, keep)
        shutil.rmtree(saved, ignore_errors=True)
    (BUILD / "data.json").write_text(json.dumps(data, separators=(",", ":"), default=str))
    return BUILD


def deploy(quiet: bool = False) -> str | None:
    """Build and publish. Refuses to publish if the password isn't set on Vercel (so it's never public)."""
    if not (NODE_BIN / "vercel").exists():
        console.print("[yellow]Vercel's tool isn't installed — skipping the dashboard.[/]")
        return None
    who = _vercel(["whoami"], paths.ROOT)
    if who.returncode != 0:
        console.print("[yellow]Not signed in to Vercel — run `vercel login` once. Dashboard not updated.[/]")
        return None
    out = build()
    if not (out / ".vercel").exists():
        r = _vercel(["link", "--yes", "--project", PROJECT], out)
        if r.returncode != 0:
            console.print(f"[red]Couldn't link the Vercel project:[/] {r.stderr.strip()[-300:]}")
            return None
    envs = _vercel(["env", "ls", "production"], out)
    if "DASHBOARD_PASSWORD" not in (envs.stdout + envs.stderr):
        console.print("[bold yellow]No dashboard password set yet — not publishing.[/] Run this once and type your password:\n"
                      f"  cd {out} && vercel env add DASHBOARD_PASSWORD production")
        return None
    r = _vercel(["deploy", "--prod", "--yes"], out)
    if r.returncode != 0:
        console.print(f"[red]Dashboard deploy failed:[/] {r.stderr.strip()[-400:]}")
        return None
    import re
    urls = list(dict.fromkeys(re.findall(r"https://[\w.-]+\.vercel\.app", r.stdout + "\n" + r.stderr)))
    # The short "Aliased" address stays the same every time; the long one changes with each update.
    url = next((u for u in urls if not re.search(r"-[a-z0-9]{9}-", u)), urls[-1] if urls else "")
    if not quiet:
        console.print(f"🌐 Dashboard updated: {url}")
    return url
