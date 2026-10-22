"""`inbox` — read recent job emails from the Mac Mail app (read-only) and suggest tracker updates.

  ./jobs inbox                 → list what it found (changes nothing)
  ./jobs inbox --apply 1,3,4   → apply the numbered suggestions you agree with
  ./jobs inbox --days 14       → look back 14 days (default: since your first application)

Privacy: mail is read locally from the Mail app. Only emails that match a company in your tracker are
looked at; a short snippet is kept in .cache/ (private, never uploaded). Nothing is sent, moved or deleted.
"""
from __future__ import annotations

import json
import re
import subprocess
from datetime import date, datetime, timedelta

from dateutil import parser as dateparser
from rich.console import Console
from rich.table import Table

from . import paths
from .tracker import Tracker, backup, to_date

console = Console()
SEP, END = "\x1f", "\x1e"
FINDINGS = paths.CACHE / "inbox_findings.json"

# What each kind of email does to the tracker (only ever moves forward; never touches Offer).
KINDS = [
    ("Offer", r"\boffer (letter|of employment)|pleased to (extend|offer)|we('re| are) delighted to offer"),
    ("Rejected", r"unfortunately|not (be )?(moving|progressing) forward|decided to (pursue|move forward with) other|"
                 r"other candidates|regret to inform|not been selected|will not be (moving|progressing)|"
                 r"position has been filled|no longer under consideration|unsuccessful"),
    ("Assessment", r"hirevue|pymetrics|shl\b|codility|hackerrank|online (assessment|test)|video (interview|assessment)|"
                   r"aptitude|numerical reasoning|game[- ]based|cut-e|criteria corp|harver|capp\b|sova|arctic shores"),
    ("Interview", r"invit\w* you to (an? )?(first[- ]round |final[- ]round |virtual |phone |video )?interview|"
                  r"interview invitation|schedule (an?|your) (interview|call|conversation|time)|superday|"
                  r"assessment cent(er|re)|next round|your availability for (an? )?(interview|call)|"
                  r"invite you to (speak|meet|a call)"),
    ("Action needed", r"verify your (email|account)|complete your (application|profile)|action required|"
                      r"final step of your application|finish the .{0,30}(portion|part|section) of your application|"
                      r"you('re| are) almost done|complete (the|this|our) (survey|questionnaire)|"
                      r"missing (information|documents?)|please (upload|submit|provide)"),
    ("Received", r"thank you for (applying|your (application|interest))|application (has been )?(received|submitted)|"
                 r"we('ve| have) received your application|successfully (applied|submitted)"),
]
STATUS_ORDER = ["Found", "Prepared", "Submitted", "Interview", "Offer"]


def _osascript(script: str, timeout: int = 300) -> str:
    r = subprocess.run(["osascript", "-"], input=script, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[:300] or "Mail could not be read")
    return r.stdout


def list_recent(days: int, chunk: int = 40) -> list[dict]:
    """Newest-first, in small batches, stopping once mail is older than `days`.
    (The Mail app answers slowly for Exchange accounts — about a second per message — so we read as little as possible.)"""
    cutoff = date.today() - timedelta(days=days)
    out, start = [], 1
    total = int(_osascript('tell application "Mail" to count messages of inbox', timeout=300).strip() or 0)
    while start <= total:
        stop = min(start + chunk - 1, total)
        script = f'''
        with timeout of 900 seconds
        tell application "Mail"
          tell inbox
            set ids to id of messages {start} thru {stop}
            set dts to date received of messages {start} thru {stop}
            set snds to sender of messages {start} thru {stop}
            set subs to subject of messages {start} thru {stop}
          end tell
          set out to ""
          repeat with i from 1 to count of ids
            set out to out & (item i of ids) & "{SEP}" & (item i of snds) & "{SEP}" & (item i of subs) & "{SEP}" & ((item i of dts) as «class isot» as string) & "{END}"
          end repeat
          return out
        end tell
        end timeout'''
        batch = []
        for rec in _osascript(script, timeout=960).split(END):
            parts = rec.strip("\n").split(SEP)
            if len(parts) == 4 and parts[0].strip():
                batch.append({"id": int(parts[0]), "sender": parts[1], "subject": parts[2],
                              "date": dateparser.parse(parts[3]).date().isoformat()})
        out += [m for m in batch if m["date"] >= cutoff.isoformat()]
        if not batch or min(m["date"] for m in batch) < cutoff.isoformat():
            break                                   # reached mail older than the window
        start = stop + 1
    return out


