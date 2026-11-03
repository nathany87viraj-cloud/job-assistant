"""Checks for the matching rules. Run with:  .venv/bin/python -m pytest -q"""
from datetime import date

import yaml

from assistant import paths
from assistant.filters import detect_country, program_type, title_passes
from assistant.scoring import extract_deadline, find_blockers, min_years_required

AUTH = yaml.safe_load(open(paths.PROFILE))["work_authorization"]
TODAY = date(2026, 10, 13)


def test_country_detection():
    assert detect_country("New York, NY") == "USA"
    assert detect_country("Indianapolis, IN") == "USA"
    assert detect_country("Bengaluru, IN") == "India"
    assert detect_country("London, United Kingdom") == "UK"
    assert detect_country("London, ON, Canada") == ""
    assert detect_country("Abu Dhabi") == "Dubai"
    assert detect_country("Toronto", hint="CA") == ""
    assert detect_country("Remote", hint="United States of America") == "USA"
    assert detect_country("Paris; Singapore") == "Singapore"


def test_titles():
    good = ["Business Analyst", "Financial Analyst - Class of 2027", "Analyst Program 2027",
            "Finance Leadership Development Program", "Graduate Programme - Risk", "Data Analytics Associate",
            "Advisory Consultant - New Grad"]
    bad = ["Senior Business Analyst", "Summer Analyst 2027", "Analyst Intern", "Vice President, Credit",
           "Data Engineer", "Business Analyst II", "Associate Director, Strategy", "Sales Associate",
           "Software Engineer, New Grad"]
    for t in good:
        assert title_passes(t), t
    for t in bad:
        assert not title_passes(t), t
    assert not title_passes("Business Analyst", "Intern")
    assert program_type("Finance Rotational Program") == "Rotational / Leadership Program"


def test_years():
    assert min_years_required("Requirements: 3+ years of relevant professional experience.") == 3
    assert min_years_required("0-2 years of experience in finance.") == 0
    assert min_years_required("Minimum of five years' experience in banking.") == 5
    assert min_years_required("3 years of experience preferred.") is None
    assert min_years_required("Experience: 4+ years in FP&A.") == 4


def test_blockers_usa_opt():
    b = find_blockers("Applicants must be authorized to work in the US without sponsorship now or in the future.",
                      "USA", AUTH)
    assert "No visa sponsorship" in b
    assert find_blockers("Must be authorized to work in the United States.", "USA", AUTH) == []
    assert "Citizenship/clearance required" in find_blockers("Must be a U.S. citizen.", "USA", AUTH)
    # equal-opportunity boilerplate is not a blocker
    assert find_blockers("We hire without regard to race, citizenship status or national origin.", "USA", AUTH) == []


def test_blockers_india_ignores_sponsorship():
    assert find_blockers("We are unable to sponsor visas for this role.", "India", AUTH) == []


def test_blockers_uk_singapore_uae():
    assert "Needs existing right to work" in find_blockers("You must have the right to work in the UK.", "UK", AUTH)
    assert find_blockers("You must have the right to work in the UK. Visa sponsorship is available.", "UK", AUTH) == []
    assert "Citizenship/clearance required" in find_blockers("Open to Singaporeans only.", "Singapore", AUTH)
    assert "Citizenship/clearance required" in find_blockers("This role is part of our Emiratisation program.", "Dubai", AUTH)


def test_blockers_experience_and_degree():
    assert "5+ years experience required" in find_blockers("5+ years of experience in banking required.", "USA", AUTH)
    assert "Graduate degree required" in find_blockers("A Master's degree is required.", "USA", AUTH)
    assert find_blockers("Bachelor's degree required; Master's preferred.", "USA", AUTH) == []


