"""Daily check of your queue: is each posting still open? Any closing date we don't have yet?

- Closed postings come off your list (Status → Skipped, note "Posting closed (checked MM/DD/YY)").
- A posting the company re-listed under a new link gets the new link (so apply opens the right page).
- Deadlines found in the live posting are filled in.
Only the tool's own cells are touched (Status, Deadline, Link, the start of Notes). Runs in the 7 AM routine.
"""
from __future__ import annotations

import json
import time
from datetime import date

from rich.console import Console

from . import paths
from .scoring import extract_deadline
from .tracker import Tracker, backup, to_date, wait_until_closed
from .web import SESSION, html_to_text

console = Console()


def _closed_text(text: str) -> bool:
    from .apply_cmd import CLOSED_RE
    return bool(CLOSED_RE.search(text[:8000]))


def _workday(j: dict, tab: str, today: date):
    host, site = j["board"].split("/", 1)
    tenant = host.split(".")[0]
    for attempt in range(3):
        r = SESSION.get(f"https://{host}/wday/cxs/{tenant}/{site}{j['native_id']}", timeout=25,
                        headers={"Accept": "application/json"})
        if r.status_code == 200:
            info = (r.json() or {}).get("jobPostingInfo") or {}
            if not info:
                break
            if info.get("canApply") is False or info.get("posted") is False:
                return "closed", None, None
            dl = to_date(info.get("endDate")) if info.get("endDate") else \
                extract_deadline(html_to_text(info.get("jobDescription", "")), tab, today)
            return "open", dl, None
        if r.status_code in (404, 410) or (r.status_code == 403 and '"S22"' in r.text):
            break                                   # Workday's answer for a removed posting
        time.sleep(3 * (attempt + 1))               # busy — slow down and retry
    else:
        return "unknown", None, None
    # Removed at this link — maybe re-posted under a new one with the same title?
    r = SESSION.post(f"https://{host}/wday/cxs/{tenant}/{site}/jobs", timeout=25,
                     json={"limit": 20, "offset": 0, "searchText": j["title"][:60], "appliedFacets": {}})
    if r.status_code == 200:
        for p in r.json().get("jobPostings", []):
            if (p.get("title") or "").strip().lower() == j["title"].strip().lower() and p.get("externalPath"):
                return "moved", None, p["externalPath"]
    return "closed", None, None


def _check(j: dict, tab: str, today: date):
    src, board, nid = j.get("source"), j.get("board") or "", str(j.get("native_id") or "")
    if src == "Workday" and nid and "/" in board:
        return _workday(j, tab, today)
    if src == "Greenhouse" and nid:
        r = SESSION.get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{nid}", timeout=25)
        if r.status_code == 404:
            return "closed", None, None
        return "open", extract_deadline(html_to_text(r.json().get("content", "")), tab, today), None
    if src == "Lever" and nid:
        r = SESSION.get(f"https://api.lever.co/v0/postings/{board}/{nid}", timeout=25)
        if r.status_code == 404:
            return "closed", None, None
        d = r.json()
        return "open", extract_deadline(d.get("descriptionPlain", ""), tab, today), None
    if src == "SmartRecruiters" and nid:
        r = SESSION.get(f"https://api.smartrecruiters.com/v1/companies/{board}/postings/{nid}", timeout=25)
        if r.status_code == 404:
            return "closed", None, None
        sec = r.json().get("jobAd", {}).get("sections", {})
        text = html_to_text(" ".join(v.get("text", "") for v in sec.values() if isinstance(v, dict)))
        return "open", extract_deadline(text, tab, today), None
    if src == "Ashby" and nid:
        r = SESSION.get(f"https://api.ashbyhq.com/posting-api/job-board/{board}", timeout=25)
        return ("open", None, None) if nid in {x.get("id") for x in r.json().get("jobs", [])} else ("closed", None, None)
    url = j.get("url") or j.get("apply_url")
    if not url:
        return "unknown", None, None
    r = SESSION.get(url, timeout=25, headers={"Accept": "text/html"})
    if r.status_code in (404, 410):
        return "closed", None, None
    text = html_to_text(r.text)
    return ("closed", None, None) if _closed_text(text) else ("open", extract_deadline(text, tab, today), None)


def check_queue(today: date | None = None, quiet: bool = False) -> dict:
    from .apply_cmd import load_application
    today = today or date.today()
    t = Tracker(paths.TRACKER)
    rows = [r for r in t.job_rows() if str(r["Status"]) == "Prepared"]
    results = []
    for r in rows:
        found = load_application(str(r["Job ID"]))
        if not found:
            continue
        j, folder = found
        try:
            state, dl, new_path = _check(j, r["_tab"], today)
        except Exception:
            state, dl, new_path = "unknown", None, None
        results.append((str(r["Job ID"]), state, dl, new_path, j, folder))
        time.sleep(0.8)                              # be polite to the job sites

    wait_until_closed(paths.TRACKER)
    backup(paths.TRACKER, paths.BACKUPS)
    t = Tracker(paths.TRACKER)
    summary = {"closed": [], "moved": [], "deadlines": [], "unknown": 0, "checked": len(results)}
    for jid, state, dl, new_path, j, folder in results:
        row = t.find_row(jid)
        if not row or str(row["Status"]) != "Prepared":
            continue
        ws, col = t.wb[row["_tab"]], t.cols[row["_tab"]]
        name = f"{row['Company']} — {str(row['Role'])[:60]}"
        if state == "closed":
            if t.set_status(row["_tab"], row["_row"], "Skipped", only_if=("Prepared",)):
                ws.cell(row["_row"], col["Notes"], f"Posting closed (checked {today:%m/%d/%y}) | " + str(row.get("Notes") or ""))
                summary["closed"].append(name)
        elif state == "moved":
            host, site = j["board"].split("/", 1)
            j["native_id"], j["url"] = new_path, f"https://{host}/{site}{new_path}"
            j["apply_url"] = j["url"] + "/apply"
            (folder / "job.json").write_text(json.dumps(j, indent=1))
            ws.cell(row["_row"], col["Link"], j["url"])
            summary["moved"].append(name)
        elif state == "open" and dl and dl != to_date(row["Deadline"]) and dl >= today:
            ws.cell(row["_row"], col["Deadline"], dl).number_format = "mm/dd/yy"
            summary["deadlines"].append(f"{name} → {dl:%b %d}")
        elif state == "unknown":
            summary["unknown"] += 1
    if summary["closed"] or summary["moved"] or summary["deadlines"]:
        t.save()
    if not quiet:
        console.print(f"🔎 Checked {summary['checked']} queued postings: {len(summary['closed'])} closed (removed), "
                      f"{len(summary['moved'])} re-posted (link updated), {len(summary['deadlines'])} new deadline(s)"
                      + (f", {summary['unknown']} couldn't be checked" if summary["unknown"] else ""))
        for k in ("closed", "moved", "deadlines"):
            for n in summary[k]:
                console.print(f"   {dict(closed='✗ closed', moved='↻ new link', deadlines='⏰')[k]}: {n}")
    return summary
