"""Command-line entry point:  ./jobs run | ./jobs apply | ./jobs status"""
import argparse
import sys
import warnings

warnings.filterwarnings("ignore", message=".*doesn't match a supported version.*")

from .tracker import TrackerError  # noqa: E402
from . import paths  # noqa: E402


def main():
    p = argparse.ArgumentParser(prog="jobs", description="Viraj's job application assistant")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="find new jobs, score, tailor, update Excel")
    r.add_argument("--only", help="comma-separated company names to check (e.g. 'Citi,Stripe')")
    r.add_argument("--limit", type=int, help="only check the first N companies (for testing)")
    r.add_argument("--max-drafts", type=int, help="override max cover letters this run")
    r.add_argument("--no-draft", action="store_true", help="skip cover-letter drafting")
    r.add_argument("--recheck", action="store_true", help="re-look at jobs previously skipped")

    sub.add_parser("status", help="show pipeline and deadlines in the next 7 days")
    sub.add_parser("checklive", help="check queued postings are still open; update links and deadlines")
    sub.add_parser("dashboard", help="update your private web dashboard on Vercel")
    apl = sub.add_parser("app", help="open the Apply page on this Mac (chat docked inside Chrome)")
    apl.add_argument("--background", action="store_true", help="run quietly (used at login); don't open a page")
    sub.add_parser("daily", help="once-a-day routine: run + inbox + To Do tab + Notes widget")
    sub.add_parser("todo", help="rebuild just the To Do tab and the Notes widget (quick)")
    dn = sub.add_parser("done", help="mark email to-do item(s) as done, e.g. ./jobs done 1,3")
    dn.add_argument("numbers")
    ib = sub.add_parser("inbox", help="read job emails from the Mail app and suggest tracker updates")
    ib.add_argument("--days", type=int, help="how many days back to look")
    ib.add_argument("--apply", help="apply these numbered suggestions, e.g. 1,3,4")
    ib.add_argument("--pick", help="for 'which application?' rows: 3=2 means row 3 → choice 2 (comma-separate several)")
    ap = sub.add_parser("apply", help="fill applications for Prepared jobs (you submit)")
    ap.add_argument("--only", help="only jobs whose company/role contains this text (e.g. 'Citi')")

    a = p.parse_args()
    try:
        if a.cmd == "run":
            from .run_cmd import run
            run(only=[x.strip() for x in a.only.split(",")] if a.only else None, limit=a.limit,
                max_drafts=a.max_drafts, no_draft=a.no_draft, recheck=a.recheck)
        elif a.cmd == "status":
            from .status_cmd import status
            status()
        elif a.cmd == "daily":
            from .daily_cmd import daily
            daily()
        elif a.cmd == "todo":
            from datetime import date
            from .daily_cmd import build_todo, note_counts, remember_email_actions, write_note
            from .tracker import Tracker
            t = Tracker(paths.TRACKER)
            n = build_todo(t, date.today())
            t.save()
            ok = write_note(note_counts(t, n), remember_email_actions(date.today()), date.today())
            print("To Do tab and note updated." if ok else "To Do tab updated (Apple Notes not updated).")
        elif a.cmd == "done":
            from datetime import date
            from .daily_cmd import build_todo, mark_done, note_counts, remember_email_actions, write_note
            from .tracker import Tracker
            from .daily_cmd import clear_action_notes
            from .tracker import backup, wait_until_closed
            done = mark_done([int(x) for x in a.numbers.split(",") if x.strip()], date.today())
            for d in done:
                print(f"✓ done: {d['what']} — {d['company']}")
            wait_until_closed(paths.TRACKER)
            t = Tracker(paths.TRACKER)
            if any("ACTION:" in str(r.get("Notes") or "") for r in t.job_rows()):
                cleared = clear_action_notes(t, done, date.today())
                if cleared:
                    backup(paths.TRACKER, paths.BACKUPS)
                    t.save()
                    for c in cleared:
                        print("  tracker note updated —", c)
            write_note(note_counts(t, build_todo(t, date.today())), remember_email_actions(date.today()), date.today())
        elif a.cmd == "inbox":
            from .inbox_cmd import apply as inbox_apply, scan
            if a.apply:
                picks = {int(k): int(v) for k, v in (p.split("=") for p in (a.pick or "").split(",") if "=" in p)}
                inbox_apply([int(x) for x in a.apply.split(",") if x.strip()], picks)
            else:
                scan(a.days)
        elif a.cmd == "checklive":
            from .live_check import check_queue
            check_queue()
        elif a.cmd == "app":
            from .app_cmd import serve
            serve(open_browser=not a.background)
        elif a.cmd == "dashboard":
            from .dashboard_cmd import deploy
            deploy()
        elif a.cmd == "apply":
            from .apply_cmd import apply
            apply(only=a.only)
    except TrackerError as e:
        print(f"\n❌ Tracker problem: {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nStopped. Nothing was half-saved — the tracker is only written at the end of a step.")
        sys.exit(130)


if __name__ == "__main__":
    main()
