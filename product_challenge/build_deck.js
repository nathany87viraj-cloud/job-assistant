// Product Challenge deck — Job Application Assistant (Viraj Nathany, Fall 2026)
// Build:  node build_deck.js   →  Product_Challenge_Job_Assistant.pptx
const pptxgen = require("pptxgenjs");
const path = require("path");
const SKILL = "/Users/virajnathany/Library/Application Support/Claude/local-agent-mode-sessions/skills-plugin/2271b4a9-bc3c-4ebe-be93-32c5f7174f9d/6e838a63-b609-4bd9-b680-990e624c993f/skills/pptx";
const { applyTheme } = require(path.join(SKILL, "scripts/apply_theme.js"));

const THEME = {
  name: "Job Assistant",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1D1A16", lt1: "FFFFFF", dk2: "6B645B", lt2: "F4F1EC",
    accent1: "E8553A", accent2: "C2371A", accent3: "2F7A4B", accent4: "E3DED6", accent5: "9C948A", accent6: "1D1A16",
    hlink: "C2371A", folHlink: "6B645B",
  },
};
const HEX = THEME.colors;

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";            // 13.333 x 7.5 in
pres.author = "Viraj Nathany";
pres.title = "Job Application Assistant — Product Challenge";
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
const C = pres.SchemeColor;
const W = 13.333, M = 0.75;

// ---------------------------------------------------------------- layouts
pres.defineSlideMaster({
  title: "Dark",
  background: { color: C.text1 },
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: M, y: 1.6, w: 8, h: 0.4, fontSize: 13, bold: true, color: C.accent1, charSpacing: 3, margin: 0, align: "left" }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: M, y: 2.1, w: 11, h: 2.0, fontSize: 54, bold: true, color: C.background1, valign: "top", margin: 0, align: "left" }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: M, y: 4.3, w: 9.5, h: 1.2, fontSize: 20, color: C.accent4, valign: "top", margin: 0, align: "left" }, text: "" } },
    { placeholder: { options: { name: "byline", type: "body", x: M, y: 6.3, w: 9, h: 0.4, fontSize: 13, color: C.accent5, margin: 0, align: "left" }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "Light Title",
  background: { color: C.background1 },
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: M, y: 1.6, w: 8, h: 0.4, fontSize: 13, bold: true, color: C.accent2, charSpacing: 3, margin: 0, align: "left" }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: M, y: 2.1, w: 11, h: 2.0, fontSize: 54, bold: true, color: C.text1, valign: "top", margin: 0, align: "left" }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: M, y: 4.3, w: 9.5, h: 1.2, fontSize: 20, color: C.text2, valign: "top", margin: 0, align: "left" }, text: "" } },
    { placeholder: { options: { name: "byline", type: "body", x: M, y: 6.3, w: 9, h: 0.4, fontSize: 13, color: C.accent5, margin: 0, align: "left" }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "Content",
  background: { color: C.background1 },
  slideNumber: { x: W - M - 0.5, y: 6.95, w: 0.5, h: 0.3, fontSize: 10, color: C.accent5, align: "right" },
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: M, y: 0.55, w: 9, h: 0.3, fontSize: 11, bold: true, color: C.accent2, charSpacing: 3, margin: 0, align: "left" }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: M, y: 0.9, w: W - 2 * M, h: 0.85, fontSize: 32, bold: true, color: C.text1, valign: "top", margin: 0, align: "left" }, text: "" } },
    { placeholder: { options: { name: "note", type: "body", x: M, y: 6.95, w: 10.5, h: 0.3, fontSize: 10, color: C.accent5, margin: 0, align: "left" }, text: "" } },
  ],
});

let n = 0;
function content(kicker, title, note) {
  const s = pres.addSlide({ masterName: "Content", sectionTitle: SECTION });
  s.addText(kicker.toUpperCase(), { placeholder: "kicker" });
  s.addText(title, { placeholder: "title" });
  if (note) s.addText(note, { placeholder: "note" });
  n++;
  return s;
}
const T = (s, text, o) => s.addText(text, Object.assign({ isTextBox: true, margin: 0, fontFace: THEME.bodyFontFace, color: C.text1, valign: "top" }, o));
const line = (s, x, y, w, h, color) => s.addShape(pres.shapes.LINE, { x, y, w, h, line: { color: color || C.accent4, width: 1 }, objectName: "rule" });
let SECTION = "";

