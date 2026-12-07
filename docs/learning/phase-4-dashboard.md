# Phase 4 learning guide: the analyst dashboard

This guide explains what Phase 4 built, why each piece is there, and how to talk
about it in an interview. Read it with `frontend/src/` open next to it.

---

## 1. The big picture

Phase 3 gave us an API. An API is for programs; a fraud analyst needs screens.
Phase 4 is a **single-page app** (SPA): the browser downloads one HTML page and
a JavaScript bundle once, and after that every screen change happens in the
browser. Only data travels over the network, as JSON.

```
Browser (React app, port 5173)
  │  1. user clicks a held return
  │  2. TanStack Query: is "review-case 41" in the cache?  no -> fetch it
  │  GET /api/v1/review-cases/41   Authorization: Bearer <token>
  ▼
Vite dev server ── forwards /api/* ──► FastAPI (port 8000) ──► Postgres / Redis
  ▲
  │  JSON: {"score": 99, "band": "high", "reasons": [...], ...}
  │  3. React draws the drawer; the analyst clicks "Fraud: refuse refund"
  │  POST /api/v1/review-cases/41/decision  {"decision": "fraud", "notes": "..."}
  │  4. on success: refresh the queue, the counts, the customer
```

Where the code lives:

| Folder | Job | Example |
|---|---|---|
| `src/api/` | Talking to the backend: fetch wrapper, one hook per endpoint, TypeScript copies of the schemas | `client.ts`, `hooks.ts`, `types.ts` |
| `src/auth/` | Who is logged in, shared with every screen | `AuthContext.tsx` |
| `src/components/` | Pieces used by several screens | `CaseDrawer.tsx`, `states.tsx`, `ui.tsx` |
| `src/pages/` | One file per screen | `QueuePage.tsx` |
| `src/lib/` | Plain helper functions (no React) | `format.ts` |

Same idea as the backend's layers: pages do not call `fetch` themselves, they use
hooks; hooks do not know about HTML. Each part can change and be tested alone.

## 2. The stack, and why each piece

| Tool | What it is | Why we use it |
|---|---|---|
| **React 19** | A library that draws the screen from data: `UI = f(state)` | The most used UI library; huge job market |
| **TypeScript** (strict) | JavaScript with types | If the API changes a field, the compiler points at every screen that breaks |
| **Vite** | Dev server and bundler | Starts in under a second, reloads one file on save (hot module replacement) |
| **React Router** | Maps URLs to screens | `/customers/519` opens customer 519; the back button works |
| **TanStack Query** | Fetching, caching and refreshing server data | Removes most hand-written loading/error/caching code (section 4) |
| **Tailwind CSS v4** | Utility classes (`px-3 text-muted`) | Styles sit next to the markup; the design tokens live in one `@theme` block |
| **Recharts** | Charts as React components | Simple API, SVG output |
| **Vitest + Testing Library** | Tests | Same config as Vite; tests click and type like a user |

The roadmap mentioned shadcn/ui. We kept its idea (own small components instead
of a big library) but wrote the few we need by hand in `components/ui.tsx`:
`Button`, `Input`, `Select`, `ScoreChip`. They are short enough to read in one go,
which is better for learning, and nothing default leaks into the design.

## 3. React in five ideas

1. **A component is a function that returns markup.** `ScoreChip({score, band})`
   returns a small coloured label. You use it like an HTML tag: `<ScoreChip score={87} band="high" />`.
2. **Props go in, markup comes out.** A component never edits its props.
3. **State is memory between draws.** `const [notes, setNotes] = useState("")`
   in `CaseDrawer`. Calling `setNotes` makes React draw the component again with
   the new value. The textarea is *controlled*: React owns its value.
4. **Effects talk to the outside world.** `useEffect` in `CaseDrawer` listens for
   the Esc key and *cleans up* (removes the listener) when the drawer closes.
   Forgetting cleanup is a classic memory-leak bug.
5. **Context shares data without passing props through every level.**
   `AuthProvider` holds the logged-in user; any screen calls `useAuth()`.

## 4. Server state with TanStack Query (the most important idea of this phase)

