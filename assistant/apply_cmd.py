"""`apply` — fill each Prepared application in a visible browser, then hand over for YOU to submit.

Hard limits: never clicks the final Submit button, never solves CAPTCHAs, never creates accounts,
never types passwords. At each of those points it pauses and tells you what's needed.
"""
from __future__ import annotations

import json
import re
from datetime import date

from docx import Document
from rich.console import Console

from . import paths
from .answers import Answerer
from .formfill import (FillReport, decline_cookies, fill_page, learn_from_page, has_captcha, has_password_field, safe_click,
                       wait_for_login_or_form)
from .tracker import Tracker, backup, to_date
from .workday_experience import fill_experience

console = Console()


class SkipJob(Exception):
    pass


class QuitAll(Exception):
    pass


# Set by the Apply page (./jobs app): questions go to its chat instead of the terminal.
UI = None


def safe_input(prompt: str, default: str = "") -> str:
    """input() that survives odd keys (e.g. Ctrl+Y then `fg`): re-attaches to the terminal and asks again."""
    import sys
    if UI is not None:
        from .web_ui import choices_for
        text, choices = choices_for(prompt)
        return UI.ask(text, choices)
    for _ in range(3):
        try:
            return input(prompt)
        except EOFError:
            try:
                sys.stdin = open("/dev/tty")
                print("\n   (Got an unexpected keypress — please answer again.)")
            except OSError:
                return default
    return default


def ask(prompt: str) -> str:
    """Wait for you in the terminal. Enter = continue, s = skip this job, q = stop for today."""
    if UI is not None:
        go = "Start application" if "Ready to start" in prompt else "Done — continue" if "then press Enter" in prompt \
            or "press Enter" in prompt else "Continue"
        ans = UI.ask(prompt.replace("press Enter", "click below").replace("Press Enter", "Click below"),
                     [(go, ""), ("Skip this job", "s"), ("Quit for today", "q")])
        if ans == "q":
            raise QuitAll()
        if ans == "s":
            raise SkipJob()
        return ans
    ans = safe_input(f"\n👉 {prompt}\n   [Enter] continue · [s] skip this job · [q] quit: ").strip().lower()
    if ans == "q":
        raise QuitAll()
    if ans == "s":
        raise SkipJob()
    return ans


# ------------------------------------------------------------------ data for a job
def load_application(job_id: str) -> tuple[dict, "Path"] | None:
    for meta in paths.APPLICATIONS.glob("*/job.json"):
        try:
            d = json.loads(meta.read_text())
        except json.JSONDecodeError:
            continue
        if d.get("job_id") == job_id:
            return d, meta.parent
    return None


def cover_letter_text(folder) -> str:
    docx = next(folder.glob("*Cover_Letter*.docx"), None)
    if not docx:
        return ""
    paras = [p.text for p in Document(docx).paragraphs]
    start = next((i for i, t in enumerate(paras) if t.strip().lower().startswith("dear")), 0)
    return "\n\n".join(t for t in paras[start:] if t.strip())


def report_to_terminal(rep: FillReport):
    if rep.filled:
        names = list(dict.fromkeys(l[:30] for l, _, _ in rep.filled))
        console.print(f"   [green]✓ Filled {len(names)} field(s)[/]: " + ", ".join(names[:14]) + (" …" if len(names) > 14 else ""))
    for key, label in rep.uploads:
        console.print(f"   [green]✓ Uploaded {dict(cover='cover letter', transcript='transcript').get(key, 'resume')}[/] ({label[:40]})")
    if rep.eeo:
        console.print(f"   [cyan]• Demographic questions left for you:[/] " + "; ".join(x[:40] for x in rep.eeo[:6]))
    if rep.consent:
        console.print(f"   [cyan]• Consent/terms boxes left for you:[/] " + "; ".join(x[:40] for x in rep.consent[:4]))
    req = rep.required_unsure()
    opt = rep.optional_unsure()
    if req:
        console.print("   [bold yellow]⚠ Required fields I couldn't confidently fill:[/]")
        for l in req[:15]:
            console.print(f"      – {l[:90]}")
    if opt:
        console.print(f"   [dim]Optional fields left blank: {', '.join(l[:25] for l in opt[:8])}[/]")


