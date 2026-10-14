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
