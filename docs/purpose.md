# App Tracker: purpose

*Approved by Jordan, section by section, during step 1 of the rebuild.*

## 1. Problem

Students applying to many internships at once track them in spreadsheets, and the spreadsheet fails in three ways:

1. **It's hard to read, so it gets abandoned.** As rows pile up, the sheet becomes hard to scan. Updating it feels like a chore, and eventually it's closed for good. *(Most important.)*
2. **Adding an application is slow.** Every field is typed by hand, so applications go unlogged.
3. **Nothing reminds you.** A missed interview happened because nothing gave a warning beforehand.

A smaller pain: the resume is tailored for each application, and later it's hard to know which exact version was sent. This is worth handling simply. It is not a focus.

**What matters most:** the tracker has to stay pleasant to read and fast to add to. If it is, it keeps being used. A clean, well-aligned interface is part of the solution, not decoration.

**Tried before:** spreadsheets. Notion templates do better on readability and per-application pages, but they're still slow to fill in, keep no history, and give weak reminders.

## 2. User

**First user: Jordan**, searching for internships. The app has to carry Jordan's whole search without falling back to a spreadsheet.

**Next: other students** searching for internships.

**Later: full-time job seekers.** Same tracker, different shape:
- **No terms.** Internship searches are organized by term (the next one is next semester's). A full-time search is one continuous search.
- **Different focus.** For full-time seekers, resume tailoring and related tools matter more.

**Build order:** internship version first. The full-time version comes later on the same foundation.

**Onboarding survey:** a short survey when a new user signs up asks which version they want (internship or full-time) and is saved on their account. Until the full-time version exists, choosing it shows a "coming soon" note and starts the user in the internship version. Their answer also shows how much demand there is for full-time.

**What this means for the design:**
- **Applications belong to a "search", not directly to a term.** An internship search has a term and a full-time search doesn't. Built this way, adding full-time later needs no rewrite.
- **Scale: 400–500 applications per user per term.** The app has to stay readable and fast at that size, with grouping by stage, filters, search, bulk actions, and a short "needs attention" view.
- **Laptop first.** On a phone it must still work for quick checks and updates, but it isn't optimized there.
- **Multi-user from the start.** Each user only ever sees their own data.

## 3. Core jobs

The app has failed if any of these is missing. Each "done when" check becomes a test.

1. **Add an application fast.** *Done when:* pasting a job link fills in company, role and location, and saving takes under ~10 seconds.
2. **See where everything stands at a glance.** *Done when:* with 500 applications, the user can tell in seconds how many are in each stage and which ones need action.
3. **Move an application forward.** *Done when:* changing a stage takes one action, and the app keeps a dated history of every stage.
4. **Never miss an interview or assessment.** *Done when:* the user can set a date on an application and gets an **email reminder** before it, without having to open the app.

**Notes:**
- Reminders are sent by an email pipeline. The design is decided when it's built.
- Recording which resume was sent with each application is a later feature, not a core job.
- Importing from a spreadsheet (CSV) is undecided and will be revisited later.

## 4. Feature inventory

Every feature of the current app, with its decision for the rebuild.

**Keep** = in the first rebuild · **Change** = rebuilt differently · **Later** = after the core works · **Drop** = not coming back · **New** = not in the current app

### Core tracker
| Feature | Decision | Why |
|---|---|---|
| Group by season/term, archive old ones | Change | It becomes a "search" with a term (Section 2). |
| Six stages: Applied → Online assessment → Interviews → Offer / Rejected / Withdrawn | Keep | It covers the real process. |
| Stage history with dates | Keep | Core job 3. |
| Notes per application | Keep | Cheap and useful. |
| Search, stage filters, sorting | Keep | Needed at 500 applications. |
| Bulk change stage / archive | Keep | Needed at 500 applications. |
| Delete with a confirmation | Keep | Protects from a wrong click. Undo and the trash were dropped: a deleted application is really gone. |
| Duplicate detection (same company + role) | Keep | Easy to double-add at 500 applications. |
| Pipeline cards (stage counts) | Keep | Core job 2. |
| Three layouts: table, split inbox, cards | Change | Design one great main view first, then add others. |
| Company logos | Later | Polish. |
| Unfinished new application saved as a draft | Later | Nice to have. |
| Move an application to another term | Later | It's rare. |

### Accounts
| Feature | Decision | Why |
|---|---|---|
| Sign up / sign in, password rules, rate limits | Keep | Multi-user from day one. |
| Cookie sessions + older JWT tokens | Change | One auth approach, not two side by side. |
| Email verification | Keep | The email pipeline needs real addresses. |
| Password reset by email | Keep | Uses the same email pipeline. |
| Profile page | Keep, slimmed | Only what's actually used. |
| Account deletion | Keep | It's a privacy basic. |
| Onboarding survey (internship or full-time) | New | Section 2. |
| Sign in with Google | Later | Convenient, but adds complexity. |
| Demo account | Later | Useful for showing off the portfolio, not for using the app. |

### AI
| Feature | Decision | Why |
|---|---|---|
| Autofill the form from a job link | Keep | Core job 1. |
| Save the job description text | Keep | Postings disappear. It's cheap and also feeds the AI features later. |
| Key points of a posting | Keep | Shorter than the whole description. About $0.0005 each (decision 14). |
| Ask assistant (questions over saved postings) | Later | It's the most complex part: a separate service, embeddings, pgvector. |

### Extras
| Feature | Decision | Why |
|---|---|---|
| Email reminders | New | Core job 4. |
| Which resume/cover letter was sent | Later | Section 3. |
| Salary range | Later | Small, but it's not core. |
| CSV export | Later | Pairs with the import decision. |
| CSV import | Undecided | Section 3. |
| Legacy API (`/applications`) and its migrations | Drop | It only existed for backward compatibility. |

## 5. Out of scope

**Never:**
- **Applying for you.** The app tracks applications. It never submits them, auto-applies, or fills in job sites.
- **Reading your inbox.** No Gmail or Outlook access to detect interviews or rejections automatically. Users update stages themselves. It's a privacy risk and fragile to build.
- **Job search or listings.** The app doesn't find jobs. Users bring the links.
- **Teams or recruiters.** One user per account, with no sharing or collaboration.

**Not now, maybe once everything else is built** (only if it can be done at a really low cost):
- **Native mobile apps.** Until then it's web only, and the phone gets the responsive website.
- **Payments.** Until then the app is free.

## 6. Principles

1. **Understood before approved.** Every change is explained in plain English and approved by Jordan before it's merged. If Jordan can't explain a file, it isn't done.
2. **Simple over clever.** Prefer boring, well-known tools and patterns. A new library or abstraction has to earn its place.
3. **Built in small slices.** Each step works end to end (database → API → screen) before the next one starts.
4. **Readable first.** The interface stays clean and well aligned at 500 applications, because a cluttered UI is how the spreadsheet failed.
5. **Secure and private by default.** Each user's data is isolated, checked on the server, never trusted from the browser.
6. **Low running cost: under $20–30/month in total.** That covers the server, the database, email, AI and the domain. Paid APIs are used only where they clearly pay off, with usage limits.
7. **Tested where it matters.** Every core job has tests, run automatically on every push.
8. **Ready to grow.** The foundation (accounts, "searches", resume versions) is built so that the full-time version and the future app can be added without rewrites.

## 7. Success

**The rebuild is a success when:**
1. **Jordan uses it for a whole real search** (400+ applications) without falling back to a spreadsheet.
2. **Capture is fast:** adding an application from a link takes under 10 seconds.
3. **Nothing is missed:** every interview or assessment with a date gets its email reminder, and no reminder fails silently.
4. **Jordan can explain every file**, and a walkthrough of any part of the code needs no outside help.
5. **No data is ever lost**, and backups are tested by actually restoring one.
6. **It stays within budget:** under $20–30/month.
7. **Other students keep using it:** at least one tester is still updating it after 4 weeks.

**Timeline:** no strict deadline. Quality and understanding come before speed.

## 8. Foundation for a future app

A second app will build on top of this one. It isn't described here yet. For now, the foundation should keep accounts and application data cleanly separated from the tracker's screens and logic, so another app can reuse them. This section is filled in when that app is ready to be discussed.
