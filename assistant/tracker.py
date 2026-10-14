"""Everything that reads or writes job_tracker.xlsx.

Safety rules (so your own edits are never overwritten):
  * Columns are found by their header NAME every time, so moving/adding columns is fine.
  * Existing rows are never rewritten. The tool only:
      - appends new rows at the bottom of a country tab,
      - changes Status  Found → Prepared  (after drafting) and  Prepared → Submitted  (after apply),
      - fills Date Submitted when it marks a job Submitted,
      - adds new rows to the Accounts tab (never edits existing ones),
      - rebuilds the "Due Soon" tab and the "Last run" stamp on the Dashboard.
  * A timestamped backup is saved before every run.
"""
from __future__ import annotations

import os
import shutil
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from .filters import COUNTRY_TABS, PROGRAM_TYPES

HEADERS = ["Company", "Role", "Program Type", "Location", "Link", "Date Found", "Deadline", "Fit Score",
           "Blockers", "Resume Version", "Portal", "Account Needed", "Status", "Date Submitted", "Notes",
           "Job ID", "Account Key"]
HIDDEN = {"Job ID", "Account Key"}
WIDTHS = {"Company": 22, "Role": 40, "Program Type": 24, "Location": 24, "Link": 34, "Date Found": 11,
          "Deadline": 11, "Fit Score": 8, "Blockers": 26, "Resume Version": 10, "Portal": 15,
          "Account Needed": 10, "Status": 12, "Date Submitted": 12, "Notes": 46, "Job ID": 14, "Account Key": 30}
STATUSES = ["Found", "Prepared", "Submitted", "Interview", "Offer", "Rejected", "Skipped"]
OPEN_STATUSES = {"Found", "Prepared", ""}
ACCOUNT_HEADERS = ["Portal", "Company", "Account Key", "Sign-up Link", "Account Created", "Email Used",
                   "Date Created", "Notes"]
DUE_HEADERS = ["Country", "Company", "Role", "Deadline", "Days Left", "Status", "Fit Score", "Link"]
MAX_ROWS = 5000
DATE_FMT = "mm/dd/yy"

NAVY = PatternFill("solid", fgColor="1F3864")
UPDATE_FILL = PatternFill("solid", fgColor="D9E1F2")
RED_FILL = PatternFill("solid", fgColor="F8CBAD")
WHITE_BOLD = Font(bold=True, color="FFFFFF")
BOLD = Font(bold=True)
THIN = Border(bottom=Side(style="thin", color="8EA9DB"))


class TrackerError(Exception):
    pass


# ------------------------------------------------------------------ helpers
def lock_file(path: Path) -> Path:
    return path.parent / f"~${path.name}"


def wait_until_closed(path: Path, interactive: bool = True):
    """Excel keeps a hidden ~$ lock file while the workbook is open. Don't write over your open copy."""
    import sys
    interactive = interactive and sys.stdin.isatty()
    attempts = 0
    while lock_file(path).exists():
        attempts += 1
        print(f"\n⚠️  {path.name} is open in Excel. Please SAVE and CLOSE it so I can update it.")
        if interactive:
            ans = input("   Press Enter once it's closed (or type 'force' if Excel is definitely closed): ").strip()
            if ans.lower() == "force":
                return
        else:
            time.sleep(15)
            if attempts > 240:
                raise TrackerError("Tracker stayed open in Excel for an hour — nothing was overwritten. "
                                   "Close Excel and run again; drafted letters are kept and picked up automatically.")


def backup(path: Path, backup_dir: Path, keep: int = 30) -> Path | None:
    if not path.exists():
        return None
    backup_dir.mkdir(exist_ok=True)
    dest = backup_dir / f"{path.stem}_{datetime.now():%Y-%m-%d_%H%M%S}{path.suffix}"
    shutil.copy2(path, dest)
    olds = sorted(backup_dir.glob(f"{path.stem}_*{path.suffix}"))
    for old in olds[:-keep]:
        old.unlink()
    return dest


