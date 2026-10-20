"""`daily` — the once-a-day routine (run automatically each morning; see README → Daily routine).

  1. sync your resume / transcript from the CV folder
  2. `run`  : new jobs + up to 12 cover letters
  3. `inbox`: read yesterday's job emails (read-only) → suggestions only, nothing changed
  4. rebuild the "To Do" tab in job_tracker.xlsx and show a Mac notification
"""
from __future__ import annotations

import json
import re
import subprocess
from datetime import date, datetime, timedelta

from openpyxl.styles import Alignment, Font, PatternFill
from rich.console import Console

from . import paths
from .tracker import NAVY, RED_FILL, WHITE_BOLD, Tracker, backup, to_date

console = Console()


def notify(title: str, text: str):
    t = text.replace('"', "'")[:230]
    subprocess.run(["osascript", "-e", f'display notification "{t}" with title "{title}" sound name "Glass"'],
                   capture_output=True)


def build_todo(tracker: Tracker, today: date) -> dict:
    rows = list(tracker.job_rows())
    acc = tracker.accounts()
    open_rows = [r for r in rows if str(r["Status"]) in ("Found", "Prepared")]
    held = lambda r: str(r["Notes"] or "").upper().startswith(("ON HOLD", "TO DO"))
    sections = []

    # 1. Email follow-ups (from today's inbox scan)
    findings = json.loads((paths.CACHE / "inbox_findings.json").read_text()) if (paths.CACHE / "inbox_findings.json").exists() else []
    fresh = [f for f in findings if f["date"] >= (today - timedelta(days=2)).isoformat()]
    emails = [[f"#{f['n']}", f["kind"], f["company"], f["subject"][:70],
               f"due {f['due']}" if f.get("due") else ""] for f in fresh if f["kind"] != "Received"]
    sections.append(("📧 Emails that need you (tell Claude 'apply inbox #…' or run ./jobs inbox --apply …)",
                     ["#", "Type", "Company", "Subject", "Due"], emails))

    # 2. Action items saved from earlier emails (assessments, verifications…)
    acts = [[r["Company"], str(r["Role"])[:55], re.search(r"ACTION:[^|]*", str(r["Notes"])).group(0)]
            for r in rows if "ACTION:" in str(r["Notes"] or "") and str(r["Status"]) not in ("Rejected", "Skipped")]
    sections.append(("✅ Action items (assessments, verifications)", ["Company", "Role", "What to do"], acts))

    # 3. Deadlines in the next 7 days
    threshold = int(paths.load_settings().get("fit_score_to_tailor", 60))
    worth = lambda r: str(r["Status"]) == "Prepared" and not held(r) or (
        str(r["Status"]) == "Found" and str(r["Blockers"] or "None") == "None" and (r["Fit Score"] or 0) >= threshold)
    due = [[r["_deadline"].strftime("%a %m/%d"), f"{r['_days']}d", r["Company"], str(r["Role"])[:55],
            "ready to apply" if str(r["Status"]) == "Prepared" else "letter not written yet"]
           for r in tracker.due_soon(today, 7) if worth(r)]
    sections.append(("⏰ Deadlines this week", ["Deadline", "In", "Company", "Role", "Status"], due))

    # 4. Ready to apply
    ready = [r for r in open_rows if str(r["Status"]) == "Prepared" and not held(r)]
    ready.sort(key=lambda r: (to_date(r["Deadline"]) or date(2100, 1, 1), -(r["Fit Score"] or 0)))
    ready_rows = [[r["Fit Score"], r["Company"], str(r["Role"])[:55],
                   (to_date(r["Deadline"]).strftime("%m/%d") if to_date(r["Deadline"]) else "—"),
                   "new account" if (r["Account Key"] and not acc.get(r["Account Key"])) else "ready"] for r in ready]
    sections.append(("📝 Ready to apply — run ./jobs apply", ["Fit", "Company", "Role", "Deadline", "Account"], ready_rows))

    # 5. Waiting on you
    wait = [[r["Company"], str(r["Role"])[:55], str(r["Notes"])[:90]] for r in rows if held(r) and str(r["Status"]) in ("Prepared", "Found")]
    sections.append(("⏳ Waiting on you (on hold / to do)", ["Company", "Role", "Note"], wait))

    # 6. Pipeline snapshot
    from collections import Counter
    c = Counter(str(r["Status"]) for r in rows)
    snap = [[k, c.get(k, 0)] for k in ("Submitted", "Interview", "Offer", "Rejected", "Prepared")]
    sections.append(("📊 Pipeline", ["Status", "Count"], snap))

    # write the tab
    wb = tracker.wb
    if "To Do" in wb.sheetnames:
        del wb["To Do"]
    ws = wb.create_sheet("To Do", 0)
    ws["A1"] = f"To Do — {today:%A, %B %d}"
    ws["A1"].font = Font(bold=True, size=16, color="1F3864")
    ws["A2"] = f"Built {datetime.now():%m/%d/%y %I:%M %p} by the daily routine. This tab is rebuilt every morning — don't edit it."
    ws["A2"].font = Font(italic=True, color="808080")
    r = 4
    for title, headers, items in sections:
        ws.cell(r, 1, title).font = Font(bold=True, size=12, color="1F3864")
        r += 1
        if not items:
            ws.cell(r, 1, "Nothing here today.").font = Font(italic=True, color="808080")
            r += 2
            continue
        for i, h in enumerate(headers, 1):
            cell = ws.cell(r, i, h)
            cell.font, cell.fill = WHITE_BOLD, NAVY
        for item in items:
            r += 1
            for i, v in enumerate(item, 1):
                cell = ws.cell(r, i, v)
                cell.alignment = Alignment(vertical="top", wrap_text=i >= 3)
            if title.startswith("⏰") and item[1] in ("0d", "1d", "2d", "3d"):
                for i in range(1, len(item) + 1):
                    ws.cell(r, i).fill = RED_FILL
        r += 2
    for col, w in zip("ABCDE", (14, 26, 58, 40, 14)):
        ws.column_dimensions[col].width = w
    wb.active = 0
    return {"emails": len(emails), "actions": len(acts), "due": len(due), "ready": len(ready_rows), "waiting": len(wait),
            "_sections": sections}


