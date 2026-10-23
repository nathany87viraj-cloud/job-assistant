"""Draft a cover letter + short answers with Claude Code, then FACT-CHECK them against profile.yaml.

Files written to applications/<Company>_<Role>/ :
  <Your_Name>_Cover_Letter_<Company>.pdf   ← uploaded by `apply`
  <Your_Name>_Cover_Letter_<Company>.docx  ← editable copy (re-export to PDF if you edit it)
  answers.txt        ← short answers + your standard answers (sponsorship, start date...)
  job_posting.txt    ← saved copy of the posting
  fact_check.txt     ← what the checker verified / flagged
  job.json           ← details `apply` needs (link, portal, resume...)
"""
from __future__ import annotations

import json
import re
import subprocess
from datetime import date
from pathlib import Path

import yaml
from docx import Document
from docx.shared import Pt
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from . import paths
from .models import Job, slug

DEFAULT_QUESTIONS = [
    "Why are you interested in this role and in {company}?",
    "Tell us about your most relevant experience for this role.",
    "Describe a time you used data or analysis to influence a decision.",
    "What are your career goals over the next few years?",
]

# Tools/credentials that must never appear unless they're in your profile.
WATCHED_SKILLS = ["Python", "SQL", "Tableau", "VBA", "Alteryx", "SAS", "Stata", "MATLAB", "Java", "JavaScript",
                  "C++", "Bloomberg", "Capital IQ", "FactSet", "PitchBook", "Looker", "Snowflake", "AWS", "Azure",
                  "SPSS", "CFA", "CPA", "FRM", "Series 7", "PowerPoint", "Salesforce", "SAP", "Argus", "Refinitiv"]


class DraftError(Exception):
    pass


class ClaudeSignedOut(DraftError):
    """No point trying more drafts this run."""


def folder_for(job: Job) -> Path:
    base = paths.APPLICATIONS / f"{slug(job.company, 30)}_{slug(job.title, 50)}"
    meta = base / "job.json"
    if meta.exists():
        try:
            if json.loads(meta.read_text()).get("job_id") != job.job_id:
                base = base.with_name(f"{base.name}_{job.job_id[:6]}")
        except json.JSONDecodeError:
            pass
    return base


def _facts(profile: dict) -> str:
    keep = {k: profile[k] for k in ("personal", "education", "experience", "skills", "certifications",
                                    "motivation_building_blocks", "targets") if k in profile}
    keep["personal"] = {k: v for k, v in keep.get("personal", {}).items()
                        if k in ("full_name", "email", "phone", "linkedin", "city", "state")}
    return yaml.safe_dump(keep, sort_keys=False, allow_unicode=True, width=120)


def _style_examples() -> str:
    texts = []
    for p in sorted(paths.STYLE_EXAMPLES.glob("*.txt")):
        if p.name.lower() != "readme.txt":
            texts.append(p.read_text(encoding="utf-8").strip())
    return "\n\n---\n\n".join(texts[:3])


def build_prompt(job: Job, profile: dict, questions: list[str], job_extra: dict | None = None) -> str:
    job_extra = job_extra or {}
    name = profile["personal"]["full_name"]
    edu = profile["education"][0]
    do_not = ", ".join(profile.get("skills", {}).get("do_not_claim", []))
    qlist = "\n".join(f"- {q}" for q in questions)
    return f"""You are drafting job-application materials for {name}. Write in his voice.

ABSOLUTE RULES
1. Use ONLY facts from PROFILE FACTS below. Never invent or embellish experience, skills, tools, numbers, awards,
   courses, dates, people, conversations, or events. Do not round or change any number.
2. Facts about the company or role may come ONLY from the JOB POSTING below. Don't add outside knowledge about the company.
3. Never claim knowledge of: {do_not}. If the posting asks for one of them, do not mention it at all.
4. He is a senior (Class of {edu.get('graduation', '2027').split()[-1]}); GPA {edu.get('gpa')}. Never call him a junior.
5. Tone: direct, specific, plain English — like the STYLE EXAMPLES. No clichés ("I am excited/thrilled",
   "perfect fit", "passionate", "leverage", "synergy", "fast-paced"). No em-dash overuse.
6. Cover letter: 250-350 words, 4-5 short paragraphs. Start with the salutation ("Dear Hiring Team," unless the
   posting names a person) and end with "Sincerely,\\n{name}". No address block, no date, no subject line.
7. TIME: today is {date.today():%B %d, %Y}. Describe each experience with its real dates from PROFILE FACTS
   (e.g. "in summer 2025 at NetBulk"). Never say "this past summer"/"recently" unless the dates support it.
   Never say he worked or lived somewhere unless an experience entry shows it.
8. Answers: 80-150 words each unless the question implies shorter. If a question cannot be answered truthfully from
   PROFILE FACTS, answer with exactly: [NEEDS YOUR INPUT: <what is missing>]
9. Output ONLY a JSON object, no commentary, in this exact shape:
   {{"cover_letter": "...", "answers": [{{"question": "...", "answer": "..."}}]}}

QUESTIONS TO ANSWER
{qlist}

PROFILE FACTS (the only allowed source of facts about {name})
{_facts(profile)}

{("REFERRAL (a fact you may mention once, naturally, near the start): " + job_extra.get("referral_name") + " at " + job_extra.get("referral_company", job.company) + " referred him to this role." + chr(10)) if job_extra.get("referral_name") else ""}JOB POSTING
Company: {job.company}
Role: {job.title}
Location: {job.location}
{job.description[:9000]}

STYLE EXAMPLES (tone only — do NOT copy facts from these that aren't in PROFILE FACTS)
{_style_examples()}
"""


