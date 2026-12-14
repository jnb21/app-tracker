# App Tracker: frontend design brief

The source of truth for Step 10. Every later step reads it; nothing here changes without asking Jordan.
Inspired by the old app (`~/Git/job-tracker/frontend`): a calm, Notion-like workspace.

## Answers

| Question | Answer |
| --- | --- |
| What is it | Web app UI (a signed-in tool), plus its sign-up/sign-in pages |
| Main goal | Sign up, then track 400–500 applications per term quickly (purpose.md, core jobs 1–4) |
| Audience | Co-op / internship students (Jordan and testers) |
| Devices | Laptop first; phones must work for quick checks (purpose.md) |
| Languages | English only |
| Theme | Follows the system, with a System / Light / Dark switch in Settings (remembered per browser) |
| Palette | Notion blue (the old app's) |
| Typography | System font stack, tabular figures for numbers |
| Feel | Calm and minimal |
| Layout | Sidebar (searches) + list + detail side panel |
| Density / motion | Balanced (15px text, ~44px rows), subtle motion (120–180 ms fades and hovers), reduced motion respected |
| Stack | Vite + React + TypeScript (strict), ESLint + Prettier, API types generated with `openapi-typescript` (decision 6) |
| Components | Hand-built, `lucide-react` icons |
| Imagery | None needed: a company is shown as its initial in a tinted square (logos come later) |
| References | The old app only |

## Colour tokens

Light (dark in brackets). Accent text and filled buttons use `--accent-strong`, so they pass 4.5:1 on white.

| Role | Light | Dark |
| --- | --- | --- |
| `--bg` page | `#FFFFFF` | `#191919` |
| `--surface-muted` sidebar, hovers | `#F7F6F3` | `#202020` |
| `--hover` | `rgb(55 53 47 / .06)` | `rgb(255 255 255 / .055)` |
| `--border` hairline | `#E9E9E7` | `#2F2F2F` |
| `--border-strong` | `#DCDBD8` | `#3A3A3A` |
| `--text` | `#37352F` | `#D4D4D4` |
| `--text-muted` | `#787774` | `#9B9B9B` |
| `--accent` focus rings, links on hover | `#2383E2` | `#529CCA` |
| `--accent-strong` filled buttons, accent text | `#1A6DC2` | `#529CCA` (dark text on it: `#0B1A26`) |
| `--accent-soft` selected rows | `#E7F3F8` | `#1F2E38` |
| `--danger` | `#C4423D` | `#E56B65` |

**Stage tags** (text on tint, plus a dot colour), the same everywhere a stage appears:

| Stage | fg / bg (light) | fg / bg (dark) | dot |
| --- | --- | --- | --- |
| saved | `#7A5B12` / `#FBF3DB` | `#F1DFB0` / `#4A3B16` | `#D9A62E` |
| applied | `#2B5D7A` / `#E3EEF5` | `#CFE1F2` / `#22384F` | `#5B9BC4` |
| online_assessment | `#5E3A7A` / `#F0E9F4` | `#E5D6F3` / `#3A2A4C` | `#A985C4` |
| interviewing | `#7A4719` / `#FCE9DA` | `#F5DCC6` / `#5C3A1C` | `#E8913C` |
| offer | `#2C5E43` / `#E6F2E6` | `#D4ECDA` / `#254535` | `#6AA383` |
| accepted | `#1F4F36` / `#D4ECDC` | `#CDEBD6` / `#1E3F2D` | `#3F8F63` |
| rejected | `#8A3229` / `#FFECEA` | `#F6D6D2` / `#522C28` | `#E07470` |
| withdrawn | `#5F5D58` / `#ECEAE8` | `#E0E0E0` / `#3A3A3A` | `#B4B3B0` |

## Type, spacing, shape

- Font: `ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif`; mono `ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace`. Numbers: `font-variant-numeric: tabular-nums`.
- Sizes: 12 / 14 / 15 (base) / 18 / 24 / 30 px. Weights 400, 500, 600.
- Spacing: 4 px scale (4, 8, 12, 16, 20, 24, 32, 40).
- Radii: 4 / 6 / 8 px. Shadows only on floating things (menus, dialogs, toasts).

## Breakpoints

| Width | Layout |
| --- | --- |
| ≥ 1280 px | Sidebar (240 px) + list + detail panel (420 px) side by side |
| 1024–1279 px | Sidebar + list; the detail panel slides over the list |
| 640–1023 px | The sidebar becomes a menu button; the detail is a full-height sheet |
| < 640 px | Phone: list rows become two-line cards; dialogs go full screen |

## Screens

1. **Auth** (centred card, no sidebar): sign up, "check your inbox", confirm email, sign in, forgot password, reset password, confirm email change.
2. **Onboarding**: internship or full-time ("coming soon"), and the first term.
3. **Main**: sidebar (searches, archived toggle, new search, Settings), header (search name + summary pipeline cards that filter the list), toolbar (search box, sort, Add), the list (select for bulk move/delete), "No response in 30 days" and Upcoming (next 7 days) blocks.
4. **Detail panel**: fields (edit in place), stage control with history and an Undo toast, events with their reminder statuses, notes.
5. **Add application dialog**: paste a link → autofill → review → save; the duplicate warning offers "Save anyway".
6. **Settings**: profile, appearance (theme), password, email, signed-in devices, delete account.
7. **Deletion pending**: "Restore or sign out".

## Do not

- No AI anything (no Ask assistant, no key points).
- No Kanban board, no gradients, no glass blur, no decorative illustrations.
- No Tailwind or component kits; no web fonts.
- No invented data (counts, users, testimonials). Empty states say what to do next.
- No Google sign-in or company logos yet.

## Fix in the rebuild (from the old app)

- Filled buttons used `#2383E2` with white text (about 3.9:1): use `--accent-strong`.
- Stages were fetched from an API; here they're the backend's fixed 8 stages.
- Layout switching (inbox / side panel) is dropped: one main view (data-model.md, "left out on purpose").