Data from the API is not like a checkbox's state: someone else can change it,
it can be stale, and many screens need the same piece. TanStack Query treats it
as a **cache keyed by a name**:

```ts
useQuery({
  queryKey: ["review-queue", filters],       // the cache key
  queryFn: () => get("/review-queue", filters),
  placeholderData: keepPreviousData,         // keep page 1 visible while page 2 loads
});
```

What you get for free: `isPending` (draw the skeleton), `isError` + `error`
(draw the error state with a Retry button), `data`, de-duplication (two
components asking for the same key make one request), and caching (go back to
a page and it shows instantly).

**Mutations** change data. After a decision we *invalidate* every key the
decision affects, so those screens refetch:

```ts
onSuccess: (updated) => {
  client.invalidateQueries({ queryKey: ["review-queue"] });
  client.invalidateQueries({ queryKey: ["summary"] });         // the hero number
  client.invalidateQueries({ queryKey: ["customer", updated.customer_id] });
}
```

Settings in `main.tsx`: data is "fresh" for 30 seconds; failed requests retry
twice, **except 4xx errors** (asking again will not fix a 404 or a 403).

## 5. Talking to the API safely (`api/client.ts`)

- **One wrapper around `fetch`.** It adds `Authorization: Bearer <token>`, turns
  FastAPI errors into readable text (`{"detail": "Case already decided."}`, or
  the list FastAPI sends for a 422), and says "Cannot reach the API" when the
  network fails.
- **Expired token:** any 401 clears the token and shows the login page.
- **Where the token lives:** `sessionStorage` (cleared when the tab closes).
  Trade-off to mention in interviews: JavaScript can read it, so a cross-site
  scripting (XSS) bug could steal it. The stronger option is an `HttpOnly`
  cookie, which JavaScript cannot read, plus CSRF protection. React escapes
  text by default, which blocks most XSS. Note it as Phase 6 hardening.
- **Logout clears the query cache**, so the next user never sees the previous
  user's data.
- **No CORS in development.** The browser only talks to Vite (5173); Vite
  forwards `/api/*` to FastAPI (`vite.config.ts`, `proxy`). Same origin, so the
  browser's CORS rule never triggers. In production (Phase 5) the app calls the
  API's real URL (`VITE_API_URL`) and the backend's `cors_origins` setting
  allows the dashboard's domain.
- **The CSV download** needs the token, which a plain `<a href>` cannot send. We
  fetch it as a blob and click a temporary link (`download()` in `client.ts`).

## 6. The screens and the decisions behind them

| Screen | Endpoints | Notes |
|---|---|---|
| Login | `POST /auth/login` (form fields), `GET /auth/me` | OAuth2 password form, same as the `/docs` Authorize button |
| Review queue (`/queue`) | `/review-queue`, `/review-queue/counts`, `/analytics/summary` | Filters live in the URL: `/queue?status=decided&page=2&case=41`. Refresh or share the link and you get the same view |
| Case drawer | `/review-cases/{id}`, `/returns/{id}`, `POST .../decision` | Slides over the right side so the analyst keeps their place in the list |
| Customers | `/customers?q=&band=`, `/export/flagged.csv` | Search waits 300 ms after typing stops (debounce): one request, not one per key |
| Customer detail | `/customers/{id}` | Flags, score trend chart with the 70 threshold, every return |
| Analytics | `/analytics/summary`, `/trends`, `/categories` | Each chart's title is the question it answers |
| Rules | `GET /rules`, `PUT /rules/{id}` | Inputs only for admins. The API also checks (403): never trust the UI alone for security |
| Scoring sandbox (`/score`) | `POST /score/return?dry_run=true` | Shows the API live in a demo: score, action, reasons, latency |

**Code splitting:** Recharts is big, so the two chart pages are loaded with
`React.lazy` only when first opened. The login page and the queue download less.

## 7. Designing so it does not look AI-generated

Most generated dashboards look the same: Inter font, purple gradient, four equal
KPI cards with icons, round corners and soft shadows everywhere. We used the
`human-crafted-ui` checklist and wrote every decision down *before* building, in
[`frontend/DESIGN.md`](../../frontend/DESIGN.md):

