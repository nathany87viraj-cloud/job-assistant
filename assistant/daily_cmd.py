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
               f"due {f['due']}" if f.get("due") else ""] for f in fresh if f["kind"] not in ("Received",)]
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


ACTIONS = paths.CACHE / "email_actions.json"
LABEL = {"Assessment": "Online screening / assessment", "Interview": "Interview invite",
         "Action needed": "Action needed", "Offer": "OFFER"}


def remember_email_actions(today: date) -> list[dict]:
    """Keep every email that needs you (from inbox scans) until it's due — so nothing is missed."""
    store = json.loads(ACTIONS.read_text()) if ACTIONS.exists() else {}
    findings = json.loads((paths.CACHE / "inbox_findings.json").read_text()) \
        if (paths.CACHE / "inbox_findings.json").exists() else []
    for f in findings:
        if f["kind"] in LABEL:
            key = f"{f['company']}|{re.sub(r'^\[external\]\s*', '', f['subject'].lower())[:60]}"   # repeat reminders = one item
            subj = re.sub(r"^\[external\]\s*", "", f["subject"], flags=re.I).strip()
            what = LABEL[f["kind"]] if f["kind"] in ("Interview", "Offer") else f"{LABEL[f['kind']]}: {subj[:70]}"
            store.setdefault(key, {"what": what, "company": display_name(f["company"]),
                                   "due": f.get("due"), "email": f["date"], "subject": f["subject"][:80],
                                   "detail": f.get("snippet", "")[:300]})
    # Nothing is dropped automatically — past-due items show as OVERDUE until you mark them done.
    paths.CACHE.mkdir(exist_ok=True)
    ACTIONS.write_text(json.dumps(store, indent=1))
    items = [dict(v, key=k) for k, v in store.items() if not v.get("done")]
    items.sort(key=lambda v: (v["due"] or "9999", v["email"]))
    for i, v in enumerate(items, 1):
        v["n"] = i
        v["overdue"] = bool(v["due"] and v["due"] < today.isoformat())
    return items


def mark_done(numbers: list[int], today: date) -> list[dict]:
    items = remember_email_actions(today)
    store = json.loads(ACTIONS.read_text())
    done = []
    for v in items:
        if v["n"] in numbers:
            store[v["key"]]["done"] = today.isoformat()
            done.append(v)
    ACTIONS.write_text(json.dumps(store, indent=1))
    return done


def clear_action_notes(tracker: Tracker, done_items: list[dict], today: date) -> list[str]:
    """When an email to-do is done, swap the matching 'ACTION: …' in the tracker's Notes for 'Done MM/DD: …'."""
    from .inbox_cmd import company_aliases
    changed = []
    for item in done_items:
        label = short_action(item).lower()
        who = item["company"].lower()
        for r in tracker.job_rows():
            note = str(r.get("Notes") or "")
            if "ACTION:" not in note or not any(a in who or who in a for a in company_aliases(str(r["Company"]))):
                continue
            new = re.sub(r"ACTION:\s*([^|]*?)\s*(\(ASAP\)|by \S+)?\s*(?=\||$)",
                         lambda m: f"Done {today:%m/%d}: {m.group(1).strip()} " if label in m.group(1).lower() else m.group(0),
                         note)
            if new != note:
                tracker.wb[r["_tab"]].cell(r["_row"], tracker.cols[r["_tab"]]["Notes"], new)
                changed.append(f"{r['Company']}: {new[:70]}")
    return changed


def display_name(company: str) -> str:
    m = re.match(r"^(.*?)\s*\((.*)\)$", company)
    return m.group(2).split("/")[0].strip() if m else company