// ================================================================= 1. TITLE
SECTION = "Opening"; pres.addSection({ title: SECTION });
{
  const s = pres.addSlide({ masterName: "Light Title", sectionTitle: SECTION });
  s.addText("PRODUCT CHALLENGE", { placeholder: "kicker" });
  s.addText("Job Application Assistant", { placeholder: "title" });
  s.addText("It finds the roles, writes the first draft and fills the forms. I review everything and press Submit.", { placeholder: "body" });
  s.addText("Viraj Nathany  ·  Fall 2026", { placeholder: "byline" });
  s.addNotes("Introduce yourself. One sentence on what you built and why: you were applying across five countries and spending most of your time retyping the same information instead of choosing roles.");
}

// ================================================================= 2. PROBLEM
{
  const s = content("The problem", "Most of applying is retyping, not deciding",
    "Figures from my own application tracker, Oct 14 – Nov 9, 2026.");
  T(s, "As an international student recruiting for 2027 roles in five countries, each application meant:", { x: M, y: 2.05, w: 5.4, h: 0.9, fontSize: 18, color: C.text2 });
  const steps = ["Upload a résumé, then retype it because the portal misread it",
    "Answer the same visa, start-date and relocation questions again",
    "Create a new account on a new portal",
    "Find out later that the posting had already closed"];
  T(s, steps.map((t, i) => ({ text: t, options: { bullet: { type: "number" }, breakLine: i < steps.length - 1, paraSpaceAfter: 10 } })),
    { x: M, y: 3.0, w: 5.4, h: 3.2, fontSize: 17 });
  const stats = [["5", "countries, each with its own visa answers"], ["31 of 92", "postings in my queue had closed within about two weeks"], ["1,321", "postings the tool screened for me in four weeks"]];
  stats.forEach(([big, small], i) => {
    const y = 2.05 + i * 1.55;
    T(s, big, { x: 7.3, y, w: 5.3, h: 0.8, fontSize: 44, bold: true, fontFace: THEME.headFontFace, color: i === 1 ? C.accent2 : C.text1 });
    T(s, small, { x: 7.3, y: y + 0.78, w: 5.3, h: 0.5, fontSize: 15, color: C.text2 });
    if (i < 2) line(s, 7.3, y + 1.38, 5.3, 0);
  });
  s.addNotes("Speak from experience. The pain is not deciding where to apply, it is the repeated data entry and the dead postings. The 31 of 92 number comes from the daily check the tool now runs.");
}

// ================================================================= 3. PRODUCT
SECTION = "The product"; pres.addSection({ title: SECTION });
{
  const s = content("The product", "Five steps, one routine",
    "Steps 1–4 run on their own each morning at 7 AM. Step 5 runs when I choose to apply.");
  const flow = [["Find", "Reads public job boards at 111 companies in the US, UK, Singapore, India and UAE."],
    ["Score", "Rates fit from 0–100 and flags visa blockers by country before I spend time on a role."],
    ["Write", "Drafts a cover letter and answers from my profile. A fact-checker blocks anything not in it."],
    ["Track", "Drops closed postings and reads my inbox for assessments, interviews and rejections."],
    ["Fill", "Opens the application, fills what it knows and asks me in a side chat. I press Submit."]];
  const cw = (W - 2 * M - 4 * 0.3) / 5;
  flow.forEach(([h, d], i) => {
    const x = M + i * (cw + 0.3);
    T(s, String(i + 1).padStart(2, "0"), { x, y: 2.6, w: cw, h: 0.5, fontSize: 14, bold: true, color: C.accent2 });
    line(s, x, 3.15, cw, 0, HEX.dk1);
    T(s, h, { x, y: 3.35, w: cw, h: 0.6, fontSize: 26, bold: true, fontFace: THEME.headFontFace });
    T(s, d, { x, y: 4.05, w: cw, h: 2.4, fontSize: 16, color: C.text2 });
  });
  s.addNotes("Walk left to right. Emphasise the split: the boring work runs automatically every morning; the judgement calls (which role, what to submit) stay with you.");
}

