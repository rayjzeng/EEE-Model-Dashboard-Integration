# Webapp Architecture: Client-Server Redesign

## Context

The EEE-SD model pipeline produces precomputed scenario results (SEM trajectories + CDC epidemiological outputs) for ~50 US states across 10-100 intervention scenarios. The current Streamlit app reads pickles directly — it can't serve concurrent users, has no API layer, and requires the full pipeline codebase to run.

This design defines a standalone webapp with a clear API boundary to the model pipeline. The model pipeline exports results to a database; the webapp serves them via REST API to a React frontend. The design is portable across codebases — it depends only on the data contract, not on pipeline internals.

**Outcome:** A deployed webapp where stakeholders select a scenario + state and view interactive SEM/CDC plots. Baseline is always shown alongside the selected intervention. <100 concurrent users, mobile-friendly.

## Stack

| Layer | Technology | Hosting | Cost/mo |
|---|---|---|---|
| Frontend | Next.js + React + Plotly.js + Tailwind | Vercel (free tier) | $0-20 |
| Backend API | FastAPI (Python) | Railway | $5-20 |
| Database | PostgreSQL | Railway (addon) or Supabase | $0-15 |
| Total | | | **$5-55** |

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                    Vercel CDN                        │
│  Next.js Frontend (SSG + client-side Plotly)        │
│  Pages: / (scenario picker) → /view (charts)       │
└────────────────────┬────────────────────────────────┘
                     │ HTTPS (JSON)
                     │