def call_claude(prompt: str, settings: dict, timeout: int = 300) -> dict:
    cmd = paths.claude_command(settings)
    if not cmd:
        raise DraftError("Claude Code ('claude') wasn't found. Set claude_command in my_data/settings.yaml.")
    args = [cmd, "-p", "--output-format", "json", "--no-session-persistence", "--tools", ""]
    if settings.get("claude_model"):
        args += ["--model", settings["claude_model"]]
    work = paths.CACHE / "claude_workdir"
    work.mkdir(parents=True, exist_ok=True)
    try:
        res = subprocess.run(args, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=work)
    except subprocess.TimeoutExpired:
        raise DraftError("Claude Code took too long (timed out).")
    try:
        outer = json.loads(res.stdout)
    except json.JSONDecodeError:
        outer = None
    if isinstance(outer, dict) and outer.get("is_error"):
        msg = str(outer.get("result", ""))
        if re.search(r"authenticat|log ?in|oauth|api key", msg, re.I):
            raise ClaudeSignedOut("Claude Code is signed out. In Terminal run:  ~/.local/bin/claude  then type /login")
        raise DraftError(f"Claude Code error: {msg[:200]}")
    if res.returncode != 0:
        raise DraftError(f"Claude Code error: {(res.stderr or res.stdout)[:300]}")
    text = outer.get("result", "") if isinstance(outer, dict) else res.stdout
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise DraftError("Claude Code didn't return the expected format.")
    try:
        data = json.loads(m.group(0), strict=False)   # tolerate raw line breaks inside strings
    except json.JSONDecodeError as e:
        raise DraftError(f"Couldn't read Claude's reply: {e}")
    if not data.get("cover_letter"):
        raise DraftError("Reply had no cover letter.")
    return data


# ------------------------------------------------------------------ fact check
def _norm_num(s: str) -> str:
    return s.replace(",", "").replace("$", "").rstrip("+%").rstrip(".")


