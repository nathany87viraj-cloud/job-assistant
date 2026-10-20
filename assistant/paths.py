"""Where every file lives, and helpers to load your settings/profile."""
import os
import shutil
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

MY_DATA = ROOT / "my_data"
PROFILE = MY_DATA / "profile.yaml"
SETTINGS = MY_DATA / "settings.yaml"
COMPANIES = MY_DATA / "companies.csv"
INBOX = MY_DATA / "inbox.txt"
INBOX_DONE = MY_DATA / "inbox_done.txt"
STYLE_EXAMPLES = MY_DATA / "style_examples"

TRACKER = ROOT / "job_tracker.xlsx"
BACKUPS = ROOT / "backups"
APPLICATIONS = ROOT / "applications"
LOGS = ROOT / "logs"
BROWSER_PROFILE = ROOT / "browser_profile"
CACHE = ROOT / ".cache"          # job details + "already looked at" list


def load_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_profile() -> dict:
    return load_yaml(PROFILE)


def load_settings() -> dict:
    return load_yaml(SETTINGS)


def resume_path(profile: dict, name: str) -> Path:
    for r in profile.get("resumes", []):
        if r["name"] == name:
            return MY_DATA / r["file"]
    return MY_DATA / profile["resumes"][0]["file"]


def claude_command(settings: dict) -> str | None:
    configured = os.path.expanduser(settings.get("claude_command") or "")
    if configured and Path(configured).exists():
        return configured
    return shutil.which("claude")


def sync_resumes(profile: dict) -> list[str]:
    """If your master resume (e.g. in your CV folder) changed, copy it in. Keeps the previous version."""
    import filecmp
    from datetime import date
    msgs = []
    for r in profile.get("resumes", []):
        src = Path(os.path.expanduser(r.get("source") or ""))
        dst = MY_DATA / r["file"]
        if not r.get("source") or not src.is_file():
            continue
        if dst.exists() and filecmp.cmp(src, dst, shallow=False):
            continue
        if dst.exists():
            keep = dst.with_name(f"{dst.stem}_old_{date.today():%Y-%m-%d}{dst.suffix}")
            if not keep.exists():
                shutil.copy2(dst, keep)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        msgs.append(f"📄 Updated resume '{r['name']}' from {src.name} (previous version kept in my_data/resumes/).")
    return msgs