def check_blockers(page, company: str, tracker: Tracker, account_key: str, captcha_only_if_no_form=True):
    """Login / CAPTCHA → hand control to you. A CAPTCHA *widget* next to a form is handled at the end
    (you tick it just before submitting); a CAPTCHA that blocks the page is handled now."""
    form_visible = page.locator("input:visible, textarea:visible").count() > 2
    if has_captcha(page) and not (captcha_only_if_no_form and form_visible):
        console.print("   [bold red]🛑 CAPTCHA / human check on screen.[/] I never solve these.")
        ask("Complete it in the browser, then press Enter.")
    if has_password_field(page):
        console.print(f"   [bold yellow]🔐 Sign-in page for {company}.[/] I never type passwords or create accounts.")
        console.print(f"      Sign in — or click Create Account and use [bold]{paths.load_profile()['personal']['email']}[/] — in the browser.")
        ask("Press Enter once you're signed in and see the application.")
        if account_key and not fresh_tracker().accounts().get(account_key, False):
            if safe_input(f"   Mark '{account_key}' as created on the Accounts tab? [Y/n]: ", "y").strip().lower() in ("", "y", "yes"):
                mark_account_created(tracker, account_key)


CLOSED_RE = re.compile(r"page you are looking for (doesn.t|does not) exist|no longer (available|accepting|open)|"
                       r"job (is )?(no longer|not) (available|found)|position has been (filled|closed)|"
                       r"this job (has )?(expired|closed)|posting (has )?(expired|closed)|page not found|"
                       r"we couldn.t find (that|this) (job|page)|job you('re| are) looking for", re.I)


def posting_closed(page) -> bool:
    try:
        page.wait_for_timeout(1500)
        return bool(CLOSED_RE.search(page.inner_text("body", timeout=5000)[:6000]))
    except Exception:
        return False


def fresh_tracker() -> Tracker:
    """Re-read the tracker from disk right before any change, so edits you made in Excel
    while `apply` was running are never overwritten by an older copy."""
    from .tracker import wait_until_closed
    wait_until_closed(paths.TRACKER)
    return Tracker(paths.TRACKER)


def mark_account_created(tracker: Tracker, key: str):
    tracker = fresh_tracker()
    ws, col = tracker.wb["Accounts"], tracker.acols
    for r in range(2, ws.max_row + 1):
        if str(ws.cell(r, col["Account Key"]).value or "").strip() == key:
            if str(ws.cell(r, col["Account Created"]).value or "").strip().lower() != "yes":
                ws.cell(r, col["Account Created"], "Yes")
                if not ws.cell(r, col["Email Used"]).value:
                    ws.cell(r, col["Email Used"], paths.load_profile()["personal"]["email"])
                c = ws.cell(r, col["Date Created"], date.today())
                c.number_format = "mm/dd/yy"
            break
    tracker.save()


# ------------------------------------------------------------------ portal flows
def fill_single_page(page, answerer, files, tracker, company, account_key) -> FillReport:
    """Greenhouse, Lever, Ashby, SmartRecruiters and most company sites: one long form."""
    check_blockers(page, company, tracker, account_key)
    # Lever/Ashby job pages sometimes show the description first with an "Apply" link
    for txt in ("Apply for this job", "Apply to this job", "Apply now", "I'm interested"):
        btn = page.get_by_role("link", name=re.compile(txt, re.I)).or_(page.get_by_role("button", name=re.compile(txt, re.I)))
        if btn.count() and page.locator("input[type=file]").count() == 0:
            safe_click(btn.first)
            page.wait_for_load_state("domcontentloaded")
            page.wait_for_timeout(1500)
            break
    rep = fill_page(page, answerer, files)
    page.wait_for_timeout(800)
    fill_page(page, answerer, files, rep)          # second pass: fields that appear after earlier answers
    return rep