// ================================================================= 4. DEMO
{
  const s = content("Demo", "What it looks like", "Left: my live dashboard. Right: the apply chat, shown with sample data.");
  s.addImage({ path: "img/dashboard.png", x: M, y: 2.1, w: 5.04, h: 3.15, objectName: "dashboard screenshot", altText: "Dashboard showing 48 applied, 69 ready to send, next jobs and weekly chart" });
  s.addImage({ path: "img/apply.png", x: W - M - 6.22, y: 2.1, w: 6.22, h: 3.15, objectName: "apply screenshot", altText: "Job application form filled automatically, with an assistant chat docked on the right" });
  T(s, "Each morning: what's next, how many are out, and what my inbox needs.", { x: M, y: 5.5, w: 5.04, h: 0.8, fontSize: 15, color: C.text2 });
  T(s, "When I apply: the form fills in, and the chat tells me what is left for me.", { x: W - M - 6.22, y: 5.5, w: 6.22, h: 0.8, fontSize: 15, color: C.text2 });
  s.addNotes("This is where to switch to the live screen share or play the 40-second demo video. Show the dashboard, click Start applying, let the form fill, answer one question in the chat, stop at the review page.");
}

// ================================================================= 5. TRACTION
{
  const s = content("Results so far", "Four weeks of real use",
    "My own tracker, Oct 14 – Nov 9, 2026. One user (me); not yet tested with others.");
  const st = [["1,321", "postings screened"], ["205", "cover letters drafted"], ["48", "applications submitted"], ["27", "companies"], ["83", "answers it learned and reuses"]];
  const cw = (W - 2 * M) / 5;
  st.forEach(([big, small], i) => {
    const x = M + i * cw;
    T(s, big, { x, y: 2.6, w: cw - 0.2, h: 1.1, fontSize: 52, bold: true, fontFace: THEME.headFontFace, color: i === 2 ? C.accent2 : C.text1 });
    T(s, small, { x, y: 3.75, w: cw - 0.25, h: 0.8, fontSize: 16, color: C.text2 });
  });
  line(s, M, 5.0, W - 2 * M, 0);
  T(s, "The honest limit: these numbers prove it works for one applicant. Whether it saves other students time is the next thing to test.", { x: M, y: 5.25, w: 10.5, h: 0.9, fontSize: 17, italic: true, color: C.text1 });
  s.addNotes("Keep this factual. Saying the limitation out loud builds credibility and sets up the next-steps slide.");
}

// ================================================================= 6. BUSINESS MODEL
SECTION = "Competitiveness"; pres.addSection({ title: SECTION });
{
  const s = content("Business Model Canvas (Unit 1)", "Who it is for and how it would earn",
    "Cost estimate: about 7,000 input and 3,000 output tokens per cover letter at published model API prices (Oct 2026).");
  const cells = [
    ["Customer segment", "International students and new graduates applying to many large employers through online portals"],
    ["Value proposition", "Hours back each week, fewer form errors, visa-aware filtering, and the applicant still presses Submit"],
    ["Channels", "University career centres and student groups, LinkedIn demos, word of mouth among classmates"],
    ["Revenue", "Subscription: $5 a month for search and form filling, $10 a month with cover letters, capped usage"],
    ["Key costs", "AI drafting (about $2–5 per active user a month), hosting, keeping portal connectors working, support"],
    ["Key resources", "Portal connectors, each user's profile and saved-answer library, the daily automated routine"]];
  const cw = (W - 2 * M - 2 * 0.3) / 3, ch = 2.05;
  cells.forEach(([h, d], i) => {
    const x = M + (i % 3) * (cw + 0.3), y = 2.0 + Math.floor(i / 3) * (ch + 0.3);
    s.addShape(pres.shapes.RECTANGLE, { x, y, w: cw, h: ch, fill: { color: C.background2 }, line: { color: C.background2 }, objectName: "cell" });
    T(s, h.toUpperCase(), { x: x + 0.25, y: y + 0.25, w: cw - 0.5, h: 0.3, fontSize: 11, bold: true, charSpacing: 2, color: C.accent2 });
    T(s, d, { x: x + 0.25, y: y + 0.65, w: cw - 0.5, h: ch - 0.85, fontSize: 15 });
  });
  s.addNotes("Only the boxes that matter. The cost line is an estimate from the measured size of a real cover-letter request; say it is an estimate.");
}