def short_action(a: dict) -> str:
    """'You're almost done! Citigroup is hoping you'll finish the Plum portion…' → 'finish Plum profile'."""
    t = a.get("subject", "") + " " + a.get("what", "") + " " + a.get("detail", "")
    rules = [(r"plum", "finish Plum profile"), (r"hirevue", "HireVue video interview"), (r"pymetrics", "Pymetrics games"),
             (r"codility|hackerrank", "coding test"), (r"\bshl\b|numerical|verbal reasoning", "online test"),
             (r"survey|final step|contextual", "finish application survey"), (r"verify", "verify your email"),
             (r"almost done|complete your (application|profile)|finish", "finish your application"),
             (r"interview", "interview invite — reply"), (r"offer", "OFFER — read it"),
             (r"assessment|test", "online assessment")]
    for rx, label in rules:
        if re.search(rx, t, re.I):
            return label
    return re.sub(r"^.*?:\s*", "", a["what"])[:40]


def write_note(counts: dict, actions: list[dict], today: date) -> bool:
    """The widget note — readable at a glance: one summary line, then one short line per thing to do."""
    if not paths.load_settings().get("notes_widget", True):
        return True                                   # paused in settings.yaml
    import html as h
    c = counts
    need = len(actions)
    summary = (f"🔴 {need} need you" if need else "🟢 Nothing needs you") + \
              f" · ✅ {c['submitted']} applied" + (f" ({c.get('rejected', 0)} rejected)" if c.get("rejected") else "") + \
              f" · 📝 {c['ready']} ready" + (f" · 🎤 {c['interviews']} interviews" if c["interviews"] else "")
    lines = [f"<h2>Job To-Do</h2><p><b>{h.escape(summary)}</b></p>"]
    for a in actions:
        if a.get("overdue"):
            when = f"🔴 OVERDUE ({date.fromisoformat(a['due']):%b %d})"
        elif a["due"]:
            d = date.fromisoformat(a["due"])
            soon = (d - today).days <= 2
            when = ("⚠️ " if soon else "") + ("today" if d == today else "tomorrow" if (d - today).days == 1 else f"{d:%a %b %d}")
        else:
            when = "ASAP"
        lines.append(f"<p>{a['n']}. <b>{h.escape(a['company'])}</b> — {h.escape(short_action(a))} · {when}</p>")
    if c["due"]:
        lines.append(f"<p>⏰ {c['due']} job deadline(s) this week — see To Do tab</p>")
    lines.append(f"<p><i>Updated {datetime.now():%a %I:%M %p} · done? tell Claude 'done with 1'</i></p>")
    body = "".join(lines).replace("\\", "\\\\").replace('"', '\\"')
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


def note_counts(tracker: Tracker, n: dict) -> dict:
    rows = list(tracker.job_rows())
    return {"submitted": sum(1 for r in rows if str(r["Status"]) in ("Submitted", "Interview", "Offer", "Rejected")),
            "rejected": sum(1 for r in rows if str(r["Status"]) == "Rejected"),
            "interviews": sum(1 for r in rows if str(r["Status"]) == "Interview"),
            "ready": n["ready"], "due": n["due"]}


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
    try:                                           # drop closed postings, refresh links and deadlines
        from .live_check import check_queue
        check_queue(today)
    except Exception as e:
        console.print(f"[yellow]posting check skipped:[/] {e}")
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
    actions = remember_email_actions(today)
    if not write_note(note_counts(t, n), actions, today):
        console.print("[yellow]Couldn't update the 'Job To-Do' note in Apple Notes (allow access if macOS asks).[/]")
    if actions:
        a = actions[0]
        notify("Job email needs you", f"{a['what']} — {a['company']}" +
               (" — OVERDUE" if a.get("overdue") else f" — due {a['due']}" if a["due"] else "") +
               (f" (+{len(actions) - 1} more)" if len(actions) > 1 else ""))
    else:
        notify("Job to-do", f"No job emails need action · {n['ready']} ready to apply")
    console.print("✓ To Do tab updated.")
    try:                                          # private web dashboard (skipped quietly if Vercel isn't set up)
        from .dashboard_cmd import deploy
        deploy()
    except Exception as e:
        console.print(f"[yellow]Dashboard not updated: {e}[/]")
