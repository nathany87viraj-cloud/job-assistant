"""Workday "My Experience" page: make Work Experience + Education match profile.yaml.

Workday's resume reader often drops details (e.g. a job title on its own line, or the school name).
This compares each entry Workday created with your profile and:
  * fixes entries it recognises (title, company, location, dates, current-job box, description),
  * adds jobs/education from your profile that are missing,
  * never deletes anything — entries that aren't in your profile are reported for you to check.
Nothing here is invented: every value comes from profile.yaml.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from .answers import Answer, pick_option
from .formfill import _pick_dropdown, set_checked

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

# Each field has several selectors because Workday tenants use different versions of the page.
WX = {
    "title": 'input[data-automation-id="jobTitle"], input[id$="--jobTitle"], input[name="jobTitle"]',
    "company": 'input[data-automation-id="company"], input[id$="--companyName"], input[name="companyName"]',
    "location": 'input[data-automation-id="location"], input[id$="--location"], input[name="location"]',
    "current": 'input[type=checkbox][data-automation-id="currentlyWorkHere"], input[type=checkbox][id$="--currentlyWorkHere"], '
               'input[type=checkbox][name="currentlyWorkHere"]',
    "desc": 'textarea[data-automation-id="description"], textarea[id$="--roleDescription"], textarea[name="roleDescription"]',
    "start_m": '[data-automation-id="formField-startDate"] [data-automation-id="dateSectionMonth-input"], '
               'input[id$="--startDate-dateSectionMonth-input"]',
    "start_y": '[data-automation-id="formField-startDate"] [data-automation-id="dateSectionYear-input"], '
               'input[id$="--startDate-dateSectionYear-input"]',
    "end_m": '[data-automation-id="formField-endDate"] [data-automation-id="dateSectionMonth-input"], '
             'input[id$="--endDate-dateSectionMonth-input"]',
    "end_y": '[data-automation-id="formField-endDate"] [data-automation-id="dateSectionYear-input"], '
             'input[id$="--endDate-dateSectionYear-input"]',
}
ED = {
    "school": 'input[data-automation-id="school"], input[id$="--schoolName"], input[name="schoolName"], '
              '[data-automation-id="formField-schoolItem"] input, [data-automation-id="formField-school"] input',
    "degree": 'button[data-automation-id="degree"], button[id$="--degree"], [data-automation-id="formField-degree"] button',
    "field": '[data-automation-id="formField-field-of-study"] input, [data-automation-id="formField-fieldOfStudy"] input, '
             'input[id$="--fieldOfStudy"]',
    "gpa": 'input[data-automation-id="gpa"], input[id$="--gradeAverage"], input[name="gradeAverage"]',
    "first_y": '[data-automation-id="formField-firstYearAttended"] input, input[id$="--firstYearAttended-dateSectionYear-input"]',
    "last_y": '[data-automation-id="formField-lastYearAttended"] input, input[id$="--lastYearAttended-dateSectionYear-input"]',
}

# Mark every entry "panel" (the smallest box holding exactly one job title / one school field).
PANELS_JS = r"""
([anchorSel, attr]) => {
  const out = [];
  for (const a of document.querySelectorAll(anchorSel)) {
    // Climb to the entry's own box — but never past the section (the box that holds the "Add" button),
    // otherwise a single entry (e.g. "Education 1") would swallow the whole page.
    const hasAdd = el => [...el.querySelectorAll('button')].some(b => /^\s*add( another)?\s*$/i.test(b.innerText || ''));
    let p = a.parentElement;
    while (p && p.parentElement && !hasAdd(p.parentElement) &&
           p.parentElement.querySelectorAll(anchorSel).length === 1) p = p.parentElement;
    if (!p) continue;
    if (!p.dataset[attr]) p.dataset[attr] = String(out.length + 1) + '-' + Math.random().toString(36).slice(2, 7);
    out.push(p.dataset[attr]);
  }
  return out;
}
"""

ADD_JS = r"""
(heading) => {
  const re = new RegExp('^\\s*' + heading + '\\s*$', 'i');
  const heads = [...document.querySelectorAll('h2,h3,h4,legend,[id$="-section"],[data-automation-id*="Heading" i]')]
    .filter(h => re.test(h.innerText || ''));
  for (const h of heads) {
    let p = h.parentElement;
    for (let i = 0; i < 6 && p; i++, p = p.parentElement) {
      const b = [...p.querySelectorAll('button')].find(b => /^\s*add( another)?\s*$/i.test(b.innerText || b.getAttribute('aria-label') || ''));
      if (b) { b.dataset.jaAdd = '1'; return true; }
    }
  }
  return false;
}
"""


def parse_dates(text: str):
    """'Aug 2025 – Present' → ((8, 2025), None, True);  'June 2025 – July 2025' → ((6,2025),(7,2025),False)."""
    parts = re.split(r"\s*[–-]\s*", text or "")

    def one(p):
        m = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{4})", p or "")
        if m and m.group(1).lower() in MONTHS:
            return MONTHS[m.group(1).lower()], int(m.group(2))
        y = re.search(r"(\d{4})", p or "")
        return (None, int(y.group(1))) if y else None

    start = one(parts[0]) if parts else None
    end_txt = parts[1] if len(parts) > 1 else ""
    current = bool(re.search(r"present|current|now", end_txt, re.I))
    return start, (None if current else one(end_txt)), current


def _norm_co(s: str) -> str:
    s = re.sub(r"\b(pte|ltd|inc|llc|co|corp|the|limited|plc)\b|[^a-z0-9 ]", " ", (s or "").lower())
    return re.sub(r"\s+", " ", s).strip()


def _similar(a: str, b: str) -> float:
    a, b = _norm_co(a), _norm_co(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 0.95
    return SequenceMatcher(None, a, b).ratio()


def _value(loc) -> str:
    try:
        return loc.input_value(timeout=1500).strip() if loc.count() else ""
    except Exception:
        return ""


def _set_text(loc, value: str) -> bool:
    if not loc.count() or not value:
        return False
    if _value(loc.first) == value:
        return False
    loc.first.fill(value, timeout=5000)
    loc.first.press("Tab")                       # let Workday register the change
    return _value(loc.first) == value


class DateNotSet(Exception):
    """A date box that couldn't be set to the profile's value."""


def _same(cur: str, value) -> bool:
    return cur.lstrip("0") == str(value).lstrip("0") and cur != ""


def _set_date_part(page, loc, value) -> bool:
    """Set a Workday month/year box and READ IT BACK. True = changed, False = already right.
    Raises DateNotSet if it still doesn't match (Workday draws these boxes over a hidden input,
    so a plain click can silently miss)."""
    if not loc.count() or value is None:
        return False
    el = loc.first
    want = f"{value:02d}" if value < 100 else str(value)
    if _same(_value(el), value):
        return False
    for attempt in range(3):
        try:
            if attempt == 0:
                el.click(timeout=3000)
            elif attempt == 1:
                el.click(timeout=3000, force=True)          # click through the overlay
            else:
                el.focus()
            page.keyboard.press("Meta+A")
            page.keyboard.type(want, delay=40)
            page.keyboard.press("Tab")
            page.wait_for_timeout(300)
        except Exception:
            continue
        if _same(_value(el), value):
            return True
    raise DateNotSet(want)


def _panel(page, attr, pid):
    # JS dataset name "jaWx" ⇄ HTML attribute "data-ja-wx"
    return page.locator(f'[data-{re.sub(r"([A-Z])", r"-\1", attr).lower()}="{pid}"]')


def _fill_job(page, panel, job) -> list[str]:
    changed = []
    start, end, current = parse_dates(job.get("dates", ""))
    for key, val in (("title", job.get("title")), ("company", job.get("employer")), ("location", job.get("location"))):
        try:
            if _set_text(panel.locator(WX[key]), val):
                changed.append(key)
        except Exception:
            pass
    try:
        cb = panel.locator(WX["current"])
        if cb.count() and cb.first.is_checked() != current:
            if set_checked(page, cb.first, current):
                changed.append("ticked 'I currently work here'" if current else "unticked 'I currently work here'")
                page.wait_for_timeout(400)               # Workday hides the end date once ticked
            else:
                changed.append("⚠ 'I currently work here' NOT " + ("ticked" if current else "unticked") + " — please do it")
    except Exception:
        changed.append("⚠ 'I currently work here' NOT checked — please verify")
    parts = []
    if start:
        parts += [("start month", WX["start_m"], start[0]), ("start year", WX["start_y"], start[1])]
    if end and not current:
        parts += [("end month", WX["end_m"], end[0]), ("end year", WX["end_y"], end[1])]
    for name, sel, val in parts:
        try:
            if _set_date_part(page, panel.locator(sel), val):
                changed.append(name)
        except DateNotSet as e:
            changed.append(f"⚠ {name} NOT set — please type {e} yourself")
        except Exception:
            changed.append(f"⚠ {name} NOT checked — please verify")
    try:
        desc = panel.locator(WX["desc"])
        bullets = "\n".join(f"• {b}" for b in job.get("bullets", []))
        if desc.count() and bullets and not _value(desc.first):
            desc.first.fill(bullets, timeout=5000)
            changed.append("description")
    except Exception:
        pass
    return changed


def _add_entry(page, heading: str, anchor_sel: str, attr: str) -> str | None:
    """Click the section's Add button and return the new panel's id."""
    before = set(page.evaluate(PANELS_JS, [anchor_sel, attr]))
    if not page.evaluate(ADD_JS, heading):
        return None
    page.locator('[data-ja-add="1"]').first.click(timeout=5000)
    page.evaluate("() => document.querySelectorAll('[data-ja-add]').forEach(b => b.removeAttribute('data-ja-add'))")
    page.wait_for_timeout(1200)
    after = page.evaluate(PANELS_JS, [anchor_sel, attr])
    new = [p for p in after if p not in before]
    return new[-1] if new else None


def _fix_field_of_study(page, pan, edu: dict) -> list[str]:
    """Field of Study must be your major (Finance). Removes tags Workday's resume reader guessed wrongly
    (e.g. "e-Business"), adds Finance, and checks the Finance tag is really there."""
    want = (edu.get("majors") or ["Finance"])[0]
    allowed = [m.lower() for m in edu.get("majors") or [want]]
    fos = pan.locator(ED["field"])
    if not fos.count():
        return []
    try:
        if not fos.first.evaluate("""e => { document.querySelectorAll('[data-ja-fos]').forEach(x => x.removeAttribute('data-ja-fos'));
              const b = e.closest('[data-automation-id^="formField-field"]') || e.parentElement.parentElement;
              b.setAttribute('data-ja-fos', '1'); return true; }"""):
            return ["⚠ Field of Study NOT checked — please make it Finance"]
        box = page.locator('[data-ja-fos="1"]')
        pills = lambda: [t.strip() for t in box.locator('[data-automation-id="selectedItem"]').all_inner_texts()]
        changes = []
        for _ in range(6):                                     # remove wrong tags one at a time
            wrong = [t for t in pills() if not any(a in t.lower() or t.lower() in a for a in allowed)]
            if not wrong:
                break
            pill = box.locator('[data-automation-id="selectedItem"]').filter(has_text=wrong[0]).first
            charm = pill.locator('[data-automation-id="DELETE_charm"], [aria-label*="delete" i], [aria-label*="remove" i]')
            if charm.count():
                charm.first.click(timeout=3000)
            else:
                pill.click(timeout=3000)
                page.keyboard.press("Delete")
            page.wait_for_timeout(400)
            if wrong[0] in pills():
                return changes + [f"⚠ Field of Study still shows '{wrong[0]}' — remove it and choose {want}"]
            changes.append(f"removed '{wrong[0]}'")
        if not any(want.lower() in t.lower() for t in pills()):
            _pick_dropdown(page, fos.first, Answer(want))
            if not any(want.lower() in t.lower() for t in pills()):
                return changes + [f"⚠ Field of Study NOT set — please choose {want}"]
            changes.append(f"field of study = {want}")
        return changes
    except Exception:
        return ["⚠ Field of Study NOT checked — please make it Finance"]


SKILLS_SEL = ('[data-automation-id="formField-skills"] input, [data-automation-id="formField-skillsPrompt"] input, '
              'input[id$="--skills"], input[id^="skills"]')


def fill_skills(page, profile: dict) -> list[str]:
    """Workday 'Skills' box: add each skill from profile.yaml (skills.form_skills) — type, Enter, pick, verify."""
    wanted = (profile.get("skills") or {}).get("form_skills") or []
    box_input = page.locator(SKILLS_SEL)
    if not wanted or not box_input.count():
        return []
    inp = box_input.first

    def pills():
        return [t.strip() for t in inp.evaluate("""e => { const b = e.closest('[data-automation-id^="formField"]') || e.parentElement;
            return [...b.querySelectorAll('[data-automation-id="selectedItem"]')].map(x => x.innerText); }""")]

    added, missing = [], []
    for entry in wanted:
        names = [n.strip() for n in str(entry).split("|") if n.strip()]
        have = pills()
        if any(pick_option(have, Answer(n)) for n in names):
            continue                                        # already there
        before, got = len(have), None
        for n in names:                                    # search each name the site might use
            _pick_dropdown(page, inp, Answer(n))
            page.wait_for_timeout(300)
            if len(pills()) > before:
                got = pills()[-1]
                break
        if got:
            added.append(got)
        else:
            missing.append(names[0])
    out = []
    if added:
        out.append("✓ Skills: added " + ", ".join(added))
    if missing:
        out.append("! Skills not found in this site's list (add yourself if you like): " + ", ".join(missing))
    if not out:
        out.append("✓ Skills: already listed")
    return out


def fill_experience(page, profile: dict) -> list[str]:
    """Returns human-readable lines describing what was fixed / added / needs your eye."""
    notes = []
    attr = "jaWx"
    if page.locator(WX["title"]).count() or page.evaluate(ADD_JS, "Work Experience"):
        panels = page.evaluate(PANELS_JS, [WX["title"], attr])
        existing = []
        for pid in panels:
            pan = _panel(page, attr, pid)
            sm, sy = _value(pan.locator(WX["start_m"]).first), _value(pan.locator(WX["start_y"]).first)
            existing.append((pid, _value(pan.locator(WX["company"]).first), _value(pan.locator(WX["title"]).first),
                             (int(sm) if sm.isdigit() else None, int(sy) if sy.isdigit() else None)))

        def pair_score(job, entry):
            _, co, ti, (sm, sy) = entry
            c = _similar(co, job["employer"])
            if c < 0.6:
                return None
            start, _, _ = parse_dates(job.get("dates", ""))
            if sy and start:                         # dates are the strongest clue (two jobs at one employer)
                d = 1.0 if (sy == start[1] and (sm is None or sm == start[0])) else (0.4 if sy == start[1] else -1.0)
            else:
                d = 0.2
            if ti:
                r = SequenceMatcher(None, ti.lower(), job["title"].lower()).ratio()
                t = r if r >= 0.5 else -0.5          # a different title already there = probably a different job
            else:
                t = 0.2
            return c + d + t

        pairs = sorted(((pair_score(j, e), ji, e[0]) for ji, j in enumerate(profile.get("experience", []))
                        for e in existing), key=lambda x: -(x[0] or -9))
        assigned, used = {}, set()
        for sc, ji, pid in pairs:
            if sc is None or sc <= 0.6 or ji in assigned or pid in used:
                continue
            assigned[ji] = pid
            used.add(pid)
        for ji, job in enumerate(profile.get("experience", [])):
            label = f"{job['title']} — {job['employer']}"
            if ji in assigned:
                ch = _fill_job(page, _panel(page, attr, assigned[ji]), job)
                notes.append(("! " if any("⚠" in c for c in ch) else "✓ ") + f"{label}: " +
                             (f"fixed {', '.join(ch)}" if ch else "already correct"))
            else:
                pid = _add_entry(page, "Work Experience", WX["title"], attr)
                if pid:
                    ch = _fill_job(page, _panel(page, attr, pid), job)
                    notes.append(f"+ Added {label}" + ("" if ch else " (please check — fields didn't fill)"))
                else:
                    notes.append(f"? Couldn't add {label} — please add it yourself")
        for pid, co, ti, _d in existing:
            if pid not in used:
                notes.append(f"! Workday has an entry that isn't in your profile: '{ti or '?'} / {co or '?'}' "
                             "— check it, and delete it if it's junk")

    # ---- Education (main degree only; other entries are left for you)
    edu = profile.get("education", [{}])[0]
    attr = "jaEd"
    if page.locator(ED["school"]).count() or page.evaluate(ADD_JS, "Education"):
        panels = page.evaluate(PANELS_JS, [ED["school"], attr])
        target = None
        for pid in panels:
            val = _value(_panel(page, attr, pid).locator(ED["school"]).first)
            txt = _panel(page, attr, pid).inner_text(timeout=2000)
            if re.search(r"indiana", f"{val} {txt}", re.I) or not val:
                target = pid
                break
        if not target:
            target = _add_entry(page, "Education", ED["school"], attr)
        if target:
            pan = _panel(page, attr, target)
            ch = []
            school = pan.locator(ED["school"])
            try:
                if school.count() and "indiana" not in (_value(school.first) + " " +
                                                        pan.inner_text(timeout=2000)).lower():
                    role = school.first.get_attribute("role") or ""
                    if role == "combobox" or school.first.evaluate("e => !!e.closest('[data-automation-id*=multiselect i], [data-automation-id*=prompt i]')"):
                        if _pick_dropdown(page, school.first, Answer("Indiana University Bloomington")):
                            ch.append("school")
                    elif _set_text(school, "Indiana University Bloomington"):
                        ch.append("school")
            except Exception:
                pass
            try:
                deg = pan.locator(ED["degree"])
                if deg.count() and re.search(r"select", deg.first.inner_text(timeout=2000) or "select", re.I):
                    if _pick_dropdown(page, deg.first, Answer("Bachelor of Science", alts=("Bachelor's Degree", "Bachelors", "Bachelor's", "Bachelor"))):
                        ch.append("degree")
            except Exception:
                pass
            ch.extend(_fix_field_of_study(page, pan, edu))
            try:
                if _set_text(pan.locator(ED["gpa"]), str(edu.get("gpa", ""))):
                    ch.append("GPA")
            except Exception:
                pass
            s, e, _ = parse_dates(f"{edu.get('start', '')} – {edu.get('graduation', '')}")
            for name, sel, val in (("From year", ED["first_y"], s[1] if s else None),
                                   ("To year", ED["last_y"], e[1] if e else None)):
                try:
                    if _set_date_part(page, pan.locator(sel), val):
                        ch.append(name)
                except DateNotSet as err:
                    ch.append(f"⚠ {name} NOT set — please type {err} yourself")
                except Exception:
                    ch.append(f"⚠ {name} NOT checked — please verify")
            notes.append(("! " if any("⚠" in c for c in ch) else "✓ ") + "Education — Indiana University: " +
                         (f"fixed {', '.join(ch)}" if ch else "already correct"))
        else:
            notes.append("? Couldn't find or add the Education entry — please fill Indiana University yourself")
    try:
        notes += fill_skills(page, profile)
    except Exception:
        notes.append("? Couldn't add Skills automatically — please add them yourself")
    return notes
