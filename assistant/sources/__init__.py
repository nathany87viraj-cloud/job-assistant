"""Job discovery: public job-board APIs for companies.csv + links pasted into inbox.txt."""
from __future__ import annotations

import csv
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from .. import paths
from ..filters import countries_in
from ..models import Job
from ..web import get_html, html_to_text
from . import ashby, greenhouse, lever, smartrecruiters, workday

FETCHERS = {
    "greenhouse": greenhouse.fetch,
    "lever": lever.fetch, "lever-eu": lever.fetch,
    "ashby": ashby.fetch,
    "smartrecruiters": smartrecruiters.fetch,
    "workday": workday.fetch,
}
URL_READERS = [greenhouse.from_url, lever.from_url, ashby.from_url, smartrecruiters.from_url, workday.from_url]

# Sites we deliberately do NOT read automatically (their terms forbid scraping).
BLOCKED_SITES = re.compile(r"linkedin\.com|joinhandshake\.com|handshake|indeed\.|glassdoor\.", re.I)


def load_companies(only: list[str] | None = None, limit: int | None = None) -> list[dict]:
    with open(paths.COMPANIES, newline="", encoding="utf-8-sig") as f:
        rows = [{k.strip(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(f)]
    rows = [r for r in rows if r.get("Active", "Yes").lower().startswith("y")
            and r.get("ATS", "").lower() in FETCHERS and r.get("Board")]
    if only:
        wanted = [o.lower() for o in only]
        rows = [r for r in rows if any(w in r["Company"].lower() for w in wanted)]
    return rows[:limit] if limit else rows


def discover(companies: list[dict], settings: dict, skip_ids: set, progress=None) -> tuple[list[Job], list[str]]:
    """Ask every company's job board for open entry-level roles. Returns (jobs, error messages)."""
    jobs, errors = [], []

    def one(c):
        return c, FETCHERS[c["ATS"].lower()](c, settings, skip_ids)

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(one, c): c for c in companies}
        for fut in as_completed(futures):
            c = futures[fut]
            try:
                _, found = fut.result()
                jobs.extend(found)
                if progress:
                    progress(c["Company"], c["ATS"], len(found), None)
            except Exception as e:  # one broken board never stops the run
                errors.append(f"{c['Company']} ({c['ATS']}): {type(e).__name__}: {str(e)[:120]}")
                if progress:
                    progress(c["Company"], c["ATS"], 0, e)
    return jobs, errors


# ------------------------------------------------------------------ inbox.txt
def read_inbox() -> list[str]:
    if not paths.INBOX.exists():
        return []
    urls = []
    for line in paths.INBOX.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and line.startswith("http"):
            urls.append(line.split()[0])
    return list(dict.fromkeys(urls))


def archive_inbox(processed: list[str]):
    """Move processed links to inbox_done.txt, keep the instructions at the top of inbox.txt."""
    if not processed:
        return
    stamp = datetime.now().strftime("%m/%d/%y")
    with open(paths.INBOX_DONE, "a", encoding="utf-8") as f:
        for u in processed:
            f.write(f"{stamp}\t{u}\n")
    keep = [ln for ln in paths.INBOX.read_text(encoding="utf-8").splitlines()
            if not (ln.strip().startswith("http") and ln.strip().split()[0] in processed)]
    paths.INBOX.write_text("\n".join(keep).rstrip() + "\n\n", encoding="utf-8")


def _company_for_board(url: str, companies: list[dict]) -> str | None:
    for c in companies:
        b = c.get("Board", "")
        if b and (b.lower() in url.lower() or (c["ATS"].lower() == "workday" and b.split("/")[2] in url)):
            return c["Company"]
    return None


def _generic(url: str) -> tuple[Job, str]:
    page, final_url = get_html(url)
    soup = BeautifulSoup(page, "html.parser")

    def meta(prop):
        tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        return (tag.get("content") or "").strip() if tag else ""

    title = meta("og:title") or (soup.title.string.strip() if soup.title and soup.title.string else "")
    host = urlparse(final_url).netloc.replace("www.", "")
    company = meta("og:site_name") or host.split(".")[-2].title()
    body = soup.find("main") or soup.body or soup
    text = html_to_text(str(body))[:20000]
    hits = countries_in(text[:4000])
    job = Job(company=company, title=title[:150] or "(open link to check title)", location=hits[0] if hits else "",
              url=final_url, apply_url=final_url, description=text, source="Web", board=host,
              native_id=final_url, from_inbox=True)
    return job, page


def jobs_from_inbox(companies: list[dict]) -> tuple[list[tuple[Job, str]], list[str], list[str]]:
    """Returns ([(job, page_html)], processed urls, messages)."""
    out, processed, messages = [], [], []
    for url in read_inbox():
        if BLOCKED_SITES.search(url):
            messages.append(f"Skipped (not allowed to read automatically): {url}\n"
                            "   → open it, click Apply, and paste the company's own link instead.")
            processed.append(url)
            continue
        company = _company_for_board(url, companies)
        job, page = None, ""
        try:
            for reader in URL_READERS:
                job = reader(url, company)
                if job:
                    break
            if not job:
                job, page = _generic(url)
                if company:
                    job.company = company
        except Exception as e:
            messages.append(f"Couldn't read {url} ({type(e).__name__}). It stays in inbox.txt — check the link.")
            continue
        out.append((job, page))
        processed.append(url)
    return out, processed, messages
