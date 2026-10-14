"""Fit score (0-100), hard blockers, deadline, and which resume to use.

Score breakdown (all rules, no AI, so you can always see why):
  Role match        up to 35   (is it the kind of role you're targeting?)
  Entry level       up to 20   (new-grad signals vs. years of experience asked)
  Your skills       up to 25   (Excel, Power BI, Power Query... found in the posting)
  Domain fit        up to 10   (commodities, markets, analytics, consulting...)
  Location          10         (one of your five markets)
  Skill gaps        minus up to 12 (SQL/Python/Tableau/VBA mentioned)
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from dateutil import parser as dateparser

from .filters import program_type

WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10}
_NUM = r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)"
_YEARS_RE = re.compile(
    _NUM + r"\s*\+?\s*(?:(?:-|–|to|or)\s*" + _NUM + r"\s*\+?\s*)?(?:years?|yrs?)\b(?:['’]s?)?"
    r"(?:\s+of)?(?:\s+[\w/&,\-]+){0,5}?\s+(?:experience|work experience)", re.I)
_YEARS_REV_RE = re.compile(r"experience[^.\n]{0,25}?\b" + _NUM + r"\s*\+?\s*(?:years?|yrs?)\b", re.I)
_PREFERRED = re.compile(r"prefer|nice to have|a plus|bonus|desirable|ideally|advantage", re.I)
_REQUIRED = re.compile(r"requir|must|minimum|at least", re.I)


def sentences(text: str) -> list[str]:
    # Split on . ! ? ; followed by a capital letter — but not after abbreviations like "U.S."
    return [s.strip() for s in re.split(r"(?<!\.[A-Z]\.)(?<=[.!?;])\s+(?=[A-Z0-9•(\"'])|\n+", text or "")
            if s.strip()]


def _num(s: str) -> int:
    return WORD_NUM.get(s.lower(), None) or int(s)


def min_years_required(text: str) -> int | None:
    """Smallest 'N years of experience' that is required (not just preferred)."""
    found = []
    for s in sentences(text):
        if _PREFERRED.search(s) and not _REQUIRED.search(s):
            continue
        for rx in (_YEARS_RE, _YEARS_REV_RE):
            for m in rx.finditer(s):
                try:
                    found.append(_num(m.group(1)))
                except (TypeError, ValueError):
                    pass
    found = [n for n in found if 0 <= n <= 20]
    return min(found) if found else None


# ------------------------------------------------------------------ blockers
_NEG = re.compile(r"\b(not|no|unable|cannot|can't|won't|without|ineligible|n't)\b|n't\b", re.I)
_SPONSOR_OK = re.compile(r"sponsorship (is )?(available|provided|offered|possible)|(we|will|can|do|able to) "
                         r"(provide |offer )?(visa )?sponsor|offers? (visa )?sponsorship|visa support", re.I)
_RIGHT_TO_WORK = re.compile(
    r"(must|need to|needs to|should|required to|will need to)\s+(already\s+)?(have|hold|possess)\s+"
    r"(the\s+|a\s+|full\s+|existing\s+|valid\s+|current\s+)*(right|eligibility|authori[sz]ation|permission|work permit|visa)"
    r"|eligible to work in [a-z ]{2,25} without", re.I)
_CITIZEN_PATTERNS = {
    "USA": [r"\b(u\.?s\.?|united states|american) (citizens?|citizenship|persons?)\b[^.]{0,60}(requir|only|must|eligib)",
            r"must be (a )?(u\.?s\.?|united states) (citizen|person)",
            r"(security|secret|government) clearance|top secret|ts/sci|public trust clearance"],
    "UK": [r"\b(british|uk) (citizens?|nationals?)\b[^.]{0,40}(only|must|requir)",
           r"\b(sc|dv|security) clearance\b"],
    "Singapore": [r"singapore(an)?s? (citizens?|only)", r"(citizens?|prs?) (and|or|/) (singapore )?(prs?|permanent residents?) only",
                  r"open to singapore(an)?s?\b", r"only (open to )?singapore(an)?s?"],
    "Dubai": [r"(uae|emirati) nationals?", r"emiratis? only", r"emirati[sz]ation", r"uae nationals? only"],
    "India": [],
}
_GRAD_DEGREE = re.compile(r"\b(master'?s|mba|ph\.?d|doctorate|graduate degree|advanced degree|postgraduate)\b", re.I)
_GRAD_REQUIRED = re.compile(r"requir|must|currently (pursuing|enrolled)|candidates? (pursuing|enrolled)", re.I)
_GRAD_SOFTENER = re.compile(r"bachelor|undergraduate|or equivalent|prefer|a plus|desirable|advantage|bonus", re.I)


def find_blockers(text: str, country: str, work_auth: dict) -> list[str]:
    """Hard blockers given YOUR work authorization in that country."""
    blockers = []
    auth = work_auth.get(country, {})
    needs_sponsor_ever = auth.get("requires_sponsorship_now") or auth.get("requires_sponsorship_future")
    sents = sentences(text)
    low = (text or "").lower()

    # Citizenship / clearance
    for s in sents:
        if any(re.search(p, s, re.I) for p in _CITIZEN_PATTERNS.get(country, [])):
            if "regardless" in s.lower() or "without regard" in s.lower():
                continue                       # equal-opportunity boilerplate
            blockers.append("Citizenship/clearance required")
            break

    # Sponsorship (only matters if you'd ever need it in this country)
    if needs_sponsor_ever:
        sponsor_ok = bool(_SPONSOR_OK.search(low)) and not any(
            "sponsor" in s.lower() and _NEG.search(s) for s in sents)
        for s in sents:
            sl = s.lower()
            if "sponsor" in sl and _NEG.search(sl) and "regardless" not in sl:
                blockers.append("No visa sponsorship")
                break
        else:
            if not auth.get("authorized_now") and not sponsor_ok:
                if any(_RIGHT_TO_WORK.search(s) for s in sents):
                    blockers.append("Needs existing right to work")

    # Experience
    years = min_years_required(text)
    if years is not None and years >= 3:
        blockers.append(f"{years}+ years experience required")

    # Graduate degree
    for s in sents:
        if _GRAD_DEGREE.search(s) and _GRAD_REQUIRED.search(s) and not _GRAD_SOFTENER.search(s):
            blockers.append("Graduate degree required")
            break
    return blockers


def sponsorship_offered(text: str) -> bool:
    return bool(_SPONSOR_OK.search(text or ""))


# ------------------------------------------------------------------ deadline
_DEADLINE_KEY = re.compile(
    r"(deadline(?!s)|apply by|applications? (will )?close|closing date|closes? on|close date|due (by|date)|"
    r"accepting applications (until|through)|posting (will )?(close|end)s?|apply before|no later than|"
    r"submit[^.]{0,40}\bby\b|open until)", re.I)
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE_RES = [
    re.compile(_MONTH + r"\s+\d{1,2}(st|nd|rd|th)?,?\s+\d{4}", re.I),
    re.compile(r"\d{1,2}(st|nd|rd|th)?\s+(of\s+)?" + _MONTH + r",?\s+\d{4}", re.I),
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b"),
    re.compile(_MONTH + r"\s+\d{1,2}(st|nd|rd|th)?\b", re.I),
    re.compile(r"\b\d{1,2}(st|nd|rd|th)?\s+(of\s+)?" + _MONTH, re.I),
]


def extract_deadline(text: str, country: str, today: date | None = None) -> date | None:
    """Closing date stated in the posting (may be in the past — that's shown so you know)."""
    today = today or date.today()
    dayfirst = country != "USA"
    for m in _DEADLINE_KEY.finditer(text or ""):
        window = text[m.end(): m.end() + 90]
        for i, rx in enumerate(_DATE_RES):
            dm = rx.search(window)
            if not dm:
                continue
            try:
                d = dateparser.parse(dm.group(0), dayfirst=dayfirst, fuzzy=True,
                                     default=dateparser.parse(f"{today.year}-01-01")).date()
            except (ValueError, OverflowError):
                continue
            has_year = i < 4                         # first four patterns include a year
            if not has_year and d < today:
                d = d.replace(year=d.year + 1)      # "October 31" with no year = the next one
            if today - timedelta(days=365) <= d <= today + timedelta(days=400):
                return d
            break                                    # a stale/odd date here — don't re-read it without the year
    return None


# ------------------------------------------------------------------ score
_ROLE_RULES = [
    (r"rotation|leadership (development )?program(me)?\b|development program(me)?\b", 35, "rotational/leadership program"),
    (r"analyst program|graduate (program|programme|scheme)|new grad|analyst class|early career|campus|2027|trainee|graduate", 35, "analyst/graduate program"),
    (r"(business|data|financial|finance|fp&a|investment|research|risk|credit|strategy|operations|commercial|"
     r"pricing|commodit|trading|markets?|valuation|advisory|consulting|deals?|transaction|treasury|reporting|"
     r"insights?|\bbi\b|analytics|planning)\b.*\banalyst|analyst\b.*\b(business|data|financ|investment|research|"
     r"risk|credit|strategy|operations|commercial|pricing|commodit|trading|markets?|valuation|advisory|"
     r"consulting|deals?|treasury|reporting|insights?|analytics|planning)", 32, "target analyst role"),
    (r"consultant|advisory", 28, "entry consulting/advisory role"),
    (r"analyst|analytics", 25, "general analyst role"),
    (r"associate", 18, "associate role (check level)"),
]
_ENTRY_TITLE = re.compile(r"new grad|graduate|entry[- ]level|early career|campus|university|2027|rotational|"
                          r"development program|analyst program|trainee", re.I)
_ENTRY_DESC = re.compile(r"new grad|recent graduates?|graduating|entry[- ]level|early career|class of 2027|"
                         r"2027 graduat|0\s*(-|–|to)\s*[12]\s*years|no prior experience|final[- ]year|"
                         r"undergraduate", re.I)


def score_job(job, settings: dict) -> tuple[int, str]:
    title, desc = job.title, job.description or ""
    tl = title.lower()
    reasons = []

    role_pts, role_label = 8, "role type unclear"
    for pattern, pts, label in _ROLE_RULES:
        if re.search(pattern, tl):
            role_pts, role_label = pts, label
            break
    reasons.append(role_label)

    years = min_years_required(desc)
    if years is not None and years >= 3:
        entry = 0
        reasons.append(f"asks {years}+ yrs")
    elif years == 2:
        entry = 6
        reasons.append("asks 2 yrs")
    elif _ENTRY_TITLE.search(title):
        entry = 20
        reasons.append("explicitly entry-level")
    elif _ENTRY_DESC.search(desc):
        entry = 15
        reasons.append("new-grad friendly")
    else:
        entry = 9

    matched = [name for name, rx in settings.get("skill_keywords", {}).items() if re.search(rx, desc, re.I)]
    skills = min(25, 5 * len(matched))
    if matched:
        reasons.append("matches " + ", ".join(matched[:4]))

    gaps = [name for name, rx in settings.get("gap_skills", {}).items() if re.search(rx, desc, re.I)]
    gap_penalty = min(12, 4 * len(gaps))
    if gaps:
        reasons.append("gap: " + "/".join(gaps))

    domain = min(10, 2 * sum(1 for rx in settings.get("domain_keywords", []) if re.search(rx, desc, re.I)))
    location = 10 if job.country else 0

    total = max(0, min(100, role_pts + entry + skills + domain + location - gap_penalty))
    return total, "; ".join(reasons)


def choose_resume(job, profile: dict) -> str:
    resumes = profile.get("resumes", [])
    if not resumes:
        return ""
    text = f"{job.title}\n{job.description}".lower()
    best, best_hits = resumes[0]["name"], 0
    for r in resumes:
        hits = sum(1 for kw in r.get("use_for_keywords") or [] if kw.lower() in text)
        if hits > best_hits:
            best, best_hits = r["name"], hits
    return best


def evaluate(job, profile: dict, settings: dict, today: date | None = None):
    """Fill in program type, score, reason, blockers, deadline and resume on a Job."""
    full_text = f"{job.title}\n{job.description}"
    job.program_type = program_type(job.title)
    job.score, job.reason = score_job(job, settings)
    job.blockers = find_blockers(full_text, job.country, profile.get("work_authorization", {}))
    job.deadline = extract_deadline(job.description, job.country, today)
    job.resume = choose_resume(job, profile)
    auth = profile.get("work_authorization", {}).get(job.country, {})
    if auth.get("requires_sponsorship_now") and sponsorship_offered(job.description) and not job.blockers:
        job.reason += "; sponsorship mentioned as available"
    return job