┌────────────────────▼────────────────────────────────┐
│              Railway Container                       │
│  FastAPI (Python 3.12+)                             │
│  ┌──────────────────────────────────────────┐       │
│  │ GET /api/scenarios                        │       │
│  │ GET /api/states                           │       │
│  │ GET /api/results/{scenario}/{state}       │       │
│  │ GET /api/metadata                         │       │
│  └──────────────────────────────────────────┘       │
│                     │                                │
│              ┌──────▼──────┐                        │
│              │  PostgreSQL  │                        │
│              └─────────────┘                        │
└─────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────┐
│          Model Pipeline (offline, separate)          │
│  Run scenarios → export_to_db.py → PostgreSQL       │
│  (runs locally or on researcher's machine)          │
└─────────────────────────────────────────────────────┘
```

## Data Contract

The webapp depends on these data shapes from the pipeline. The pipeline must export data conforming to this contract — the webapp has no knowledge of pipeline internals (Jacobians, fitting, shrinkage, etc.).

### SEM Variables (m=8, from `sem_v_names` in standardized_input.npz)
```
stigma_ahs, stigma_gss, stigma_family, out_gid,
seehcp, risk_behavior, hivtest12, prep_used
```
These are proportions in [0, 1] (the pipeline predicts in logit space and inverse-logits back).

### CDC Output Variables (k=4, fields on CDCOutput dataclass)
```
diagnosed, incidence, prep_on_count, undiagnosed
```
These are counts. `undiagnosed` is a latent state — not directly observable.

### CDC Raw/Observed Variable Names (from `cdc_raw_names` in standardized_input.npz)
The CDC output fields have **different names** from the CDC raw observed data:

| CDC output field | CDC raw observed name         | Used in plots |
|------------------|-------------------------------|---------------|
| `incidence`      | `Estimated HIV incidence (MSM)` | yes        |
| `diagnosed`      | `HIV diagnoses`               | yes           |
| `prep_on_count`  | `PrEP`                        | yes           |
| `undiagnosed`    | _(no observed counterpart)_   | no            |

Additional CDC raw variables exist in the input (`PrEP Eligible`, `Estimated HIV prevalence (MSM)`, `HIV viral suppression`) but these are model inputs, not plotted outputs.

### Per scenario + state, the pipeline produces:
```
SEM uncertainty:  (n_samples, m, T_sem) float64   — trajectories in probability space
CDC uncertainty:  (n_samples, k, T_cdc) float64   — count time series
SEM observed:     (m, T_obs) float64               — historical AMIS values (Unit.amis_values)
CDC observed:     (K, T_cdc_obs) float64           — historical CDC values (Unit.cdc_values)
SEM years:        (T_sem,) float64
CDC years:        (T_cdc,) float64
SEM obs years:    (T_obs,) float64                 — Unit.amis_years
CDC obs years:    (T_cdc_obs,) float64             — Unit.cdc_years
```

Note: `forecast_start_year` is per-unit, derived as `max(Unit.amis_years)` for SEM and `max(Unit.cdc_years)` for CDC. It is not a global constant.

### Intervention Codebook
```
Each scenario is defined by:
  - scenario_id: str (unique key)
  - label: str (human-readable name)
  - description: str
  - state_interventions: list[str]  (codes from INTERVENTION_CODEBOOK in prediction/codebooks.py)
  - relationship_interventions: list[str]  (codes from REL_CODEBOOK in prediction/codebooks.py)

Available state codes: reduce_gss, reduce_family_stigma, reduce_ahs, increase_seehcp, reduce_risk
Available relationship codes: weaken_stigma_to_care, weaken_stigma_to_prep,
    strengthen_care_feedback, strengthen_prep_feedback, weaken_stigma_to_hivtest
```

## Database Schema

```sql
-- Scenario definitions
CREATE TABLE scenarios (
    id          TEXT PRIMARY KEY,
    label       TEXT NOT NULL,
    description TEXT,
    state_interventions      TEXT[],   -- codebook codes
    relationship_interventions TEXT[],
    created_at  TIMESTAMPTZ DEFAULT now()
);

-- Pre-aggregated quantiles (what the frontend actually needs)
-- This avoids sending 1000 raw samples to the client.
CREATE TABLE sem_quantiles (
    scenario_id TEXT NOT NULL REFERENCES scenarios(id),
    state       TEXT NOT NULL,       -- e.g. 'TX'
    variable    TEXT NOT NULL,       -- e.g. 'stigma_ahs'
    year        REAL NOT NULL,
    q025        REAL NOT NULL,
    q50         REAL NOT NULL,
    q975        REAL NOT NULL,
    PRIMARY KEY (scenario_id, state, variable, year)
);

-- CDC quantiles (same structure)
CREATE TABLE cdc_quantiles (
    scenario_id TEXT NOT NULL REFERENCES scenarios(id),
    state       TEXT NOT NULL,
    variable    TEXT NOT NULL,       -- 'diagnosed', 'incidence', etc.
    year        REAL NOT NULL,
    q025        REAL NOT NULL,
    q50         REAL NOT NULL,
    q975        REAL NOT NULL,
    PRIMARY KEY (scenario_id, state, variable, year)
);

-- Observed data (shared across scenarios, one copy)
CREATE TABLE sem_observed (
    state       TEXT NOT NULL,
    variable    TEXT NOT NULL,
    year        REAL NOT NULL,
    value       REAL NOT NULL,
    PRIMARY KEY (state, variable, year)
);

CREATE TABLE cdc_observed (
    state       TEXT NOT NULL,
    variable    TEXT NOT NULL,       -- CDC raw name (e.g. 'HIV diagnoses')
    year        REAL NOT NULL,
    value       REAL,               -- nullable (missing data)
    PRIMARY KEY (state, variable, year)
);

-- Per-unit forecast start years (derived from observed data endpoints)
CREATE TABLE forecast_starts (
    state           TEXT NOT NULL,
    sem_start_year  REAL NOT NULL,   -- max(Unit.amis_years)
    cdc_start_year  REAL NOT NULL,   -- max(Unit.cdc_years)
    PRIMARY KEY (state)
);

-- Metadata
CREATE TABLE metadata (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL
);
-- Expected keys: 'sem_variables', 'cdc_variables',
--                'target_end_year', 'n_samples', 'last_updated'

-- Indexes for the primary query pattern: one scenario + one state
CREATE INDEX idx_sem_q_lookup ON sem_quantiles(scenario_id, state);
CREATE INDEX idx_cdc_q_lookup ON cdc_quantiles(scenario_id, state);
```

### Why pre-aggregated quantiles instead of raw samples?

| Approach | Storage (100 scenarios) | API response size (1 state) | Flexibility |
|---|---|---|---|
| Raw samples (1000 × 8 × 20) | ~15 GB | ~1.3 MB | User can pick any quantile |
| 3 quantiles (q025, q50, q975) | ~45 MB | ~4 KB | Fixed quantile range |

Pre-aggregating reduces storage by 300x and API response by 300x. The tradeoff is losing the ability for users to adjust quantile sliders — but since stakeholders are viewing results (not doing analysis), fixed 95% CI is appropriate.

**If adjustable quantiles are later needed:** store additional quantile rows (e.g. q05, q10, q25, q75, q90, q95) — still far smaller than raw samples.

## API Specification

### `GET /api/scenarios`
Returns list of available scenarios.
```json
{
  "scenarios": [
    {
      "id": "reduce_ahs",
      "label": "Reduce AHS Stigma",
      "description": "Reduce anti-homosexuality stigma by 1 logit unit",
      "state_interventions": ["reduce_ahs"],
      "relationship_interventions": []
    }
  ]
}
```

### `GET /api/states`
Returns available states.
```json
{
  "states": ["AK", "AL", "AR", ..., "WY"]
}
```

### `GET /api/results/{scenario_id}/{state}`
Returns all data needed to render one state's charts.
```json
{
  "scenario_id": "reduce_ahs",
  "state": "TX",
  "sem": {
    "variables": ["stigma_ahs", "stigma_gss", "stigma_family", "out_gid",
                   "seehcp", "risk_behavior", "hivtest12", "prep_used"],
    "years": [2010, 2011, "...", 2036],
    "forecast_start_year": 2022,
    "baseline": {
      "stigma_ahs": { "q025": ["..."], "q50": ["..."], "q975": ["..."] }
    },
    "intervention": {
      "stigma_ahs": { "q025": ["..."], "q50": ["..."], "q975": ["..."] }
    },
    "observed": {
      "stigma_ahs": { "years": [2010, "..."], "values": [0.42, "..."] }
    }
  },
  "cdc": {
    "variables": ["diagnosed", "incidence", "prep_on_count"],
    "years": [2010, 2011, "...", 2036],
    "forecast_start_year": 2021,
    "baseline": {
      "diagnosed": { "q025": ["..."], "q50": ["..."], "q975": ["..."] }
    },
    "intervention": {
      "diagnosed": { "q025": ["..."], "q50": ["..."], "q975": ["..."] }
    },
    "observed": {
      "diagnosed": { "years": [2010, "..."], "values": [1234, "..."] }
    }
  }
}
```

### `GET /api/metadata`
Returns model metadata (variable names, year ranges, sample count).

## Pipeline Export Script

The model pipeline produces a standalone `export_to_db.py` script that:

1. Generates scenario results via the pipeline CLI (or loads saved pickles)
2. Computes quantiles from MC samples
3. Writes to Postgres via SQLAlchemy or psycopg

### Generating scenario data

For each scenario, run baseline + intervention in uncertainty mode:
```bash
python -m cli --mode uncertainty --scenario-mode baseline \
  --n-samples 1000 --seed 123 --save output/baseline.pkl

python -m cli --mode uncertainty --scenario-mode intervention \
  --state-codes reduce_ahs --relationship-codes weaken_stigma_to_hivtest \
  --n-samples 1000 --seed 123 --save output/reduce_ahs.pkl
```

Saved pickles contain `UncertaintyOutput` objects (via `output/io.py`).

### Interface (what the export script needs from the pipeline)

For each scenario:
  - scenario definition (id, label, interventions)
  - baseline `UncertaintyOutput`
  - intervention `UncertaintyOutput`

For observed data (once):
  - `StandardizedBundle.build_units()` → `dict[str, Unit]` with amis_values, amis_years, cdc_values, cdc_years, cdc_names

### Quantile computation

The pipeline output types don't have a `get_quantiles()` method. Stack samples manually — this pattern comes from `plotting.py`:

```python
# SEM: stack trajectories from UncertaintyResult.samples
unc_res: UncertaintyResult = output.results[state_id]
sem_stack = np.array([s.sem_trajectory for s in unc_res.samples])  # (n_samples, m, T_sem)
sem_q025, sem_q50, sem_q975 = np.quantile(sem_stack, [0.025, 0.5, 0.975], axis=0)

# CDC: stack per-metric from CDCOutput fields
for metric in ["diagnosed", "incidence", "prep_on_count"]:
    cdc_stack = np.array([getattr(s.cdc_output, metric) for s in unc_res.samples])  # (n_samples, T_cdc)
    cdc_q025, cdc_q50, cdc_q975 = np.quantile(cdc_stack, [0.025, 0.5, 0.975], axis=0)
```

### Observed data export

```python
from input.standardized_runtime import StandardizedBundle

bundle = StandardizedBundle(Path("standardized_input.npz"))
units = bundle.build_units()

for state_id, unit in units.items():
    # SEM observed: unit.amis_values (m, T_obs), unit.amis_years (T_obs,), unit.amis_names
    # CDC observed: unit.cdc_values (K, T_cdc_obs), unit.cdc_years (T_cdc_obs,), unit.cdc_names
    # Forecast starts: max(unit.amis_years), max(unit.cdc_years)
```

This script lives in the model pipeline repo, not the webapp repo. The webapp repo has no dependency on the model code.

## Frontend Pages

### Page 1: Scenario + State Selector (`/`)
- Dropdown: select scenario (from `/api/scenarios`)
- Dropdown: select state (from `/api/states`)
- Button or auto-navigate to results view
- Mobile: stacked dropdowns, full-width

### Page 2: Results View (`/view?scenario={id}&state={state}`)
- Title bar: scenario label + state name
- **SEM section**: 2×4 grid (mobile: single column) of all 8 SEM variable charts
  - Each chart: baseline band (gray) + intervention band (blue) + observed dots (black)
  - Forecast region shaded after per-unit `sem_start_year`
  - Y-axis: proportion (0–1)
- **CDC section**: 1×3 row (mobile: stacked) of outcome charts (diagnosed, incidence, prep_on_count)
  - Each chart: baseline band + intervention band + CDC observed dots
  - Forecast region shaded after per-unit `cdc_start_year`
  - Y-axis: counts
- Back button to selector

Note: The pipeline's `plotting.py` currently renders only 3 SEM variables (testing, PrEP use, risk behavior) in a 3×2 grid alongside 3 CDC panels. The webapp should show all 8 SEM variables since stakeholders care about the full stigma dynamics picture.

### Chart Component
Single reusable `<UncertaintyChart>` component:
```tsx
Props:
  title: string
  years: number[]
  forecastStartYear: number
  baseline: { q025: number[], q50: number[], q975: number[] }
  intervention: { q025: number[], q50: number[], q975: number[] }
  observed?: { years: number[], values: number[] }
  yAxisFormat: 'percent' | 'count'
```

Renders a Plotly chart with:
- Gray band + line (baseline)
- Blue band + line (intervention)
- Black dots (observed)
- Light gray forecast region

### Responsive Behavior
- Desktop: 4-column SEM grid (2 rows × 4), 3-column CDC row
- Tablet: 2-column grid
- Mobile: single column, full-width charts

## Deployment

### Initial Setup
1. Create Railway project → add PostgreSQL addon
2. Deploy FastAPI backend as Docker container on Railway
3. Run `export_to_db.py` from pipeline machine pointing at Railway Postgres URL
4. Deploy Next.js frontend to Vercel, set `NEXT_PUBLIC_API_URL` env var

### Updating Scenarios
1. Researcher runs pipeline with new scenario definitions
2. Runs `export_to_db.py` (idempotent — upserts by scenario_id)
3. Webapp automatically serves new data, no redeploy needed

### Updating the Model
1. Researcher updates model code in pipeline repo
2. Re-runs all scenarios
3. Re-runs `export_to_db.py`
4. If API contract unchanged → no webapp changes needed

## Directory Structure (webapp repo)

```
webapp/
├── frontend/                  # Next.js app (deploys to Vercel)
│   ├── app/
│   │   ├── page.tsx           # Scenario + state selector
│   │   └── view/
│   │       └── page.tsx       # Results view (charts)
│   ├── components/
│   │   ├── UncertaintyChart.tsx
│   │   ├── SemGrid.tsx
│   │   ├── CdcRow.tsx
│   │   ├── ScenarioSelector.tsx
│   │   └── StateSelector.tsx
│   ├── lib/
│   │   └── api.ts             # API client (fetch wrappers)
│   ├── tailwind.config.ts
│   └── package.json
│
├── backend/                   # FastAPI app (deploys to Railway)
│   ├── main.py                # FastAPI app + CORS
│   ├── routes.py              # API route handlers
│   ├── db.py                  # Database connection + queries
│   ├── schemas.py             # Pydantic response models
│   ├── Dockerfile
│   └── requirements.txt       # fastapi, uvicorn, psycopg, pydantic
│
└── README.md
```

The export script (`export_to_db.py`) lives in the **model pipeline repo**, not here.

## Verification

1. **Backend**: `curl /api/scenarios` returns scenario list; `curl /api/results/reduce_ahs/TX` returns full JSON with SEM + CDC quantiles + observed data
2. **Frontend**: Load `/view?scenario=reduce_ahs&state=TX` → see 2×4 SEM grid + 1×3 CDC row with baseline/intervention bands and observed dots
3. **Mobile**: Same page on phone → charts stack single-column, dropdowns full-width
4. **Concurrency**: `ab -n 100 -c 20 /api/results/reduce_ahs/TX` → all 200 OK, p99 < 200ms

---

## Implementation Phases

### Architecture Decision: FastAPI + Postgres vs. Static JSON

All data is precomputed and pre-aggregated (~4KB per scenario+state response, ~45MB total for 100 scenarios × 50 states). Two viable approaches:

| | FastAPI + Postgres (plan as designed) | Static JSON via Next.js |
|---|---|---|
| Stack | FastAPI + Postgres + Next.js | Next.js only |
| Hosting | Railway ($5-55/mo) + Vercel | Vercel ($0) |
| Data update | `export_to_db.py` → DB (no redeploy) | `export_json.py` → git push (auto-redeploy) |
| Complexity | 3 tiers, DB migrations, CORS | 1 tier, JSON files in repo |
| Scalability | Better if data grows or queries get dynamic | Fine for <100 users, static scenarios |

**Recommendation:** Start with static JSON. It gets to a working demo faster and can be upgraded to the DB approach later if needed — the API response shape is identical, so the frontend doesn't change.

The phases below assume static JSON. Notes in [brackets] indicate what changes for the Postgres approach.

---

### Phase 1: Export Script + Seed Data (this repo)

Generate real data from the pipeline in the JSON shape the frontend will consume. One scenario (baseline + `reduce_ahs`) for a handful of states.

- [ ] Write `export_json.py` in this repo that:
  - Runs baseline + intervention via `runner.run_prediction()` (or loads saved pickles)
  - Stacks MC samples and computes quantiles (q025, q50, q975)
  - Extracts observed data from `StandardizedBundle.build_units()`
  - Writes JSON files matching the API response contract
- [ ] Define output file structure:
  ```
  data/
  ├── scenarios.json          # scenario list
  ├── states.json             # state list
  ├── metadata.json           # variable names, year ranges
  └── results/
      ├── baseline/
      │   ├── NY.json          # full response for baseline + NY
      │   └── ...
      └── reduce_ahs/
          ├── NY.json
          └── ...
  ```
- [ ] Run export for 1 scenario (`reduce_ahs`) + baseline, 2-3 states (e.g. `NY CA TX`)
- [ ] Spot-check: compare exported quantiles against `plotting.py` output for same scenario+state to verify correctness
- [ ] Commit seed data to a `webapp/` directory (or separate repo — decide now)

#### Phase 1 Testing
- [ ] **Unit tests** (`tests/test_export_json.py`):
  - Quantile computation: synthetic (n_samples, m, T) array → verify q025/q50/q975 match `np.quantile` directly
  - SEM year axis reconstruction: verify `extend_years(sem_pred_years, trajectory_len)` matches trajectory length
  - JSON shape validation: exported JSON matches the API response contract (all required keys present, arrays correct length)
  - Observed data extraction: verify observed years/values match Unit fields
  - CDC variable name mapping: raw CDC names map correctly to CDCOutput field names
- [ ] **Integration test**: run export for 1 state with low n_samples (e.g. 10), verify full round-trip produces valid JSON

**Exit criteria:** `data/results/reduce_ahs/NY.json` exists and matches the API response shape from the plan. All tests pass.

[Postgres variant: write `export_to_db.py` instead, set up local Postgres, run migrations from the schema section above.]

---

### Phase 2: Localhost — Backend + Frontend (1 scenario)

Stand up the full webapp locally with the seed data from Phase 1.

#### 2a: Next.js scaffold + API routes
- [ ] Initialize Next.js app in `webapp/frontend/` (App Router, TypeScript, Tailwind)
- [ ] Create API routes that read from static JSON files:
  - `app/api/scenarios/route.ts` → reads `data/scenarios.json`
  - `app/api/states/route.ts` → reads `data/states.json`
  - `app/api/results/[scenario]/[state]/route.ts` → reads `data/results/{scenario}/{state}.json`
  - `app/api/metadata/route.ts` → reads `data/metadata.json`
- [ ] Verify with curl: `curl http://localhost:3000/api/results/reduce_ahs/NY`
- [ ] Define TypeScript types for API responses (matching the JSON contract)

[Postgres variant: set up FastAPI in `webapp/backend/` instead, wire up psycopg queries, run on port 8000.]

#### 2b: Chart component
- [ ] Install Plotly.js (`react-plotly.js` + `plotly.js`)
- [ ] Build `<UncertaintyChart>` component with props from the plan
- [ ] Render: baseline band (gray) + intervention band (blue) + observed dots (black) + forecast region shading
- [ ] Test with hardcoded data first, then wire to API response

#### 2c: Pages
- [ ] **Selector page** (`/`): scenario dropdown + state dropdown + navigate button
  - Fetch scenario list and state list from API on mount
- [ ] **Results page** (`/view?scenario=...&state=...`): fetch results, render charts
  - SEM section: 2×4 grid of `<UncertaintyChart>` (one per SEM variable)
  - CDC section: 1×3 row of `<UncertaintyChart>` (diagnosed, incidence, prep_on_count)
  - Title bar with scenario label + state name
  - Back button
- [ ] Verify: select `reduce_ahs` + `NY` → charts render with bands + observed dots + forecast shading
- [ ] Visually compare against `plotting.py` output for the same scenario+state

#### Phase 2 Testing
- [ ] **Unit tests** (Vitest or Jest):
  - API route handlers: mock JSON files, verify response shape and status codes
  - API client (`lib/api.ts`): mock fetch, verify correct URL construction and response parsing
  - TypeScript types: compile-time check that API response types match the JSON contract
- [ ] **Component tests** (React Testing Library):
  - `<UncertaintyChart>`: renders with valid props, handles missing observed data gracefully
  - `<ScenarioSelector>` / `<StateSelector>`: renders options from API data, fires selection events
- [ ] **Integration test**: dev server + curl all API routes, verify 200 responses with correct shapes
- [ ] **Visual regression**: screenshot comparison of charts against `plotting.py` output (manual for now)

**Exit criteria:** Full round-trip works on localhost — select scenario + state, see 11 interactive charts with correct data. All tests pass.

---

### Phase 3: Hosting

Deploy the working localhost app to production.

- [ ] Deploy Next.js to Vercel:
  - Connect GitHub repo, set root directory to `webapp/frontend/`
  - Include `data/` directory in the deployment (or set as build-time asset)
  - Verify: production URL serves the same pages as localhost
- [ ] Set up custom domain if applicable (e.g. subdomain of stigmascope.com)
- [ ] Verify mobile layout: charts stack single-column, dropdowns full-width
- [ ] Share URL with one stakeholder for initial feedback

[Postgres variant: also deploy FastAPI to Railway, add Postgres addon, run `export_to_db.py` against Railway DB URL, set `NEXT_PUBLIC_API_URL` env var on Vercel.]

#### Phase 3 Testing
- [ ] **Smoke test**: production URL returns 200 for all API routes and pages
- [ ] **Cross-browser**: verify charts render in Chrome, Safari, Firefox (manual)
- [ ] **Mobile**: verify responsive layout on real device or DevTools emulation

**Exit criteria:** Public URL works end-to-end with 1 scenario, mobile-friendly. Smoke tests pass.

---

### Phase 4: Additional Scenarios + Polish

Expand from 1 scenario to full coverage and refine based on feedback.

#### 4a: Full scenario coverage
- [ ] Define all scenario combinations (state codes × relationship codes) in a config
- [ ] Run `export_json.py` for all scenarios × all states
- [ ] Commit updated `data/` directory, push to trigger Vercel redeploy
- [ ] Verify: all scenarios appear in dropdown, all state+scenario pairs load

#### 4b: UI polish
- [ ] Human-readable labels for SEM variables (e.g. `stigma_ahs` → "Anticipated Healthcare Stigma")
- [ ] Human-readable labels for CDC variables (e.g. `diagnosed` → "HIV Diagnoses")
- [ ] Chart axis formatting (proportion for SEM, comma-separated counts for CDC)
- [ ] Loading states and error handling (scenario not found, state not found)
- [ ] Responsive breakpoints: verify tablet (2-col) and mobile (1-col)

#### 4c: Stretch features (as needed)
- [ ] Additional quantile bands (q05/q95 or q10/q90) for narrower/wider uncertainty
- [ ] Scenario comparison: select two interventions and overlay on same charts
- [ ] Download chart as PNG / download data as CSV
- [ ] URL sharing: deep links to specific scenario+state views

#### Phase 4 Testing
- [ ] **Regression**: run full export for all scenarios, diff JSON output against previous export to catch unintended changes
- [ ] **End-to-end**: Playwright or Cypress test that loads selector → picks scenario+state → verifies charts render with data
- [ ] **Accessibility**: verify keyboard navigation, screen reader labels on charts, sufficient color contrast

**Exit criteria:** All planned scenarios deployed, stakeholder feedback addressed, ready for broader use. E2E tests pass.