def test_deadline():
    assert extract_deadline("Application deadline: October 31, 2026.", "USA", TODAY) == date(2026, 10, 31)
    assert extract_deadline("Applications close on 15 November 2026", "UK", TODAY) == date(2026, 11, 15)
    assert extract_deadline("Please apply by 11/01/2026", "USA", TODAY) == date(2026, 11, 1)
    assert extract_deadline("Applications close 01/11/2026", "UK", TODAY) == date(2026, 11, 1)
    assert extract_deadline("Deadline: Jan 5", "USA", TODAY) == date(2027, 1, 5)
    assert extract_deadline("We were founded in 2010.", "USA", TODAY) is None
    # a past close date stays in the past (not bumped to next year)
    assert extract_deadline("Posting Close Date: Aug 06, 2026---", "USA", TODAY) == date(2026, 8, 6)
    assert extract_deadline("Must manage deadlines well. Founded Oct 2, 2026", "USA", TODAY) is None


def test_programmer_is_not_a_program():
    assert not title_passes("Applications Development Programmer Analyst")
    assert program_type("Development Programmer") != "Rotational / Leadership Program"


def test_fact_checker_catches_inventions():
    from assistant.models import Job
    from assistant.tailoring import fact_check
    profile = yaml.safe_load(open(paths.PROFILE))
    job = Job(company="Acme", title="Business Analyst", location="New York, NY", url="u",
              description="We want Excel skills. 2 offices.", source="Greenhouse", board="acme", native_id="1")
    honest = {"cover_letter": "At NetBulk I cleaned 15,000+ trading records in Power Query. GPA " + profile["education"][0]["gpa"] + ".",
              "answers": [{"question": "Q", "answer": "I tutored 100+ students in Excel and Access."}]}
    problems, _ = fact_check(honest, job, profile)
    assert problems == [], problems
    invented = {"cover_letter": "As a junior I analyzed 40,000 records using SQL and Python, GPA 3.78.",
                "answers": [{"question": "Q", "answer": "[NEEDS YOUR INPUT: salary history]"}]}
    problems, _ = fact_check(invented, job, profile)
    text = " ".join(problems)
    for expected in ("40,000", "SQL", "Python", "junior", "3.78", "needs your input"):
        assert expected.lower() in text.lower(), (expected, problems)


def test_events_are_not_jobs():
    assert not title_passes("Exclusive Networking Event – Client Forward: Early Careers")
    assert not title_passes("Ratings Early Careers Virtual Insight Day")
    assert not title_passes("Join our Analyst Talent Community")


def test_insight_programmes_are_not_jobs():
    assert not title_passes("2027 Point72 Academy Spring Insight Programme UK")


def test_workday_myworkdaysite_accounts():
    from assistant.portals import account_key, signup_url
    u = "https://wd1.myworkdaysite.com/recruiting/wf/WellsFargoJobs/job/X/Y_R-1/apply"
    assert account_key("Workday", "Wells Fargo", u) == "Workday | wf.wd1"
    assert signup_url("Workday", u).endswith("/recruiting/wf/WellsFargoJobs/login")
    assert account_key("Workday", "Citi", "https://citi.wd5.myworkdayjobs.com/2/job/x") == "Workday | citi.wd5"


def test_answerer_basics():
    from assistant.answers import SKIP_CONSENT, SKIP_EEO, Answer, Answerer, pick_option
    profile = yaml.safe_load(open(paths.PROFILE))
    us = Answerer(profile, {"country": "USA"}, "Greenhouse")
    uk = Answerer(profile, {"country": "UK"}, "Greenhouse")
    india = Answerer(profile, {"country": "India"}, "Greenhouse")
    assert us.answer_for("Are you legally authorized to work in the United States?").value == "Yes"
    assert us.answer_for("Will you now or in the future require visa sponsorship?").value == "Yes"
    assert us.answer_for("Do you currently require sponsorship?").value == "No"
    assert uk.answer_for("Do you have the right to work in the UK?").value == "No"
    assert india.answer_for("Will you require sponsorship?").value == "No"
    assert us.answer_for("Full name ✱").value == profile["personal"]["full_name"]
    assert us.answer_for("Gender") == SKIP_EEO or us.answer_for("Gender").why == "your voluntary disclosures"
    assert us.answer_for("Name Pronunciation | How do you pronounce your name?") != SKIP_EEO
    assert us.answer_for("I agree to the privacy policy") == SKIP_CONSENT
    assert us.answer_for("GPA").value == profile["education"][0]["gpa"]
    # never picks the wrong Bloomington
    assert pick_option(["Bloomington, Texas, United States", "Bloomington, Indiana, United States"],
                       Answer("Bloomington, Indiana")) == "Bloomington, Indiana, United States"
    assert pick_option(["Bloomington, Texas, United States"], Answer("Bloomington, Indiana")) is None
    assert pick_option(["Yes", "No"], Answer("No", yes_no=True)) == "No"