def read_body(msg_id: int) -> str:
    script = f'''
    with timeout of 120 seconds
    tell application "Mail"
      set m to (first message of inbox whose id is {msg_id})
      set c to content of m
      if (length of c) > 4000 then set c to text 1 thru 4000 of c
      return c
    end tell
    end timeout'''
    try:
        return _osascript(script, timeout=130)
    except Exception:
        return ""


def company_aliases(company: str) -> list[str]:
    """'Marsh McLennan (Oliver Wyman / Mercer)' → ['marsh mclennan', 'oliver wyman', 'mercer', 'mmc'…]."""
    names = [company] + re.findall(r"\(([^)]*)\)", company)
    parts = []
    for n in names:
        parts += [p.strip() for p in re.split(r"[(/),]", n) if len(p.strip()) > 2]
    extra = {"johnson & johnson": ["j&j", "jnj"], "s&p global": ["spglobal", "s&p"], "bank of america": ["bofa", "merrill"],
             "morgan stanley": ["morganstanley"], "wells fargo": ["wellsfargo"], "deutsche bank": ["db.com"],
             "state street": ["statestreet"], "marsh mclennan": ["mmc", "nera", "marsh"]}
    al = {p.lower() for p in parts if p.lower() not in ("campus", "experienced")}
    for k, v in extra.items():
        if k in company.lower():
            al.update(v)
    return sorted(al, key=len, reverse=True)


FEEDBACK = re.compile(r"how was your (recent )?experience|candidate (experience|satisfaction) survey|"
                      r"how likely are you to recommend|rate your (application )?experience|survey distribution", re.I)


# Legal footers like "This email is not an offer of employment" must never count as an offer.
NOT_AN_OFFER = re.compile(r"(is|does) not (an?|constitute an?|represent an?) (offer|contract)[^.\n]*|"
                          r"nothing in this (email|message)[^.\n]*offer[^.\n]*", re.I)


# "Unfortunately, due to the high volume… we are unable to provide feedback" is in many receipts — not a rejection.
NOT_A_NO = re.compile(r"unfortunately,?[^.\n]{0,80}?(we are|we're|we) (unable|not able|cannot|can't) to "
                      r"(provide|give|offer|respond|reply)[^.\n]*(feedback|individual|personal|everyone|each)[^.\n]*", re.I)


def classify(text: str) -> str | None:
    text = NOT_A_NO.sub(" ", NOT_AN_OFFER.sub(" ", text))
    if FEEDBACK.search(text):
        return "Received"                     # optional feedback survey — information only, nothing to do
    for kind, rx in KINDS:
        if re.search(rx, text, re.I):
            return kind
    return None


_WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
            "ten": 10, "fourteen": 14, "a": 1, "an": 1}


def _n(x: str) -> int:
    return int(x) if x.isdigit() else _WORDNUM.get(x.lower(), 0)


