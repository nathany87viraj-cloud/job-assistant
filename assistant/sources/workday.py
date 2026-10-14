"""Workday public career-site search (the same data the careers page shows) — no login needed."""
import re

from ..filters import title_passes
from ..models import Job, make_job_id
from ..web import get_json, html_to_text, post_json

BOARD_RE = re.compile(r"https?://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)")


def parse_board(url: str):
    m = BOARD_RE.match(url.strip())
    if not m:
        raise ValueError(f"Not a Workday careers link: {url}")
    tenant, wd, site = m.groups()
    host = f"{tenant}.{wd}.myworkdayjobs.com"
    return host, tenant, site


def _detail(host, tenant, site, path, company, from_inbox=False) -> Job | None:
    d = get_json(f"https://{host}/wday/cxs/{tenant}/{site}{path}")
    info = d.get("jobPostingInfo") or {}
    if not info:
        return None
    locs = [info.get("location", "")] + list(info.get("additionalLocations") or [])
    url = info.get("externalUrl") or f"https://{host}/{site}{path}"
    return Job(
        company=company or (d.get("hiringOrganization") or {}).get("name", tenant.title()),
        title=info.get("title", "").strip(),
        location="; ".join(x for x in locs if x),
        country_hint=(info.get("country") or {}).get("descriptor", "") or "",
        employment_type=info.get("timeType", "") or "",
        url=url, apply_url=url.rstrip("/") + "/apply",
        description=html_to_text(info.get("jobDescription", "")),
        source="Workday", board=f"{host}/{site}", native_id=path, from_inbox=from_inbox,
    )


def fetch(company: dict, settings: dict, skip_ids: set) -> list[Job]:
    host, tenant, site = parse_board(company["Board"])
    api = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    pages = int(settings.get("workday_pages_per_term", 2))
    candidates = {}
    for term in settings.get("search_terms", ["analyst"]):
        for page in range(pages):
            data = post_json(api, {"appliedFacets": {}, "limit": 20, "offset": page * 20, "searchText": term})
            posts = data.get("jobPostings") or []
            for p in posts:
                path = p.get("externalPath")
                if path and path not in candidates and title_passes(p.get("title", "")):
                    candidates[path] = p
            if len(posts) < 20:
                break
    out = []
    for path in candidates:
        if make_job_id("Workday", f"{host}/{site}", path) in skip_ids:
            continue
        try:
            job = _detail(host, tenant, site, path, company["Company"])
        except Exception:
            continue
        if job and title_passes(job.title, job.employment_type):
            out.append(job)
    return out


JOB_RE = re.compile(r"https?://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)(/job/[^?#]+)")


def from_url(url: str, company_name: str | None) -> Job | None:
    m = JOB_RE.match(url.strip())
    if not m:
        return None
    tenant, wd, site, path = m.groups()
    path = re.sub(r"/apply(/.*)?$", "", path)
    return _detail(f"{tenant}.{wd}.myworkdayjobs.com", tenant, site, path, company_name, from_inbox=True)
