import re
"""`status` — pipeline counts and deadlines in the next 7 days. Read-only: never changes the tracker."""
from collections import Counter
from datetime import date

from rich.console import Console
from rich.table import Table

from . import paths
from .filters import COUNTRY_TABS
from .tracker import STATUSES, Tracker

console = Console()


def status():
    if not paths.TRACKER.exists():
        console.print("No tracker yet — run [bold]./jobs run[/] first.")
        return
    today = date.today()
    tracker = Tracker(paths.TRACKER)
    rows = list(tracker.job_rows())
    counts = Counter((r["_tab"], str(r["Status"] or "").strip() or "Found") for r in rows)

    console.rule(f"[bold]Pipeline — {today:%m/%d/%y}")
    t = Table()
    t.add_column("Status", style="bold")
    for tab in COUNTRY_TABS:
        t.add_column(tab, justify="right")
    t.add_column("Total", justify="right", style="bold")
    for s in STATUSES:
        vals = [counts[(tab, s)] for tab in COUNTRY_TABS]
        t.add_row(s, *[str(v or "·") for v in vals], str(sum(vals)))
    console.print(t)

    due = tracker.due_soon(today, 7)
    console.rule("[bold]Deadlines in the next 7 days")
    if not due:
        console.print("Nothing due in the next 7 days.")
    else:
        d = Table()
        for h in ("Days", "Deadline", "Country", "Company", "Role", "Status"):
            d.add_column(h)
        for r in due:
            style = "bold red" if r["_days"] <= 3 else ""
            d.add_row(str(r["_days"]), r["_deadline"].strftime("%m/%d/%y"), r["_tab"], str(r["Company"])[:24],
                      str(r["Role"])[:46], str(r["Status"]), style=style)
        console.print(d)

    actions = [r for r in rows if "ACTION:" in str(r.get("Notes") or "")]
    if actions:
        console.rule("[bold]Action items from your email")
        for r in actions:
            note = re.search(r"ACTION:[^|]*", str(r["Notes"])).group(0)
            console.print(f"  • {r['Company']}: {note}")
    accounts = tracker.accounts()
    prepared = [r for r in rows if str(r["Status"]) == "Prepared"]
    held = [r for r in prepared if str(r.get("Notes") or "").upper().startswith("ON HOLD")]
    prepared = [r for r in prepared if r not in held]
    if held:
        console.print(f"On hold: {len(held)} — " + "; ".join(f"{r['Company']}: {str(r['Role'])[:40]}" for r in held))
    blocked = [r for r in prepared if tracker.account_needed(r, accounts)]
    console.rule("[bold]Ready to apply")
    console.print(f"{len(prepared)} job(s) Prepared · {len(prepared) - len(blocked)} ready now · "
                  f"{len(blocked)} waiting on a portal account")
    for key in dict.fromkeys(r["Account Key"] for r in blocked):
        console.print(f"  • create account: {key}")