def test_voluntary_disclosures():
    import copy
    from assistant.answers import SKIP_EEO, Answerer, pick_option
    profile = yaml.safe_load(open(paths.PROFILE))
    vd = profile.get("voluntary_disclosures") or {}
    a = Answerer(profile, {"country": "USA"}, "Workday")
    if vd.get("race"):
        opts = ["Hispanic or Latino", "White (Not Hispanic or Latino)", "Asian (Not Hispanic or Latino)",
                "Native Hawaiian or Other Pacific Islander (Not Hispanic or Latino)", "I do not wish to answer"]
        ans = a.answer_for("Please select the ethnicity which most accurately describes you", "dropdown", opts)
        assert vd["race"].lower() in pick_option(opts, ans).lower()
    if vd.get("hispanic_or_latino"):
        ans = a.answer_for("Are you Hispanic or Latino?", "radio", ["Yes", "No"])
        assert pick_option(["Yes", "No"], ans) == vd["hispanic_or_latino"]
    if vd.get("veteran"):
        opts = ["I identify as one or more of the classifications of protected veteran",
                "I am not a protected veteran", "I do not wish to self-identify"]
        assert pick_option(opts, a.answer_for("Veteran Status", "dropdown", opts)) == "I am not a protected veteran"
    # UK-style categories are always left for you
    uk = ["Asian or Asian British - Indian", "Asian or Asian British - Pakistani", "White British"]
    assert a.answer_for("Ethnicity", "dropdown", uk) == SKIP_EEO
    # anything you didn't provide stays yours
    p2 = copy.deepcopy(profile); p2["voluntary_disclosures"] = {}
    assert Answerer(p2, {"country": "USA"}, "Workday").answer_for("Gender") == SKIP_EEO
    if not vd.get("sexual_orientation"):
        assert a.answer_for("Sexual orientation") == SKIP_EEO


def test_experience_dates_and_matching():
    from assistant.workday_experience import _similar, parse_dates
    assert parse_dates("Aug 2025 – Present") == ((8, 2025), None, True)
    assert parse_dates("June 2025 – July 2025") == ((6, 2025), (7, 2025), False)
    assert parse_dates("Jun 2022 – Jul 2022") == ((6, 2022), (7, 2022), False)
    assert _similar("NETBULK PTE, LTD", "NetBulk PTE, LTD") > 0.9
    assert _similar("Bloomington, IN", "IU Recreational Sports") < 0.6


def test_salary_answers():
    import copy
    from assistant.answers import Answerer
    profile = yaml.safe_load(open(paths.PROFILE))
    p = copy.deepcopy(profile)
    p["standard_answers"]["salary_by_currency"] = {"USD": 75000, "GBP": None}
    us = Answerer(p, {"country": "USA"}, "Workday")
    uk = Answerer(p, {"country": "UK"}, "Workday")
    assert us.answer_for("What are your salary expectations?", "textarea").value.startswith("Around $75,000 USD")
    assert us.answer_for("Desired salary", "number").value == "75000"
    assert uk.answer_for("What are your salary expectations?", "textarea") is None      # no GBP figure → left for you
    assert uk.currency("Expected salary (£)") == "GBP"
    assert us.currency("Salary in GBP") == "GBP"                                          # question wording wins