// ================================================================= 7. STEEP
{
  const s = content("STEEP", "Three shifts make this possible now",
    "Evidence column: my own application data and the countries I recruit in. Add published sources for any market-wide claims you cite aloud.");
  const rows = [["Technological", "AI can now read a web page, fill a form and write a tailored draft reliably enough for everyday use.", "I built the product with no coding background, in four weeks."],
    ["Social", "Students apply to far more roles per cycle, often across countries, through the same few portals.", "48 applications to 27 companies in 4 weeks, in 5 countries."],
    ["Political", "Work-visa rules differ by country, so the right answer to the same question changes from form to form.", "My answers differ for the US, UK, Singapore, India and UAE."]];
  T(s, [{ text: "Shift", options: { bold: true } }], { x: M, y: 2.05, w: 2.3, h: 0.3, fontSize: 12, color: C.accent5 });
  T(s, "What changed", { x: M + 2.6, y: 2.05, w: 5.3, h: 0.3, fontSize: 12, bold: true, color: C.accent5 });
  T(s, "Evidence", { x: M + 8.2, y: 2.05, w: 3.6, h: 0.3, fontSize: 12, bold: true, color: C.accent5 });
  rows.forEach(([a, b, c], i) => {
    const y = 2.5 + i * 1.4;
    line(s, M, y, W - 2 * M, 0, HEX.dk1);
    T(s, a, { x: M, y: y + 0.2, w: 2.3, h: 0.5, fontSize: 22, bold: true, fontFace: THEME.headFontFace });
    T(s, b, { x: M + 2.6, y: y + 0.22, w: 5.3, h: 1.1, fontSize: 15 });
    T(s, c, { x: M + 8.2, y: y + 0.22, w: 3.6, h: 1.1, fontSize: 15, color: C.text2 });
  });
  s.addNotes("You only need the relevant STEEP elements. Technological is the big one: AI agents that can operate a browser. Social and political explain why international students feel the pain most.");
}

// ================================================================= 8. S-CURVE
{
  const s = content("S-Curve", "Applying is jumping to a new curve",
    "Illustrative curves; positions reflect my reading of where each approach sits today.");
  const xs = Array.from({ length: 21 }, (_, i) => i);
  const logistic = (x, mid, k, top) => +(top / (1 + Math.exp(-k * (x - mid)))).toFixed(2);
  s.addChart(pres.charts.LINE, [
    { name: "Manual forms and autofill", labels: xs.map(String), values: xs.map(x => logistic(x, 5, 0.9, 55)) },
    { name: "AI agents that apply with you", labels: xs.map(String), values: xs.map(x => logistic(x, 14, 0.75, 100)) },
  ], {
    x: M, y: 2.0, w: 7.6, h: 4.6, chartColors: [HEX.accent5, HEX.accent1], lineSize: 3, lineDataSymbol: "none",
    showLegend: true, legendPos: "b", legendFontSize: 12, legendFontFace: "+mn-lt", legendColor: HEX.dk2,
    catAxisHidden: false, catAxisLabelColor: HEX.accent5, catAxisLabelFontSize: 1, catAxisLineShow: true, catAxisLineColor: HEX.accent4,
    valAxisHidden: true, valGridLine: { style: "none" }, catGridLine: { style: "none" },
    showCatAxisTitle: true, catAxisTitle: "Time and effort invested", catAxisTitleFontSize: 12, catAxisTitleColor: HEX.dk2, catAxisTitleFontFace: "+mn-lt",
    showValAxisTitle: true, valAxisTitle: "Performance", valAxisTitleFontSize: 12, valAxisTitleColor: HEX.dk2, valAxisTitleFontFace: "+mn-lt",
    objectName: "s-curve chart",
  });
  const notes = [["Old curve is flattening", "Autofill extensions are free and mature. Each new feature adds little: they still cannot fix a misread résumé or judge fit."],
    ["New curve is early", "Agents that read the page, check facts and hand control back are just starting to climb."],
    ["Where this sits", "Early on the new curve. Performance is rising fast, and the leaders are not settled yet."]];
  notes.forEach(([h, d], i) => {
    const y = 2.1 + i * 1.5;
    T(s, h, { x: 8.9, y, w: 3.7, h: 0.4, fontSize: 17, bold: true, color: i === 2 ? C.accent2 : C.text1 });
    T(s, d, { x: 8.9, y: y + 0.42, w: 3.7, h: 1.0, fontSize: 14, color: C.text2 });
  });
  s.addNotes("The old curve (typing, then browser autofill) has matured. The new curve is agents that act on the page with you. Being early on a new curve is an opportunity and a risk: no one has won it yet.");
}

