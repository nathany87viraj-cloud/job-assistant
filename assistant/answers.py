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

EEO_VALUE_RE = re.compile(r"veteran|\bmale\b|female|non-?binary|disab|hispanic|latin[oa]|asian|white|black|"
                          r"african|pacific islander|native|two or more races|heterosexual|gay|lesbian|bisexual|"
                          r"transgender|pronoun|she/her|he/him|they/them", re.I)
EEO_RE = re.compile(r"describes how you (think of|identify)|i believe that|identify yourself|how do you identify|"
                    r"gender|^sex$|\bsex\b(?! offen)|\brace\b|ethnic|hispanic|latin[oa]|veteran|disabilit|sexual orientation|\bpronouns?\b|"
                    r"transgender|lgbt|self[- ]identif|military status", re.I)
CONSENT_RE = re.compile(r"\b(i agree|agree to|terms|privacy (policy|notice)|consent|acknowledg|certify|attest|"
                        r"electronic signature|e-?signature|i confirm|i understand)\b", re.I)


WITHOUT_SPONSOR_RE = re.compile(r"without (the )?(need(ing)? (for|of) |requiring |requirement (for|of) )?"
                                r"(any |a )?(visa |employer |company |work )?sponsor", re.I)
YESNO_Q_RE = re.compile(r"^(are|do|does|have|has|is|will|would|can|could|did|were|was|may)\b", re.I)
AUTH_RE = re.compile(r"authori[sz]ed to work|legally (authorized|eligible|permitted)|right to work|eligible to work|"
                     r"permitted to work|work authori[sz]ation", re.I)


COUNTRY_CURRENCY = {"USA": "USD", "UK": "GBP", "Singapore": "SGD", "India": "INR", "Dubai": "AED"}
PHONE_TYPE_ALTS = ("Mobile Phone", "Cell", "Cell Phone", "Personal Mobile", "Mobile/Cell")
HEARD_ALTS = ("Careers Website", "Career Website", "Company Career Site", "Company website", "Company Careers Site", "Careers page", "Career site", "Website")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*✱:?()|]", " ", s or "")).strip().lower()


def learned_path():
    from . import paths
    return paths.MY_DATA / "learned_answers.yaml"


def load_learned() -> dict:
    import yaml
    p = learned_path()
    try:
        return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.exists() else {}
    except Exception:
        return {}


def save_learned(new: dict):
    """Remember answers YOU chose in menus/dropdowns (never free text, consent or demographic questions)."""
    import yaml
    data = load_learned()
    data.update(new)
    header = ("# Answers you chose yourself in menus/dropdowns during `apply`.\n"
              "# The assistant reuses them for the exact same question. Edit or delete lines freely.\n")
    learned_path().write_text(header + yaml.safe_dump(data, allow_unicode=True, sort_keys=True, width=200),
                              encoding="utf-8")