- **Fonts:** IBM Plex Sans for text, IBM Plex Mono with tabular numbers for
  scores, money and IDs, so numbers line up in columns.
- **One accent colour:** deep teal `#0F766E`. Red, amber and green are reserved for
  risk bands and decisions, and **always** come with a word or number
  ("99 High"), because about 1 in 12 men is colour-blind.
- **Shape:** 6px corners, borders instead of shadows (only the floating drawer has one).
- **Layout by task:** the home page is the work itself (the queue), with one big
  number, not a grid of identical cards.
- **Every state designed:** loading skeletons shaped like the table rows, empty
  states that say what to do next, error states with Try again.
- **Accessibility:** rows open with Enter, Esc closes the drawer, visible focus
  outlines, a "Skip to content" link, labels on every input, reduced motion respected.

Self-check score: 0 of 10 AI tells.

## 8. Running it with Docker (Windows, PowerShell)

```powershell
cd C:\Users\mohit\Desktop\ReturnGaurd\Return_risk_Analyser
git pull                                   # or Pull in VS Code's Source Control panel
docker compose up --build                  # db, redis, api and now the dashboard
```

Open http://localhost:5173 and log in as `analyst@returnguard.dev` /
`analyst-demo-pass`. If the queue is empty, run the demo setup once (in a
second PowerShell window):

```powershell
docker compose --profile setup run --rm setup
docker compose restart api
```

How the `frontend` service works (`docker-compose.yml` and `frontend/Dockerfile`):

- The image installs packages with `npm ci` in its own layer, so it is rebuilt
  only when `package.json` or `package-lock.json` change.
- `./frontend/src` is mounted into the container: save a file in VS Code and the
  browser updates in about a second. `VITE_POLLING=true` makes this work on
  Windows, where Docker can miss file-change events.
- `API_PROXY_TARGET=http://api:8000`: inside Docker's network, the API's
  hostname is its service name.
- If you add an npm package, rebuild: `docker compose up --build frontend`.

Without Docker (needs Node.js 22): `cd frontend; npm install; npm run dev`.

## 9. Testing and CI

- `npm test` runs Vitest: formatting helpers (R$, UTC dates, labels), the API
  error parser, the score chip (number and word, not colour alone), and the
  login form (a wrong password shows the API's message; the button stays disabled
  until both fields are filled). `fetch` is replaced by a fake in tests, so no
  backend is needed.
- `npm run lint` (ESLint, including the rules of hooks), `npm run typecheck`
  (TypeScript), `npm run build`.
- CI has a new `frontend` job running all four, and the Docker job also builds
  the dashboard image.
- Checked by hand in a real browser against the real API with the Olist demo
  data: login, queue filters, the drawer, a fraud and a legit decision, customers,
  analytics, rules, try a score, with no console errors.

## 9b. The upgrade: admin console, faster review, patterns, model comparison

Feedback after the first version: "the admin screen looks like the analyst one,
25 pages of Next is hard to work through, and I want more pattern charts and the
fraud probability from every model". Here is what changed and why.

### Two roles, two homes
- `Layout.tsx` reads the user's role. Admins get a dark header with an ADMIN
  badge and a **Console** link; analysts get the light header.
- `App.tsx`: the home route (`/`) is `AdminConsole` for admins and a redirect to
  `/queue` for analysts. Same app, different starting point for different jobs.
- The console answers "is the system healthy and is the team keeping up": health
  (`/health/ready`), live p50/p95 latency (`/admin/scoring`), the open backlog,
  decisions per day and per analyst (`/admin/activity`). Both admin endpoints
  return 403 to analysts: the API checks, not only the UI.

### Working the queue without pressing Next 25 times
- **Facets with counts** (`/review-queue/counts`): chips for category, stated
  reason and score range, each with how many cases match. Click one to filter.
  Interview detail: each facet's counts ignore *its own* filter (otherwise the
  other chips of that row would all show 0), done with `dataclasses.replace`.
- **Everything in the URL** (`?category=...&score=90-100&sort=-refund&page=2`):
  refresh, back button and shared links all keep the view.