// ================================================================= 9. FIVE FORCES
{
  const s = content("Five Forces", "A tough industry, so the product has to stand apart",
    "Competitor examples: free browser autofill extensions and paid auto-apply services.");
  const boxes = [
    ["Rivalry", "High", "Free autofill extensions and auto-apply bots compete for the same students.", M + 4.05, 3.45],
    ["New entrants", "High", "AI makes building a basic version cheap. I built mine in four weeks.", M + 4.05, 1.95],
    ["Substitutes", "Medium", "Applying by hand, career-centre help, recruiters and referrals.", M + 4.05, 4.95],
    ["Buyer power", "High", "Students are price-sensitive and can switch to free tools in minutes.", M + 8.1, 3.45],
    ["Supplier power", "Medium", "AI model providers set costs; job portals can change pages or block automation.", M, 3.45]];
  const bw = 3.75, bh = 1.3;
  boxes.forEach(([h, lvl, d, x, y]) => {
    const center = h === "Rivalry";
    s.addShape(pres.shapes.RECTANGLE, { x, y, w: bw, h: bh, fill: { color: center ? C.text1 : C.background2 }, line: { color: center ? C.text1 : C.background2 }, objectName: h });
    T(s, [{ text: h + "  ", options: { bold: true, fontFace: THEME.headFontFace, fontSize: 17 } },
          { text: lvl.toUpperCase(), options: { bold: true, fontSize: 11, color: lvl === "High" ? C.accent1 : C.accent5 } }],
      { x: x + 0.2, y: y + 0.15, w: bw - 0.4, h: 0.4, color: center ? C.background1 : C.text1 });
    T(s, d, { x: x + 0.2, y: y + 0.55, w: bw - 0.4, h: 0.7, fontSize: 13, color: center ? C.accent4 : C.text2 });
  });
  s.addNotes("Be honest: on most forces this is a hard market. That is why the next two slides matter — what is hard to copy, and how the product earns loyalty.");
}

// ================================================================= 10. VRIO
{
  const s = content("VRIO", "The bundle is harder to copy than any single feature",
    "V = valuable, R = rare, I = costly to imitate, O = organised to capture it.");
  const head = ["Resource", "V", "R", "I", "O", "Implication"].map((t, i) => ({ text: t, options: { bold: true, color: HEX.lt1, fill: { color: HEX.dk1 }, align: i > 0 && i < 5 ? "center" : "left" } }));
  const Y = "Yes", N = "No";
  const data = [
    ["Fact-checked writing from my own profile", Y, N, N, Y, "Competitive parity"],
    ["Never submits or types passwords (trust)", Y, N, N, Y, "Competitive parity"],
    ["Portal know-how: fixing what Workday misreads", Y, Y, "Partly", Y, "Temporary advantage"],
    ["Each user's saved-answer library (83 for me)", Y, Y, Y, Y, "Sustained advantage"]];
  const rows = [head].concat(data.map(r => r.map((t, i) => ({ text: t, options: {
    align: i > 0 && i < 5 ? "center" : "left", bold: i === 5 && t.startsWith("Sustained"),
    color: (t === Y && i > 0 && i < 5) ? HEX.accent3 : (t === N ? HEX.accent5 : (i === 5 && t.startsWith("Sustained") ? HEX.accent2 : HEX.dk1)) } }))));
  s.addTable(rows, { x: M, y: 2.05, w: W - 2 * M, colW: [4.6, 0.8, 0.8, 0.9, 0.8, 3.93], fontSize: 15, fontFace: THEME.bodyFontFace,
    border: { type: "solid", pt: 0.75, color: HEX.accent4 }, rowH: 0.62, valign: "middle", margin: 0.1, objectName: "VRIO table" });
  T(s, "Any one feature can be copied. The saved answers grow with every application, so switching tools means starting over.", { x: M, y: 5.6, w: 11.5, h: 0.8, fontSize: 17, italic: true });
  s.addNotes("Walk the table top to bottom: the obvious features are parity; the portal know-how took weeks of fixing real Workday pages; the personal answer library is the real moat because it compounds and creates switching costs.");
}