def _header_row(ws, headers, widths=None):
    for i, h in enumerate(headers, 1):
        c = ws.cell(row=1, column=i, value=h)
        c.font, c.fill = WHITE_BOLD, NAVY
        c.alignment = Alignment(vertical="center", wrap_text=True)
        if widths:
            ws.column_dimensions[get_column_letter(i)].width = widths.get(h, 14)
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 30


def to_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str) and v.strip():
        from dateutil import parser
        try:
            return parser.parse(v.strip()).date()
        except (ValueError, OverflowError):
            return None
    return None


# ------------------------------------------------------------------ create
def create_tracker(path: Path):
    wb = Workbook()
    dash = wb.active
    dash.title = "Dashboard"
    wb.create_sheet("Due Soon")
    for tab in COUNTRY_TABS:
        ws = wb.create_sheet(tab)
        _header_row(ws, HEADERS, WIDTHS)
        col = {h: get_column_letter(i) for i, h in enumerate(HEADERS, 1)}
        last = get_column_letter(len(HEADERS))
        for h in HIDDEN:
            ws.column_dimensions[col[h]].hidden = True
        ws.auto_filter.ref = f"A1:{last}1"
        dv = DataValidation(type="list", formula1='"' + ",".join(STATUSES) + '"', allow_blank=True,
                            showErrorMessage=True, errorTitle="Status",
                            error="Pick one of: " + ", ".join(STATUSES))
        ws.add_data_validation(dv)
        dv.add(f"{col['Status']}2:{col['Status']}{MAX_ROWS}")
        dv2 = DataValidation(type="list", formula1='"Yes,No"', allow_blank=True)
        ws.add_data_validation(dv2)
        dv2.add(f"{col['Account Needed']}2:{col['Account Needed']}{MAX_ROWS}")
        d, s = col["Deadline"], col["Status"]
        ws.conditional_formatting.add(
            f"A2:{col['Notes']}{MAX_ROWS}",
            FormulaRule(formula=[f'AND(ISNUMBER(${d}2),${d}2>=TODAY(),${d}2-TODAY()<=3,'
                                 f'OR(${s}2="Found",${s}2="Prepared",${s}2=""))'],
                        fill=RED_FILL, font=Font(color="9C0006", bold=True)))
        ws.conditional_formatting.add(
            f"{col['Fit Score']}2:{col['Fit Score']}{MAX_ROWS}",
            ColorScaleRule(start_type="num", start_value=30, start_color="F8696B",
                           mid_type="num", mid_value=60, mid_color="FFEB84",
                           end_type="num", end_value=90, end_color="63BE7B"))

    acc = wb.create_sheet("Accounts")
    _header_row(acc, ACCOUNT_HEADERS, {"Portal": 16, "Company": 26, "Account Key": 34, "Sign-up Link": 50,
                                       "Account Created": 16, "Email Used": 22, "Date Created": 13, "Notes": 40})
    acc.auto_filter.ref = f"A1:{get_column_letter(len(ACCOUNT_HEADERS))}1"
    dv = DataValidation(type="list", formula1='"Yes,No"', allow_blank=True)
    acc.add_data_validation(dv)
    dv.add(f"E2:E{MAX_ROWS}")
    acc.conditional_formatting.add(f"E2:E{MAX_ROWS}", FormulaRule(formula=['$E2="No"'], fill=PatternFill("solid", fgColor="FFF2CC")))

    _build_dashboard(dash)
    _due_soon_headers(wb["Due Soon"])
    wb.calculation.fullCalcOnLoad = True
    wb.save(path)


