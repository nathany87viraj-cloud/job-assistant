"""Generic form reading + filling with Playwright, plus the safety guards.

SAFETY: `safe_click` refuses to click anything that looks like a final submit button. The assistant
never types into password fields and never touches CAPTCHAs — it pauses and hands control to you.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .answers import EEO_VALUE_RE, SKIP_CONSENT, SKIP_EEO, Answer, Answerer, load_learned, learn_key, pick_option

SUBMIT_RE = re.compile(r"^\s*(submit|send|finish|complete)\b|submit (my |your )?application|send application|"
                       r"complete application|^\s*apply\s*$", re.I)

SCAN_JS = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    const t = (el.getAttribute('type') || '').toLowerCase();
    if ((t === 'radio' || t === 'checkbox') && (parseFloat(s.opacity) === 0 || r.width <= 2)) {
      const host = (el.labels && el.labels[0]) || el.parentElement;            // custom-drawn circles/boxes
      if (!host) return false; const hr = host.getBoundingClientRect();
      return hr.width > 2 && hr.height > 2 && getComputedStyle(host).visibility !== 'hidden'; }
    if (el.getAttribute('aria-hidden') === 'true' || parseFloat(s.opacity) === 0) return false;   // hidden helper inputs
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const clean = t => (t || '').replace(/\s+/g, ' ').trim().slice(0, 300);
  const byIds = ids => ids.split(/\s+/).map(i => document.getElementById(i)).filter(Boolean).map(e => e.innerText).join(' ');
  const placeholderish = t => /^(select|choose|search|type)\b.{0,15}$/i.test(t);
  function labelOf(el) {
    if (el.tagName === 'BUTTON') {                       // dropdowns: the question heading, not "No Required"
      const fs = el.closest('fieldset'); const lg = fs && fs.querySelector('legend');
      if (lg && clean(lg.innerText)) return clean(lg.innerText);
    }
    if (el.labels && el.labels.length) { const t = clean([...el.labels].map(l => l.innerText).join(' ')); if (t && !placeholderish(t)) return t; }
    if (el.getAttribute('aria-labelledby')) {
      const t = clean(byIds(el.getAttribute('aria-labelledby'))
        .split(/\n/).filter(x => !placeholderish(x.trim())).join(' '));
      if (t && !placeholderish(t)) return t; }
    const al = clean(el.getAttribute('aria-label'));
    if (al && !placeholderish(al) && !/^select one/i.test(al)) return al;
    const fs = el.closest('fieldset'); if (fs) { const lg = fs.querySelector('legend'); if (lg && clean(lg.innerText)) return clean(lg.innerText); }
    let p = el.parentElement;
    for (let i = 0; i < 5 && p; i++, p = p.parentElement) {
      const lab = p.querySelector('label, legend, [class*="label" i]:not([class*="placeholder" i]), [data-automation-id*="label" i]');
      if (lab && !lab.contains(el) && clean(lab.innerText) && !placeholderish(clean(lab.innerText))) return clean(lab.innerText);
    }
    return clean(el.getAttribute('placeholder') || el.name || el.id);
  }
  function groupLabel(el) {
    const g = el.closest('fieldset, [role=radiogroup], [role=group]');
    if (g) {
      if (g.getAttribute('aria-labelledby')) { const t = byIds(g.getAttribute('aria-labelledby')); if (clean(t)) return clean(t); }
      const lg = g.querySelector('legend'); if (lg) return clean(lg.innerText);
      if (g.getAttribute('aria-label')) return clean(g.getAttribute('aria-label'));
    }
    let p = el.parentElement;
    for (let i = 0; i < 6 && p; i++, p = p.parentElement) {
      if (p.querySelectorAll('input[type=' + el.type + ']').length > 1) {
        const lab = p.querySelector('label:not(:has(input)), legend, [class*="label" i], p, span');
        if (lab && clean(lab.innerText)) return clean(lab.innerText);
      }
    }
    return labelOf(el);
  }
  const out = [];
  const els = document.querySelectorAll('input, textarea, select, [role=combobox], button[aria-haspopup=listbox]');
  for (const el of els) {
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (el.tagName === 'INPUT' && ['hidden', 'submit', 'button', 'image', 'reset', 'password'].includes(type)) continue;
    if (el.tagName === 'BUTTON' && el.getAttribute('aria-haspopup') !== 'listbox') continue;
    if (el.closest('ul[aria-label="items selected"]')) continue;
    if (el.tagName === 'INPUT' && type !== 'file' && el.parentElement &&
        el.parentElement.querySelector(':scope > button[aria-haspopup=listbox]')) continue;   // Workday's hidden twin of a dropdown
    if (el.tagName === 'INPUT' && el.getAttribute('role') === 'combobox' && el.closest('[data-ja-id]')) continue;
    if (type !== 'file' && !vis(el)) continue;
    if (!el.dataset.jaId) el.dataset.jaId = 'ja' + (window.__jaN = (window.__jaN || 0) + 1);
    const isRadio = type === 'radio';
    const label = (isRadio || type === 'checkbox') ? groupLabel(el) : labelOf(el);
    const own = isRadio || type === 'checkbox' ? clean((el.labels && el.labels[0] && el.labels[0].innerText) || el.getAttribute('aria-label') || el.value) : '';
    out.push({
      id: el.dataset.jaId, tag: el.tagName.toLowerCase(), type, role: el.getAttribute('role') || '',
      label, own, name: el.name || '', elid: el.id || '',
      required: !!(el.required || el.getAttribute('aria-required') === 'true' || /\*/.test(label)),
      value: (el.tagName === 'BUTTON' ? '' : (el.value || '')), checked: !!el.checked,
      buttonText: el.tagName === 'BUTTON' ? clean(el.innerText) : '',
      section: (() => { let p = el.parentElement;                // e.g. "Cover Letter", "Resume/CV"
        for (let i = 0; i < 8 && p; i++, p = p.parentElement) {
          if (type === 'file' && p.querySelectorAll('input[type=file]').length > 1) break;   // stay inside this upload box
          const h = p.querySelector(':scope > h3, :scope > h4, :scope > legend, :scope > div > h3, :scope > div > h4');
          if (h && h.textContent.trim()) return clean(h.textContent); }
        return ''; })(),
      context: (() => { if (type !== 'file') return '';            // the words around an upload box
        let p = el.parentElement;
        for (let i = 0; i < 10 && p; i++, p = p.parentElement) {
          if (p.querySelectorAll('input[type=file]').length > 1) break;                      // stay inside this upload box
          const t = clean(p.innerText);
          const words = t.replace(/drop files? here|select files?|upload a file|\(\d+\s*mb max\)|\bor\b|\*/gi, '').trim();
          if (words.length > 10) return t.slice(0, 200); }
        return ''; })(),
      prompt: !!el.closest('[data-automation-id="multiselectInputContainer"]') || el.getAttribute('data-automation-id') === 'searchBox',
      inSection: !!el.closest('[data-ja-wx], [data-ja-ed], [data-automation-id^="workExperience"], [data-automation-id^="education"], [data-automation-id="formField-skills"]'),
      options: el.tagName === 'SELECT' ? [...el.options].map(o => clean(o.text)) : [],
    });
  }
  return out;
}
"""