def step_name(page) -> str:
    """The current Workday step (e.g. "My Experience") — not the job title, which is also an <h2>."""
    try:
        return (page.evaluate("""() => {
            const h = [...document.querySelectorAll('h2')].find(e => e.getAttribute('data-automation-id') !== 'jobTitleHeading'
                         && e.textContent.trim() && !/^current step/i.test(e.textContent.trim()));
            if (h) return h.textContent;
            const sel = ['[data-automation-id="progressBarActiveStep"]', '[aria-current="step"]'];
            for (const s of sel) { const e = document.querySelector(s); if (e && e.innerText.trim()) return e.innerText; }
            return ''; }""") or "").strip()
    except Exception:
        return ""


FIELDS_SEL = ("input:visible, textarea:visible, select:visible, button[aria-haspopup=listbox]:visible, "
              "[role=radio]:visible, [role=checkbox]:visible")


def wait_for_fields(page, max_seconds: float = 10) -> int:
    """Wait until the number of form fields stops changing (Workday renders questions late)."""
    last, stable = -1, 0
    for _ in range(int(max_seconds / 0.7)):
        try:
            n = page.locator(FIELDS_SEL).count()
        except Exception:
            n = 0
        if n == last and n > 0:
            stable += 1
            if stable >= 2:
                return n
        else:
            stable = 0
        last = n
        page.wait_for_timeout(700)
    return max(last, 0)


def save_snapshot(page, company: str, step: str):
    """Private debugging aid: what the tool saw on each Workday step (stays in logs/, never uploaded)."""
    try:
        from .formfill import SCAN_JS
        from .models import slug
        d = paths.LOGS / "apply_debug"
        d.mkdir(parents=True, exist_ok=True)
        from datetime import datetime as _dt
        base = d / f"{_dt.now():%Y-%m-%d_%H%M%S}_{slug(company, 25)}_{slug(step, 30) or 'page'}"
        base.with_suffix(".json").write_text(json.dumps(page.evaluate(SCAN_JS), indent=1), encoding="utf-8")
        base.with_suffix(".html").write_text(page.content(), encoding="utf-8")
    except Exception:
        pass


def looks_submitted(page) -> bool:
    """Workday's confirmation page / candidate home after you click Submit."""
    try:
        txt = page.locator("body").inner_text(timeout=3000)[:4000]
    except Exception:
        return False
    if page.locator(WD_NEXT).count():
        return False                                    # still inside the application
    return bool(re.search(r"application (has been |was )?submitted|thank you for (applying|your application)|"
                          r"successfully submitted|you have (already )?applied", txt, re.I | re.M))


WD_NEXT = '[data-automation-id="bottom-navigation-next-button"], [data-automation-id="pageFooterNextButton"]'


