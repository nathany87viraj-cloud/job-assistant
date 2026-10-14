"""Ashby public Job Board API (api.ashbyhq.com) — no login needed."""
import re

from ..filters import title_passes
from ..models import Job
from ..web import get_json, html_to_text

API = "https://api.ashbyhq.com/posting-api/job-board"


def _job(j: dict, company: str, org: str, from_inbox=False) -> Job:
    secondary = "; ".join((s.get("location") or "") for s in j.get("secondaryLocations") or [])
    country = (((j.get("address") or {}).get("postalAddress")) or {}).get("addressCountry", "") or ""
    return Job(
        company=company, title=j.get("title", "").strip(),
        location=j.get("location", "") or "", location_detail=secondary, country_hint=country,
        employment_type=j.get("employmentType", "") or "",
        url=j.get("jobUrl", ""), apply_url=j.get("applyUrl") or j.get("jobUrl", ""),
        description=j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml", "")),
        source="Ashby", board=org, native_id=j.get("id", ""), from_inbox=from_inbox,
    )


def _board(org: str) -> list[dict]:
    return get_json(f"{API}/{org}", params={"includeCompensation": "false"}).get("jobs", [])


def fetch(company: dict, settings: dict, skip_ids: set) -> list[Job]:
    org = company["Board"].strip()
    return [_job(j, company["Company"], org) for j in _board(org)
            if j.get("isListed", True) and title_passes(j.get("title", ""), j.get("employmentType", ""))]


URL_RE = re.compile(r"jobs\.ashbyhq\.com/([^/]+)/([0-9a-f-]{36})")


def from_url(url: str, company_name: str | None) -> Job | None:
    m = URL_RE.search(url)
    if not m:
        return None
    org, jid = m.group(1), m.group(2)
    for j in _board(org):
        if j.get("id") == jid:
            return _job(j, company_name or org.replace("-", " ").title(), org, from_inbox=True)
    return None
