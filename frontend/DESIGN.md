# ReturnGuard dashboard: design decisions

Written before any screen was built, so every visual choice is deliberate.
The tokens live in `src/index.css` (`@theme`).

## Who uses it and for what

A fraud analyst opens the dashboard to clear held returns. The main job is
"look at the riskiest held return, read why it was held, decide fraud or legit,
move on". Everything else (customers, charts, rules) supports that job.

## Fonts

- **IBM Plex Sans** for text. Designed for IBM's data tools, slightly narrow, readable at 13 to 14px in dense tables.
- **IBM Plex Mono** with tabular numbers for scores, money, IDs and dates, so columns of numbers line up.
- Sizes: 12 (labels), 14 (body), 16 (section titles), 22 (page titles), 40 (the one hero number). Real jumps, not 14/15/16.

## Colour

- Warm grey neutrals (`#f5f5f3` page, white surfaces, `#e1e1dc` borders).
- One accent: deep teal `#0F766E`. Teal reads as "calm, checked, trusted" which fits a review tool; it is far from the indigo/violet that most generated UIs default to, and it does not clash with the red/amber used for risk.
- Red, amber and olive green are reserved for the risk bands (high, medium, low) and decisions. They always come with a word or number ("High 87"), never colour alone.
- Body text `#1b1b19` on white is about 17:1; muted text `#6a6a63` is about 5.3:1 (passes WCAG AA).

## Shape and depth

- One radius: 6px. Chips use 3px.
- Panels lie on the page: a border and one low, warm shadow (`shadow-lying`), the same everywhere. The case drawer has a
  larger one, because it floats above the page.
- Buttons have a solid 3px lower edge and go down onto the page when pressed (`pressable`). Filters use 2px, and one
  that is on stays down. Links and tabs are flat, so what looks like a button is one.
- No gradients, no glass, no glow.

## Icons and motion

- One icon set: Lucide, 16px, stroke 1.75. No emoji anywhere.
- Motion: 70 ms for a button going down, 150 ms on hover and on the drawer slide. A table row that leads somewhere rises off the table, with a teal edge. Nothing fades in on load, nothing pulses (the loading skeleton dims slowly, and stops for people who ask for reduced motion).

## Layout per task

| Screen | Task | Layout |
|---|---|---|
| Admin console (admin home) | Is the system healthy, is the team keeping up | Dark header with an ADMIN badge so the role is obvious at a glance; one system strip (API, DB, Redis, latency), the backlog as the lead block, then decisions per day, team table, rules and model versions |
| Review queue (analyst home, `/queue`) | Clear held returns | One hero line (cases waiting, money held), clickable facet chips with counts (category, stated reason, score range), then the queue table; a side drawer for the case so the analyst never loses their place. Keyboard first: `j`/`k`, `Enter`, `n`/`p`, `f`/`l`, `/` |
| Customers | Find a customer, see their pattern | Search + table, then a detail page with flags and the full return history |
| Analytics | Is fraud rising, where is it | Each chart answers one question, written as its title. Risk patterns: category x reason heatmap (one teal ramp, light to dark, blank when under 5 scored), score histogram in band colours, return speed, small multiples per category instead of one tangled line chart |
| Model (`/model`) | Check how the production model performs and why it was selected | A registry strip (model, trained at, windows, holdout PR-AUC, selection metric), then tabs held in the URL: Overview, Candidates, Threshold and cost, Calibration, Features, Data and drift, Training runs. Neutral labels and short captions only, like an internal model-monitoring tool; the teaching material lives in `docs/learning/model-selection.md`. The model in focus is teal and every other model grey; SHAP pushes toward fraud are orange, toward legit teal |
| Retraining results (`/retraining`, analysts and admins) | Did the last retrain help or hurt, and what did we do about it | One plain sentence per run ("The new model caught 4 more frauds but cost R$285 more. We kept the old model because..."), three big changes (frauds caught, total cost, money saved or avoided by the decision) with a Better/Worse word next to each, then old vs new paired bars per measure (old grey, new teal), the two switch rules as Passed/Failed, a cost-change chart per run (teal below zero, red above), and every run in a table. Technical metrics stay on the Model page's Retraining tab |
| Rules | Tune the fallback rules | Plain table with inline edit (admins only) |
| Scoring sandbox (`/score`) | Send a request to the scoring API | A form on the left, the result on the right |

A slim top bar instead of a left sidebar: there are only six screens, and the
width goes to the table. Model comparison is a table with one bar per model and a
tick at that model's threshold, never a row of model cards.

## Copy

Domain words (held, refund, inspection, wardrobing). Sentence case. No
"seamless", "powerful", "unlock". Empty states say what the empty means and what
to do next.

## Self-check (AI-look checklist from the human-crafted-ui skill)

| # | Check | Result |
|---|---|---|
| 1 | Only Inter / Geist / Roboto / system font | No: IBM Plex Sans + Mono |
| 2 | Purple/indigo gradient or purple button | No: one teal, no gradients |
| 3 | Centered hero with one CTA | No: the home page is the work queue |
| 4 | 3 or 4 equal cards with icons | No: one hero number, the rest is a table |
| 5 | Very round corners, soft shadows | No: 6px, and one low shadow that shows what lies on the page |
| 6 | Emoji as icons | No: Lucide only |
| 7 | Buzzwords, many em-dashes | No |
| 8 | Fake or perfect data | No: real Olist customers, long names and blanks shown as they are |
| 9 | Everything fades, glows, pulses | No |
| 10 | Missing hover/focus/empty/error states | No: each list has loading, empty and error states |

Score: 0 of 10.