def fill_workday(page, answerer, files, tracker, company, account_key) -> FillReport:
    total = FillReport()
    page.wait_for_timeout(2500)
    decline_cookies(page)
    # Start screen: first time with this company → "Autofill with Resume" (Workday reads your resume);
    # once you've applied there before → "Use My Last Application".
    has_account = bool(account_key) and Tracker(paths.TRACKER).accounts().get(account_key, False)
    order = (("Use My Last Application", "Autofill with Resume", "Apply Manually") if has_account
             else ("Autofill with Resume", "Apply Manually", "Use My Last Application"))
    for name in order:
        b = page.get_by_role("button", name=re.compile(name, re.I)).or_(page.get_by_role("link", name=re.compile(name, re.I)))
        if b.count():
            safe_click(b.first)
            page.wait_for_timeout(2500)
            break
    wait_for_login_or_form(page, 12)
    files = dict(files)
    check_blockers(page, company, tracker, account_key)
    page.wait_for_timeout(1500)

    reviewed_experience = False
    files = dict(files)            # local copy: once the resume is uploaded, don't upload it again on later pages
    for _ in range(14):
        page.wait_for_timeout(1500)
        check_blockers(page, company, tracker, account_key)
        heading = ""
        try:
            # The current step's name (e.g. "My Experience") — not the job title, which is also an <h2>.
            heading = step_name(page)
        except Exception:
            pass
        nxt = page.locator(WD_NEXT)
        next_text = nxt.first.inner_text(timeout=3000).strip() if nxt.count() else ""
        console.print(f"   [bold]Workday step:[/] {heading.strip()[:60] or '(page)'}")
        if re.search(r"^\s*submit", next_text, re.I) or re.search(r"review", heading, re.I):
            total.reached_review = True
            return total                            # Review page — stop here for you

        exp_notes = []
        on_experience = bool(re.search(r"experience", heading, re.I)) or page.locator(
            '[id="Work-Experience-section"], [id="Education-section"]').count() > 0
        if on_experience:
            try:
                exp_notes = fill_experience(page, answerer.p)
            except Exception as e:
                exp_notes = [f"? Couldn't update experience automatically ({type(e).__name__}) — please check it yourself"]
            for n in exp_notes:
                color = "green" if n.startswith(("✓", "+")) else "yellow"
                console.print(f"   [{color}]{n}[/]")
        n_fields = wait_for_fields(page)             # Workday loads questions a moment after the page title
        save_snapshot(page, company, heading)
        rep = fill_page(page, answerer, files)
        page.wait_for_timeout(600)
        fill_page(page, answerer, files, rep)
        if n_fields == 0 and not re.search(r"autofill|resume", heading, re.I):
            console.print("   [yellow]I couldn't see any questions on this page (saved a snapshot for Claude to "
                          "check in logs/apply_debug/).[/]")
        total.merge(rep)
        report_to_terminal(rep)

        need_you = []
        if on_experience and not reviewed_experience:
            need_you.append("Review Work Experience + Education against your resume (I matched them to profile.yaml "
                            "— see the lines above). Delete any junk entries, and add the LSE course if you want it.")
            reviewed_experience = True
        if re.search(r"voluntary|disclos|self.?identif", heading, re.I) or rep.eeo or rep.consent:
            need_you.append("Answer the demographic questions and tick any terms/consent boxes yourself.")
        if rep.required_unsure():
            need_you.append("Fill the required fields listed above.")
        if need_you:
            for n in need_you:
                console.print(f"   [yellow]→ {n}[/]")
            ask("Do that in the browser (don't click Save and Continue — I will), then press Enter.")
            got = learn_from_page(page, rep)
            if got:
                console.print("   [dim]Remembered your choice(s) for next time: " +
                              "; ".join(f"{k[:40]} → {v}" for k, v in got.items()) + "[/]")

        if not nxt.count():
            if looks_submitted(page):
                console.print("   [bold green]This looks like Workday's page after submitting.[/]")
                total.reached_review = True
                total.submitted_seen = True
                return total
            ask("I can't find Workday's 'Save and Continue' button. Move to the next page yourself, then press Enter.")
            continue
        before = heading
        if not safe_click(nxt.first):
            total.reached_review = True
            return total                            # it's the Submit button — stop
        page.wait_for_timeout(3000)
        after = step_name(page)
        if after == before:                         # Workday didn't move on — something on the page is missing
            errs = page.locator('[data-automation-id*="error" i]:visible, [role=alert]:visible')
            msgs = [t.strip()[:90] for t in errs.all_inner_texts()[:6] if t.strip()]
            console.print("   [bold yellow]Workday didn't move to the next page.[/]" +
                          ("" if not msgs else " It says: " + "; ".join(msgs)))
            ask("Fix what's highlighted in the browser and click 'Save and Continue' YOURSELF, "
                "then press Enter here once the next page is showing.")
    console.print("   [yellow]I stopped after many pages without reaching Review.[/]")
    return total


