# COT Report Generator

Mechanically generates weekly CFTC **Legacy COT** (Futures Only) positioning
reports with a **Non-Commercial (large speculator)** focus, plus commercial and
retail context. Output is a static site (HTML + Chart.js) ready to drop on
Vercel or commit to a Git repo.

No LLM calls. Pure data-and-charts: fetch → store → render.

## What it does

For each configured pair it pulls the latest Legacy COT data from the CFTC,
appends it to a local history file, and renders:

- A per-pair report: net position hero, long/short split, trader counts,
  historical net-position chart, recent-weeks table, and supporting-category
  context (commercials + non-reportable).
- An archive `index.html` linking every rendered week.

## Install

```bash
cd cot-report
python -m venv .venv && source .venv/bin/activate   # optional but recommended
pip install -r requirements.txt
```

Requires Python 3.10+ (uses `X | Y` type syntax).

## Usage

```bash
# Both default pairs
python -m cot_report --all

# Specific pairs
python -m cot_report --pairs eurusd usdjpy

# Pull more history depth on first run (builds a longer chart)
python -m cot_report --all --limit 26

# Re-render from stored data without hitting the network
python -m cot_report --all --offline
```

Output lands in `output/cot-reports/`. History is stored in `data/`.

## Configured pairs

Defined in `cot_report/config.py`:

| Slug     | CFTC code | Pair     | Notes                                  |
|----------|-----------|----------|----------------------------------------|
| `eurusd` | 099741    | EUR/USD  | Standard orientation                   |
| `usdjpy` | 097741    | USD/JPY  | Inverted: net-short yen = bullish USD/JPY |

Add a pair by appending a `Contract(...)` entry. The `inverted` flag only drives
the explanatory banner; raw numbers are always shown as the CFTC publishes them.

## Verifying the data source

The script reads the CFTC Socrata API:

```
https://publicreporting.cftc.gov/resource/6dca-aqww.json
```

That resource id (`6dca-aqww`) is the Legacy Futures-Only dataset. **On your
first run, confirm it returns data.** If a fetch reports "No rows returned":

1. Open https://publicreporting.cftc.gov/ and locate the
   *Commitments of Traders — Legacy Futures Only* dataset.
2. Copy its resource id (the code in the dataset's API endpoint).
3. Update `LEGACY_FUTURES_ONLY_RESOURCE` in `cot_report/fetch.py`.

CFTC column names contain historical typos (e.g. `noncomm_postions_spread_all`).
`fetch.py` already tolerates the known variants via `FIELD_MAP`; if the CFTC
renames a field, add the new spelling to the relevant list there.

> Note: this package was authored in an environment without network access to
> cftc.gov, so the fetch path is untested against the live API. The parse,
> storage, and render paths are tested with real sample data. Do a first run
> with `--limit 4` and eyeball the output before scheduling.

## Weekly scheduling

COT releases **Friday ~3:30 PM ET** (positions as of the prior Tuesday). Run a
bit after that.

**macOS / Linux (cron):**
```cron
# 4:00 PM Central every Friday
0 16 * * 5 cd /path/to/cot-report && /path/to/.venv/bin/python -m cot_report --all >> run.log 2>&1
```

**Windows (Task Scheduler):** create a Basic Task, weekly on Friday, action:
```
Program:   C:\path\to\.venv\Scripts\python.exe
Arguments: -m cot_report --all
Start in:  C:\path\to\cot-report
```

## Deploying to Vercel

The `output/cot-reports/` folder is a static site with no build step.

- **Drag-and-drop:** drop the folder onto https://vercel.com/new.
- **Git auto-deploy:** commit `output/cot-reports/` (or point Vercel's output
  directory at it), push, and Vercel redeploys on every push. Pair this with the
  cron job and add a `git add/commit/push` line after the generate step for a
  hands-off weekly refresh.

## Project layout

```
cot-report/
├── cot_report/
│   ├── __main__.py        CLI orchestrator
│   ├── config.py          pair definitions
│   ├── fetch.py           CFTC Socrata API client
│   ├── store.py           idempotent JSON history
│   ├── render.py          data → HTML (Jinja2)
│   └── templates/
│       ├── report.html.j2
│       └── index.html.j2
├── data/                  persisted history (Git-friendly JSON)
├── output/cot-reports/    generated static site
├── requirements.txt
└── README.md
```

## Design choices worth knowing

- **Official API over scraping.** Uses the CFTC Socrata API, not Tradingster
  HTML. A scheduled job should never depend on a third party's markup.
- **Week-over-week changes are computed from the stored series**, not read from
  the CFTC "change" columns, avoiding the typo-prone change fields.
- **Idempotent merge keyed by report date**, so re-running a week refreshes it
  rather than duplicating.
- **Atomic history writes**, so an interrupted run can't corrupt the JSON.
- **Presentation is fully in templates**; `render.py` only computes values.

Not investment advice.