def fact_check(draft: dict, job: Job, profile: dict, extra_sources: str = "") -> tuple[list[str], list[str]]:
    """Returns (problems that block 'Prepared', warnings to glance at)."""
    profile_text = yaml.safe_dump(profile, allow_unicode=True)
    source = f"{profile_text}\n{job.company}\n{job.title}\n{job.location}\n{job.description}\n{extra_sources}"
    source_nums = {_norm_num(n) for n in re.findall(r"\$?\d[\d,]*(?:\.\d+)?", source)}
    texts = [("cover letter", draft.get("cover_letter", ""))] + [
        (f"answer to '{a.get('question', '')[:50]}'", a.get("answer", "")) for a in draft.get("answers", [])]
    problems, warnings = [], []
    do_not = [s.lower() for s in profile.get("skills", {}).get("do_not_claim", [])]
    pl = profile_text.lower()
    for where, t in texts:
        tl = t.lower()
        for n in re.findall(r"\$?\d[\d,]*(?:\.\d+)?\+?%?", t):
            core = _norm_num(n)
            if core and core not in source_nums:
                problems.append(f"Number '{n}' in {where} isn't in your profile or the posting.")
        for skill in WATCHED_SKILLS:
            if re.search(r"(?<![A-Za-z])" + re.escape(skill.lower()) + r"(?![A-Za-z])", tl):
                if skill.lower() in do_not:
                    problems.append(f"{where} mentions {skill}, which you said you don't know.")
                elif skill.lower() not in pl and skill.lower() not in job.description.lower():
                    problems.append(f"{where} mentions {skill}, which isn't in your profile.")
        if re.search(r"\bjunior\b", tl.replace(job.title.lower(), " ")):   # "Junior Analyst" in the job title is fine
            problems.append(f"{where} calls you a junior (you're a senior).")
        if "[needs your input" in tl:
            problems.append(f"{where} needs your input: " + re.findall(r"\[needs your input:?([^\]]*)\]", tl)[0].strip())
        # Proper-noun phrases not found anywhere in the sources → just a warning to eyeball.
        src_low = source.lower()
        for phrase in set(re.findall(r"\b([A-Z][a-zA-Z&]+(?:\s+[A-Z][a-zA-Z&]+)+)\b", t)):
            phrase = re.sub(r"^(At|In|My|The|This|That|While|When|As|At|On|With|During|Over|I)\s+", "", phrase)
            if " " in phrase and phrase.lower() not in src_low and not re.match(r"(Dear|Hiring|Thank|Sincerely)", phrase):
                warnings.append(f"Check name/phrase '{phrase}' in {where}.")
    return list(dict.fromkeys(problems)), list(dict.fromkeys(warnings))[:15]


# ------------------------------------------------------------------ files
def display_company(job: Job) -> str:
    """'Marsh McLennan (Oliver Wyman / Mercer)' + title 'Oliver Wyman - ...' → 'Oliver Wyman'."""
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", job.company)
    if not m:
        return job.company
    parent, brands = m.group(1), [b.strip() for b in re.split(r"/|,", m.group(2)) if b.strip()]
    for b in brands:
        if b.lower() in job.title.lower():
            return b
    return parent


def _header_lines(profile: dict, job: Job) -> list[str]:
    p = profile["personal"]
    return [p["full_name"], f"{p['phone']} | {p['email']} | {p['linkedin'].replace('https://', '')}",
            date.today().strftime("%B %d, %Y").replace(" 0", " "), display_company(job)]


def write_pdf(path: Path, profile: dict, job: Job, letter_text: str):
    doc = SimpleDocTemplate(str(path), pagesize=letter, leftMargin=inch, rightMargin=inch,
                            topMargin=0.9 * inch, bottomMargin=0.9 * inch,
                            title=f"Cover Letter - {job.company}", author=profile["personal"]["full_name"])
    name = ParagraphStyle("name", fontName="Helvetica-Bold", fontSize=15, leading=18)
    small = ParagraphStyle("small", fontName="Helvetica", fontSize=9.5, leading=12, textColor="#333333")
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=10.5, leading=14.5, spaceAfter=9)
    h = _header_lines(profile, job)
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    flow = [Paragraph(esc(h[0]), name), Paragraph(esc(h[1]), small), Spacer(1, 16),
            Paragraph(esc(h[2]), body), Paragraph(esc(h[3]), body), Spacer(1, 4)]
    for para in re.split(r"\n\s*\n", letter_text.strip()):
        flow.append(Paragraph(esc(para.strip()).replace("\n", "<br/>"), body))
    doc.build(flow)


def write_docx(path: Path, profile: dict, job: Job, letter_text: str):
    d = Document()
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(11)
    h = _header_lines(profile, job)
    r = d.add_paragraph().add_run(h[0])
    r.bold, r.font.size = True, Pt(15)
    d.add_paragraph(h[1])
    d.add_paragraph(h[2])
    d.add_paragraph(h[3])
    for para in re.split(r"\n\s*\n", letter_text.strip()):
        d.add_paragraph(para.strip())
    d.save(path)