def _build_dashboard(ws):
    ws["A1"] = "Job Search Dashboard"
    ws["A1"].font = Font(bold=True, size=16, color="1F3864")
    ws["A2"] = "Last run:"
    ws["A2"].font = BOLD
    ws["A3"] = "Counts update automatically from the country tabs. This tab is managed by the assistant."
    ws["A3"].font = Font(italic=True, color="808080")
    status_col = get_column_letter(HEADERS.index("Status") + 1)
    prog_col = get_column_letter(HEADERS.index("Program Type") + 1)
    dl_col = get_column_letter(HEADERS.index("Deadline") + 1)
    id_col = get_column_letter(HEADERS.index("Job ID") + 1)

    def table(top, title, labels, formula_for):
        ws.cell(row=top, column=1, value=title).font = Font(bold=True, size=12, color="1F3864")
        hdr = ["", *COUNTRY_TABS, "Total"]
        for i, h in enumerate(hdr, 1):
            c = ws.cell(row=top + 1, column=i, value=h)
            c.font, c.fill = WHITE_BOLD, NAVY
        for r, label in enumerate(labels, top + 2):
            ws.cell(row=r, column=1, value=label).font = BOLD
            for ci, tab in enumerate(COUNTRY_TABS, 2):
                ws.cell(row=r, column=ci, value=formula_for(tab, f"$A{r}"))
            ws.cell(row=r, column=len(hdr), value=f"=SUM(B{r}:{get_column_letter(len(hdr) - 1)}{r})").font = BOLD
        return top + 2 + len(labels)

    nxt = table(5, "Pipeline by status", STATUSES, lambda t, a: f"=COUNTIF('{t}'!${status_col}:${status_col},{a})")
    r = nxt
    ws.cell(row=r, column=1, value="All jobs").font = BOLD
    for ci, tab in enumerate(COUNTRY_TABS, 2):
        ws.cell(row=r, column=ci, value=f"=MAX(0,COUNTA('{tab}'!${id_col}:${id_col})-1)")
    ws.cell(row=r, column=7, value=f"=SUM(B{r}:F{r})").font = BOLD
    r += 1
    ws.cell(row=r, column=1, value="Open deadlines ≤ 7 days").font = BOLD
    for ci, tab in enumerate(COUNTRY_TABS, 2):
        rng_d, rng_s = f"'{tab}'!${dl_col}:${dl_col}", f"'{tab}'!${status_col}:${status_col}"
        ws.cell(row=r, column=ci, value=(
            f'=COUNTIFS({rng_d},">="&TODAY(),{rng_d},"<="&TODAY()+7,{rng_s},"Found")'
            f'+COUNTIFS({rng_d},">="&TODAY(),{rng_d},"<="&TODAY()+7,{rng_s},"Prepared")'))
    ws.cell(row=r, column=7, value=f"=SUM(B{r}:F{r})").font = BOLD

    nxt = table(r + 3, "Jobs by program type", PROGRAM_TYPES,
                lambda t, a: f"=COUNTIF('{t}'!${prog_col}:${prog_col},{a})")
    ws.cell(row=nxt + 1, column=1, value="Portal accounts still to create").font = BOLD
    ws.cell(row=nxt + 1, column=2, value='=COUNTIF(Accounts!$E:$E,"No")')
    ws.column_dimensions["A"].width = 34
    for c in "BCDEFG":
        ws.column_dimensions[c].width = 12


def _due_soon_headers(ws):
    _header_row(ws, DUE_HEADERS, {"Country": 11, "Company": 24, "Role": 42, "Deadline": 12, "Days Left": 10,
                                  "Status": 12, "Fit Score": 9, "Link": 50})