def learn_key(label: str) -> str:
    return _norm(label)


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

    def currency(self, label: str = "") -> str:
        """Currency for this job: from the question's wording first, then the job's country."""
        t = f"{label} {self.job.get('_currency_hint', '')}"
        for cur, rx in (("GBP", r"£|\bgbp\b|pound"), ("SGD", r"s\$|\bsgd\b"), ("INR", r"₹|\binr\b|lakh|rupee"),
                        ("AED", r"\baed\b|dirham"), ("EUR", r"€|\beur\b|euro"), ("USD", r"\busd\b|us\$|\$")):
            if re.search(rx, t, re.I):
                return cur
        return COUNTRY_CURRENCY.get(self.country, "USD")

    def _salary(self, label: str, numeric: bool):
        cur = self.currency(label)
        amount = (self.sa.get("salary_by_currency") or {}).get(cur)
        if not amount:
            return None                          # no figure for this currency → left for you
        if cur == "INR" and re.search(r"lakh|lac\b|\blpa\b", label, re.I):    # Indian forms: "Expected CTC (in lakhs)"
            lakhs = f"{amount / 100000:g}"
            return Answer(lakhs if numeric else f"{lakhs} LPA", "profile.yaml (INR, in lakhs)")
        monthly = bool(re.search(r"month|/\s*mo\b", label, re.I))     # common on UAE forms
        if monthly:
            amount = round(amount / 12, -2)
        if numeric:
            return Answer(str(int(amount)), f"profile.yaml ({cur}{', monthly' if monthly else ''})")
        compact = getattr(self, "_kind", "") == "text"         # one-line box → just the figure
        sym = {"USD": "$", "GBP": "£", "SGD": "S$", "INR": "₹", "AED": "AED ", "EUR": "€"}.get(cur, "")
        note = self.sa.get("salary_note", "")
        period = "per month" if monthly else "per year"
        if cur == "INR":                                   # Indian style: ₹12 lakh (₹12,00,000)
            n = str(int(amount)); head, tail = n[:-3], n[-3:]
            head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1]) if head else ""
            figure = f"₹{amount / 100000:g} lakh (₹{head + ',' if head else ''}{tail})"
        elif sym.strip() == cur:
            figure = f"{cur} {int(amount):,}"
        else:
            figure = f"{sym}{int(amount):,} {cur}"
        if compact:
            return Answer(figure.split(" (")[0] if cur == "INR" else figure.replace(f" {cur}", "") if sym.strip() != cur else figure,
                          f"profile.yaml ({cur})")
        return Answer(f"Around {figure} {period}" + (f", {note}." if note else "."),
                      f"profile.yaml ({cur})")

    def _disclosure(self, l: str, options: list[str]):
        """Demographic questions: only answered with what YOU put under voluntary_disclosures."""
        vd = self.p.get("voluntary_disclosures") or {}
        if any("british" in o.lower() for o in options):
            return SKIP_EEO                      # UK-style categories — yours to choose
        if re.search(r"\bpronouns?\b", l):
            return SKIP_EEO                                  # pronouns: always yours
        if re.search(r"sexual orientation|orientation|sexuality|lgbt", l) and not re.search(r"race|ethnic", l):
            v = vd.get("sexual_orientation")
            return Answer(v, "your voluntary disclosures",
                          alts=("Heterosexual or straight", "Straight", "Straight/Heterosexual", "Heterosexual/Straight")
                          if v and re.search(r"hetero|straight", v, re.I) else ()) if v else SKIP_EEO
        if re.search(r"same as (the )?sex (you were )?assigned|assigned at birth", l):
            gi = vd.get("gender_identity") or ""
            if re.search(r"\bcis", gi, re.I):
                return Answer("Yes", "your voluntary disclosures", yes_no=True)
            return SKIP_EEO
        if re.search(r"gender identity|identity is|transgender|cisgender|how do you identify", l) and not re.search(r"race|ethnic", l):
            v = vd.get("gender_identity")
            return Answer(v, "your voluntary disclosures", alts=("Cisgender", "Cisgender man", "Cis man", "Man", "Male")) \
                if v else SKIP_EEO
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
        # Oddly-worded demographic question ("I believe that…") — offer every saved answer and let the
        # dropdown's own options decide which one fits (never a bare "No").
        vals = [vd.get(k) for k in ("gender", "veteran", "disability", "race") if vd.get(k)]
        if vals:
            extra = ("I am not a veteran",) if vd.get("veteran") else ()
            return Answer(vals[0], "your voluntary disclosures (matched by options)", alts=tuple(vals[1:]) + extra)
        return SKIP_EEO

    def answer_for(self, label: str, kind: str = "text", options: list[str] | None = None):
        ans = self._answer_for(label, kind, options)
        if ans is None and kind in ("dropdown", "select", "radio"):
            v = load_learned().get(learn_key(label))
            if v:
                return Answer(str(v), "your earlier answer (my_data/learned_answers.yaml)",
                              yes_no=str(v) in ("Yes", "No"))
        return ans

    def _answer_for(self, label: str, kind: str = "text", options: list[str] | None = None):
        l = _norm(label)
        if not l:
            return None
        self._kind = kind
        numeric = kind == "number"
        if numeric:
            kind = "text"
        if re.search(r"current (ctc|salary|compensation)|present (ctc|salary)", l):
            return None                                  # you're a student — yours to answer (0 / N/A)
        if re.search(r"salary|compensation|pay expectation|desired pay|expected pay|expected ctc|desired ctc", l):
            return self._salary(label, numeric)
        if EEO_RE.search(l):
            return self._disclosure(l, options or [])
        if kind in ("checkbox",) or CONSENT_RE.search(l):
            return SKIP_CONSENT if CONSENT_RE.search(l) else None

        me, edu, sa = self.me, self.edu, self.sa
        # GPA questions first — they often mention "university", which must not trigger the school answer.
        if re.search(r"\bgpa\b|grade point|overall result", l):
            if re.search(r"master|mba|postgrad|graduate gpa|graduate \(", l) and "undergraduate" not in l:
                return None                              # no graduate degree → left for you ("N/A")
            scale = edu.get("gpa_scale", "4.00")
            return Answer(edu["gpa"] if kind != "textarea" else f"{edu['gpa']} on a {scale} scale", "profile.yaml")
        # Standardized tests (SAT/ACT/GMAT…) — only scores you've put in profile.yaml
        if re.search(r"\b(sat|act|gmat|gre|ielts|toefl)\b|standardi[sz]ed test", l):
            scores = edu.get("test_scores") or {}
            if not scores:
                return None
            if getattr(self, "_kind", "") == "number":     # a number-only box gets just the score
                asked = [k for k in scores if re.search(rf"\b{k.lower()}\b", l)]
                return Answer(str(scores[asked[0]]), "profile.yaml") if asked else None
            return Answer("; ".join(f"{k}: {v}" for k, v in scores.items()), "profile.yaml (test scores)")
        # Referrals and preferred office — only when you've told me for THIS job (job.json)
        ref = self.job.get("referral_name")
        if ref and not re.search(r"government|official|state.owned|public (office|sector)|politic", l):
            if re.search(r"how did you (hear|find|learn)|where did you (hear|find|learn)|^source$|referral source", l):
                return Answer("Employee Referral", f"referral ({ref})",
                              alts=("Referral", "Referred by an Employee", "Employee", "Referred by Employee"))
            if re.search(r"were you referred|have you been referred|referred by (a|an) (current )?employee", l):
                return Answer("Yes", f"referral ({ref})", yes_no=True)
            if kind in ("text", "textarea") and re.search(r"(name of|who) .{0,30}refer|referr(er|al) name|referred by|referral.{0,20}name", l):
                return Answer(ref, "referral (job.json)")
        pref = self.job.get("preferred_location")
        if pref and re.search(r"(preferred|preference|which) .{0,20}(office|location|city)|location preference", l):
            return Answer(pref, "your preferred office (job.json)")
        short = len(l) <= 45                             # field labels ("School"), not long questions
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
            (r"\b(school|university|college|institution)\b", "Indiana University Bloomington" if short else None),
            (r"\bdegree\b(?!.*(year|date))",
             ("Bachelor's Degree" if kind != "text" else edu["degree"]) if short else None),
            (r"discipline|\bmajor\b|field of study|area of study", "Finance" if short else None),
            (r"graduation month|month of graduation|month you (will )?graduate",
             (edu["graduation"].split()[0] if edu.get("graduation") else None)),
            (r"final year|penultimate|graduated or (i am|i'm) in|currently in (my|your) (final|last) year",
             None if re.search(r"penultimate", l) else "Yes"),
            (r"graduation (year|date)|expected graduation|year of graduation|grad(uation)? year|class year",
             "2027" if re.search(r"year", l) else edu["graduation"]),
            (r"relocation (assistance|package|support|benefit|allowance)|assistance.{0,20}relocat", None),  # yours
            (r"(willing|open|able|prepared).{0,20}relocat|relocat.{0,20}(willing|consider)|^relocat", "Yes"),
            (r"willing to travel|able to travel|\btravel\b", sa.get("willing_to_travel")),
            (r"notice period", sa.get("notice_period")),
            (r"start date|available to start|earliest (date|start)|when can you start|availability",
             sa.get("earliest_start_date")),
            (r"how did you (hear|find|learn)|where did you (hear|find|learn)|referral source|^source$",
             sa.get("how_did_you_hear")),
            (r"previously (worked|been employed|employed)|former employee|ever (worked|been employed)|"
             r"worked (for|at) .{0,40} before|current or former", "No"),
            (r"18 years|over the age|at least 18", "Yes"),
        ]

        # A text box asking for DETAILS of your visa situation gets a sentence, not "Yes"/"No".
        wants_words = kind == "textarea" or re.search(r"detail|explain|describe|provide|specify|please list|tell us|"
                                                      r"what (type|kind)|status|which visa|elaborate", l)
        if kind in ("text", "textarea") and wants_words and re.search(
                r"sponsor|visa|work authori[sz]ation|immigration|right to work|authori[sz]ed to work|permitted to work|"
                r"eligible to work", l):
            # A typing box about visas ALWAYS gets a sentence — never a bare "Yes"/"No".
            if self.auth.get("detail"):
                return Answer(self.auth["detail"], "work authorization (profile.yaml)")
            cit = self.p.get("work_authorization", {}).get("citizenship", "")
            status = (self.auth.get("status") or "").rstrip(".")
            if not self.auth.get("authorized_now"):
                text = f"I am a citizen of {cit} and {status[:1].lower() + status[1:]}." if status else \
                       f"I am a citizen of {cit} and would require visa sponsorship."
            elif self.auth.get("requires_sponsorship_future"):
                text = (f"I am a citizen of {cit}. My current status: {status}. "
                        "I will require visa sponsorship in the future.")
            else:
                text = f"I am a citizen of {cit}; I do not require visa sponsorship here."
            return Answer(text, "work authorization (profile.yaml)")
        # "List your technical skills" → exactly the technical skills from your resume/profile.
        if kind in ("text", "textarea") and re.search(r"(technical|software|computer|it|programming|systems?) skills|"
                                                       r"skills.{0,20}(proficient|software|tools)|proficien.{0,30}(skills|software|tools)|"
                                                       r"which (software|tools|programs)", l):
            tech = self.p.get("skills", {}).get("technical", [])
            return Answer(", ".join(tech), "skills (profile.yaml)") if tech else None
        # Sponsorship / authorization first (they're the most important to get exactly right).
        # "Can you work WITHOUT sponsorship?" is the opposite of "Will you NEED sponsorship?".
        if WITHOUT_SPONSOR_RE.search(l):
            free = self.auth.get("authorized_now") and not self.auth.get("requires_sponsorship_now")
            if re.search(r"future|now or|ever|at any time|permanent|ongoing|indefinite", l):
                free = free and not self.auth.get("requires_sponsorship_future")
            return Answer("Yes" if free else "No", "work authorization (profile.yaml)", yes_no=True)
        if re.search(r"sponsor", l):
            return Answer(self._sponsor(l), "work authorization (profile.yaml)", yes_no=True)
        if AUTH_RE.search(l):
            ok = self.auth.get("authorized_now")
            if re.search(r"permanent|ongoing|indefinite|unrestricted", l):
                ok = ok and not self.auth.get("requires_sponsorship_future")
            return Answer("Yes" if ok else "No", "work authorization (profile.yaml)", yes_no=True)
        yes_no_question = bool(YESNO_Q_RE.match(l))

        for pattern, value in rules:
            if re.search(pattern, l):
                if value is None:
                    return None
                if yes_no_question and value not in ("Yes", "No"):
                    continue                     # a yes/no question never gets a name/company/text answer
                yn = value in ("Yes", "No")
                alts = (HEARD_ALTS if re.search(r"hear|find|learn|source", l) and not yn else
                        PHONE_TYPE_ALTS if re.search(r"phone (device )?type", l) else ())
                return Answer(str(value), "profile.yaml", yes_no=yn, alts=alts)

        # Cover letter text box
        if re.search(r"cover letter", l) and kind == "textarea":
            return Answer(self.job.get("_cover_letter_text", ""), "drafted cover letter")

        # Drafted short answers (match the question text)
        if kind in ("textarea", "text") and not yes_no_question:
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