@dataclass
class FillReport:
    filled: list = field(default_factory=list)       # (label, value, why)
    eeo: list = field(default_factory=list)
    consent: list = field(default_factory=list)
    unsure: list = field(default_factory=list)       # (label, required)
    uploads: list = field(default_factory=list)
    reached_review: bool = False
    submitted_seen: bool = False

    def merge(self, other: "FillReport"):
        for k in ("filled", "eeo", "consent", "unsure", "uploads"):
            seen = {str(x) for x in getattr(self, k)}
            getattr(self, k).extend(x for x in getattr(other, k) if str(x) not in seen)

    def _done(self):
        return {l for l, _, _ in self.filled}

    def required_unsure(self):
        return list(dict.fromkeys(l for l, req in self.unsure if req and l not in self._done()))

    def optional_unsure(self):
        return list(dict.fromkeys(l for l, req in self.unsure if not req and l not in self._done()))


# ------------------------------------------------------------------ detection
def has_password_field(page) -> bool:
    try:
        return page.locator("input[type=password]:visible").count() > 0
    except Exception:
        return False


def has_captcha(page) -> bool:
    try:
        for f in page.frames:
            if re.search(r"recaptcha/api2/(anchor|bframe)|hcaptcha\.com|challenges\.cloudflare\.com", f.url or ""):
                # an *invisible* reCAPTCHA badge isn't a challenge — only count visible challenge frames
                el = f.frame_element()
                box = el.bounding_box() if el else None
                if box and box["width"] > 60 and box["height"] > 60:
                    return True
        txt = page.locator("body").inner_text(timeout=2000)[:5000].lower()
        return bool(re.search(r"verify you are (a )?human|i'm not a robot|security check", txt))
    except Exception:
        return False


