"""Which country tab a job belongs to, and whether its title is entry-level."""
import re

COUNTRY_TABS = ["USA", "UK", "Singapore", "India", "Dubai"]   # "Dubai" tab = all of the UAE

_CODES = {
    "us": "USA", "usa": "USA", "gb": "UK", "uk": "UK", "gbr": "UK",
    "sg": "Singapore", "sgp": "Singapore", "in": "India", "ind": "India",
    "ae": "Dubai", "are": "Dubai",
}
_NAMES = {
    "united states": "USA", "united states of america": "USA",
    "united kingdom": "UK", "great britain": "UK", "england": "UK",
    "singapore": "Singapore", "india": "India",
    "united arab emirates": "Dubai", "uae": "Dubai",
}

_PATTERNS = {
    "USA": [
        r"\bunited states\b", r"(?<![a-z])u\.s\.a?\.?(?![a-z])", r"(?<![a-z])usa(?![a-z])", r"(?<![a-z])us(?![a-z])",
        r"\bnew york\b", r"\bnyc\b", r"\bchicago\b", r"\bsan francisco\b", r"\bboston\b", r"\bseattle\b",
        r"\bcharlotte\b", r"\bdallas\b", r"\bhouston\b", r"\batlanta\b", r"\bdenver\b", r"\bminneapolis\b",
        r"\bindianapolis\b", r"\bjersey city\b", r"\bwashington,? d\.?c\b", r"\blos angeles\b",
        r"\bphiladelphia\b", r"\bmiami\b", r"\baustin\b", r"\bpittsburgh\b", r"\bcincinnati\b",
        r"\bcolumbus\b", r"\bst\.? louis\b", r"\bsalt lake city\b", r"\bphoenix\b", r"\bmclean\b",
        r"\bplano\b", r"\brichmond, va\b", r"\bnew jersey\b", r"\bcalifornia\b", r"\btexas\b",
        r"\billinois\b", r"\bmassachusetts\b", r"\bnorth carolina\b", r"\bindiana\b",
    ],
    "UK": [
        r"\bunited kingdom\b", r"(?<![a-z])u\.?k\.?(?![a-z])", r"\bengland\b", r"\bscotland\b", r"\bwales\b",
        r"\bnorthern ireland\b", r"\blondon\b(?!,?\s*(?:on\b|ontario|canada|ky\b|kentucky|oh\b))",
        r"\bmanchester\b(?!,?\s*(?:nh\b|ct\b|new hampshire))", r"\bedinburgh\b", r"\bglasgow\b",
        r"\bbirmingham\b(?!,?\s*(?:al\b|alabama|mi\b))", r"\bleeds\b", r"\bbelfast\b", r"\bcanary wharf\b",
        r"\bknutsford\b", r"\bnorthampton\b",
    ],
    "Singapore": [r"\bsingapore\b"],
    "India": [
        r"\bindia\b", r"\bmumbai\b", r"\bbengaluru\b", r"\bbangalore\b", r"\bgurgaon\b", r"\bgurugram\b",
        r"\bhyderabad\b", r"\bpune\b", r"\bchennai\b", r"\bnew delhi\b", r"\bdelhi\b", r"\bnoida\b",
        r"\bkolkata\b", r"\bahmedabad\b", r"\bjaipur\b",
    ],
    "Dubai": [
        r"\bunited arab emirates\b", r"(?<![a-z])uae(?![a-z])", r"\bdubai\b", r"\babu dhabi\b",
        r"\bsharjah\b", r"\bajman\b", r"\bdifc\b", r"\badgm\b",
    ],
}
_US_STATES = ("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
              "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY").split()
_STATE_RE = re.compile(r",\s*(?:" + "|".join(_US_STATES) + r")(?![A-Za-z])")


def countries_in(text: str) -> list[str]:
    """All target countries mentioned in a location string, in order of appearance."""
    if not text:
        return []
    low = text.lower()
    first = {}
    for tab, pats in _PATTERNS.items():
        for p in pats:
            m = re.search(p, low)
            if m:
                first[tab] = min(first.get(tab, 10**9), m.start())
    m = _STATE_RE.search(text)
    if m:
        first["USA"] = min(first.get("USA", 10**9), m.start())
    return [t for t, _ in sorted(first.items(), key=lambda kv: kv[1])]


