"""Decide what to put in a form field, using ONLY profile.yaml + the job's drafted answers.

answer_for(label, kind, options) returns one of:
  Answer(value)        → fill this
  SKIP_EEO             → demographic question: always left for you
  SKIP_CONSENT         → terms / consent / certification: always left for you
  None                 → not confident → left for you (and listed)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher


@dataclass
class Answer:
    value: str
    why: str = ""
    yes_no: bool = False      # value is "Yes"/"No" — match options loosely
    alts: tuple = ()          # other truthful wordings to try in dropdowns


SKIP_EEO = "EEO"
SKIP_CONSENT = "CONSENT"

EEO_RE = re.compile(r"gender|\brace\b|ethnic|hispanic|latin[oa]|veteran|disabilit|sexual orientation|\bpronouns?\b|"
                    r"transgender|lgbt|self[- ]identif|military status", re.I)
CONSENT_RE = re.compile(r"\b(i agree|agree to|terms|privacy (policy|notice)|consent|acknowledg|certify|attest|"
                        r"electronic signature|e-?signature|i confirm|i understand)\b", re.I)


AUTH_RE = re.compile(r"authori[sz]ed to work|legally (authorized|eligible|permitted)|right to work|eligible to work|"
                     r"permitted to work|work authori[sz]ation", re.I)


PHONE_TYPE_ALTS = ("Mobile Phone", "Cell", "Cell Phone", "Personal Mobile", "Mobile/Cell")
HEARD_ALTS = ("Careers Website", "Career Website", "Company Career Site", "Company website", "Company Careers Site", "Careers page", "Career site", "Website")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*✱:?()|]", " ", s or "")).strip().lower()


class Answerer:
    def __init__(self, profile: dict, job: dict, portal: str):
        self.p = profile
        self.job = job
        self.portal = portal
        self.me = profile["personal"]
        self.edu = profile["education"][0]
        self.sa = profile.get("standard_answers", {})
        self.country = job.get("country") or "USA"
        self.auth = profile.get("work_authorization", {}).get(self.country, {})
        self.drafted = job.get("answers") or []

    # ---- yes/no facts
    def _authorized(self):
        return "Yes" if self.auth.get("authorized_now") else "No"

    def _sponsor(self, label: str):
        now = self.auth.get("requires_sponsorship_now")
        future = self.auth.get("requires_sponsorship_future")
        if re.search(r"future|now or|at any time|ever|will you (now|ever)|will you require|in the future", label):
            return "Yes" if (now or future) else "No"
        return "Yes" if now else "No"

    def _disclosure(self, l: str, options: list[str]):
        """Demographic questions: only answered with what YOU put under voluntary_disclosures."""
        vd = self.p.get("voluntary_disclosures") or {}
        if any("british" in o.lower() for o in options):
            return SKIP_EEO                      # UK-style categories — yours to choose
        if re.search(r"sexual orientation|\bpronouns?\b|transgender|lgbt", l):
            return SKIP_EEO
        if re.search(r"hispanic|latin[oa]", l) and not re.search(r"\brace\b|ethnicit", l):
            v = vd.get("hispanic_or_latino")
            return Answer(v, "your voluntary disclosures", yes_no=True,
                          alts=("Not Hispanic or Latino", "No, I am not Hispanic or Latino")) if v else SKIP_EEO
        if re.search(r"\brace\b|ethnic", l):
            v = vd.get("race")
            return Answer(v, "your voluntary disclosures") if v else SKIP_EEO
        if re.search(r"gender|\bsex\b", l):
            v = vd.get("gender")
            return Answer(v, "your voluntary disclosures", alts=("Man",) if v == "Male" else ()) if v else SKIP_EEO
        if re.search(r"veteran|military", l):
            v = vd.get("veteran")
            return Answer(v, "your voluntary disclosures",
                          alts=("I am not a veteran", "I identify as not being a protected veteran",
                                "Not a protected veteran", "No")) if v else SKIP_EEO
        if re.search(r"disabilit", l):
            v = vd.get("disability")
            return Answer(v, "your voluntary disclosures",
                          alts=("No, I don't have a disability", "No, I do not have a disability", "No")) if v else SKIP_EEO
        return SKIP_EEO

    def answer_for(self, label: str, kind: str = "text", options: list[str] | None = None):
        l = _norm(label)
        if not l:
            return None
        numeric = kind == "number"
        if numeric:
            kind = "text"
            if re.search(r"salary|compensation|pay", l):
                n = self.sa.get("salary_expectation_number")
                return Answer(str(n), "profile.yaml") if n else None
        if EEO_RE.search(l):
            return self._disclosure(l, options or [])
        if kind in ("checkbox",) or CONSENT_RE.search(l):
            return SKIP_CONSENT if CONSENT_RE.search(l) else None

        me, edu, sa = self.me, self.edu, self.sa
        rules = [
            (r"\bpreferred (first )?name\b", me["first_name"]),
            (r"\bfirst name\b|\bgiven name\b|\bforename\b", me["first_name"]),
            (r"\blast name\b|\bsurname\b|\bfamily name\b", me["last_name"]),
            (r"^(full )?name$|^your name$|\blegal name\b(?!.*(first|last))", me["full_name"]),
            (r"e-?mail", me["email"]),
            (r"country (phone )?code|phone country", "United States (+1)" if kind != "text" else "+1"),
            (r"phone device type|phone type", "Mobile"),   # alternatives in PHONE_TYPE_ALTS
            (r"\b(phone|mobile|telephone)\b(?!.*(type|extension|code))",
             me["phone_digits"] if self.portal == "Workday" else me["phone"]),
            (r"linkedin", me["linkedin"]),
            (r"address line 1|street address|^address$", me.get("address_line1") or None),
            (r"\b(zip|postal)\b", me.get("postal_code") or None),
            (r"^city$|\bcity\b(?!.*(willing|relocat))",
             me["city"] if kind == "text" and "location" not in l else f"{me['city']}, {me['state']}"),
            (r"^state$|state/province|\bprovince\b|^region$", me["state"]),
            (r"^location$|current location|where are you (currently )?(located|based)|city, state",
             f"{me['city']}, {me['state']}"),
            (r"(citizenship|nationality|citizen of)", self.p["work_authorization"].get("citizenship")),
            (r"^country$|country of residence|country/region|country.{0,30}(reside|live|located|based)",
             me["country"]),
            (r"(current|previous|most recent).{0,20}(employer|company)|^employer$|^company$",
             sa.get("current_or_recent_employer")),
            (r"(current|previous|most recent).{0,20}(job )?title|^title$|^job title$",
             sa.get("current_or_recent_title")),
            (r"\b(school|university|college|institution)\b", "Indiana University Bloomington"),
            (r"\bdegree\b(?!.*(year|date))", "Bachelor's Degree" if kind != "text" else edu["degree"]),
            (r"discipline|\bmajor\b|field of study|area of study", "Finance"),
            (r"graduation (year|date)|expected graduation|year of graduation|grad(uation)? year|class year",
             "2027" if re.search(r"year", l) else edu["graduation"]),
            (r"\bgpa\b|grade point", edu["gpa"]),
            (r"relocat", "Yes"),
            (r"willing to travel|able to travel|\btravel\b", sa.get("willing_to_travel")),
            (r"start date|available to start|earliest (date|start)|when can you start|availability",
             sa.get("earliest_start_date")),
            (r"salary|compensation|pay expectation|desired pay", sa.get("salary_expectation") if kind == "textarea" or kind == "text" else None),
            (r"how did you (hear|find|learn)|where did you (hear|find|learn)|referral source|^source$",
             sa.get("how_did_you_hear")),
            (r"previously (worked|been employed|employed)|former employee|ever (worked|been employed)|"
             r"worked (for|at) .{0,40} before|current or former", "No"),
            (r"18 years|over the age|at least 18", "Yes"),
        ]

        # Sponsorship / authorization first (they're the most important to get exactly right).
        if re.search(r"sponsor", l):
            return Answer(self._sponsor(l), "work authorization (profile.yaml)", yes_no=True)
        if AUTH_RE.search(l):
            return Answer(self._authorized(), "work authorization (profile.yaml)", yes_no=True)

        for pattern, value in rules:
            if re.search(pattern, l):
                if value is None:
                    return None
                yn = value in ("Yes", "No")
                alts = (HEARD_ALTS if re.search(r"hear|find|learn|source", l) and not yn else
                        PHONE_TYPE_ALTS if re.search(r"phone (device )?type", l) else ())
                return Answer(str(value), "profile.yaml", yes_no=yn, alts=alts)

        # Cover letter text box
        if re.search(r"cover letter", l) and kind == "textarea":
            return Answer(self.job.get("_cover_letter_text", ""), "drafted cover letter")

        # Drafted short answers (match the question text)
        if kind in ("textarea", "text"):
            best, score = None, 0.0
            for a in self.drafted:
                s = SequenceMatcher(None, l, _norm(a.get("question", ""))).ratio()
                if s > score:
                    best, score = a, s
            if best and score >= 0.62 and "[needs your input" not in best.get("answer", "").lower():
                return Answer(best["answer"], f"drafted answer ({int(score * 100)}% match)")
        return None


STOP = {"of", "the", "and", "in", "at", "a", "an", "s", "degree"}


def pick_option(options: list[str], answer: Answer) -> str | None:
    """Choose the dropdown/radio option that best matches an answer (or one of its alternatives)."""
    for value in (answer.value, *answer.alts):
        got = _pick_one(options, Answer(value, answer.why, answer.yes_no))
        if got:
            return got
    return None


def _pick_one(options: list[str], answer: Answer) -> str | None:
    opts = [o for o in options if o and not re.match(r"^\s*(select|choose|--|please select)", o, re.I)]
    if not opts:
        return None
    want = answer.value.strip().lower()
    if answer.yes_no:
        for o in opts:
            if re.match(rf"^\s*{want}\b", o.strip().lower()):
                return o
        return None
    for o in opts:
        if o.strip().lower() == want:
            return o
    if want in ("united states", "united states of america"):
        for o in opts:
            if re.match(r"^\s*(us|usa|u\.s\.a?\.?|united states( of america)?)\s*(\(.*\)|\+1)?\s*$", o, re.I):
                return o
    # Every meaningful word of the answer must appear in the option ("Bloomington" AND "Indiana"),
    # so we never pick "Bloomington, Texas" for "Bloomington, Indiana".
    words = [w for w in re.findall(r"[a-z0-9']+", want) if w not in STOP and len(w) > 1]
    contains_all = [o for o in opts if words and all(re.search(rf"\b{re.escape(w)}", o.lower()) for w in words)]
    if contains_all:
        return min(contains_all, key=len)       # the most specific/shortest full match
    best, score = None, 0.0
    for o in opts:
        r = SequenceMatcher(None, want, o.strip().lower()).ratio()
        if r > score:
            best, score = o, r
    return best if score >= 0.8 else None
