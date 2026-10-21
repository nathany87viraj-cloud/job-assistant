"""Practice copies of Workday pages (tests/fixtures) — checks the filler against known tricky cases.
Needs Google Chrome; skipped automatically if it isn't available."""
from pathlib import Path

import pytest

from assistant import paths

FIX = Path(__file__).parent / "fixtures"
pw = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def page():
    with pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=True)
        except Exception:
            pytest.skip("Google Chrome not available")
        pg = browser.new_page()
        yield pg
        browser.close()


def test_my_experience(page):
    from assistant.workday_experience import fill_experience
    page.goto((FIX / "workday_my_experience.html").as_uri())
    notes = fill_experience(page, paths.load_profile())
    rows = page.evaluate("""() => [...document.querySelectorAll('.panel')].map(p => [
        p.querySelector('[data-automation-id=jobTitle]').value,
        p.querySelector('[data-automation-id=formField-startDate] [data-automation-id=dateSectionYear-input]').value,
        p.querySelector('[data-automation-id=formField-startDate] [data-automation-id=dateSectionMonth-input]').value])""")
    assert rows[0] == ["Evaluator", "2025", "08"]            # matched by date, not swapped
    assert rows[1] == ["Head Supervisor", "2025", "01"]
    assert rows[2][0] == "Business Analyst Intern"           # caps fixed
    titles = [r[0] for r in rows]
    for job in paths.load_profile()["experience"]:
        assert job["title"] in titles                        # nothing missing
    fos = page.evaluate("""() => [...document.querySelectorAll('[data-automation-id^=formField-field] [data-automation-id=selectedItem]')]
        .map(p => p.firstChild.textContent.trim())""")
    assert fos == ["Finance"], fos                                           # wrong "e-Business" removed
    edu = page.evaluate("""() => { const e = document.querySelector('[data-automation-id=education-1]');
        return [e.querySelector('[data-automation-id=school]').value,
                ...[...e.querySelectorAll('[data-automation-id=dateSectionYear-input]')].map(i => i.value)]; }""")
    assert edu == ["Indiana University Bloomington", "2023", "2027"]       # even with Workday's overlay
    current = page.evaluate("""() => Object.fromEntries([...document.querySelectorAll('.panel')].map(p => [
        p.querySelector('[data-automation-id=jobTitle]').value,
        p.querySelector('[data-automation-id=currentlyWorkHere]').checked]))""")
    for job in paths.load_profile()["experience"]:
        assert current[job["title"]] == ("present" in job["dates"].lower()), (job["title"], current)
    proctor = [r for r in rows if r[0] == "Accounting Proctor"]
    assert proctor == [["Accounting Proctor", "2025", "02"]]                 # wrong date corrected, no duplicate
    assert not any(n.startswith("?") for n in notes), notes
    skills = page.evaluate("""() => [...document.querySelectorAll('[data-automation-id=formField-skills] [data-automation-id=selectedItem]')]
        .map(p => p.textContent.trim())""")
    assert skills == ["Microsoft Excel", "Pivot Tables", "Power Query", "Microsoft Power BI", "Microsoft Access",
                      "R (Programming Language)", "Financial Statement Analysis", "Data Analysis"], skills
    assert "Python (Programming Language)" not in skills and "Excellent Communication" not in skills


def test_my_information_menus(page):
    from assistant.answers import Answerer
    from assistant.formfill import fill_page
    page.goto((FIX / "workday_my_information.html").as_uri())
    fill_page(page, Answerer(paths.load_profile(), {"country": "UK"}, "Workday"), {})
    assert page.locator('[data-automation-id=selectedItem]').all_inner_texts() == ["Wells Fargo Careers Website"]
    assert page.locator("button").inner_text() == "Mobile"                   # slow-opening list
    assert page.locator('input[name=candidateIsPreviousWorker][value=false]').is_checked()   # hidden radio → "No"


def test_learns_your_menu_choice(page, tmp_path, monkeypatch):
    from assistant import answers
    from assistant.answers import Answerer
    from assistant.formfill import FillReport, fill_page, learn_from_page
    monkeypatch.setattr(answers, "learned_path", lambda: tmp_path / "learned.yaml")
    profile = paths.load_profile()
    profile["standard_answers"]["how_did_you_hear"] = None          # pretend the tool can't answer it
    a = Answerer(profile, {"country": "UK"}, "Workday")
    monkeypatch.setattr(answers, "HEARD_ALTS", ())
    page.goto((FIX / "workday_my_information.html").as_uri())
    rep = fill_page(page, a, {})
    assert any("How Did You Hear" in l for l, _ in rep.unsure)
    # you pick it by hand in the browser…
    page.locator("[data-automation-id=searchBox]").click()
    page.get_by_role("option", name="Referral").click()
    page.get_by_role("option").first.click()
    learned = learn_from_page(page, rep)
    assert list(learned.values()) == ["Referral - Other"]
    # …and next time it fills itself
    page.goto((FIX / "workday_my_information.html").as_uri())
    fill_page(page, a, {})
    assert page.locator("[data-automation-id=selectedItem]").all_inner_texts() == ["Referral - Other"]


