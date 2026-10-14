"""Polite internet access (timeouts, retries) and HTML-to-text cleanup."""
import html
import re
import time

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) personal-job-search-assistant",
    "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
})
_retry = Retry(total=2, backoff_factor=1.5, status_forcelist=[429, 500, 502, 503, 504], allowed_methods=None)
SESSION.mount("https://", HTTPAdapter(max_retries=_retry, pool_maxsize=16))
SESSION.mount("http://", HTTPAdapter(max_retries=_retry, pool_maxsize=16))

TIMEOUT = 25


def _json_with_retry(send):
    """Some boards occasionally answer with an empty/HTML page under load — wait and try once more."""
    for attempt in range(2):
        r = send()
        r.raise_for_status()
        try:
            return r.json()
        except ValueError:
            if attempt == 0:
                time.sleep(3)
                continue
            raise


def get_json(url, params=None):
    return _json_with_retry(lambda: SESSION.get(url, params=params, timeout=TIMEOUT))


def post_json(url, payload):
    return _json_with_retry(lambda: SESSION.post(url, json=payload, timeout=TIMEOUT,
                                                 headers={"Content-Type": "application/json"}))


def get_html(url):
    r = SESSION.get(url, timeout=TIMEOUT, headers={"Accept": "text/html"})
    r.raise_for_status()
    return r.text, r.url


BLOCK_TAGS = ["p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "table"]


def html_to_text(raw: str) -> str:
    """Turn a job description's HTML into readable plain text."""
    if not raw:
        return ""
    if "&lt;" in raw:            # Greenhouse sends escaped HTML
        raw = html.unescape(raw)
    soup = BeautifulSoup(raw, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    for li in soup.find_all("li"):
        li.insert(0, "• ")
    for t in soup.find_all(BLOCK_TAGS):
        t.append("\n")
    text = soup.get_text("")
    lines = [re.sub(r"[ \t\xa0]+", " ", ln).strip() for ln in text.splitlines()]
    out = []
    for ln in lines:
        if ln or (out and out[-1]):
            out.append(ln)
    return "\n".join(out).strip()