def standard_answers_text(profile: dict, job: Job) -> str:
    sa = profile.get("standard_answers", {})
    auth = profile.get("work_authorization", {}).get(job.country, {})
    yn = lambda b: "Yes" if b else "No"
    lines = [
        f"Authorized to work in {job.country if job.country != 'Dubai' else 'the UAE'}? {yn(auth.get('authorized_now'))}"
        f"  ({auth.get('status', '')})",
        f"Require visa sponsorship now? {yn(auth.get('requires_sponsorship_now'))}",
        f"Require visa sponsorship now OR in the future? "
        f"{yn(auth.get('requires_sponsorship_now') or auth.get('requires_sponsorship_future'))}",
        f"Earliest start date: {sa.get('earliest_start_date', '')}",
        f"Notice period: {sa.get('notice_period', '')}",
        f"Graduation date: {sa.get('graduation_date', '')}",
        f"Willing to relocate: {sa.get('willing_to_relocate', '')}",
        f"Willing to travel: {sa.get('willing_to_travel', '')}",
        f"Salary expectation: {sa.get('salary_expectation', '')}",
        f"How did you hear about us: {sa.get('how_did_you_hear', '')}",
        f"GPA: {profile['education'][0].get('gpa')} / {profile['education'][0].get('gpa_scale')}",
        "Demographic / EEO questions: answer these yourself.",
    ]
    return "\n".join(lines)


def draft_application(job: Job, profile: dict, settings: dict, extra: dict | None = None) -> tuple[bool, str, Path]:
    """Draft everything for one job. Returns (ok_to_mark_prepared, short note, folder)."""
    questions = [q.format(company=job.company) for q in DEFAULT_QUESTIONS]
    if job.source == "Greenhouse" and not job.questions:
        from .sources.greenhouse import custom_questions
        job.questions = custom_questions(job)
    # Standard form questions (salary, notice period, visa, start date…) are answered from profile.yaml
    # by the form filler — never sent to the writer.
    standard = re.compile(r"salary|ctc|compensation|notice period|start date|available to start|sponsor|visa|"
                          r"authori[sz]ed to work|right to work|relocat|how did you hear|gpa|phone|email|address|"
                          r"linkedin|website|previously (worked|employed)|gender|race|ethnic|veteran|disabilit", re.I)
    for q in job.questions:
        if q["label"] not in questions and not standard.search(q["label"]):
            questions.append(q["label"])

    prompt = build_prompt(job, profile, questions, extra or {})
    try:
        data = call_claude(prompt, settings)
    except ClaudeSignedOut:
        raise
    except DraftError:
        data = call_claude(prompt, settings)          # one automatic retry (odd replies are usually one-offs)
    problems, warnings = fact_check(data, job, profile, extra_sources=" ".join(str(v) for v in (extra or {}).values()))

    folder = folder_for(job)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{slug(profile['personal']['full_name'])}_Cover_Letter_{slug(job.company, 30)}"
    letter_text = data["cover_letter"].strip()
    write_pdf(folder / f"{stem}.pdf", profile, job, letter_text)
    write_docx(folder / f"{stem}.docx", profile, job, letter_text)

    ans = [f"{job.title} — {job.company}", f"Link: {job.url}", "",
           "=== STANDARD ANSWERS (from profile.yaml) ===", standard_answers_text(profile, job), "",
           "=== DRAFTED SHORT ANSWERS ==="]
    for a in data.get("answers", []):
        ans += ["", f"Q: {a.get('question', '')}", a.get("answer", "").strip()]
    (folder / "answers.txt").write_text("\n".join(ans) + "\n", encoding="utf-8")
    (folder / "job_posting.txt").write_text(
        f"{job.title}\n{job.company} — {job.location}\n{job.url}\n\n{job.description}", encoding="utf-8")
    fc = ["FACT CHECK", "==========", f"Checked against my_data/profile.yaml and the job posting on {date.today():%m/%d/%y}.", ""]
    fc += ["PROBLEMS (must fix before this is 'Prepared'):"] + [f"  ✗ {p}" for p in problems] if problems else ["✓ No invented numbers, skills, or wrong facts found."]
    if warnings:
        fc += ["", "Worth a glance (names/phrases not found word-for-word in your sources):"] + [f"  • {w}" for w in warnings]
    (folder / "fact_check.txt").write_text("\n".join(fc) + "\n", encoding="utf-8")

    job.folder = str(folder.relative_to(paths.ROOT))
    meta = job.to_dict()
    meta.update({k: v for k, v in (extra or {}).items() if v})
    meta["cover_letter_file"] = f"{stem}.pdf"
    meta["answers"] = data.get("answers", [])
    meta["fact_check_problems"] = problems
    (folder / "job.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")

    if problems:
        return False, f"Draft needs review ({len(problems)} issue(s)) — see {job.folder}/fact_check.txt", folder
    return True, f"Draft ready: {job.folder}", folder
