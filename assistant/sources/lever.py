"""Lever public Postings API (api.lever.co) — no login needed."""
import re

from ..filters import title_passes
from ..models import Job
from ..web import get_json, html_to_text


def _host(ats: str) -> str:
    return "api.eu.lever.co" if "eu" in (ats or "").lower() else "api.lever.co"


def _job(p: dict, company: str, site: str, from_inbox=False) -> Job:
    cats = p.get("categories") or {}
    lists = "\n".join(f"{x.get('text', '')}\n{html_to_text(x.get('content', ''))}" for x in p.get("lists") or [])
    desc = "\n\n".join(filter(None, [p.get("descriptionPlain", ""), lists, p.get("additionalPlain", "")]))
    return Job(
        company=company, title=p.get("text", "").strip(),
        location=cats.get("location", "") or "", location_detail="; ".join(cats.get("allLocations") or []),
        country_hint=p.get("country", "") or "", employment_type=cats.get("commitment", "") or "",
        url=p.get("hostedUrl", ""), apply_url=p.get("applyUrl") or p.get("hostedUrl", ""),
        description=desc, source="Lever", board=site, native_id=p.get("id", ""), from_inbox=from_inbox,
    )


def fetch(company: dict, settings: dict, skip_ids: set) -> list[Job]:
    site = company["Board"].strip()
    data = get_json(f"https://{_host(company.get('ATS'))}/v0/postings/{site}", params={"mode": "json"})
    out = []
    for p in data:
        commitment = (p.get("categories") or {}).get("commitment", "") or ""
        if title_passes(p.get("text", ""), commitment):
            out.append(_job(p, company["Company"], site))
    return out


URL_RE = re.compile(r"jobs\.(eu\.)?lever\.co/([^/]+)/([0-9a-f-]{36})")


def from_url(url: str, company_name: str | None) -> Job | None:
    m = URL_RE.search(url)
    if not m:
        return None
    host = "api.eu.lever.co" if m.group(1) else "api.lever.co"
    p = get_json(f"https://{host}/v0/postings/{m.group(2)}/{m.group(3)}")
    return _job(p, company_name or m.group(2).replace("-", " ").title(), m.group(2), from_inbox=True)