def test_work_auth_question_wordings():
    from assistant.answers import Answerer
    profile = yaml.safe_load(open(paths.PROFILE))
    uk = Answerer(profile, {"country": "UK"}, "Workday")
    us = Answerer(profile, {"country": "USA"}, "Workday")
    india = Answerer(profile, {"country": "India"}, "Workday")
    q = ("Do you have the legal right to work in the United Kingdom on a permanent and ongoing basis, "
         "without the need for sponsorship now or in the future?")
    assert uk.answer_for(q, "dropdown").value == "No"
    assert us.answer_for("Are you authorized to work in the US without sponsorship now or in the future?").value == "No"
    assert us.answer_for("Are you legally authorized to work in the United States?").value == "Yes"
    assert us.answer_for("Will you now or in the future require sponsorship?").value == "Yes"
    assert india.answer_for("Can you work in India without visa sponsorship?").value == "Yes"
    # yes/no compliance questions never get a company name
    q2 = ("Are you aware of any ongoing negotiations, tenders, RFPs, or other procurements involving "
          "Marsh & McLennan Companies and your current employer?")
    assert uk.answer_for(q2, "dropdown") is None
    assert uk.answer_for("Who is your current or previous employer?", "text").value  # still answered


def test_gpa_school_and_monthly_salary():
    import copy
    from assistant.answers import Answerer
    profile = yaml.safe_load(open(paths.PROFILE))
    gpa = profile["education"][0]["gpa"]
    uk = Answerer(profile, {"country": "UK"}, "Workday")
    q = "What is your cumulative undergraduate (Bachelor) GPA on the scale used by your university?"
    assert uk.answer_for(q, "textarea").value.startswith(gpa)
    assert uk.answer_for("What is your cumulative graduate (Master) GPA on the scale used by your university?",
                         "textarea") is None
    assert uk.answer_for("School or University*", "text").value == "Indiana University Bloomington"
    p = copy.deepcopy(profile)
    p["standard_answers"]["salary_by_currency"] = {"AED": 219000}
    uae = Answerer(p, {"country": "Dubai"}, "Workday")
    assert uae.answer_for("Expected monthly salary (AED)", "number").value == "18200"


def test_inr_salary_formats():
    from assistant.answers import Answerer
    profile = yaml.safe_load(open(paths.PROFILE))
    inr = profile["standard_answers"]["salary_by_currency"].get("INR")
    a = Answerer(profile, {"country": "India"}, "Workday")
    if inr:
        lakhs = f"{inr / 100000:g}"
        assert a.answer_for("Expected CTC (in lakhs)", "number").value == lakhs
        assert a.answer_for("Expected CTC (LPA)", "text").value == f"{lakhs} LPA"
        assert a.answer_for("What are your salary expectations?", "textarea").value.startswith("Around ₹" + f"{inr / 100000:g}" + " lakh")
    assert a.answer_for("Current CTC", "text") is None


def test_graduation_questions():
    from assistant.answers import Answerer
    profile = yaml.safe_load(open(paths.PROFILE))
    a = Answerer(profile, {"country": "UK"}, "Workday")
    assert a.answer_for("Please select your graduation month.*", "dropdown").value == profile["education"][0]["graduation"].split()[0]
    assert a.answer_for("I am applying for a Full-time Graduate position and I have graduated or I am in my final year",
                        "dropdown").value == "Yes"
    assert a.answer_for("Are you in your penultimate year of study?*", "dropdown") is None


def test_visa_detail_text_and_sex():
    from assistant.answers import SKIP_EEO, Answerer
    profile = yaml.safe_load(open(paths.PROFILE))
    sg = Answerer(profile, {"country": "Singapore"}, "Workday")
    ans = sg.answer_for("In the text box below please provide additional details on your required sponsorship.*", "textarea")
    assert profile["work_authorization"]["citizenship"] in ans.value and ans.value not in ("Yes", "No")
    assert profile["work_authorization"]["Singapore"]["status"].lower() in ans.value.lower()
    # the yes/no dropdown version is unchanged
    assert sg.answer_for("Will you, now or in the future, require sponsorship?", "dropdown").value == "Yes"
    sex = sg.answer_for("Sex", "dropdown", ["Male", "Female", "I do not wish to answer"])
    vd = profile.get("voluntary_disclosures") or {}
    assert (sex == SKIP_EEO) if not vd.get("gender") else (sex.value == vd["gender"])


