# Job Application Assistant

Finds entry-level analyst and program jobs in the **USA, UK, Singapore, India and the UAE**, scores how well each one fits you, writes a tailored cover letter for the good ones, and keeps everything in an Excel tracker. It can also fill in application forms for you. **You always click Submit yourself.**

> **Hard limits (built in):** it never clicks the final Submit button, never solves CAPTCHAs, never creates accounts and never types passwords. At those points it stops and hands control to you.

---

## 1. Where things live

The app lives in **`~/Projects/job-assistant`**. Your original CV folder is never touched.

```
job-assistant/
├── jobs                   ← the command you run:  ./jobs run | ./jobs status | ./jobs apply
├── setup.command          ← one-time setup (double-click in Finder)
├── job_tracker.xlsx       ← YOUR TRACKER (open in Excel)
├── my_data/               ← everything about you — edit these
│   ├── profile.yaml       ← single source of truth: your facts, GPA, visa status, standard answers
│   ├── settings.yaml      ← knobs: score thresholds, search words, keyword lists
│   ├── companies.csv      ← companies to search (open in Excel to add/remove)
│   ├── inbox.txt          ← paste job links here, one per line
│   ├── resumes/           ← resume PDF(s) used for uploads
│   └── style_examples/    ← your past cover letters (teach tone only, never facts)
├── applications/          ← one folder per prepared job (cover letter, answers, fact check)
├── backups/               ← automatic tracker backups (last 30 kept)
├── logs/                  ← what each run looked at and why it skipped things
└── assistant/             ← the program itself (you never need to open this)
```

**Private by design:** your profile, resumes, tracker, applications, logs and browser logins are listed in `.gitignore`, so they are **never uploaded to GitHub**. Only the program code is.

---

## 2. One-time setup

1. **Python** is already installed on your Mac (3.12). ✅
2. **Install the app's helpers:** in Finder, open `~/Projects/job-assistant` and double-click **`setup.command`**. (If macOS blocks it: right-click → Open.) It's already been run once for you.
3. **Sign in to Claude Code** (used to write cover letters). Open Terminal and run:
   ```bash
   ~/.local/bin/claude
   ```
   Type `/login`, sign in in the browser window, then type `/exit`. You only need to do this again if it signs you out.
4. **Open in VS Code:** VS Code → File → Open Folder… → `job-assistant`.

## 3. How to run things

**In VS Code (easiest):** menu **Terminal → Run Task…** → pick **Jobs: run**, **Jobs: status** or **Jobs: apply**.

**Or in Terminal:**
```bash
cd ~/Projects/job-assistant
```
then one of:
```bash
./jobs run
```
```bash
./jobs status
```
```bash
./jobs apply
```

> ⚠️ **Close `job_tracker.xlsx` in Excel before `run` or `apply`.** If it's open, the assistant waits and asks you to close it, so it never writes over your unsaved changes.

---

## 4. What `run` does (no input needed)

1. **Backs up** the tracker into `backups/`.
2. **Finds jobs** on the public job boards of every company in `companies.csv` where `Active = Yes` (Greenhouse, Lever, Ashby, SmartRecruiters, Workday), plus any links in `inbox.txt`. It **never** reads LinkedIn, Handshake, Indeed or Glassdoor.
3. **Keeps only** full-time, entry-level / new-grad / analyst / program roles in your five countries. Internships, senior roles and engineering jobs are dropped. Jobs asking for **5+ years** are dropped. **3–4 years** are kept with a blocker flag. Anything already in the tracker is skipped.
4. **Scores fit (0–100)** with a one-line reason. These are transparent rules, not AI:

   | Part | Points | What it looks at |
   |---|---|---|
   | Role match | up to 35 | Is it a rotational/graduate program or a finance/business/data analyst role? |
   | Entry level | up to 20 | "New grad", "2027", "entry level" vs. years of experience asked |
   | Your skills | up to 25 | Excel, Power BI, Power Query, modeling, dashboards, commodities… in the posting |
   | Domain | up to 10 | Commodities, energy, markets, consulting, analytics… |
   | Location | 10 | It's in one of your five markets |
   | Skill gaps | minus up to 12 | Mentions SQL / Python / Tableau / VBA |