- **Bigger pages** (50 by default), search by name or id (debounced), date range,
  sort by score, refund or date.
- **Keyboard**: `j`/`k` move, `Enter` opens, `/` search, `[` `]` page; in the
  drawer `n`/`p` next and previous, `f`/`l` decide, `Esc` closes. `lib/keys.ts`
  skips shortcuts while you type in a box (try `f` inside the notes field).
- **Auto-next**: after a decision the drawer opens the next case. The choice is
  saved in `localStorage`, so it survives a reload.

### Pattern charts (Analytics, "Risk patterns")
- Category x stated reason **heatmap** of hold rate. One colour, light to dark,
  because it shows *how much*, not *which kind*. Cells with fewer than 5 scored
  returns stay blank: a 100% rate from 1 return is noise, not a pattern.
- **Score distribution** (SQL: `least(score // 10, 9)`; note `//` is integer
  division, `/` gave decimals and wrong buckets).
- **Return speed**: days from delivery to request, in buckets.
- **Small multiples**: one tiny trend chart per category instead of ten lines
  on one chart that nobody can read.

### Every model's opinion
- Training now saves *every* model of the race (logistic regression, random
  forest, LightGBM, XGBoost, CatBoost) into `models/compare/`, each wrapped in
  `ReturnRiskModel` with its own calibration and threshold.
- `GET /returns/{id}/compare` uses the features saved with the latest score;
  `POST /score/compare` builds them fresh and also adds the rule baseline. Nothing
  is saved, and **only the production model decides**: the rest is a second
  opinion. Disagreement between strong models is a hint to look closer.
- Lesson learned: `joblib` (pickle) stores a class by its module path. The
  logistic model class was defined in the training script, so it was saved as
  `__main__.LogisticReference` and the API could not load it. Fix: move the class
  into an importable module (`model/zoo.py`). A test now checks this.
- Very small probabilities show as "<0.1%" rather than a misleading "0%".

### The Model page
`/model` shows the production model's performance and how it was selected, read
from the training run's report, in the neutral style of an internal ML tool.
Explanations and interview answers:
[model-selection.md](model-selection.md).

## 10. Exercises

1. Open the browser dev tools, Network tab. Open a case, close it, open it
   again. Why is there no second request? (Hint: `staleTime`.)
2. Stop the API (`docker compose stop api`) and reload the queue. Which state do
   you see? Start it again and press Try again.
3. Log in as the analyst and open Rules, then as the admin. What changes? Then,
   as the analyst, send `PUT /api/v1/rules/1` from `/docs`. What does the API say?
4. Add a "State" column to the customers table. Which files change? (types, page.)
5. Open the review queue, click a category chip, then a reason chip. Watch the
   URL and the Network tab. Which requests are sent, and why do the counts on the
   chips you did not click change?
6. Open a case, expand "Compare all models". Find a case where two models
   disagree (one Hold, one Pass). Which features explain it?

## 11. Interview questions you can now answer

- *What is a single-page app? Pros and cons?* Fast screen changes and rich
  interaction; costs a bigger first download and needs care for SEO (not a
  concern for an internal tool).
- *Server state vs client state?* Server state is a cache of data someone else
  owns (use TanStack Query); client state is UI-only (open drawer, typed notes).
- *How do you keep the UI in sync after a write?* Invalidate the affected query
  keys (or update the cache directly from the response, as we do for the case).
- *Where do you store a JWT in the browser, and what are the risks?* Section 5.
- *What is CORS and how did you avoid problems with it?* The dev proxy; the
  backend allow-list in production.
- *How did you make the UI accessible?* Labels, focus, keyboard, status never by
  colour alone, reduced motion.
- *How did you make it fast?* Code splitting, keeping old pages visible while
  the next loads, debounced search, server-side pagination (50 rows per request,
  never the whole table), comparison loaded only when opened.
- *How would you design faceted search?* Section 9b: counts per facet that
  ignore their own filter, filters in the URL.
- *Why keep several models in production if only one decides?* Second opinion
  for analysts, a ready challenger for the next retrain, and a way to see
  disagreement (uncertainty).
- *Why are filters in the URL?* Refresh-safe, shareable, and the back button works.
