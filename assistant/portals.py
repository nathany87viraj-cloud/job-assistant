"""Work out which application portal a job uses and whether you need an account."""
import re
from urllib.parse import urlparse

# (url pattern, portal name, needs an account to apply?)
PORTALS = [
    (r"myworkdayjobs\.com|myworkdaysite\.com|workday\.com", "Workday", True),
    (r"greenhouse\.io", "Greenhouse", False),
    (r"lever\.co", "Lever", False),
    (r"ashbyhq\.com", "Ashby", False),
    (r"smartrecruiters\.com", "SmartRecruiters", False),
    (r"taleo\.net", "Taleo", True),
    (r"icims\.com", "iCIMS", True),
    (r"successfactors|jobs\.sap\.com|sapsf", "SuccessFactors", True),
    (r"oraclecloud\.com", "Oracle Cloud", True),
    (r"avature\.net", "Avature", True),
    (r"brassring|kenexa", "BrassRing", True),
    (r"eightfold\.ai", "Eightfold", True),
    (r"jobvite\.com", "Jobvite", False),
    (r"workable\.com", "Workable", False),
    (r"bamboohr\.com", "BambooHR", False),
    (r"recruitee\.com", "Recruitee", False),
]


def detect_portal(url: str, page_html: str = "") -> tuple[str, bool]:
    """Return (portal name, needs account). Looks at the link, then the page's links."""
    for pattern, name, needs in PORTALS:
        if re.search(pattern, url or "", re.I):
            return name, needs
    for pattern, name, needs in PORTALS:
        if page_html and re.search(pattern, page_html, re.I):
            return name, needs
    return "Company website", True       # unknown: assume you may need an account


WORKDAY_SITE_RE = re.compile(r"(wd\d+)\.myworkdaysite\.com/(?:[a-z]{2}-[A-Z]{2}/)?recruiting/([^/]+)/([^/?#]+)")


def account_key(portal: str, company: str, url: str) -> str:
    """One account per Workday tenant / Taleo site / company — this is how the Accounts tab is keyed."""
    host = urlparse(url or "").netloc.lower()
    site = WORKDAY_SITE_RE.search(url or "")
    if portal == "Workday" and site:                       # wd1.myworkdaysite.com/recruiting/<tenant>/<site>
        return f"Workday | {site.group(2)}.{site.group(1)}"
    if portal == "Workday" and host:
        return f"Workday | {host.split('.myworkday')[0]}"
    if portal in ("Taleo", "iCIMS", "SuccessFactors", "Oracle Cloud", "Avature", "BrassRing", "Eightfold") and host:
        return f"{portal} | {host}"
    return f"{portal} | {company}"


def signup_url(portal: str, url: str) -> str:
    """Best direct link for creating an account."""
    if portal == "Workday":
        site = WORKDAY_SITE_RE.search(url or "")
        if site:
            return f"https://{site.group(1)}.myworkdaysite.com/recruiting/{site.group(2)}/{site.group(3)}/login"
        m = re.match(r"(https?://[^/]+\.myworkdayjobs\.com)/(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)", url or "")
        if m:
            return f"{m.group(1)}/{m.group(2)}/login"
    return url


NO_ACCOUNT_SOURCES = {"Greenhouse", "Lever", "Ashby", "SmartRecruiters"}


def apply_portal_info(job, page_html: str = ""):
    """Set portal, account_needed, account_key, signup_url on a Job."""
    if job.source in NO_ACCOUNT_SOURCES:          # found via that board's API → we know the portal
        job.portal, job.account_needed = job.source, False
    else:
        job.portal, job.account_needed = detect_portal(job.apply_url or job.url, page_html)
    job.account_key = account_key(job.portal, job.company, job.apply_url or job.url) if job.account_needed else ""
    job.signup_url = signup_url(job.portal, job.apply_url or job.url) if job.account_needed else ""
    return job
