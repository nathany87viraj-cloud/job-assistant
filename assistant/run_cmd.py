"""`run` — discover → score → tailor → write to Excel → summary. No input needed (unless Excel is open)."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import date, datetime

from rich.console import Console
from rich.table import Table

from . import paths
from .filters import COUNTRY_TABS, detect_country, program_key, title_passes
from .models import Job
from .portals import apply_portal_info
from .scoring import evaluate, min_years_required
from .sources import archive_inbox, discover, jobs_from_inbox, load_companies
from .tailoring import ClaudeSignedOut, DraftError, draft_application
from .tracker import Tracker, backup

console = Console()


# ---- small JSON caches in .cache/ -----------------------------------------
def _seen_load() -> dict:
    p = paths.CACHE / "seen.json"
    return json.loads(p.read_text()) if p.exists() else {}


def _seen_save(seen: dict):
    paths.CACHE.mkdir(exist_ok=True)
    (paths.CACHE / "seen.json").write_text(json.dumps(seen, indent=0))


def cache_job(job: Job):
    d = paths.CACHE / "jobs"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{job.job_id}.json").write_text(json.dumps(job.to_dict(), default=str))


def cached_job(job_id: str) -> Job | None:
    p = paths.CACHE / "jobs" / f"{job_id}.json"
    return Job.from_dict(json.loads(p.read_text())) if p.exists() else None


def sync_prepared(tracker) -> int:
    """Self-healing: if a draft folder exists and passed the fact check, its row should say Prepared.
    (Covers runs that drafted letters but couldn't save the tracker.)"""
    rows = {str(r["Job ID"]): r for r in tracker.job_rows()}
    n = 0
    for meta in paths.APPLICATIONS.glob("*/job.json"):
        try:
            d = json.loads(meta.read_text())
        except json.JSONDecodeError:
            continue
        row = rows.get(str(d.get("job_id")))
        if row and not d.get("fact_check_problems") and \
                tracker.set_status(row["_tab"], row["_row"], "Prepared", only_if=("Found",)):
            n += 1
    return n


def _norm(url: str) -> str:
    return (url or "").strip().rstrip("/").lower()


def run(only=None, limit=None, max_drafts=None, no_draft=False, recheck=False):
    today = date.today()
    settings, profile = paths.load_settings(), paths.load_profile()
    threshold = int(settings.get("fit_score_to_tailor", 60))
    record_min = int(settings.get("record_min_score", 40))
    max_years = int(settings.get("max_years_to_record", 4))
    max_drafts = int(max_drafts if max_drafts is not None else settings.get("max_drafts_per_run", 12))
    for d in (paths.LOGS, paths.CACHE, paths.APPLICATIONS):
        d.mkdir(exist_ok=True)
    log_lines = [f"Run {datetime.now():%Y-%m-%d %H:%M}", ""]

    console.rule("[bold]Job assistant — run")
    for m in paths.sync_resumes(profile):
        console.print(m)
    bkp = backup(paths.TRACKER, paths.BACKUPS)
    tracker = Tracker(paths.TRACKER)
    console.print(f"📒 Tracker: {paths.TRACKER.name}" + (f"  (backup → backups/{bkp.name})" if bkp else "  (created new)"))
    known_ids, known_links = tracker.known()
    seen = {} if recheck else _seen_load()
    done_programs = {program_key(str(r["Company"]), str(r["Role"])) for r in tracker.job_rows()
                     if str(r["Status"]) in ("Submitted", "Prepared", "Interview", "Offer", "Skipped", "Rejected")}
    one_app = {c.lower() for c in settings.get("one_application_per_season") or []}
    cap = int(settings.get("max_applications_per_company") or 0)
    per_company = {}
    for r in tracker.job_rows():
        if str(r["Status"]) in ("Submitted", "Interview", "Offer", "Rejected", "Prepared"):
            per_company[str(r["Company"]).lower()] = per_company.get(str(r["Company"]).lower(), 0) + 1
    def over_cap(company: str) -> bool:
        return bool(cap) and per_company.get(company.lower(), 0) >= cap
    used_up = {str(r["Company"]).lower() for r in tracker.job_rows()
               if str(r["Status"]) == "Submitted" and str(r["Company"]).lower() in one_app}

    # 1) DISCOVER --------------------------------------------------------------
    companies = load_companies(only, limit)
    console.print(f"🔎 Checking {len(companies)} companies' job boards…")

    def progress(company, ats, n, err):
        if err:
            console.print(f"   [yellow]⚠ {company} ({ats}): couldn't read board[/]")
        elif n:
            console.print(f"   {company}: {n} entry-level title(s)")

    found, errors = discover(companies, settings, known_ids | set(seen), progress)
    inbox_jobs, processed_urls, inbox_msgs = jobs_from_inbox(load_companies())
    if inbox_jobs:
        console.print(f"📥 inbox.txt: {len(inbox_jobs)} link(s) read")
    for m in inbox_msgs:
        console.print(f"   [yellow]{m}[/]")

    page_html = {}
    candidates = []
    for job in found:
        candidates.append(job)
    for job, html in inbox_jobs:
        page_html[job.job_id] = html
        candidates.append(job)

    # 2) DEDUPE + SCORE ---------------------------------------------------------
    new_jobs, batch_ids = [], set()
    skipped_known = 0
    for job in candidates:
        jid = job.job_id
        if jid in known_ids or _norm(job.url) in known_links:
            skipped_known += 1
            continue
        if jid in batch_ids or (jid in seen and not job.from_inbox):
            continue
        batch_ids.add(jid)
        if job.company.lower() in used_up:
            seen[jid] = "one application per season — already applied"
            log_lines.append(f"SKIP  one-per-season | {job.company} | {job.title}")
            continue
        job.country = detect_country(job.location, job.country_hint, job.location_detail)
        if not job.country:
            if job.from_inbox:
                job.country = "USA"
                job.notes = "Country not detected — check the location. "
            else:
                seen[jid] = "not in target countries"
                log_lines.append(f"SKIP  not-target-country | {job.company} | {job.title} | {job.location}")
                continue
        evaluate(job, profile, settings, today)
        apply_portal_info(job, page_html.get(jid, ""))
        years = min_years_required(job.description)
        if years is not None and years > max_years and not job.from_inbox:
            seen[jid] = f"asks {years}+ years"
            log_lines.append(f"SKIP  asks {years}+ yrs | {job.company} | {job.title}")
            continue
        if job.score < record_min and not job.from_inbox:
            seen[jid] = f"score {job.score}"
            log_lines.append(f"SKIP  score {job.score:>3} | {job.company} | {job.title} | {job.reason}")
            continue
        new_jobs.append(job)

    # 3) TAILOR -----------------------------------------------------------------
    for j in new_jobs:
        if j.deadline and j.deadline < today:
            j.notes += f"Stated deadline {j.deadline:%m/%d/%y} has passed — check if still open. "
    # One letter per program: skip a role you've already applied to/prepared in another city,
    # and draft only the first of several cities posted at once (the others are noted).
    drafted_keys = set(done_programs)
    for j in sorted(new_jobs, key=lambda j: -j.score):
        k = program_key(j.company, j.title)
        if k in drafted_keys:
            j.notes += "Same role as one you've already applied to/prepared in another city — not drafted. "
            j.score_note_same = True
        else:
            drafted_keys.add(k)
    for j in sorted(new_jobs, key=lambda j: -j.score):
        if j.score >= threshold and not j.blockers and not getattr(j, "score_note_same", False):
            if over_cap(j.company):
                j.notes += f"Not drafted: you're at the {cap}-application cap for {j.company}. "
                j.score_note_same = True
            else:
                per_company[j.company.lower()] = per_company.get(j.company.lower(), 0) + 1
    eligible = sorted([j for j in new_jobs if j.score >= threshold and not j.blockers
                       and not getattr(j, "score_note_same", False)
                       and not (j.deadline and j.deadline < today)],
                      key=lambda j: (j.deadline or date(2100, 1, 1), -j.score))
    drafted_ok, drafted_review, draft_fail = [], [], []
    to_draft = [] if no_draft else eligible[:max_drafts]
    if to_draft:
        console.print(f"✍️  Drafting {len(to_draft)} cover letter(s) with Claude Code (≈30-60s each)…")
    signed_out = None
    for i, job in enumerate(to_draft, 1):
        console.print(f"   [{i}/{len(to_draft)}] {job.company} — {job.title[:60]}")
        try:
            ok, note, _ = draft_application(job, profile, settings)
            job.notes += note
            if ok:
                job.status = "Prepared"
                drafted_ok.append(job)
            else:
                drafted_review.append(job)
        except ClaudeSignedOut as e:
            signed_out = str(e)
            console.print(f"   [red]{e}[/]")
            break
        except DraftError as e:
            job.notes += f"Draft failed ({e}) — will retry next run."
            draft_fail.append(job)
    attempted = set(map(id, drafted_ok + drafted_review + draft_fail))
    for job in eligible:
        if id(job) not in attempted:
            job.notes += "Fit ≥ threshold — draft queued for next run."
    if signed_out:
        to_draft = [j for j in to_draft if id(j) in attempted]
    for job in new_jobs:
        if not job.blockers and job.score < threshold:
            job.notes += f"Below {threshold} — not tailored. "
        job.notes = (job.notes.strip() + " | " + job.reason).strip(" |")

    # 3b) BACKLOG: earlier "Found" jobs that qualified but weren't drafted yet
    remaining = max(0, max_drafts - len(to_draft)) if not (no_draft or signed_out) else 0
    backlog_done = []
    if remaining:
        backlog = []
        for row in tracker.job_rows():
            if str(row["Status"] or "") != "Found" or str(row["Blockers"] or "None") != "None":
                continue
            if not isinstance(row["Fit Score"], (int, float)) or row["Fit Score"] < threshold:
                continue
            job = cached_job(str(row["Job ID"]))
            if not job or (paths.ROOT / (job.folder or "_none_") / "job.json").exists():
                continue
            if job.deadline and job.deadline < today:
                continue
            if not title_passes(job.title, job.employment_type):   # rules may have tightened since it was found
                continue
            if job.company.lower() in used_up:
                continue
            k = program_key(job.company, job.title)
            if k in done_programs or k in {program_key(j.company, j.title) for _, j in backlog}:
                continue
            backlog.append((row, job))
        # respect the per-company cap: best fits first
        backlog.sort(key=lambda rj: -rj[1].score)
        kept = []
        for row, job in backlog:
            if over_cap(job.company):
                continue
            per_company[job.company.lower()] = per_company.get(job.company.lower(), 0) + 1
            kept.append((row, job))
        backlog = kept
        backlog.sort(key=lambda rj: (rj[1].deadline or date(2100, 1, 1), -rj[1].score))
        if backlog:
            console.print(f"✍️  Drafting from the queue ({min(remaining, len(backlog))} of {len(backlog)} waiting, "
                          "earliest deadline first)…")
        for row, job in backlog:
            if remaining <= 0:
                break
            console.print(f"   [backlog] {job.company} — {job.title[:60]}")
            try:
                ok, note, _ = draft_application(job, profile, settings)
                remaining -= 1
                cache_job(job)
                if ok and tracker.set_status(row["_tab"], row["_row"], "Prepared", only_if=("Found",)):
                    backlog_done.append(job)
            except ClaudeSignedOut as e:
                signed_out = str(e)
                break
            except DraftError as e:
                console.print(f"      [yellow]draft failed: {e}[/]")

    # 3c) SYNC: any letter on disk that passed the fact check → mark its row Prepared
    synced = sync_prepared(tracker)

    # 4) EXCEL ------------------------------------------------------------------
    by_country = defaultdict(list)
    for job in new_jobs:
        by_country[job.country].append(job)
    for tab in COUNTRY_TABS:
        jobs = sorted(by_country.get(tab, []), key=lambda j: -j.score)
        tracker.add_jobs(tab, jobs, today)
    new_accounts = tracker.ensure_accounts([j for j in new_jobs if j.status == "Prepared" or j in eligible], today)
    tracker.refresh_due_soon(today)
    tracker.stamp(f"{datetime.now():%m/%d/%y %I:%M %p} — {len(new_jobs)} new, {len(drafted_ok) + len(backlog_done) + synced} prepared")
    tracker.save()
    for job in new_jobs:
        cache_job(job)
    _seen_save(seen)
    archive_inbox(processed_urls)

    # 5) SUMMARY ------------------------------------------------------------------
    for job in new_jobs:
        log_lines.append(f"ADD   score {job.score:>3} | {job.country} | {job.company} | {job.title} | "
                         f"{job.status} | blockers: {'; '.join(job.blockers) or 'None'} | {job.reason}")
    log_lines += ["", "Board errors:"] + errors
    log_path = paths.LOGS / f"run_{datetime.now():%Y-%m-%d_%H%M}.txt"
    log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    _summary(today, new_jobs, drafted_ok, drafted_review, draft_fail, backlog_done + [None] * synced, eligible, to_draft,
             tracker, errors, log_path, skipped_known, threshold)
    if signed_out:
        console.print(f"\n[bold red]Cover letters were skipped:[/] {signed_out}\n"
                      "They'll be drafted automatically on your next `./jobs run`.")


def _summary(today, new_jobs, ok, review, fail, backlog, eligible, to_draft, tracker, errors, log_path,
             skipped_known, threshold):
    console.rule("[bold green]Summary")
    counts = Counter(j.country for j in new_jobs)
    by = " · ".join(f"{t} {counts[t]}" for t in COUNTRY_TABS if counts[t])
    console.print(f"[bold]{len(new_jobs)} new jobs found[/]" + (f"  ({by})" if by else ""))
    console.print(f"[bold green]{len(ok) + len(backlog)} prepared[/] (cover letter + answers ready)")
    if review:
        console.print(f"[yellow]{len(review)} draft(s) need your review[/] — see fact_check.txt in each folder")
    if fail:
        console.print(f"[red]{len(fail)} draft(s) failed[/] — will retry next run")
    queued = len(eligible) - len(to_draft)
    if queued > 0:
        console.print(f"{queued} more qualify and will be drafted next run")
    console.print(f"{sum(1 for j in new_jobs if j.blockers)} flagged with blockers · "
                  f"{sum(1 for j in new_jobs if not j.blockers and j.score < threshold)} below {threshold} · "
                  f"{skipped_known} already in tracker")

    top = sorted(new_jobs, key=lambda j: -j.score)[:12]
    if top:
        t = Table(title="Top new matches", show_lines=False)
        for h in ("Score", "Country", "Company", "Role", "Deadline", "Status / blockers"):
            t.add_column(h)
        for j in top:
            t.add_row(str(j.score), j.country, j.company[:22], j.title[:44],
                      j.deadline.strftime("%m/%d/%y") if j.deadline else "—",
                      ("; ".join(j.blockers) if j.blockers else j.status)[:34])
        console.print(t)

    ws, col = tracker.wb["Accounts"], tracker.acols
    todo = []
    for r in range(2, ws.max_row + 1):
        if str(ws.cell(r, col["Account Created"]).value or "").strip().lower() != "yes" and ws.cell(r, col["Account Key"]).value:
            todo.append((ws.cell(r, col["Company"]).value, ws.cell(r, col["Portal"]).value,
                         ws.cell(r, col["Sign-up Link"]).value))
    if todo:
        console.print(f"\n[bold]Accounts to create ({len(todo)})[/] — needed before `apply` for your "
                      "prepared/queued jobs. Create each, then set 'Account Created' = Yes on the Accounts tab:")
        for company, portal, link in todo[:25]:
            console.print(f"  • {company} — {portal}: {link}")
        if len(todo) > 25:
            console.print(f"  … and {len(todo) - 25} more on the Accounts tab.")
    else:
        console.print("\nNo portal accounts needed right now.")
    if errors:
        console.print(f"\n[yellow]{len(errors)} job board(s) couldn't be read this time[/] (details in the log).")
    console.print(f"\n📄 Log: logs/{log_path.name}")
    console.print("Open job_tracker.xlsx to review. Next: create any accounts above, then `./jobs apply`.")
