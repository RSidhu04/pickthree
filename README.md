# PickThree

Helps a real estate investor go from 40 weekly listings to the 3 worth a closer look in under 10 minutes, with every number traceable to an assumption.

**Live URL:** https://pickthree-k64x.onrender.com
**Track:** 1. Investor Marketplace
**Video walkthrough:** TODO

## The problem

Maya gets about 40 listings a week and has 10 minutes between meetings to pick 3. Her spreadsheet buries the numbers, and a good flip and a good rental are different deals, so one column of "spread" misleads her. She needs a ranking she can read, argue with and trust on her phone.

## What I built

1. Open the app. The top 3 for a **flip** are at the top, each with its return, projected profit and how many checks it passes.
2. Switch **Flip / Rent**. The list re-ranks with rental math: cash-on-cash, cash flow, cap rate.
3. Tap a listing. You get a verdict, the checks it passes or fails, any data warnings, a stress test, and **the math line by line**, each line naming the assumption behind it.
4. Choose **Add to shortlist** and add a note. Open **Shortlist** to compare saved deals side by side.
5. Turn on **Stress test** (repairs +20%, ARV and rent −5%) to see which deals still hold up.
6. Open **Assumptions** to change any cost, rate or threshold. The list re-ranks and the change is saved.

## Key decisions

Full reasoning is in [docs/DECISION_LOG.md](docs/DECISION_LOG.md). The top three:

- **Two strategies, not one score.** Flip and rental are judged by different measures, so the app asks which one Maya is buying for.
- **The ranking explains itself.** Listings sort by how many plain pass/fail checks they meet, then by the strategy's main return. There is no hidden weighted score.
- **Suspicious data is flagged, not hidden.** For example, listing P029 has 4 beds in 872 sq ft and an ARV 181% above the Houston median per sq ft. It still ranks, with the warning beside it.

## Architecture

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2. All deal math lives in pure functions in `app/finance.py`, `app/ranking.py` and `app/quality.py`, with no web or database code mixed in.
- **Frontend:** plain HTML, CSS and JavaScript in `static/`, served by FastAPI. It only displays what the API computes, so the math exists in one place.
- **Database:** Postgres in production (Neon) and SQLite locally. Tables are `listings`, `shortlist` and `settings`, where `settings` holds the saved assumptions. The 30 seed listings load on first start, and reloading is idempotent, so a redeploy never duplicates or wipes data.
- **Hosting:** Render web service (`render.yaml`). A `Dockerfile` is included for Fly.io or Railway.
- **Cost at this scale:** $0/month on the free tiers. Render's free instance sleeps when idle, so the first request after a quiet spell takes about 30–50 seconds.

```
browser ──> FastAPI ──> ranking / finance / quality (pure functions)
                  └──> SQLAlchemy ──> Postgres (listings, shortlist, settings)
```

## Running locally

```bash
git clone <this repo> && cd pickthree
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
# open http://localhost:8000
```

Environment variables (see `.env.example`):

- `DATABASE_URL`: Postgres connection string. Optional locally; SQLite is used if it's unset. **Required in production**, because the server's disk is wiped on redeploy.
- `ANTHROPIC_API_KEY`: optional. Turns on AI deal summaries.
- `ANTHROPIC_MODEL`: optional. Sets which model writes the summaries.

## Tests

```bash
pytest                                                   # all 51 tests on SQLite
TEST_DATABASE_URL=postgresql://... pytest tests/test_api.py   # API tests on real Postgres
```

- `test_finance.py`: flip and rental math against hand-worked numbers. Covers the mortgage formula, the 70% rule boundary, state tax rates, all-cash purchases and the stress test.
- `test_rules.py`: data-quality rules, ranking order, pending handling, and the AI-summary number checker.
- `test_api.py`: endpoints, shortlist and assumptions persistence across a simulated redeploy, input validation, `HEAD /` support, and database URL handling.

CI (`.github/workflows/tests.yml`) runs everything on SQLite and runs the API tests on a Postgres 16 service.

## AI usage

See [docs/AI_LOG.md](docs/AI_LOG.md) and the exported history it links to.

## Known limitations

- **Single user.** There is no login. There is one shared shortlist and one set of assumptions, built for Maya. A second user would overwrite her settings.
- **Estimates can't be overridden per listing.** ARV, repairs and rent come from the listing. You can stress-test them globally but not correct one listing's ARV.
- **Property-tax rates are rough statewide averages.** Real rates vary by county.
- **The data checks are heuristics.** The ARV outlier check needs at least 3 listings in a city and can flag legitimate deals.
- **The AI summary checker has gaps.** It verifies dollar amounts and percentages only, not counts like beds or days. A wrong number that happens to equal another computed number would pass.
- **No database migrations.** Tables are created on startup, and a schema change would need Alembic.