def decline_cookies(page):
    """Cookie banners: always choose the most private option. Never clicks 'Accept'."""
    try:
        btn = page.get_by_role("button", name=re.compile(
            r"^\s*(decline|decline all|reject all|reject|reject all cookies|only necessary|necessary only|"
            r"use necessary cookies only|reject non-essential)\s*$", re.I))
        if btn.count():
            btn.first.click(timeout=3000)
            page.wait_for_timeout(500)
    except Exception:
        pass


def wait_for_login_or_form(page, seconds: int = 10) -> bool:
    """Workday loads in stages. Returns True if a sign-in box is showing."""
    for _ in range(seconds * 2):
        if has_password_field(page):
            return True
        if page.locator("input:visible, textarea:visible, input[type=file]").count() > 1:
            return has_password_field(page)
        page.wait_for_timeout(500)
    return has_password_field(page)


def safe_click(locator, what: str = "") -> bool:
    """Click — unless it looks like a final submit button. Returns False if refused."""
    try:
        text = (locator.inner_text(timeout=2000) or locator.get_attribute("value") or "").strip()
    except Exception:
        text = ""
    if SUBMIT_RE.search(text) and not re.search(r"apply manually|autofill|use my last|apply with", text, re.I):
        return False
    locator.click(timeout=8000)
    return True


# ------------------------------------------------------------------ filling
# Workday shows chosen items ("tags") in two styles: older [data-automation-id=selectedItem] boxes, and newer
# role=option items reading "X, press delete to clear value." inside an "items selected" list.
PILL_SEL = ('[data-automation-id="selectedItem"], ul[aria-label="items selected"] [role="option"], '
            '[role="option"][aria-label*="press delete"]')
# Search results / dropdown choices — never an already-chosen tag
OPTION_SEL = ('[role=option]:visible:not([aria-label*="press delete"]):not([data-automation-id="selectedItem"])'
              ':not(ul[aria-label="items selected"] [role="option"])')


def pill_texts(container_loc) -> list[str]:
    """Text of the chosen tags inside a field (works for both tag styles)."""
    try:
        return [t.strip() for t in container_loc.evaluate("""(b, sel) => [...b.querySelectorAll(sel)].map(p =>
            ((p.getAttribute('aria-label') || '').split(', press delete')[0] || p.innerText || '').trim()).filter(Boolean)""",
            PILL_SEL)]
    except Exception:
        return []


def _all_words_in(answer: str, text: str) -> bool:
    """Strict: every meaningful word of the answer appears in the text (no 'close enough' guessing).
    'Asian' fits 'Asian (United States of America)'; 'No, I do not have a disability…' does NOT fit 'Yes, I have…'."""
    words = [w for w in re.findall(r"[a-z0-9']+", answer.lower()) if len(w) > 1 or w in ("i",)]
    if len(words) < 1 or answer.strip().lower() in ("yes", "no"):
        return False                                   # a bare Yes/No can't identify a tick-box
    return all(re.search(rf"\b{re.escape(w)}\b", text.lower()) for w in words)