def detect_country(location: str, hint: str = "", extra: str = "") -> str:
    """Pick the country tab for a job ('' if it's not in one of your five markets)."""
    h = (hint or "").strip().lower()
    if h in _CODES:
        return _CODES[h]
    if h in _NAMES:
        return _NAMES[h]
    found = countries_in(location) or countries_in(extra)
    return found[0] if found else ""


# ---------------------------------------------------------------- titles
_SENIOR = re.compile(
    r"\b(senior|sr|lead|leader|principal|staff|manager|mgr|director|head|vp|svp|avp|"
    r"vice president|chief|partner|executive|managing|expert)\b"
    r"|\b(ii|iii|iv)\b|\blevel\s*[2-5]\b|\b[2-5]\s*$",
    re.I)
_EXCLUDE = re.compile(
    r"\b(intern|interns|internship|co-?op|summer|apprentice|apprenticeship|placement|phd|ph\.d|"
    r"post-?doc|mba|part[- ]time|temporary|temp|contract|contractor|freelance|engineer|engineering|"
    r"developer|programmer|scientist|designer|nurse|clinical|pharmacist|technician|mechanic|driver|warehouse|"
    r"store|retail|cashier|teller|recruiter|attorney|counsel|paralegal|security officer|"
    r"sales associate|customer service|call cent(er|re)|operator|electrician|welder|"
    r"event|networking|webinar|virtual|insight (day|week|programme|program)|spring (week|insight)|open house|info(rmation)? session|"
    r"talent (community|pool|network)|expression of interest|"
    r"military|veterans?|transitioning service|"                                   # veteran-only programs
    r"experienced (professionals?|hires?)|lateral|"                                # not entry level
    r"recruit(ment|ing)|recruiter|talent acquisition|human resources|hr (generalist|coordinator|assistant)|payroll)\b",
    re.I)
_ROLE = re.compile(
    r"\b(analyst|analysts|associate|consultant|graduate|new grad|rotational|rotation|"
    r"development program(me)?|leadership program(me)?|trainee|early careers?|entry[- ]level|"
    r"campus|university hire|analytics|2027)\b",
    re.I)
_BAD_EMPLOYMENT = re.compile(r"intern|part|temp|contract|seasonal|co-?op|fixed term", re.I)


def title_passes(title: str, employment_type: str = "") -> bool:
    """Is this an entry-level analyst / program role (and not an internship or senior job)?"""
    if not title or _EXCLUDE.search(title) or _SENIOR.search(title):
        return False
    if employment_type and _BAD_EMPLOYMENT.search(employment_type):
        return False
    return bool(_ROLE.search(title))


def program_type(title: str) -> str:
    t = title.lower()
    if re.search(r"rotation|leadership (development )?program(me)?\b|development program(me)?\b|\bldp\b|\bfldp\b", t):
        return "Rotational / Leadership Program"
    if re.search(r"analyst program|graduate|new grad|early career|campus|2027|analyst class|trainee", t):
        return "Analyst / Graduate Program"
    if re.search(r"consult|advisory|deals|transaction|valuation|restructuring|strategy", t):
        return "Advisory / Consulting"
    if re.search(r"financ|fp&a|investment|credit|risk|treasury|accounting|equity|fixed income|portfolio|"
                 r"banking|markets|quant|research|pricing|trading|commodit|wealth|asset|audit|tax", t):
        return "Financial Analyst"
    if re.search(r"data|business|analytics|insight|intelligence|\bbi\b|operations|reporting|commercial|"
                 r"planning|product", t):
        return "Business / Data Analyst"
    return "Other Analyst / Associate"


PROGRAM_TYPES = ["Rotational / Leadership Program", "Analyst / Graduate Program", "Advisory / Consulting",
                 "Financial Analyst", "Business / Data Analyst", "Other Analyst / Associate"]


def program_key(company: str, title: str) -> str:
    """Same role in different cities → same key. 'Merrill Advisor Development Program - Financial Advisor: Tampa Market'
    and '… : Greater Denver' both become 'bank of america|merrill advisor development program financial advisor'."""
    t = title.lower().split(":")[0]
    t = re.sub(r"\(.*?\)", " ", t)
    t = re.sub(r"\s[-–—]\s*(london|new york|charlotte|chicago|singapore|bengaluru|bangalore|mumbai|glasgow|knutsford|"
               r"dallas|houston|tampa|denver|boston|san francisco|[a-z ]*, [a-z]{2}|[a-z ]* market|multiple locations).*$", " ", t)
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return f"{company.lower()}|{' '.join(t.split())}"