# ------------------------------------------------------------------ main loop
def show_queue(rows: list[dict], accounts: dict):
    """The list shown every time apply starts: what's coming up, in order, and whether you have the account.
    One line per job, account mark first, so it still reads in a narrow terminal."""
    if UI is not None:
        UI.post("queue", f"{len(rows)} job(s) to apply for", jobs=[{
            "company": re.sub(r"\s*\(.*", "", str(r["Company"])), "role": str(r["Role"]), "country": r["_tab"],
            "account": "none" if not str(r.get("Account Key") or "").strip()
            else "have" if accounts.get(str(r.get("Account Key")).strip()) else "create"} for r in rows])
        return
    width = max(console.width, 40)
    need = {}
    console.print("[bold]Up next[/]  ([green]✓[/] have account · [red]✗[/] create first · [dim]–[/] none needed)")
    for i, r in enumerate(rows, 1):
        key = str(r.get("Account Key") or "").strip()
        company = re.sub(r"\s*\(.*", "", str(r["Company"]))
        if not key:
            mark = "[dim]–[/]"
        elif accounts.get(key):
            mark = "[green]✓[/]"
        else:
            mark = "[bold red]✗[/]"
            need.setdefault(key, company)
        ctry = {"Singapore": "SG", "India": "IN", "Dubai": "UAE"}.get(r["_tab"], r["_tab"])
        head = f"{i:>2} {{}} {company} ({ctry}) — "
        room = width - len(head.format("x")) - 1
        role = str(r["Role"])
        role = role if len(role) <= room else role[:max(room - 1, 8)] + "…"
        console.print(head.format(mark) + role, overflow="ellipsis", no_wrap=True, highlight=False)
    if need:
        console.print("[bold]Accounts to create[/] (vnathany@iu.edu): " + ", ".join(need.values()))
    console.print()


