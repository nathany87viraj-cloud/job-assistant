"""Command-line entry point:  ./jobs run | ./jobs apply | ./jobs status"""
import argparse
import sys
import warnings

warnings.filterwarnings("ignore", message=".*doesn't match a supported version.*")

from .tracker import TrackerError  # noqa: E402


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