def test_technical_skills_question():
    from assistant.answers import Answerer
    profile = yaml.safe_load(open(paths.PROFILE))
    a = Answerer(profile, {"country": "USA"}, "Workday")
    ans = a.answer_for("Please list any proficient technical skills, if relevant:*", "textarea").value
    for sk in profile["skills"]["technical"]:
        assert sk in ans
    for banned in profile["skills"].get("do_not_claim", []):
        assert banned.lower() not in ans.lower()


def test_relocation_and_compact_salary():
    from assistant.answers import Answerer
    profile = yaml.safe_load(open(paths.PROFILE))
    a = Answerer(profile, {"country": "USA"}, "Workday")
    assert a.answer_for("If yes, do you require relocation assistance?", "dropdown") is None
    assert a.answer_for("Are you willing to relocate for the position?", "dropdown").value == "Yes"
    usd = profile["standard_answers"]["salary_by_currency"]["USD"]
    assert a.answer_for("What is your desired annual gross base salary?", "text").value == f"${usd:,}"


def test_notice_period():
    from assistant.answers import Answerer
    profile = yaml.safe_load(open(paths.PROFILE))
    a = Answerer(profile, {"country": "India"}, "Workday")
    assert a.answer_for("What is your Official Notice Period ?", "text").value == profile["standard_answers"]["notice_period"]


def test_learned_answers(tmp_path, monkeypatch):
    from assistant import answers
    from assistant.answers import Answerer, learn_key, save_learned
    monkeypatch.setattr(answers, "learned_path", lambda: tmp_path / "learned.yaml")
    profile = yaml.safe_load(open(paths.PROFILE))
    a = Answerer(profile, {"country": "Singapore"}, "Workday")
    q = "Which Wells Fargo recruiting event did you attend?*"
    assert a.answer_for(q, "dropdown") is None
    save_learned({learn_key(q): "None of the above"})
    assert a.answer_for(q, "dropdown").value == "None of the above"     # reused next time
    assert a.answer_for(q, "text") is None                              # never for free text
    # a rule from your profile always wins over a learned answer
    save_learned({learn_key("Will you require sponsorship?"): "No"})
    assert a.answer_for("Will you require sponsorship?", "dropdown").value == "Yes"


def test_cleanup_rules():
    for t in ["Global Operations Accelerated Military Development Program",
              "Point72 Academy 2026 Investment Analyst Program for Experienced Professionals - UK",
              "Trainee - Recruitment Coordinator", "Talent Acquisition Analyst", "Veterans Fellowship Analyst"]:
        assert not title_passes(t), t
    for t in ["2027 Finance Leadership Development Program (FLDP)", "Analyst, Real Estate and Data Centers",
              "Business Development Analyst - US Wealth"]:
        assert title_passes(t), t


def test_test_scores():
    from assistant.answers import Answerer
    profile = yaml.safe_load(open(paths.PROFILE))
    scores = profile["education"][0].get("test_scores") or {}
    a = Answerer(profile, {"country": "USA"}, "Greenhouse")
    if scores.get("SAT"):
        assert scores["SAT"] in a.answer_for("Please provide SAT/ACT Scores", "text").value
        assert a.answer_for("SAT score", "number").value == scores["SAT"]
    assert a.answer_for("GMAT score", "number") is None          # not in profile → left for you


def test_resume_sync(tmp_path, monkeypatch):
    src, store = tmp_path / "cv.pdf", tmp_path / "data"
    src.write_bytes(b"%PDF new")
    (store / "resumes").mkdir(parents=True)
    (store / "resumes" / "r.pdf").write_bytes(b"%PDF old")
    monkeypatch.setattr(paths, "MY_DATA", store)
    prof = {"resumes": [{"name": "Kelley", "file": "resumes/r.pdf", "source": str(src)}]}
    assert paths.sync_resumes(prof)                                   # changed → copied
    assert (store / "resumes" / "r.pdf").read_bytes() == b"%PDF new"
    assert list((store / "resumes").glob("r_old_*.pdf"))              # old version kept
    assert paths.sync_resumes(prof) == []                              # unchanged → nothing to do


def test_no_yes_no_crossover():
    from assistant.answers import Answer, pick_option
    opts = ["Yes, I have a disability, or have had one in the past", "No, I don't have a disability",
            "I do not want to answer"]
    got = pick_option(opts, Answer("No, I do not have a disability and have not had one in the past"))
    assert got != opts[0]