def apply(only: str | None = None):
    from playwright.sync_api import sync_playwright

    profile = paths.load_profile()
    for m in paths.sync_resumes(profile):
        console.print(m)
    if not paths.TRACKER.exists():
        console.print("No tracker yet — run ./jobs run first.")
        return
    backup(paths.TRACKER, paths.BACKUPS)
    next_ids = set()
    try:                                           # pick up what you ticked on the web dashboard
        from .dashboard_cmd import read_ticks, sync_ticks
        for c in sync_ticks():
            console.print(f"  ✓ from your dashboard — {c}")
        next_ids = {v.get("job_id") for v in read_ticks().values() if v.get("kind") == "apply_next" and v.get("done")}
    except Exception as e:
        console.print(f"[dim]Dashboard ticks not read ({e}).[/]")
    tracker = Tracker(paths.TRACKER)
    accounts = tracker.accounts()
    today = date.today()

    prepared = [r for r in tracker.job_rows() if str(r["Status"] or "").strip() == "Prepared"]
    on_hold = [r for r in prepared if str(r.get("Notes") or "").upper().startswith("ON HOLD")]
    rows = [r for r in prepared if r not in on_hold]
    if on_hold:
        console.print(f"[dim]{len(on_hold)} job(s) on hold (Notes start with 'ON HOLD'): "
                      + ", ".join(sorted({str(r['Company']) for r in on_hold})) + " — skipped.[/]")
    if only:
        rows = [r for r in rows if only.lower() in f"{r['Company']} {r['Role']}".lower()]
    expired = [r for r in rows if to_date(r["Deadline"]) and to_date(r["Deadline"]) < date.today()]
    if expired:
        rows = [r for r in rows if r not in expired]
        console.print(f"[yellow]{len(expired)} job(s) left out — their deadline has passed:[/] " +
                      "; ".join(f"{r['Company']}: {str(r['Role'])[:45]} ({to_date(r['Deadline']):%m/%d})" for r in expired))
    # Jobs you starred "Apply next" on the dashboard go first; then earliest deadline, best fit.
    rows.sort(key=lambda r: (str(r["Job ID"]) not in next_ids, to_date(r["Deadline"]) or date(2100, 1, 1), -(r["Fit Score"] or 0)))
    if next_ids & {str(r["Job ID"]) for r in rows}:
        console.print(f"⭐ {len(next_ids & {str(r['Job ID']) for r in rows})} job(s) you picked on the dashboard come first.")
    if not rows:
        console.print("No jobs with Status = Prepared. Run ./jobs run first (or check your filter).")
        return

    console.rule(f"[bold]Apply — {len(rows)} prepared job(s), earliest deadline first")
    show_queue(rows, accounts)
    console.print("I fill each form and stop before the final Submit. You review and click Submit yourself.\n" +
                  ("Work in the Chrome window on the left; I'll ask you things here." if UI is not None else
                   "[bold]Keep this terminal visible — whenever Chrome seems to be waiting, look here: "
                   "I'll be asking you something.[/]"))
    paths.BROWSER_PROFILE.mkdir(exist_ok=True)
    submitted = 0
    with sync_playwright() as pw:
        try:
            ctx = pw.chromium.launch_persistent_context(
                str(paths.BROWSER_PROFILE), channel="chrome", headless=False, no_viewport=True,
                args=["--start-maximized"], accept_downloads=False)
        except Exception as e:
            if re.search(r"SingletonLock|ProcessSingleton|profile directory", str(e)):
                console.print("\n[bold yellow]Another `apply` (or its Chrome window) is still open.[/] Only one can use "
                              "your saved logins at a time.\n  → In that other terminal type [bold]q[/] and press Enter "
                              "(then Enter again to close its Chrome), and run this command again.")
                return
            raise
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        quitting = False
        if UI is not None:
            UI.ctx = ctx
            UI.attach_panel(ctx, page)
        try:
            for i, row in enumerate(rows, 1):
                found = load_application(str(row["Job ID"]))
                dl = to_date(row["Deadline"])
                console.rule(f"[{i}/{len(rows)}] {row['Company']} — {row['Role'][:60]}")
                console.print(f"   Country: {row['_tab']} · Portal: {row['Portal']} · "
                              f"Deadline: {dl.strftime('%m/%d/%y') if dl else 'not listed'} · Fit: {row['Fit Score']}")
                if not found:
                    console.print("   [yellow]No application folder found for this job — skipping. "
                                  "(Run ./jobs run to draft it.)[/]")
                    continue
                job, folder = found
                job["_cover_letter_text"] = cover_letter_text(folder)
                files = {"resume": paths.resume_path(profile, job.get("resume") or "Kelley"),
                         "cover": folder / job.get("cover_letter_file", "")}
                if paths.document_path(profile, "transcript"):
                    files["transcript"] = paths.document_path(profile, "transcript")
                files = {k: v for k, v in files.items() if v.exists() and v.is_file()}
                acct = str(row.get("Account Key") or "")
                if acct and not accounts.get(acct, False):
                    console.print(f"   [cyan]This portal needs an account ({acct}). I'll pause at the sign-in page.[/]")
                console.print(f"   Files: {', '.join(p.name for p in files.values())}")
                console.print(f"   Answers I'll use: {folder.relative_to(paths.ROOT)}/answers.txt")
                try:
                    try:   # show the posting in Chrome while you decide (instead of a blank page)
                        page.goto(job.get("url") or job.get("apply_url"), wait_until="domcontentloaded", timeout=45000)
                        decline_cookies(page)
                    except Exception:
                        pass
                    if posting_closed(page):
                        console.print("[yellow]This posting looks closed — the page says it no longer exists.[/]")
                        if safe_input("   Take it off your list? [Y/n]: ", "y").strip().lower() in ("", "y", "yes"):
                            t2 = fresh_tracker()
                            fr = t2.find_row(str(row["Job ID"]))
                            if fr and t2.set_status(fr["_tab"], fr["_row"], "Skipped", only_if=("Prepared",)):
                                t2.wb[fr["_tab"]].cell(fr["_row"], t2.cols[fr["_tab"]]["Notes"],
                                                       f"Posting closed {today:%m/%d/%y} | " + str(fr.get("Notes") or ""))
                                t2.save()
                                console.print("   Removed from your list.")
                            raise SkipJob()
                    ask("Chrome is showing this job's posting. Ready to start the application?")
                    url = job.get("apply_url") or job.get("url")
                    page.goto(url, wait_until="domcontentloaded", timeout=60000)
                    page.wait_for_timeout(2000)
                    decline_cookies(page)
                    answerer = Answerer(profile, job, row["Portal"])
                    if row["Portal"] == "Workday" or "myworkday" in url:
                        rep = fill_workday(page, answerer, files, tracker, row["Company"], acct)
                        if not getattr(rep, "reached_review", False):
                            console.print("   [bold yellow]⚠ I did NOT reach the Review page.[/] Finish the remaining "
                                          "pages yourself in Chrome before submitting.")
                    else:
                        rep = fill_single_page(page, answerer, files, tracker, row["Company"], acct)
                        report_to_terminal(rep)
                    check_blockers(page, row["Company"], tracker, acct)
                    if has_captcha(page):
                        console.print("   [cyan]• There's a human-check (CAPTCHA) on the page — you'll need to complete "
                                      "it yourself before submitting.[/]")

                    console.print("\n   [bold green]🟢 Stopped before the final Submit.[/] Please review EVERYTHING in the "
                                  "browser — especially anything listed above — then click Submit yourself.")
                    console.print(f"   Drafted answers to copy/paste if needed: {folder.relative_to(paths.ROOT)}/answers.txt")
                    if getattr(rep, "submitted_seen", False):
                        console.print("   It looks like you've already submitted this one.")
                    else:
                        ask("After you've clicked Submit (or decided not to), press Enter.")
                    confirm = safe_input("   Did you click Submit AND see the company's confirmation message?\n"
                                    "   Type  submitted  (or yes) to mark it Submitted — anything else keeps it Prepared: ")
                    if re.fullmatch(r"\s*(submit(ted)?|yes|y)\s*\.?\s*", confirm, re.I):
                        tracker = fresh_tracker()
                        fresh = tracker.find_row(str(row["Job ID"]))
                        if fresh and tracker.set_status(fresh["_tab"], fresh["_row"], "Submitted",
                                                        only_if=("Prepared",), submitted_on=today):
                            tracker.save()
                            submitted += 1
                            console.print(f"   [green]✓ Marked Submitted ({today:%m/%d/%y}).[/]")
                        else:
                            console.print("   [yellow]Status was changed by hand — left as is.[/]")
                    else:
                        console.print("   Left as Prepared — it'll come up again next time.")
                except SkipJob:
                    console.print("   Skipped for now (still Prepared).")
                    continue
                except (QuitAll, KeyboardInterrupt):
                    raise
                except Exception as e:                     # one job's problem never ends the session
                    if "closed" in str(e).lower() and "target" in str(e).lower():
                        console.print("\n   [yellow]Chrome was closed — stopping here. Nothing was marked Submitted.[/]")
                        raise QuitAll()
                    console.print(f"\n   [bold red]Something went wrong on this job[/] ({type(e).__name__}: {str(e)[:150]}).\n"
                                  "   It stays Prepared. Your Chrome window is still open — you can finish this "
                                  "application by hand.")
                    ask("Press Enter to go to the next job.")
                    continue
        except QuitAll:
            console.print("\nStopping for today.")
            quitting = True
        finally:
            # On the Apply page, Quit means quit: close Chrome straight away and go back to the dashboard.
            if not (UI is not None and quitting):
                try:   # never yank the browser away while you might still be working in it
                    safe_input("\n👉 Press Enter to close the Chrome window (finish anything you're doing in it first): ")
                except (EOFError, KeyboardInterrupt):
                    pass
            try:
                ctx.close()
            except Exception:
                pass          # Chrome was already closed — that's fine
    console.rule("[bold]Done")
    console.print(f"{submitted} application(s) marked Submitted. Run ./jobs status to see your pipeline.")
    if submitted:
        try:                                      # refresh the private web dashboard
            from .dashboard_cmd import deploy
            deploy()
        except Exception:
            pass