def set_checked(page, loc, want: bool = True) -> bool:
    """Tick/untick a box or choose a radio, then CHECK it took. Workday draws these over hidden inputs,
    so if clicking the input doesn't register we click its visible label, then the input via JavaScript."""
    def state():
        try:
            return loc.is_checked()
        except Exception:
            return None
    if state() == want:
        return True
    for how in ("click", "label", "js"):
        try:
            if how == "click":
                loc.check(timeout=4000, force=True) if want else loc.uncheck(timeout=4000, force=True)
            elif how == "label":
                loc.evaluate("e => { const l = (e.labels && e.labels[0]) || e.closest('label') || e.parentElement; l.click(); }")
            else:
                loc.evaluate("e => e.click()")
        except Exception:
            pass
        page.wait_for_timeout(300)
        if state() == want:
            return True
    return False


def wait_for_options(page, seconds: float = 3.0) -> int:
    """Dropdown lists open at different speeds on different sites — wait until options appear."""
    for _ in range(int(seconds / 0.25)):
        n = page.locator(OPTION_SEL).count()
        if n:
            page.wait_for_timeout(250)                # let the rest of the list render
            return page.locator(OPTION_SEL).count()
        page.wait_for_timeout(250)
    return 0


def _is_workday_prompt(loc) -> bool:
    try:
        return bool(loc.evaluate("e => !!e.closest('[data-automation-id=\"multiselectInputContainer\"], "
                                 "[data-automation-id*=\"prompt\" i]')"))
    except Exception:
        return False


def _has_pill(loc) -> bool:
    try:
        return bool(loc.evaluate("""e => { let p = e; for (let i = 0; i < 6 && p; i++, p = p.parentElement) {
            if (p.querySelector('[data-automation-id="selectedItem"], [data-automation-id*="selectedItem" i], ' +
                'ul[aria-label="items selected"] [role="option"], [role="option"][aria-label*="press delete"]')) return true; }
            return false; }"""))
    except Exception:
        return False