5. **Flags hard blockers**, based on *your* visa situation in that country:
   - It reads the `work_authorization` section of `profile.yaml` for each country. If you can work there now but will need sponsorship later (e.g. on OPT), "no sponsorship now or in the future" and "citizens only / clearance" are blockers. "Must be authorized to work here" alone is **not**.
   - Where you're a citizen, sponsorship never blocks.
   - **UK / Singapore / UAE:** "no sponsorship", "must already have the right to work", "Singaporeans only" or "UAE nationals only / Emiratisation" are blockers. If the posting says sponsorship *is* available, that's noted.
   - **Everywhere:** 3+ years required, or a graduate degree (Master's / MBA / PhD) required.
6. **Finds the deadline** if the posting states one, and **picks your resume** (from the `resumes:` list in your profile).
7. **Tailors** every job scoring **60+ with no blockers**. Claude Code drafts a cover letter and short answers using **only** facts in `profile.yaml`. Then an automatic **fact-checker** re-reads the draft:
   - Any number not in your profile or the posting, any tool you don't have (SQL, Python…), "junior", or the wrong GPA fails the check. The job stays **Found** with a note pointing to `fact_check.txt`.
   - If the check passes, the job becomes **Prepared**.
   - At most `max_drafts_per_run` (12) are written per run. The rest are drafted automatically next time.
8. **Detects the portal** (Workday, Greenhouse, Taleo…). If it needs an account (Workday, Taleo, iCIMS…), the account is added to the **Accounts** tab.
9. **Writes to Excel.** On each country tab where there are new jobs: a blank row, a bold shaded **"Update (MM/DD/YY)"** row, then the new jobs (best score first).
10. **Prints a summary:** new jobs, how many were prepared, top matches, and **Accounts to create** with direct sign-up links.

### What's in each `applications/<Company>_<Role>/` folder
| File | What it is |
|---|---|
| `<Your_Name>_Cover_Letter_<Company>.pdf` | The letter `apply` uploads |
| `…Cover_Letter_<Company>.docx` | Editable copy. If you edit it, File → Save As → PDF over the PDF |
| `answers.txt` | Drafted short answers + your standard answers (sponsorship, start date…) |
| `fact_check.txt` | What the checker verified or flagged. **Read this first** |
| `job_posting.txt` | Saved copy of the posting (in case it's taken down) |
| `job.json` | Details `apply` needs. Don't edit |

## 5. `status`

Shows counts by status and country, every deadline in the next 7 days (red = 3 days or less), and which Prepared jobs are still waiting on a portal account. It only reads the tracker and never changes it.

## 6. `apply` — you click Submit, it does the rest

```bash
./jobs apply
```
Or only certain jobs:
```bash
./jobs apply --only "Citi"
```

**Close the tracker in Excel first.** `apply` updates it after each submission.

It goes through every job with **Status = Prepared**, earliest deadline first, in a **visible Chrome window** with its own profile (`browser_profile/`), so you stay logged in between runs. For each job:

1. It shows the job in the terminal and asks **"Ready to open this application?"**. Press **Enter**, type **s** to skip, or **q** to stop for today.
2. It opens the application. Cookie banners are always **declined**, never accepted.
3. **Sign-in pages:** it stops. You sign in, or click **Create Account** using the email in your profile and a password you choose. It never types passwords. Press Enter, and it offers to mark that account "Yes" on the Accounts tab.
4. It fills every field it's confident about, using only `profile.yaml` and that job's `answers.txt`:
   - name, contact details and location (dropdowns must match every word, so it never picks the wrong city with the same name)
   - school, degree, major, GPA and graduation date
   - work-authorization answers for **that** country, from your profile
   - start date, relocation, how you heard about the job, employer and title
   - your resume and the job's cover-letter PDF
   - drafted short answers, wherever the question matches
5. **Dropdowns are read back after choosing.** A field only counts as "filled" if the choice actually shows on screen.
6. **Always left for you:** demographic (EEO) questions, terms and consent boxes, CAPTCHAs, and anything it isn't sure about. These are listed in the terminal.
7. **Workday (multi-page):** it goes step by step and clicks **Save and Continue** between pages. It pauses on:
   - **My Experience**: it first makes Work Experience and Education match your profile. It fixes entries Workday read wrongly, adds missing ones, and flags (never deletes) entries that aren't in your profile. Then it pauses for you to review;
   - **Voluntary Disclosures / Self-Identify**, which are yours to answer;
   - any page with errors or required fields it couldn't fill.
8. **It stops before the final Submit.** It's built to refuse to click any Submit / Send / Finish button. You review everything and click Submit yourself.
9. Press Enter, then type the word **submitted** (only once you've seen the company's confirmation). The job becomes **Submitted** with today's date, and it moves to the next one. Anything else keeps it Prepared.
10. At the very end it asks before closing Chrome, so it never closes a window you're still using.

**Tip:** keep `applications/<job>/answers.txt` open. Any question it couldn't match can be copy-pasted from there.

---

## Daily routine (automatic, 7:00 AM)

Every morning at **7:00 AM** (or when your Mac next wakes) the assistant runs `./jobs daily` by itself:

1. Copies in your latest resume / transcript from the CV folder if you changed them.
2. `run` — checks every company for new jobs and writes up to 12 cover letters.
3. `inbox` — reads the last few days of job emails from the **Mail app** (read-only) and lists suggested tracker updates. **Nothing is changed** until you say so.
4. Rebuilds the **To Do** tab (first tab of `job_tracker.xlsx`) and the **"Job To-Do"** note in Apple Notes, then shows a Mac notification.

**To Do sections:** emails that need you · action items (assessments, verifications) · deadlines this week · ready to apply · waiting on you (on hold / to do) · pipeline counts.

**Widget:** right-click the desktop → **Edit Widgets** → **Notes** → add the *Single Note* widget → choose **Job To-Do** (folder *Job Search*).

**Change or stop it:** edit `HOUR`/`MINUTE` in `schedule_daily.command` and double-click it; to stop: `./schedule_daily.command off`.
Run it by hand any time: `./jobs daily` (full) or `./jobs todo` (just rebuild the To Do tab + note, a few seconds).
Logs: `logs/daily.log`.

**Email updates:** the To Do lists them numbered. Apply the ones you agree with:
```bash
./jobs inbox --apply 1,3
```
(or just tell Claude "apply inbox 1 and 3"). Rejections/interviews change **Status**; assessments add an **ACTION** note (with due date) that shows in `status` and the To Do.

## 7. The Excel tracker

| Tab | What it is |
|---|---|
| **To Do** | Your daily to-do (rebuilt every morning) — emails, action items, deadlines, ready to apply |
| **Dashboard** | Live counts by status × country and program type × country, deadlines in the next 7 days, accounts still to create |
| **Due Soon** | Open jobs with deadlines in the next 7 days. *Rebuilt every run, so don't edit it* |
| **USA / UK / Singapore / India / Dubai** | Your jobs (the Dubai tab covers the whole UAE) |
| **Accounts** | One row per portal account you need. **Change "Account Created" to Yes** once you've made it |

**Columns:** Company, Role, Program Type, Location, Link, Date Found, Deadline, Fit Score, Blockers, Resume Version, Portal, Account Needed, Status, Date Submitted, Notes. Two hidden columns at the end (**Job ID**, **Account Key**) are how the assistant recognises rows. Don't delete them.

**Status flow:** Found → Prepared → Submitted → Interview → Offer / Rejected / Skipped (dropdown).

**Highlighting:** rows turn **red** when the deadline is 3 days away or less and the job isn't submitted yet. Fit Score is shaded red → yellow → green.

**Account Needed** updates by itself: it's a formula that checks the Accounts tab, so it flips to "No" as soon as you mark that account "Yes".

### Your edits are safe
- The assistant **never rewrites existing rows**. It only adds rows at the bottom.
- The only cells it ever changes are **Status** (Found → Prepared after drafting, Prepared → Submitted after `apply`) and **Date Submitted**. If you've changed a Status yourself (e.g. to Skipped), it leaves that row alone.
- It finds columns **by header name**, so you can move or add columns. Just don't rename the headers.
- Fill in Notes, Interview, Offer and so on freely.
- Avoid adding charts or pivot tables *inside* this workbook (the Python Excel library can drop them when saving). Instead, build analysis in a **separate workbook** that pulls from `job_tracker.xlsx` with **Power Query** (Data → Get Data → From File → From Workbook).

---

## 8. Everyday tasks

**Add a job you found yourself:** paste its link into `my_data/inbox.txt` (one per line), then `./jobs run`. For LinkedIn / Handshake jobs, click Apply there and paste the **company's** link instead.

**Add a company to search:** open `my_data/companies.csv` in Excel and add a row:
- **Workday:** open their careers page and copy the address up to the site name, e.g. `https://citi.wd5.myworkdayjobs.com/2`. ATS = `Workday`.
- **Greenhouse:** the word after `greenhouse.io/` in a job link, e.g. `stripe`. ATS = `Greenhouse`.
- **Lever:** the word after `jobs.lever.co/`. **Ashby:** the word after `jobs.ashbyhq.com/`. **SmartRecruiters:** the word after `jobs.smartrecruiters.com/`.
- Firms with their own portals (Goldman Sachs, JPMorgan, Big 4, MBB, Trafigura…) are listed with `Active = No`. Use `inbox.txt` for those.

**Update a fact (new GPA, new job, new skill):** edit `my_data/profile.yaml`. Every future letter uses it.

**Add more resume versions later:** put the PDF in `my_data/resumes/` and add a block to `resumes:` in `profile.yaml`:
```yaml
  - name: Commodities
    file: resumes/Resume_Commodities.pdf
    use_for_keywords: [commodit, trading, energy, metals, middle east]
```

**Change how picky it is:** in `my_data/settings.yaml`: `fit_score_to_tailor` (60), `record_min_score` (50), `max_years_to_record` (4), `max_drafts_per_run` (12).

**Re-check jobs it skipped before** (e.g. after changing settings):
```bash
./jobs run --recheck
```

**Test on a few companies only:**
```bash
./jobs run --only "Citi,Stripe" --no-draft
```

**Restore the tracker:** copy the newest file from `backups/` over `job_tracker.xlsx`.

---

## 9. GitHub + VS Code

The code can live in a **private** GitHub repo. Your personal files never go there (see `.gitignore`). Setup steps are added once we connect it together.

## 10. Troubleshooting

| You see | Do this |
|---|---|
| "Claude Code is signed out" | Terminal → `~/.local/bin/claude` → `/login`. Letters are drafted on the next run |
| "job_tracker.xlsx is open in Excel" | Save and close Excel, then press Enter |
| "Tab 'USA' is missing column(s)…" | You renamed a header. Rename it back, or restore from `backups/` |
| "⚠ Company: couldn't read board" | That company changed its job site. Fix its Board in `companies.csv` or set Active = No |
| Too many / too few jobs | Adjust `settings.yaml` (see above) |


## Apply page (chat docked inside Chrome)

**From your dashboard:** click **▶ Start applying** (or **▶ Apply** next to one job). The Apply page opens on
your Mac and starts. Chrome opens with my chat **docked on the right of the page** — answer me there with
buttons (*Continue · Skip this job · Quit · Yes/No · I submitted it*). Hide/show it with ⟩.

**One-time setup** so the button always works: double-click **apply_server_at_login.command** — it keeps the
Apply page available at http://127.0.0.1:8787 and starts by itself when you log in
(`./apply_server_at_login.command off` turns it off). Without it, double-click **Apply.command** first.

Only works on your Mac (nothing is reachable from the internet). The one-click start only works when the click
comes from your own dashboard. Same rules as always: I never click Submit, never type passwords, never solve
CAPTCHAs. While I'm filling a form, the panel lets clicks pass through to the page underneath.