# ------------------------------------------------------------------ read / update
class Tracker:
    def __init__(self, path: Path):
        self.path = path
        if not path.exists():
            create_tracker(path)
        self.wb = load_workbook(path)
        for name in [*COUNTRY_TABS, "Accounts", "Dashboard", "Due Soon"]:
            if name not in self.wb.sheetnames:
                raise TrackerError(f"The tab '{name}' is missing from {path.name}. Restore it from backups/.")
        self.cols = {tab: self._header_map(self.wb[tab], HEADERS, tab) for tab in COUNTRY_TABS}
        self.acols = self._header_map(self.wb["Accounts"], ACCOUNT_HEADERS, "Accounts")

    @staticmethod
    def _header_map(ws, required, tab):
        found = {str(c.value).strip(): c.column for c in ws[1] if c.value}
        missing = [h for h in required if h not in found]
        if missing:
            raise TrackerError(f"Tab '{tab}' is missing column(s) {missing}. Please rename the header back "
                               f"(the assistant finds columns by their header name).")
        return found

    def _last_row(self, ws, ncols):
        for r in range(ws.max_row, 1, -1):
            if any(ws.cell(r, c).value not in (None, "") for c in range(1, ncols + 1)):
                return r
        return 1

    # ---- reading
    def job_rows(self):
        """Yield every job row as a dict (with its tab/row so it can be updated)."""
        for tab in COUNTRY_TABS:
            ws, col = self.wb[tab], self.cols[tab]
            for r in range(2, ws.max_row + 1):
                jid = ws.cell(r, col["Job ID"]).value
                if not jid:
                    continue
                row = {h: ws.cell(r, col[h]).value for h in HEADERS}
                link_cell = ws.cell(r, col["Link"])
                row["Link"] = (link_cell.hyperlink.target if link_cell.hyperlink else None) or link_cell.value
                row["_tab"], row["_row"] = tab, r
                yield row

    def known(self) -> tuple[set, set]:
        ids, links = set(), set()
        for row in self.job_rows():
            ids.add(str(row["Job ID"]))
            if row["Link"]:
                links.add(str(row["Link"]).strip().rstrip("/").lower())
        return ids, links

    def accounts(self) -> dict:
        """Account Key → True if you marked 'Account Created' = Yes."""
        ws, col = self.wb["Accounts"], self.acols
        out = {}
        for r in range(2, ws.max_row + 1):
            key = ws.cell(r, col["Account Key"]).value
            if key:
                out[str(key).strip()] = str(ws.cell(r, col["Account Created"]).value or "").strip().lower() == "yes"
        return out

    def account_needed(self, row: dict, accounts: dict | None = None) -> bool:
        key = (row.get("Account Key") or "").strip()
        if not key:
            return False
        accounts = accounts if accounts is not None else self.accounts()
        return not accounts.get(key, False)

    # ---- writing
    def add_jobs(self, tab: str, jobs: list, today: date):
        if not jobs:
            return
        ws, col = self.wb[tab], self.cols[tab]
        ncols = max(col.values())
        last = self._last_row(ws, ncols)
        header_row = last + 2 if last > 1 else 2     # blank spacer row, then the "Update" header
        hdr = ws.cell(header_row, 1, f"Update ({today:%m/%d/%y})")
        for c in range(1, col["Notes"] + 1):
            cell = ws.cell(header_row, c)
            cell.fill, cell.font, cell.border = UPDATE_FILL, BOLD, THIN
        hdr.font = Font(bold=True, color="1F3864")
        acc_key_letter = get_column_letter(col["Account Key"])
        a_key = get_column_letter(self.acols["Account Key"])
        a_created = get_column_letter(self.acols["Account Created"])
        for i, job in enumerate(jobs, header_row + 1):
            values = {
                "Company": job.company, "Role": job.title, "Program Type": job.program_type,
                "Location": " ".join(job.location.split())[:120], "Date Found": today, "Deadline": job.deadline or "Not listed",
                "Fit Score": job.score, "Blockers": "; ".join(job.blockers) or "None",
                "Resume Version": job.resume, "Portal": job.portal, "Status": job.status,
                "Date Submitted": None, "Notes": job.notes, "Job ID": job.job_id, "Account Key": job.account_key,
            }
            for h, v in values.items():
                cell = ws.cell(i, col[h], v)
                if h in ("Date Found", "Deadline") and isinstance(v, date):
                    cell.number_format = DATE_FMT
            link = ws.cell(i, col["Link"], job.url)
            link.hyperlink, link.style = job.url, "Hyperlink"
            if job.account_needed:
                ws.cell(i, col["Account Needed"],
                        f'=IF(COUNTIFS(Accounts!${a_key}:${a_key},${acc_key_letter}{i},'
                        f'Accounts!${a_created}:${a_created},"Yes")>0,"No","Yes")')
            else:
                ws.cell(i, col["Account Needed"], "No")
        ws.auto_filter.ref = f"A1:{get_column_letter(ncols)}{header_row + len(jobs)}"

    def ensure_accounts(self, jobs: list, today: date) -> list:
        """Add a row to the Accounts tab for each new portal account you'll need. Returns the new ones."""
        existing = self.accounts()
        ws, col = self.wb["Accounts"], self.acols
        added, seen = [], set()
        for job in jobs:
            key = job.account_key
            if not job.account_needed or not key or key in existing or key in seen:
                continue
            seen.add(key)
            r = self._last_row(ws, max(col.values())) + 1
            ws.cell(r, col["Portal"], job.portal)
            ws.cell(r, col["Company"], job.company)
            ws.cell(r, col["Account Key"], key)
            link = ws.cell(r, col["Sign-up Link"], job.signup_url)
            link.hyperlink, link.style = job.signup_url, "Hyperlink"
            ws.cell(r, col["Account Created"], "No")
            ws.cell(r, col["Notes"], f"Added {today:%m/%d/%y}. Change to Yes once you've created it.")
            added.append(job)
        ws.auto_filter.ref = f"A1:{get_column_letter(len(ACCOUNT_HEADERS))}{max(2, self._last_row(ws, 8))}"
        return added

    def set_status(self, tab: str, row: int, new_status: str, only_if: tuple, submitted_on: date | None = None) -> bool:
        """Change Status only if it's still what the tool expects (so your manual changes win)."""
        ws, col = self.wb[tab], self.cols[tab]
        cur = str(ws.cell(row, col["Status"]).value or "").strip()
        if cur not in only_if:
            return False
        ws.cell(row, col["Status"], new_status)
        if submitted_on:
            c = ws.cell(row, col["Date Submitted"], submitted_on)
            c.number_format = DATE_FMT
        return True

    def find_row(self, job_id: str):
        for row in self.job_rows():
            if str(row["Job ID"]) == job_id:
                return row
        return None

    def due_soon(self, today: date, days: int = 7) -> list[dict]:
        out = []
        for row in self.job_rows():
            dl = to_date(row["Deadline"])
            status = str(row["Status"] or "").strip()
            if dl and today <= dl <= today + timedelta(days=days) and status in OPEN_STATUSES:
                out.append({**row, "_deadline": dl, "_days": (dl - today).days})
        return sorted(out, key=lambda r: r["_days"])

    def refresh_due_soon(self, today: date):
        ws = self.wb["Due Soon"]
        if ws.max_row > 1:
            ws.delete_rows(2, ws.max_row)
        rows = self.due_soon(today)
        for i, r in enumerate(rows, 2):
            vals = [r["_tab"], r["Company"], r["Role"], r["_deadline"], r["_days"], r["Status"], r["Fit Score"], r["Link"]]
            for c, v in enumerate(vals, 1):
                cell = ws.cell(i, c, v)
                if c == 4:
                    cell.number_format = DATE_FMT
                if r["_days"] <= 3:
                    cell.fill = RED_FILL
                    cell.font = Font(color="9C0006", bold=True)
            if r["Link"]:
                ws.cell(i, 8).hyperlink = r["Link"]
        if not rows:
            ws.cell(2, 1, "Nothing due in the next 7 days 🎉")
        ws.cell(1, 10, f"Rebuilt {datetime.now():%m/%d/%y %I:%M %p} — don't edit this tab, it's regenerated.").font = Font(italic=True, color="808080")

    def stamp(self, text: str):
        self.wb["Dashboard"]["B2"] = text

    def save(self, interactive: bool = True):
        wait_until_closed(self.path, interactive)
        self.wb.calculation.fullCalcOnLoad = True
        tmp = self.path.with_name(f".{self.path.stem}.tmp.xlsx")
        self.wb.save(tmp)
        os.replace(tmp, self.path)
