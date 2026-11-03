"""`dashboard` — publish a private, password-protected copy of your tracker to Vercel.

What goes up: companies, roles, statuses, dates, deadlines, fit scores, account status and email to-dos.
What NEVER goes up: your profile (address, phone, visa, demographics), resumes, transcript, cover letters,
email bodies, learned answers. Nothing here is ever committed to GitHub — the site is built in
.dashboard_build/ (git-ignored) and sent straight from your Mac to Vercel.
"""
from __future__ import annotations

import json
import os
import re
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
TOKENS = paths.CACHE / "dashboard.env"          # private (git-ignored): the storage token for your ticks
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
            "id": str(r.get("Job ID") or ""), "account_key": key,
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

    todos = [{"n": a["n"], "key": a["key"], "company": a["company"], "what": a["what"], "due": a.get("due"),
              "email": a.get("email"), "overdue": a.get("overdue", False)} for a in remember_email_actions(today)]

    by_status = Counter(str(r["Status"] or "") for r in rows)
    by_country = {}
    for r in rows:
        by_country.setdefault(r["_tab"], Counter())[str(r["Status"] or "")] += 1
    accounts = [{"portal": k.split("|")[0].strip(), "key": k, "created": bool(v)} for k, v in sorted(acc.items())]
    apply_next = [k for k, v in read_ticks().items() if v.get("kind") == "apply_next" and v.get("done")]
    return {
        "generated": datetime.now().isoformat(timespec="minutes"), "today": today.isoformat(),
        "counts": dict(by_status), "by_country": {k: dict(v) for k, v in by_country.items()},
        "jobs": tracked, "found": found[:300], "found_total": len(found),
        "todos": todos, "accounts": accounts, "apply_next": apply_next,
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
    # Vercel writes tokens to .env.local — keep a private copy in .cache, never in the folder that gets uploaded.
    if (BUILD / ".env.local").exists():
        TOKENS.parent.mkdir(exist_ok=True)
        shutil.move(str(BUILD / ".env.local"), TOKENS)
        TOKENS.chmod(0o600)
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
    for c in sync_ticks():
        console.print(f"  ✓ from your dashboard — {c}")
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


# ------------------------------------------------------------------ checklist ticks from the website
def _blob_env() -> dict | None:
    if not TOKENS.exists():
        return None
    env = _vercel_env()
    for line in TOKENS.read_text().splitlines():
        if line.startswith("BLOB_READ_WRITE_TOKEN="):
            env["BLOB_READ_WRITE_TOKEN"] = line.split("=", 1)[1].strip().strip('"')
    return env if "BLOB_READ_WRITE_TOKEN" in env else None


def _token() -> str | None:
    env = _blob_env()
    return env.get("BLOB_READ_WRITE_TOKEN") if env else None


def _read_state() -> tuple[dict, str | None]:
    """Read the ticks straight from storage (no cache), plus its version tag so we never overwrite newer ticks."""
    import requests
    tok = _token()
    if not tok:
        return {}, None
    store = tok.split("_")[3]                      # token format: vercel_blob_rw_<store>_<secret>
    r = requests.get(f"https://{store}.private.blob.vercel-storage.com/state.json", params={"cache": "0"},
                     headers={"Authorization": f"Bearer {tok}"}, timeout=30)
    if r.status_code == 404:
        return {}, None
    r.raise_for_status()
    return (r.json() or {}).get("ticks", {}), r.headers.get("etag")


def read_ticks() -> dict:
    try:
        return _read_state()[0]
    except Exception:
        return {}


def _write_ticks(ticks: dict, etag: str | None = None) -> bool:
    env = _blob_env()
    if not env:
        return False
    f = paths.CACHE / "dashboard_state.json"
    f.write_text(json.dumps({"ticks": ticks}))
    cmd = ["vercel", "blob", "put", str(f), "--pathname", "state.json", "--access", "private",
           "--allow-overwrite", "true", "--content-type", "application/json", "--multipart", "false"]
    if etag:
        cmd += ["--if-match", etag]               # fails if you ticked something in the meantime
    r = subprocess.run(cmd, cwd=paths.ROOT, env=env, text=True, capture_output=True, timeout=120)
    return r.returncode == 0


def sync_ticks(today: date | None = None) -> list[str]:
    """Apply what you ticked on the website to the tracker. Only touches cells the tool owns
    (Status, Date Submitted, the note prefix, Account Created). Returns a list of what changed."""
    from .daily_cmd import ACTIONS, clear_action_notes, remember_email_actions
    from .tracker import backup, wait_until_closed
    today = today or date.today()
    ticks = read_ticks()
    todo = {k: v for k, v in ticks.items() if v.get("done") and v.get("kind") != "apply_next"}
    if not todo:
        return []
    wait_until_closed(paths.TRACKER)
    backup(paths.TRACKER, paths.BACKUPS)
    t = Tracker(paths.TRACKER)
    changed, processed = [], []
    rows = {str(r.get("Job ID")): r for r in t.job_rows()}

    # email to-dos
    emails = [k for k, v in todo.items() if v["kind"] == "email_done"]
    if emails:
        items = {a["key"]: a for a in remember_email_actions(today)}
        store = json.loads(ACTIONS.read_text()) if ACTIONS.exists() else {}
        done_items = []
        for tk in emails:
            key = tk.split(":", 1)[1]
            if key in store:
                store[key]["done"] = today.isoformat()
                if key in items:
                    done_items.append(items[key])
                changed.append(f"Email to-do done: {store[key]['what'][:60]} — {store[key]['company']}")
            processed.append(tk)
        ACTIONS.write_text(json.dumps(store, indent=1))
        if done_items:
            clear_action_notes(t, done_items, today)

    for tk, v in todo.items():
        kind, jid = v["kind"], v.get("job_id", "")
        if kind == "email_done":
            continue
        if kind == "account_created":
            key = tk.split(":", 1)[1]
            ws, col = t.wb["Accounts"], t.acols
            for r in range(2, ws.max_row + 1):
                if str(ws.cell(r, col["Account Key"]).value or "").strip() == key:
                    if str(ws.cell(r, col["Account Created"]).value or "").strip().lower() != "yes":
                        ws.cell(r, col["Account Created"], "Yes")
                        if not ws.cell(r, col["Email Used"]).value:
                            ws.cell(r, col["Email Used"], paths.load_profile()["personal"]["email"])
                        ws.cell(r, col["Date Created"], today).number_format = "mm/dd/yy"
                        changed.append(f"Account created: {key}")
                    break
            processed.append(tk)
            continue
        row = rows.get(jid)
        if not row:
            processed.append(tk)
            continue
        ws, col = t.wb[row["_tab"]], t.cols[row["_tab"]]
        note = str(row.get("Notes") or "")
        if kind == "submitted":
            if t.set_status(row["_tab"], row["_row"], "Submitted", only_if=("Prepared", "Found"), submitted_on=today):
                changed.append(f"Submitted: {row['Company']} — {str(row['Role'])[:50]}")
        elif kind == "skip":
            if t.set_status(row["_tab"], row["_row"], "Skipped", only_if=("Prepared", "Found")):
                ws.cell(row["_row"], col["Notes"], f"Skipped {today:%m/%d/%y} (dashboard) | {note}")
                changed.append(f"Skipped: {row['Company']} — {str(row['Role'])[:50]}")
        elif kind == "hold":
            if not note.upper().startswith("ON HOLD"):
                ws.cell(row["_row"], col["Notes"], f"ON HOLD {today:%m/%d/%y} (dashboard) | {note}")
                changed.append(f"On hold: {row['Company']} — {str(row['Role'])[:50]}")
        elif kind == "action_done":
            new = re.sub(r"ACTION:\s*([^|]*?)\s*(?=\||$)", lambda m: f"Done {today:%m/%d}: {m.group(1).strip()} ", note, count=1)
            if new != note:
                ws.cell(row["_row"], col["Notes"], new)
                changed.append(f"Action done: {row['Company']}")
        processed.append(tk)

    if changed:
        t.save()
    # Remove the ticks we've handled (keep 'apply next' picks until those jobs are done).
    live = {str(r.get("Job ID")): str(r["Status"]) for r in Tracker(paths.TRACKER).job_rows()} if changed else \
           {k: str(r["Status"]) for k, r in rows.items()}
    for _ in range(3):                             # re-read so a tick made a moment ago is never lost
        current, etag = _read_state()
        keep = {k: v for k, v in current.items() if k not in processed and
                not (v.get("kind") == "apply_next" and live.get(v.get("job_id", "")) != "Prepared")}
        if keep == current or _write_ticks(keep, etag):
            break
    return changed