def _pick_dropdown(page, loc, answer: Answer) -> bool:
    """Custom dropdowns (Workday buttons, React-select comboboxes). Tries simpler searches until an option
    that contains every key word of the answer appears; then reads the field back to confirm."""
    def close():
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass

    try:
        tag = loc.evaluate("e => e.tagName")
        words = [w for w in re.findall(r"[A-Za-z0-9'&.+-]+", answer.value) if re.search(r"[A-Za-z0-9]", w)]
        queries = [answer.value] if answer.yes_no else [" ".join(words[:2]), words[0] if words else "", ""]
        if tag != "INPUT":
            queries = [""]
        for q in dict.fromkeys(queries):
            loc.click(timeout=5000)
            if tag == "INPUT":
                page.wait_for_timeout(300)
                loc.fill("")
                if q:
                    loc.type(q, delay=25)
                    if _is_workday_prompt(loc):
                        page.keyboard.press("Enter")     # Workday search boxes only search when you press Enter
                page.wait_for_timeout(600)
                if _is_workday_prompt(loc) and _has_pill(loc):
                    shown = loc.evaluate("""(e, sel) => { let p = e; for (let i = 0; i < 6 && p; i++, p = p.parentElement) {
                        const s = [...p.querySelectorAll(sel)].map(x => ((x.getAttribute('aria-label') || '').split(', press delete')[0]
                                  || x.innerText)).join(' | ');
                        if (s) return s; } return ''; }""", PILL_SEL)
                    if pick_option([t.strip() for t in shown.split("|")], answer):   # Enter already chose the right one
                        close()
                        return True
            wait_for_options(page, 3.0 if tag == "INPUT" else 2.5)     # async lists need a moment
            opts = page.locator(OPTION_SEL)
            texts = [t.strip() for t in opts.all_inner_texts()][:300]
            choice = pick_option(texts, answer) if texts else None
            if choice is None and texts and _is_workday_prompt(loc):
                # Two-level menu: open the top-level option that the answer belongs to ("Referral" for "Referral - Other")
                parents = [t for t in texts if len(t) > 2 and t.lower() in answer.value.lower()]
                if parents:
                    opts.nth(texts.index(max(parents, key=len))).click(timeout=5000)
                    wait_for_options(page, 2.0)
                    sub = page.locator(OPTION_SEL)
                    sub_texts = [t.strip() for t in sub.all_inner_texts()][:300]
                    leaf = pick_option(sub_texts, answer) if sub_texts else None
                    if leaf:
                        sub.nth(sub_texts.index(leaf)).click(timeout=5000)
                        page.wait_for_timeout(600)
                        ok = _has_pill(loc)
                        close()
                        return ok
            if choice is None:
                close()
                continue
            opts.nth(texts.index(choice)).click(timeout=5000)
            page.wait_for_timeout(800)
            # Two-level menus (Workday "How Did You Hear About Us?"): the first click opens a sub-list.
            for _ in range(2):
                if not _is_workday_prompt(loc) or _has_pill(loc):
                    break
                sub = page.locator(OPTION_SEL)
                sub_texts = [t.strip() for t in sub.all_inner_texts()][:300]
                sub_choice = pick_option(sub_texts, answer) if sub_texts else None
                if sub_choice is None:
                    close()
                    return False                     # not confident about the sub-option — leave it for you
                sub.nth(sub_texts.index(sub_choice)).click(timeout=5000)
                page.wait_for_timeout(800)
            if _is_workday_prompt(loc):
                ok = _has_pill(loc)                  # Workday shows a grey tag when something is really chosen
                close()
                return ok
            if page.locator(OPTION_SEL).count() and tag != "INPUT":
                close()                              # a sub-menu opened that we didn't handle — not chosen
                return False
            shown = loc.evaluate("""(e, typed) => { let p = e; for (let i = 0; i < 4 && p; i++, p = p.parentElement) {
                const vals = [...p.querySelectorAll('input')].map(x => x.value).filter(v => v && v !== typed);
                const t = ((p.innerText || '') + ' ' + vals.join(' ')).trim();
                if (t) return t; } return ''; }""", q).lower()
            c = choice.strip().lower()
            return bool(shown) and (c[:25] in shown or (len(shown) >= 2 and shown in c))
        return False
    except Exception:
        close()
        return False


CURRENT_VALUE_JS = r"""
e => {
  const box = e.closest('[data-automation-id^="formField"], fieldset') || e.parentElement;
  const pills = [...box.querySelectorAll('[data-automation-id="selectedItem"], ul[aria-label="items selected"] [role="option"], [role="option"][aria-label*="press delete"]')]
      .map(p => ((p.getAttribute('aria-label') || '').split(', press delete')[0] || p.innerText).trim()).filter(Boolean);
  if (pills.length) return pills.join(' | ');
  if (e.tagName === 'BUTTON') { const t = e.innerText.trim(); return /^select/i.test(t) ? '' : t; }
  if (e.tagName === 'SELECT') { const o = e.options[e.selectedIndex]; return o && !/^\s*(select|choose|--)/i.test(o.text) ? o.text.trim() : ''; }
  if (e.type === 'radio') { const c = [...document.querySelectorAll(`input[type=radio][name="${e.name}"]`)].find(r => r.checked);
    return c ? ((c.labels && c.labels[0] && c.labels[0].innerText) || c.value || '').trim() : ''; }
  return '';
}
"""