def test_referral_answers():
    from assistant.answers import Answerer
    profile = yaml.safe_load(open(paths.PROFILE))
    job = {"country": "USA", "referral_name": "Jane Roe", "preferred_location": "New York"}
    a = Answerer(profile, job, "Workday")
    assert a.answer_for("How Did You Hear About Us?*", "dropdown").value == "Employee Referral"
    assert a.answer_for("Were you referred by a current employee?", "dropdown").value == "Yes"
    assert a.answer_for("Name of the employee who referred you", "text").value == "Jane Roe"
    assert a.answer_for("Preferred office location", "dropdown").value == "New York"
    assert a.answer_for("Have you been referred by an employee of a government agency?", "dropdown") is None
    plain = Answerer(profile, {"country": "USA"}, "Workday")                 # no referral → normal answer
    assert plain.answer_for("How Did You Hear About Us?*", "dropdown").value != "Employee Referral"


def test_program_key_groups_cities():
    from assistant.filters import program_key
    a = program_key("Bank of America", "Merrill Advisor Development Program - Financial Advisor: Tampa Market")
    b = program_key("Bank of America", "Merrill Advisor Development Program- Financial Advisor: Greater Springfield")
    assert a == b
    assert program_key("Wells Fargo", "Corporate Banking Analyst - Fund Finance") != \
           program_key("Wells Fargo", "Corporate Banking Analyst - Healthcare")
    assert program_key("Barclays", "2027 Operations Analyst Graduate Programme Glasgow") != ""


def test_inbox_classifier():
    from datetime import date
    from assistant.inbox_cmd import classify, company_aliases, due_date
    assert classify("Thank you for your application to Citi. Unfortunately we will not be moving forward") == "Rejected"
    assert classify("Next step: complete your HireVue video interview") == "Assessment"
    assert classify("We'd like to invite you to interview for the Analyst role") == "Interview"
    assert classify("Thank you for applying to Gartner! We have received your application.") == "Received"
    assert classify("Weekly newsletter: markets update") is None
    assert "oliver wyman" in company_aliases("Marsh McLennan (Oliver Wyman / Mercer)")
    assert "nera" in company_aliases("Marsh McLennan (NERA)")
    assert due_date("Please complete the assessment within 5 days", date(2026, 10, 20)) == date(2026, 10, 25)
    assert due_date("Complete it by October 27", date(2026, 10, 20)) == date(2026, 10, 27)


def test_email_actions_kept_until_due(tmp_path, monkeypatch):
    import json
    from datetime import date
    from assistant import daily_cmd
    monkeypatch.setattr(paths, "CACHE", tmp_path)
    monkeypatch.setattr(daily_cmd, "ACTIONS", tmp_path / "email_actions.json")
    (tmp_path / "inbox_findings.json").write_text(json.dumps([
        {"n": 1, "date": "2026-10-20", "kind": "Assessment", "company": "Citi", "subject": "Complete your HireVue", "due": "2026-10-24"},
        {"n": 2, "date": "2026-10-20", "kind": "Rejected", "company": "Shell", "subject": "Update", "due": None},
        {"n": 3, "date": "2026-10-19", "kind": "Interview", "company": "Marsh McLennan (NERA)", "subject": "Interview", "due": None}]))
    acts = daily_cmd.remember_email_actions(date(2026, 10, 21))
    assert [(a["what"].split(":")[0], a["company"], a["due"]) for a in acts] == [
        ("Online screening / assessment", "Citi", "2026-10-24"), ("Interview invite", "NERA", None)]
    (tmp_path / "inbox_findings.json").write_text("[]")                     # next day: no new emails…
    assert len(daily_cmd.remember_email_actions(date(2026, 10, 23))) == 2   # …still remembered
    later = daily_cmd.remember_email_actions(date(2026, 10, 27))
    assert len(later) == 2 and later[0]["overdue"]                          # never dropped — shown as OVERDUE
    assert daily_cmd.mark_done([1], date(2026, 10, 27))[0]["what"].startswith("Online screening / assessment")
    assert [a["company"] for a in daily_cmd.remember_email_actions(date(2026, 10, 27))] == ["NERA"]


