"""SmartRecruiters public Posting API (api.smartrecruiters.com) — no login needed."""
import re

from ..filters import detect_country, title_passes
from ..models import Job, make_job_id
from ..web import get_json, html_to_text

API = "https://api.smartrecruiters.com/v1/companies"
SKIP_LEVELS = {"internship", "mid_senior_level", "director", "executive"}


def _detail(cid: str, pid: str, company: str, from_inbox=False) -> Job:
    d = get_json(f"{API}/{cid}/postings/{pid}")
    sections = (d.get("jobAd") or {}).get("sections") or {}
    desc = "\n\n".join(html_to_text((sections.get(k) or {}).get("text", ""))
                       for k in ("jobDescription", "qualifications", "additionalInformation", "companyDescription"))
    loc = d.get("location") or {}
    url = d.get("postingUrl") or f"https://jobs.smartrecruiters.com/{cid}/{pid}"
    return Job(
        company=company or (d.get("company") or {}).get("name", cid), title=d.get("name", "").strip(),
        location=", ".join(x for x in [loc.get("city"), loc.get("region"), (loc.get("country") or "").upper()] if x),
        country_hint=loc.get("country", "") or "",
        employment_type=(d.get("typeOfEmployment") or {}).get("label", "") or "",
        url=url, apply_url=d.get("applyUrl") or url, description=desc,
        source="SmartRecruiters", board=cid, native_id=str(pid), from_inbox=from_inbox,
    )


def fetch(company: dict, settings: dict, skip_ids: set) -> list[Job]:
    cid = company["Board"].strip()
    pages = int(settings.get("smartrecruiters_pages_per_term", 1))
    seen, out = set(), []
    for term in settings.get("search_terms", ["analyst"]):
        for page in range(pages):
            data = get_json(f"{API}/{cid}/postings", params={"q": term, "limit": 100, "offset": page * 100})
            items = data.get("content", [])
            for p in items:
                pid = p.get("id")
                if not pid or pid in seen:
                    continue
                seen.add(pid)
                level = (p.get("experienceLevel") or {}).get("id", "")
                emp = (p.get("typeOfEmployment") or {}).get("label", "") or ""
                if level in SKIP_LEVELS or not title_passes(p.get("name", ""), emp):
                    continue
                loc = p.get("location") or {}
                if not detect_country(f"{loc.get('city', '')}, {loc.get('region', '')}", loc.get("country", "")):
                    continue
                if make_job_id("SmartRecruiters", cid, str(pid)) in skip_ids:
                    continue
                try:
                    out.append(_detail(cid, pid, company["Company"]))
                except Exception:
                    continue
            if len(items) < 100:
                break
    return out


URL_RE = re.compile(r"smartrecruiters\.com/([^/]+)/(\d{6,})")


def from_url(url: str, company_name: str | None) -> Job | None:
    m = URL_RE.search(url)
    if not m:
        return None
    return _detail(m.group(1), m.group(2), company_name, from_inbox=True)
