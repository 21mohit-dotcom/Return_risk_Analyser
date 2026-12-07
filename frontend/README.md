# ReturnGuard dashboard (Phase 4)

The analyst dashboard: a React + TypeScript single-page app that talks to the
FastAPI backend. Design decisions (fonts, colour, layout per screen) are in
[DESIGN.md](DESIGN.md); the beginner walkthrough is
[docs/learning/phase-4-dashboard.md](../docs/learning/phase-4-dashboard.md).

## Run it

With Docker (recommended, works the same on Windows):

```powershell
docker compose up --build        # from the repo root; starts db, redis, api and this dashboard
```

Open http://localhost:5173 and log in as `analyst@returnguard.dev` / `analyst-demo-pass`
(or `admin@returnguard.dev` / `admin-demo-pass` for the admin console and rule editing). If the queue is empty,
run the one-time demo setup from the root README.

Without Docker (needs Node.js 22 and the API on port 8000):

```powershell
cd frontend
npm install
npm run dev
```

## Commands

| Command | What it does |
|---|---|
| `npm run dev` | Dev server with live reload on port 5173; `/api` is forwarded to the API |
| `npm run lint` | ESLint |
| `npm run typecheck` | TypeScript, no output files |
| `npm test` | Vitest unit and component tests |
| `npm run build` | Production build into `dist/` (Phase 5 deploys it) |

## Stack

React 19, Vite, TypeScript (strict), React Router, TanStack Query, Tailwind CSS v4,
Recharts, Lucide icons, IBM Plex fonts. Small UI parts (buttons, inputs, chips) are
written by hand in `src/components/ui.tsx` in the shadcn/ui style instead of
installing a component library.

## Folder map

```
src/
  api/          client.ts (fetch + token + errors), hooks.ts (one TanStack Query hook per endpoint), types.ts
  auth/         AuthContext.tsx (who is logged in)
  components/   Layout, CaseDrawer, FacetBar, ModelComparison, ModelCharts, PatternCharts, Pagination, loading/empty/error states, ui.tsx
  lib/          formatting (R$, dates), chart colours, keys.ts (is the user typing?),
                modelNotes.ts (the model page's sentences, built from the report's numbers)
  pages/        one file per screen
```