def test_done_clears_matching_action_note():
    from datetime import date
    from types import SimpleNamespace
    from assistant import daily_cmd
    cells = {}
    rows = [{"Company": "Marsh McLennan (Oliver Wyman / Mercer)", "_tab": "USA", "_row": 5,
             "Notes": "ACTION: finish application survey (ASAP) | Draft ready"},
            {"Company": "Citi", "_tab": "UK", "_row": 7, "Notes": "ACTION: online assessment due 10/30 | x"}]
    fake = SimpleNamespace(job_rows=lambda: rows, cols={"USA": {"Notes": 20}, "UK": {"Notes": 20}},
                           wb={t: SimpleNamespace(cell=lambda r, c, v, t=t: cells.__setitem__((t, r), v)) for t in ("USA", "UK")})
    items = [{"company": "Oliver Wyman", "what": "Action needed: application", "subject": "complete the survey"},
             {"company": "Citi", "what": "Action needed: finish Plum", "subject": "Plum"}]
    daily_cmd.clear_action_notes(fake, items, date(2026, 10, 22))
    assert cells == {("USA", 5): "Done 10/22: finish application survey | Draft ready"}   # Citi's other ACTION kept


def test_not_an_offer_footer():
    from assistant.inbox_cmd import classify
    footer = "\n\nNote: This email is not an offer of employment.\n\nAll qualified applicants will receive consideration."
    assert classify("Thank you for your interest in Wells Fargo. We have received your application." + footer) == "Received"
    assert classify("Unfortunately, we are not sponsoring work visas for this position at this time." + footer) == "Rejected"
    assert classify("We are pleased to extend you an offer of employment as an Analyst.") == "Offer"


def test_feedback_volume_line_is_not_rejection():
    from assistant.inbox_cmd import classify
    ss = ("We will be in touch with regards to next steps. Unfortunately, due to the high volume of applications we "
          "receive we are unable to provide feedback to everyone who applies, and we appreciate your patience. "
          "Thank you for applying to State Street.")
    assert classify(ss) == "Received"


def test_inbox_real_wordings():
    from assistant.inbox_cmd import classify
    citi_ack = ("Thank you for taking the time to apply for the role of Global Wealth. Once we review your application, "
                "we'll reach out. Top candidates will be required to provide a photo during the interview process.")
    assert classify(citi_ack) != "Interview"
    assert classify("You're almost done! Citigroup is hoping you'll finish the Plum portion of your application.") == "Action needed"
    assert classify("To complete the final step of your application, we invite you to submit the following survey") == "Action needed"
    assert classify("We'd like to invite you to a first-round interview next week") == "Interview"


def test_due_dates_from_email_received():
    from datetime import date
    from assistant.inbox_cmd import due_date
    got = date(2026, 10, 20)   # a Tuesday
    assert due_date("Please complete it within 5 days.", got) == date(2026, 10, 25)
    assert due_date("You have 7 days from receiving this email to finish.", got) == date(2026, 10, 27)
    assert due_date("Complete within 48 hours", got) == date(2026, 10, 22)
    assert due_date("The link expires in one week", got) == date(2026, 10, 27)
    assert due_date("within five (5) business days", got) == date(2026, 10, 27)
    assert due_date("in the next 3 days", got) == date(2026, 10, 23)
    assert due_date("Please submit by October 30", got) == date(2026, 10, 30)
    assert due_date("Please complete your profile as soon as possible.", got) is None


def test_short_action_labels():
    from assistant.daily_cmd import short_action
    assert short_action({"subject": "You're almost done! Citigroup is hoping you'll finish the Plum portion", "what": ""}) == "finish Plum profile"
    assert short_action({"subject": "Oliver Wyman - Data and Analytics Application", "what": "",
                         "detail": "To complete the final step of your application, submit the following survey"}) == "finish application survey"
    assert short_action({"subject": "Next step: HireVue", "what": ""}) == "HireVue video interview"