def test_names_phone_address_and_uploads(page, tmp_path):
    from assistant.answers import Answerer
    from assistant.formfill import fill_page
    profile = paths.load_profile()
    me = profile["personal"]
    resume, cover, transcript = tmp_path / "resume.pdf", tmp_path / "cover.pdf", tmp_path / "transcript.pdf"
    resume.write_bytes(b"%PDF-1.4 r"), cover.write_bytes(b"%PDF-1.4 c"), transcript.write_bytes(b"%PDF-1.4 t")
    page.goto((FIX / "workday_mixed_page.html").as_uri())
    rep = fill_page(page, Answerer(profile, {"country": "USA"}, "Workday"), {"resume": resume, "cover": cover, "transcript": transcript})
    val = lambda i: page.locator(f"#{i}").input_value()
    assert val("fn") == me["first_name"] and val("ln") == me["last_name"]        # capitals fixed
    assert val("ph") == me["phone_digits"]                                        # resume format → digits
    if me.get("address_line1"):
        assert val("ad") == me["address_line1"] and val("pc") == me["postal_code"]
    files = page.evaluate("() => ['res','cov','tra','oth'].map(i => document.getElementById(i).files.length ? document.getElementById(i).files[0].name : '')")
    assert files == ["", "cover.pdf", "transcript.pdf", ""], files      # resume already attached → not re-uploaded; cover in cover box; other docs left
    assert any("other relevant documents" in l for l, _ in rep.unsure)


def test_self_identify_page(page, tmp_path, monkeypatch):
    from assistant import answers
    from assistant.answers import Answerer, load_learned
    from assistant.formfill import fill_page, learn_from_page
    monkeypatch.setattr(answers, "learned_path", lambda: tmp_path / "learned.yaml")
    profile = paths.load_profile()
    vd = profile.get("voluntary_disclosures") or {}
    if not vd:
        pytest.skip("no voluntary disclosures in profile")
    page.goto((FIX / "workday_self_identify.html").as_uri())
    rep = fill_page(page, Answerer(profile, {"country": "USA"}, "Workday"), {})
    buttons = page.locator("button").all_inner_texts()
    assert buttons == ["I AM NOT A VETERAN", vd["gender"]], buttons             # odd wordings handled
    ticked = page.evaluate("() => [...document.querySelectorAll('input[type=checkbox]')].filter(c => c.checked).map(c => c.parentElement.innerText.trim())")
    assert ticked == ["Asian (United States of America)", vd["disability"]], ticked
    assert not page.locator("#terms").is_checked()                               # terms always left for you
    learn_from_page(page, rep)
    assert not any(answers.EEO_VALUE_RE.search(f"{k} {v}") for k, v in load_learned().items())   # never learned


def test_new_style_tags(page):
    """Newer Workday tag boxes (Wells Fargo): chosen items are role=option 'X, press delete to clear value.'"""
    from assistant.workday_experience import _fix_field_of_study, fill_skills
    profile = paths.load_profile()
    page.goto((FIX / "workday_new_tags.html").as_uri())
    pan = page.locator('[data-automation-id="education-1"]')
    notes = _fix_field_of_study(page, pan, profile["education"][0])
    fos = page.evaluate("""() => [...document.querySelectorAll('[data-automation-id=formField-fieldOfStudy] [role=option]')].map(x => x.innerText)""")
    assert "Finance" in fos and "Business Analytics" in fos, (fos, notes)   # BA is your real co-major — kept
    fill_skills(page, profile)
    sk = page.evaluate("""() => [...document.querySelectorAll('[data-automation-id=formField-skills] [role=option]')].map(x => x.innerText)""")
    assert sk.count("Microsoft Excel") == 1                                  # not added twice
    for want in ("Pivot Tables", "Power Query", "Microsoft Power BI", "Microsoft Access", "Financial Statement Analysis"):
        assert want in sk, sk
    assert "Excellent Communication" not in sk