// ================================================================= 11. PRODUCT COMPETITIVENESS
{
  const s = content("Product competitiveness", "How it wins and keeps users", null);
  const q = [["Quality, as first users define it", "Pilot with 10 classmates. Measure minutes per application and how many fields they still retype."],
    ["Complements", "Works alongside career-centre job lists, referrals and résumé reviews: paste any job link and it joins the queue."],
    ["Network effects", "Each user teaches it a portal's quirks, such as question wording and dropdown options, so the next user at that company starts ahead."],
    ["Human instinct", "Control: you press Submit. Progress: a weekly count and a clear next step. Loss aversion: alerts before deadlines and closed postings."]];
  const cw = (W - 2 * M - 0.5) / 2, ch = 1.95;
  q.forEach(([h, d], i) => {
    const x = M + (i % 2) * (cw + 0.5), y = 2.05 + Math.floor(i / 2) * (ch + 0.35);
    line(s, x, y, cw, 0, HEX.dk1);
    T(s, h, { x, y: y + 0.2, w: cw, h: 0.5, fontSize: 21, bold: true, fontFace: THEME.headFontFace });
    T(s, d, { x, y: y + 0.75, w: cw, h: 1.15, fontSize: 15, color: C.text2 });
  });
  s.addNotes("Tie each box to a design choice already in the product: never-submit is the control instinct; the dashboard weekly count is progress; the closed-posting check is loss aversion.");
}

// ================================================================= 12. RISKS + NEXT
SECTION = "Close"; pres.addSection({ title: SECTION });
{
  const s = content("Risks and next steps", "What could stop it, and what I would do next", null);
  const left = ["Job portals change their pages or block automation", "Terms of service on some sites limit automated use", "Holding other people's résumés and visa details safely", "AI drafts that sound generic"];
  const right = ["Pilot with 10 international students this cycle", "Measure minutes saved per application, not features shipped", "Package it as a desktop app so data stays on each user's computer", "Keep the human Submit step, even if it costs some speed"];
  [["Risks", left, C.text1], ["Next steps", right, C.accent2]].forEach(([h, items, col], k) => {
    const x = M + k * 6.15;
    T(s, h, { x, y: 2.05, w: 5.5, h: 0.5, fontSize: 22, bold: true, fontFace: THEME.headFontFace, color: col });
    line(s, x, 2.65, 5.5, 0, HEX.dk1);
    T(s, items.map((t, i) => ({ text: t, options: { bullet: true, breakLine: i < items.length - 1, paraSpaceAfter: 12 } })),
      { x, y: 2.9, w: 5.5, h: 3.4, fontSize: 17 });
  });
  s.addNotes("Close the analysis honestly. The desktop-app point answers the privacy risk directly.");
}

// ================================================================= 13. CLOSING
{
  const s = pres.addSlide({ masterName: "Dark", sectionTitle: SECTION });
  s.addText("THE POINT", { placeholder: "kicker" });
  s.addText("Spend the time choosing roles, not retyping them", { placeholder: "title" });
  s.addText("Thank you.", { placeholder: "body" });
  s.addText("Viraj Nathany  ·  Finance & Business Analytics, Class of 2027", { placeholder: "byline" });
  s.addNotes("End on the one-line takeaway. Invite questions.");
}

(async () => {
  const out = "Product_Challenge_Job_Assistant.pptx";
  await pres.writeFile({ fileName: out });
  await applyTheme(out, THEME);
  console.log("✓", out);
})();