def learn_from_page(page, report: FillReport) -> dict:
    """After you filled the questions the tool left for you, remember your MENU/DROPDOWN/YES-NO choices
    (never free text, consent, or demographic answers) so the same question fills itself next time."""
    from .answers import CONSENT_RE, EEO_RE, EEO_VALUE_RE, learn_key, save_learned
    wanted = {l for l, _ in report.unsure}
    learned = {}
    try:
        for f in page.evaluate(SCAN_JS):
            if f["label"] not in wanted or f["type"] in ("checkbox", "file", "text", "textarea"):
                continue
            if f["tag"] == "textarea" or (f["tag"] == "input" and f["type"] not in ("radio",) and not f.get("prompt")):
                continue
            if EEO_RE.search(f["label"]) or CONSENT_RE.search(f["label"]):
                continue
            if re.search(r"hear about|how did you (hear|find|learn)", f["label"], re.I):
                continue                                  # differs per company (a job board, a careers site…) — never reuse
            val = page.locator(f'[data-ja-id="{f["id"]}"]').evaluate(CURRENT_VALUE_JS)
            if val and EEO_VALUE_RE.search(val):
                continue                                  # a demographic answer — only ever from your profile
            if val and len(val) < 120:
                learned[learn_key(f["label"])] = val
    except Exception:
        return {}
    if learned:
        save_learned(learned)
    return learned