def test_visa_text_box_never_bare_yes():
    from assistant.answers import Answerer
    profile = yaml.safe_load(open(paths.PROFILE))
    us = Answerer(profile, {"country": "USA"}, "Workday")
    q = "Will you now or in the future require sponsorship for employment visa to work in the country you are applying to?"
    assert us.answer_for(q, "dropdown").value == "Yes"                      # the dropdown: Yes
    box = us.answer_for(q, "textarea").value                                 # the typing box: a sentence
    assert box not in ("Yes", "No") and "F-1" in box and "OPT" in box
    assert "F-1" in us.answer_for("Please describe your visa status", "textarea").value


def test_identity_questions_left_for_you():
    from assistant.answers import SKIP_EEO, Answer, Answerer, pick_option
    profile = yaml.safe_load(open(paths.PROFILE))
    a = Answerer(profile, {"country": "USA"}, "Workday")
    import copy
    bare = copy.deepcopy(profile)
    for k in ("sexual_orientation", "gender_identity"):
        (bare.get("voluntary_disclosures") or {}).pop(k, None)
    b = Answerer(bare, {"country": "USA"}, "Workday")
    for q in ("My Gender Identity Is", "Sexual Orientation", "How do you identify?",
              "Which of the following best describes your sexual orientation?"):
        assert b.answer_for(q, "dropdown") == SKIP_EEO, q                  # not given → left for you
    assert a.answer_for("The Pronoun I Prefer Is", "dropdown") == SKIP_EEO  # pronouns: always yours
    opts = ["Cisgender", "Transgender Male", "Transgender Female", "Non-binary", "I prefer not to answer"]
    assert pick_option(opts, Answer("Male", alts=("Man",))) is None                 # never "Transgender Male"
    assert pick_option(["Male", "Transgender Male", "Female"], Answer("Male")) == "Male"
    assert pick_option(["Man", "Woman", "Trans man"], Answer("Male", alts=("Man",))) == "Man"


def test_identity_answers_when_given():
    from assistant.answers import Answerer, pick_option
    profile = yaml.safe_load(open(paths.PROFILE))
    vd = profile.get("voluntary_disclosures") or {}
    if not vd.get("gender_identity"):
        return
    a = Answerer(profile, {"country": "USA"}, "Workday")
    gi = ["Cisgender", "Transgender Male", "Transgender Female", "Non-binary", "I prefer not to answer"]
    assert pick_option(gi, a.answer_for("My Gender Identity Is", "dropdown")) == "Cisgender"
    assert pick_option(["Man", "Woman", "Trans man", "Non-binary"], a.answer_for("Gender identity", "dropdown")) == "Man"
    so = ["Heterosexual or straight", "Gay or lesbian", "Bisexual", "Prefer not to say"]
    assert pick_option(so, a.answer_for("Sexual Orientation", "dropdown")) == "Heterosexual or straight"
    assert a.answer_for("Is your gender identity the same as the sex you were assigned at birth?", "dropdown").value == "Yes"


def test_feedback_surveys_are_not_actions():
    from assistant.inbox_cmd import classify
    assert classify("Survey Distribution TA Candidate. How was your recent experience regarding Requisition R-094409? "
                    "On a scale of 0-10, how likely are you to recommend J&J") == "Received"
    assert classify("To complete the final step of your application, we invite you to submit the following survey") == "Action needed"


def test_apply_page_turns_prompts_into_buttons():
    from assistant.web_ui import choices_for
    t, ch = choices_for("   Mark 'Workday | x' as created on the Accounts tab? [Y/n]: ")
    assert t.endswith("Accounts tab?") and [v for _, v in ch] == ["y", "n"]
    t, ch = choices_for("   Did you click Submit AND see the company's confirmation message?\n   Type  submitted ...: ")
    assert ch[0][1] == "submitted"            # the 'yes' button sends the word apply expects
    import re
    assert re.fullmatch(r"\s*(submit(ted)?|yes|y)\s*\.?\s*", ch[0][1], re.I)
    t, ch = choices_for("\n👉 Press Enter to close the Chrome window (finish anything you're doing in it first): ")
    assert ch == [("Close Chrome", "")]
