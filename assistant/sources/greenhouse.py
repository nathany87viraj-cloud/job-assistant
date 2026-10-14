"""Greenhouse public Job Board API (boards-api.greenhouse.io) — no login needed."""
import re

from ..filters import title_passes
from ..models import Job
from ..web import get_html, get_json, html_to_text

API = "https://boards-api.greenhouse.io/v1/boards"

STANDARD_FIELDS = re.compile(
    r"^(first name|last name|preferred (first )?name|email|phone|resume|cv|cover letter|linkedin|website|"
    r"location|city|portfolio|github|address)", re.I)


def _job(j: dict, company: str, token: str, from_inbox=False) -> Job:
    offices = "; ".join(filter(None, ((o.get("location") or o.get("name") or "") for o in j.get("offices", []))))
    return Job(
        company=company, title=j.get("title", "").strip(),
        location=(j.get("location") or {}).get("name", "") or offices, location_detail=offices,
        url=j.get("absolute_url", ""),
        # Greenhouse's own hosted form works even when the company embeds it on their site.
        apply_url=f"https://job-boards.greenhouse.io/embed/job_app?for={token}&token={j.get('id')}",
        description=html_to_text(j.get("content", "")),
        source="Greenhouse", board=token, native_id=str(j.get("id")), from_inbox=from_inbox,
    )


def fetch(company: dict, settings: dict, skip_ids: set) -> list[Job]:
    token = company["Board"].strip()
    data = get_json(f"{API}/{token}/jobs", params={"content": "true"})
    return [_job(j, company["Company"], token) for j in data.get("jobs", []) if title_passes(j.get("title", ""))]


def custom_questions(job: Job) -> list[dict]:
    """The posting's own short-answer questions (beyond name/email/resume)."""
    try:
        data = get_json(f"{API}/{job.board}/jobs/{job.native_id}", params={"questions": "true"})
    except Exception:
        return []
    out = []
    for q in data.get("questions", []):
        label = (q.get("label") or "").strip()
        types = {f.get("type") for f in q.get("fields", [])}
        if label and types & {"textarea", "input_text"} and not STANDARD_FIELDS.search(label):
            out.append({"label": label, "required": bool(q.get("required")), "type": "/".join(sorted(types))})
    return out


URL_RE = re.compile(r"greenhouse\.io/(?:embed/job_app\?for=)?([A-Za-z0-9_-]+)/jobs/(\d+)")


def from_url(url: str, company_name: str | None) -> Job | None:
    m = URL_RE.search(url)
    if m:
        token, jid = m.group(1), m.group(2)
    else:
        jm = re.search(r"gh_jid=(\d+)", url)
        if not jm:
            return None
        page, _ = get_html(url)
        tm = re.search(r"greenhouse\.io/(?:embed/job_app\?for=|embed/job_board\?for=)?([A-Za-z0-9_-]+)", page)
        if not tm:
            return None
        token, jid = tm.group(1), jm.group(1)
    j = get_json(f"{API}/{token}/jobs/{jid}")
    name = company_name or j.get("company_name") or token.title()
    return _job(j, name, token, from_inbox=True)