def due_date(text: str, received: date) -> date | None:
    """Deadline in an email, counted from the day the email ARRIVED when it's relative
    ("within 5 days", "48 hours", "7 days from receiving this email", "expires in a week"…)."""
    t = re.sub(r"\s+", " ", text or "")
    num = r"(\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|fourteen|a|an)"
    unit = r"(business days?|working days?|calendar days?|days?|hours?|weeks?)"
    rel = re.search(
        rf"(within|in the next|no later than|in|over the next|have|expires? in|expire after|valid for|available for)\s+"
        rf"(the )?{num}\s*\(?\d*\)?\s*{unit}"
        rf"|{num}\s*\(?\d*\)?\s*{unit}\s+(from|of|after) (the )?(date of |receipt|receiving|receiv|this (email|message|invitation))", t, re.I)
    if rel:
        g = [x for x in rel.groups() if x]
        n = next((_n(x) for x in g if re.fullmatch(num, x, re.I) and _n(x)), 0)
        u = next((x.lower() for x in g if re.fullmatch(unit, x, re.I)), "days")
        if n:
            if u.startswith("hour"):
                return received + timedelta(days=max(1, -(-n // 24)))
            if u.startswith("week"):
                return received + timedelta(days=7 * n)
            if u.startswith(("business", "working")):
                d, left = received, n
                while left:
                    d += timedelta(days=1)
                    left -= d.weekday() < 5
                return d
            return received + timedelta(days=n)
    m = re.search(r"(by|before|no later than|deadline[: ]+|due (on|by)?)\s*((mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s*)?"
                  r"((jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(st|nd|rd|th)?(,?\s*\d{4})?)", t, re.I)
    if m:
        try:
            d = dateparser.parse(m.group(5), default=datetime(received.year, 1, 1)).date()
            return d if d >= received else d.replace(year=d.year + 1)
        except (ValueError, OverflowError):
            return None
    return None


def scan(days: int | None = None):
    tracker = Tracker(paths.TRACKER)
    rows = [r for r in tracker.job_rows() if str(r["Status"]) in ("Submitted", "Interview", "Prepared")]
    if not rows:
        console.print("No submitted applications in the tracker yet.")
        return
    first = min((to_date(r["Date Submitted"]) for r in rows if to_date(r["Date Submitted"])), default=date.today())
    days = days or max(7, (date.today() - first).days + 2)
    console.rule(f"[bold]Inbox — job emails from the last {days} days (read-only)")
    try:
        msgs = list_recent(days)
    except Exception as e:
        console.print(f"[red]Couldn't read the Mail app:[/] {e}\nOpen Mail once, make sure your IU account has synced, "
                      "and allow access if macOS asks.")
        return
    by_company = {}
    for r in rows:
        by_company.setdefault(str(r["Company"]), []).append(r)
    findings = []
    for m in msgs:
        head = f"{m['sender']} {m['subject']}".lower()
        hits = [c for c in by_company if any(a in head for a in company_aliases(c))]
        body = None
        jobby = re.search(r"applica|applying|candida|interview|assessment|position|your role|opportunit|offer|"
                          r"recruit|talent acquisition|hiring|next steps|hirevue|online test|thank you for your interest", head)
        ats = re.search(r"myworkday|workday|greenhouse|lever\.co|smartrecruiters|ashby|successfactors|taleo|icims|"
                        r"avature|oraclecloud|eightfold|hirevue|pymetrics", head)
        if not hits and (ats or (jobby and re.search(r"careers|talent|recruit|hr|people|no-?reply", head))):
            body = read_body(m["id"])
            low = body.lower()
            hits = [c for c in by_company if any(a in low for a in company_aliases(c))]
        if not hits or not (jobby or ats):
            continue
        body = body if body is not None else read_body(m["id"])
        text = f"{m['subject']}\n{body}"
        kind = classify(text)
        if not kind:
            continue
        company = hits[0]
        cands = by_company[company]
        # Which application? Match role words in subject/body; otherwise ask you.
        def overlap(r):
            words = {w for w in re.findall(r"[a-z]{4,}", str(r["Role"]).lower())} - {"analyst", "program", "programme", "full", "time"}
            return sum(1 for w in words if w in text.lower())
        cands = sorted(cands, key=overlap, reverse=True)
        best = cands[0] if (len(cands) == 1 or overlap(cands[0]) > overlap(cands[1])) else None
        # A job number in the email (e.g. R-561201) decides it: it must be the one in the job's link.
        reqs = {x.upper() for x in re.findall(r"\b(?:R|JR|REQ)[-_]?\d{5,7}\b", text, re.I)}
        if reqs:
            def has_req(r):
                link = re.sub(r"[-_]", "", str(r.get("Job Link") or "").upper())
                return any(re.sub(r"[-_]", "", q) in link for q in reqs)
            same = [r for r in cands if has_req(r)]
            if same:
                best = same[0] if len(same) == 1 else None
            elif best is not None:
                # No link carries that number: keep the guess only if most of the role's words are in the email.
                words = {w for w in re.findall(r"[a-z]{4,}", str(best["Role"]).lower())} - \
                        {"analyst", "program", "programme", "full", "time"}
                if not words or overlap(best) / len(words) < 0.6:
                    best = None
        clean = re.sub(r"(You don.t often get email from.*?important|This message was sent from a non-IU address.*?sources\.)",
                       "", body, flags=re.S)
        snippet = re.sub(r"\s+", " ", clean).strip()[:400]
        d = date.fromisoformat(m["date"])
        due = due_date(text, d) if kind in ("Assessment", "Interview", "Action needed") else None
        findings.append({
            "n": len(findings) + 1, "id": m["id"], "date": m["date"], "sender": m["sender"], "subject": m["subject"][:120],
            "kind": kind, "company": company, "job_id": str(best["Job ID"]) if best else None,
            "role": str(best["Role"]) if best else None,
            "choices": [] if best else [{"job_id": str(r["Job ID"]), "role": str(r["Role"])} for r in cands[:6]],
            "due": due.isoformat() if due else None, "snippet": snippet,
        })
    paths.CACHE.mkdir(exist_ok=True)
    FINDINGS.write_text(json.dumps(findings, indent=1))
    if not findings:
        console.print(f"Checked {len(msgs)} recent emails — nothing from your applications yet that needs a tracker update.")
        return
    t = Table(show_lines=True)
    for h in ("#", "Date", "Company", "What it is", "Suggested update"):
        t.add_column(h)
    for f in findings:
        sug = {"Rejected": "Status → Rejected", "Interview": "Status → Interview", "Offer": "Status → Offer",
               "Assessment": "Note: online assessment" + (f" (due {f['due']})" if f["due"] else ""),
               "Action needed": "Note: action needed" + (f" (by {f['due']})" if f["due"] else ""),
               "Received": "Note: application confirmed"}[f["kind"]]
        which = f["role"][:45] if f["role"] else "which application? " + " / ".join(c["role"][:28] for c in f["choices"][:3])
        t.add_row(str(f["n"]), f["date"][5:], f"{f['company'][:22]}\n[dim]{which}[/]", f"{f['kind']}\n[dim]{f['subject'][:60]}[/]", sug)
    console.print(t)
    console.print("\nNothing has been changed. To apply the ones you agree with:\n"
                  "  [bold]./jobs inbox --apply 1,2,5[/]   (for 'which application?' rows add the job: --pick 3=2 means row 3 → 2nd choice)")


def _short(f: dict) -> str:
    from .daily_cmd import short_action
    return short_action({"subject": f.get("subject", ""), "what": "", "detail": f.get("snippet", "")})


def apply(numbers: list[int], picks: dict[int, int] | None = None):
    if not FINDINGS.exists():
        console.print("Run ./jobs inbox first.")
        return
    findings = {f["n"]: f for f in json.loads(FINDINGS.read_text())}
    backup(paths.TRACKER, paths.BACKUPS)
    from .tracker import wait_until_closed
    wait_until_closed(paths.TRACKER)
    t = Tracker(paths.TRACKER)
    for n in numbers:
        f = findings.get(n)
        if not f:
            console.print(f"  #{n}: no such item")
            continue
        jid = f["job_id"]
        if not jid and picks and n in picks and 0 < picks[n] <= len(f["choices"]):
            jid = f["choices"][picks[n] - 1]["job_id"]
        row = t.find_row(jid) if jid else None
        if not row:
            console.print(f"  #{n}: which application? add --pick {n}=<choice number>")
            continue
        ws, col = t.wb[row["_tab"]], t.cols[row["_tab"]]
        cur = str(row["Status"] or "")
        note = {"Rejected": f"Rejected (email {f['date']})", "Interview": f"Interview invite (email {f['date']})",
                "Offer": f"OFFER (email {f['date']})",
                "Assessment": f"ACTION: online assessment" + (f" due {f['due']}" if f["due"] else "") + f" (email {f['date']})",
                "Action needed": "ACTION: " + _short(f) + (f" by {f['due']}" if f["due"] else " (ASAP)"),
                "Received": f"Application confirmed by email {f['date']}"}[f["kind"]]
        new_status = {"Rejected": "Rejected", "Interview": "Interview", "Offer": "Offer"}.get(f["kind"])
        if new_status and cur in ("Offer",) and new_status != "Offer":
            new_status = None                                  # never downgrade an offer
        if new_status and new_status != "Rejected" and cur in STATUS_ORDER and \
                STATUS_ORDER.index(cur) >= STATUS_ORDER.index(new_status):
            new_status = None                                  # only ever move forward
        if new_status:
            ws.cell(row["_row"], col["Status"], new_status)
        ws.cell(row["_row"], col["Notes"], f"{note} | " + str(row["Notes"] or ""))
        console.print(f"  ✓ #{n} {row['Company']} — {str(row['Role'])[:45]}: " +
                      (f"Status {cur} → {new_status}; " if new_status else "") + note)
    t.save()