def write_note(sections: list, today: date, counts: dict) -> bool:
    """Put the to-do into an Apple Notes note called "Job To-Do" (for the Notes widget)."""
    import html as h
    parts = [f"<h1>Job To-Do</h1><p><i>{today:%a %b %d} · updated {datetime.now():%I:%M %p}</i></p>"]
    for title, headers, items in sections:
        if title.startswith("📊"):
            parts.append("<p><b>" + h.escape(title) + "</b>: " +
                         " · ".join(f"{h.escape(str(a))} {b}" for a, b in items) + "</p>")
            continue
        if not items:
            continue
        parts.append(f"<h3>{h.escape(title.split(' (')[0].split(' — ')[0])}</h3><ul>")
        for it in items[:12]:
            parts.append("<li>" + h.escape(" · ".join(str(x) for x in it if str(x).strip())) + "</li>")
        parts.append("</ul>")
    body = "".join(parts).replace("\\", "\\\\").replace('"', '\\"')
    script = f'''
    tell application "Notes"
      set acct to default account
      if not (exists folder "Job Search" of acct) then make new folder at acct with properties {{name:"Job Search"}}
      set f to folder "Job Search" of acct
      if exists (note "Job To-Do" of f) then
        set body of note "Job To-Do" of f to "{body}"
      else
        make new note at f with properties {{name:"Job To-Do", body:"{body}"}}
      end if
    end tell'''
    r = subprocess.run(["osascript", "-"], input=script, capture_output=True, text=True, timeout=60)
    return r.returncode == 0


def daily():
    today = date.today()
    console.rule(f"[bold]Daily routine — {today:%a %m/%d}")
    try:
        from .run_cmd import run
        run()
    except SystemExit:
        pass
    except Exception as e:
        console.print(f"[red]run failed:[/] {e}")
    try:
        from .inbox_cmd import scan
        scan(days=3)
    except Exception as e:
        console.print(f"[yellow]inbox check skipped:[/] {e}")
    from .tracker import wait_until_closed
    wait_until_closed(paths.TRACKER, interactive=False)
    backup(paths.TRACKER, paths.BACKUPS)
    t = Tracker(paths.TRACKER)
    n = build_todo(t, today)
    t.save(interactive=False)
    if not write_note(n["_sections"], today, n):
        console.print("[yellow]Couldn't update the 'Job To-Do' note in Apple Notes (allow access if macOS asks).[/]")
    bits = [f"{n['due']} deadline(s) this week" if n["due"] else "", f"{n['emails']} email(s) to check" if n["emails"] else "",
            f"{n['actions']} action item(s)" if n["actions"] else "", f"{n['ready']} ready to apply"]
    notify("Job to-do ready", " · ".join(b for b in bits if b) + " — open the To Do tab in job_tracker.xlsx")
    console.print("✓ To Do tab updated.")