QUALIFIERS = re.compile(r"\b(transgender|trans|non[- ]?binary|cisgender|cis|genderqueer|gender[- ]?fluid|queer|gay|"
                        r"lesbian|bisexual|asexual|pansexual|two[- ]spirit|intersex|agender)\b", re.I)


def _pick_one(options: list[str], answer: Answer) -> str | None:
    # Never choose an option that adds an identity word your own answer doesn't contain
    # ("Male" must never become "Transgender Male").
    mine = {q.lower() for q in QUALIFIERS.findall(answer.value)}
    options = [o for o in options if {q.lower() for q in QUALIFIERS.findall(o)} <= mine]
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
    if "voluntary disclosures" in (answer.why or ""):
        return None                                        # demographic answers: exact / all-words only, no guessing
    best, score = None, 0.0
    polarity = lambda t: "yes" if re.match(r"^\s*(yes|i have|i am a\b|i identify as one)", t, re.I) else \
                         "no" if re.match(r"^\s*(no\b|i do not|i don't|i am not)", t, re.I) else None
    for o in opts:
        if polarity(want) and polarity(o) and polarity(want) != polarity(o):
            continue                                       # never "close enough" across Yes ↔ No
        r = SequenceMatcher(None, want, o.strip().lower()).ratio()
        if r > score:
            best, score = o, r
    return best if score >= 0.8 else None
