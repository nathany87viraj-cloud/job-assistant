"""The Job record that flows through every step of `run` and `apply`."""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import date


def make_job_id(source: str, board: str, native_id: str) -> str:
    """Stable ID for a posting, so the same job is never added twice."""
    base = f"{source}|{board}|{native_id}".lower()
    return hashlib.sha1(base.encode()).hexdigest()[:12]


def slug(text: str, max_len: int = 60) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:max_len].strip("_")


@dataclass
class Job:
    company: str
    title: str
    location: str
    url: str
    description: str
    source: str               # Greenhouse, Lever, Ashby, SmartRecruiters, Workday, Web
    board: str                # board token / Workday host+site / website host
    native_id: str
    apply_url: str = ""
    location_detail: str = ""  # extra location text used only for country detection
    country_hint: str = ""     # structured country from the job board, if any
    employment_type: str = ""
    questions: list = field(default_factory=list)
    from_inbox: bool = False
    # ---- filled in by scoring / portal detection / tailoring ----
    country: str = ""
    program_type: str = ""
    score: int = 0
    reason: str = ""
    blockers: list = field(default_factory=list)
    deadline: date | None = None
    resume: str = ""
    portal: str = ""
    account_needed: bool = False
    account_key: str = ""
    signup_url: str = ""
    status: str = "Found"
    notes: str = ""
    folder: str = ""

    @property
    def job_id(self) -> str:
        return make_job_id(self.source, self.board, self.native_id)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["deadline"] = self.deadline.isoformat() if self.deadline else None
        d["job_id"] = self.job_id
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Job":
        d = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        if d.get("deadline"):
            d["deadline"] = date.fromisoformat(d["deadline"])
        return cls(**d)