def fill_page(page, answerer: Answerer, files: dict, report: FillReport | None = None,
              skip_sections: bool = True) -> FillReport:
    """One pass over every visible field on the page. Never overwrites a value that's already there."""
    report = report or FillReport()
    fields = page.evaluate(SCAN_JS)
    done_groups = set()
    for f in fields:
        loc = page.locator(f'[data-ja-id="{f["id"]}"]')
        label = f["label"]
        if skip_sections and f.get("inSection") and f["type"] != "file":
            continue            # work-experience / education entries are handled by workday_experience.py
        typ, tag = f["type"], f["tag"]

        # ---- file uploads
        if typ == "file":
            about = f"{label} {f['name']} {f['elid']} {f.get('section', '')} {f.get('context', '')}"
            ctx = f.get("context", "")
            own = f"{ctx if len(ctx) <= 140 else ''} {label}"  # the box's own short prompt wins over a heading above it
            if re.search(r"transcript", own, re.I) and not re.search(r"resume|\bcv\b", own, re.I) or \
                    (re.search(r"transcript", about, re.I) and not re.search(r"resume|\bcv\b|cover", about, re.I)):
                key = "transcript"
            elif re.search(r"cover", own, re.I) or (re.search(r"cover", about, re.I) and not re.search(r"other|additional|transcript", own, re.I)):
                key = "cover"
            elif re.search(r"other|additional|supporting|portfolio|writing sample", own, re.I):
                report.unsure.append((f"Upload: {(f.get('context') or label)[:70]}", "*" in about))
                continue
            elif re.search(r"resume|\bcv\b|curriculum vitae|autofill", about, re.I):
                key = "resume"
            else:                                       # anything else — yours to decide
                report.unsure.append((f"Upload: {(f.get('context') or label)[:70]}", "*" in about))
                continue
            path = files.get(key)
            # Only look inside THIS upload box (stop before reaching a container that holds other upload boxes)
            already = loc.evaluate("""e => { let p = e.parentElement;
                for (let i = 0; i < 6 && p && p.querySelectorAll('input[type=file]').length === 1; i++, p = p.parentElement) {
                if (/\\.(pdf|docx?)\\b|successfully uploaded/i.test(p.innerText || '')) return true; } return false; }""")
            if already:
                continue                                # a file is already attached here
            if path and (key, label) not in report.uploads:
                try:
                    loc.set_input_files(str(path))
                    report.uploads.append((key, label))
                    page.wait_for_timeout(1200)
                except Exception:
                    report.unsure.append((f"Upload: {label or key}", True))
            continue

        kind = ("textarea" if tag == "textarea" else "select" if tag == "select" else
                "radio" if typ == "radio" else "checkbox" if typ == "checkbox" else
                "dropdown" if (f["role"] == "combobox" or tag == "button" or f.get("prompt")) else
                "number" if typ == "number" else "text")

        if kind == "radio":
            if f["name"] in done_groups:
                continue
            done_groups.add(f["name"])
        if kind == "dropdown" and f.get("prompt") and _has_pill(loc):
            continue                                    # Workday menu already has a choice (grey tag)
        if kind in ("text", "textarea", "number") and f["value"].strip():
            # Already filled (by you or the portal). Only exception: same text in different capitals,
            # e.g. Workday's resume autofill typing "JANE DOE" — fix it to your profile's casing.
            ans = answerer.answer_for(label, kind, f["options"])
            cur = f["value"].strip()
            same_phone = (isinstance(ans, Answer) and re.search(r"phone|mobile", label, re.I) and
                          re.sub(r"\D", "", cur).endswith(re.sub(r"\D", "", ans.value)[-10:]) and cur != ans.value)
            if isinstance(ans, Answer) and ans.value and cur != ans.value and (
                    cur.lower() == ans.value.strip().lower() or same_phone):
                try:
                    loc.fill(ans.value, timeout=5000)
                    report.filled.append((label, ans.value, "fixed format"))
                except Exception:
                    report.unsure.append((label, f["required"]))
            continue
        if kind == "select" and f["value"] and not re.match(r"^\s*(select|choose|--)?\s*$", f["value"], re.I):
            continue
        if kind == "dropdown" and tag == "button" and f["buttonText"] and not re.search(r"select one|^select", f["buttonText"], re.I):
            if not (re.search(r"phone (device )?type", label, re.I) and not re.search(r"mobile|cell", f["buttonText"], re.I)):
                continue                             # already chosen — except a phone type that isn't Mobile

        ans = answerer.answer_for(label, kind, f["options"])
        if ans == SKIP_EEO:
            report.eeo.append(label)
            continue
        if kind == "checkbox" and ans != SKIP_CONSENT and EEO_VALUE_RE.search(f.get("own") or ""):
            vd = answerer.p.get("voluntary_disclosures") or {}
            own = (f.get("own") or "").strip()
            match = next((v for v in vd.values() if v and _all_words_in(str(v), own)), None)
            if match and set_checked(page, loc, True):
                report.filled.append((own, "✔", "your voluntary disclosures"))
            continue                                      # other demographic boxes: left unticked
        if ans == SKIP_CONSENT or kind == "checkbox":
            if ans == SKIP_CONSENT:
                report.consent.append(label)
            elif label not in done_groups and re.search(r"\s", label):     # skip junk ids like "qnxkh"
                done_groups.add(label)
                report.unsure.append((f"Tick-boxes: {label}", f["required"] or "*" in label))
            continue
        if ans is None or not ans.value:
            report.unsure.append((label, f["required"]))
            continue
        try:
            ok = True
            if kind in ("text", "textarea", "number"):
                loc.fill(ans.value, timeout=5000)
            elif kind == "select":
                choice = pick_option(f["options"], ans)
                ok = bool(choice) and bool(loc.select_option(label=choice, timeout=5000))
            elif kind == "radio":
                radios = page.locator(f'input[type=radio][name="{f["name"]}"]') if f["name"] else loc
                own = [r.get("own", "") for r in fields if r["type"] == "radio" and r["name"] == f["name"]]
                choice = pick_option(own, ans)
                ok = choice is not None
                if ok:
                    ok = set_checked(page, radios.nth(own.index(choice)), True)
            elif kind == "dropdown":
                ok = _pick_dropdown(page, loc, ans)
                learned = load_learned().get(learn_key(label))
                if not ok and learned and learned != ans.value:
                    ok = _pick_dropdown(page, loc, Answer(str(learned)))
                    ans = Answer(str(learned), "your earlier answer (learned)") if ok else ans
            if ok:
                shown = ans.value if len(ans.value) < 60 else ans.value[:57] + "..."
                report.filled.append((label, shown, ans.why))
            else:
                report.unsure.append((label, f["required"]))
        except Exception:
            report.unsure.append((label, f["required"]))
    return report
