# ReCare 360 — Beyond Prediction. Towards Prevention.

AI-assisted **30-day hospital readmission risk and care-coordination** platform: predict → explain → prioritise → recommend → clinician-approve → coordinate → monitor.
A **clinical decision-support prototype** — not an autonomous diagnostic or treatment system. All demo patients are synthetic.

| Layer | Tech |
|---|---|
| Frontend | React 18 · TypeScript · Vite · Tailwind · Recharts · React Router · Axios |
| Backend | FastAPI · Pydantic · SQLAlchemy 2 · Alembic · psycopg 3 · APScheduler |
| ML | pandas · scikit-learn · XGBoost · SHAP · joblib (trained on the UCI Diabetes 130-US Hospitals data) |
| DB | PostgreSQL (25 tables, migrations in `backend/alembic`) |
| Tests | pytest (API/workflow/ML, real PostgreSQL test DB) · Vitest + React Testing Library |

## Repository layout
```
backend/   app/{core,models,routers,services,ml}  alembic/  scripts/{init_db,seed,fetch_uci}.py  tests/  assets/fonts/
frontend/  src/{components,pages,test}
docs/      MODEL_EVALUATION.md  DEMO_GUIDE.md  PROGRESS.md
.env.example   docker-compose.yml
```

## Quick start (local, Windows/macOS/Linux)
Prerequisites: Python 3.12, Node 20+, PostgreSQL running on `localhost:5432`.

```bash
cp .env.example .env            # then edit DB_PASSWORD, JWT_SECRET, SEED_USER_PASSWORD  (.env is git-ignored)
python3.12 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt     # Windows: .venv\Scripts\...

cd backend
python -m scripts.init_db       # creates recare360_db if missing + applies Alembic migrations
python -m scripts.fetch_uci     # downloads the public UCI dataset into backend/data (or place diabetic_data.csv there manually)
python -m app.ml.train          # trains LR / RF / XGBoost, selects by validation PR-AUC, writes artifacts/ + docs/MODEL_EVALUATION.md
python -m scripts.seed          # roles, users, rules, UCI historical sample, synthetic patients A-D, sample CSV
uvicorn app.main:app --port 8000     # API docs: http://localhost:8000/docs

cd ../frontend && npm install && npm run dev                         # http://localhost:5173 (proxies /api to :8000)
```
Reset demo data at any time: `python -m scripts.seed --reset`.

### Docker
```bash
cp .env.example .env     # set real values
docker compose up --build   # UI http://localhost:8080 · API http://localhost:8000/docs
```
The backend container waits for Postgres, migrates, downloads the dataset, trains the model and seeds on first start (a few minutes).
*The compose file validates (`docker compose config`), but the images have not been built/run in this environment — treat the Docker path as untested until you run it once.*

### Demo accounts (password = `SEED_USER_PASSWORD` in `.env`)
`admin@recare360.demo` (Administrator) · `dr.rao@recare360.demo`, `dr.iyer@recare360.demo` (Clinicians) · `priya.coord@recare360.demo`, `arun.coord@recare360.demo` (Coordinators)

### Tests
```bash
cd backend && ../.venv/bin/python -m pytest tests -q     # uses an isolated DB `recare360_test` (created & seeded automatically)
cd frontend && npm test
```

## Configuration (environment variables)
| Variable | Purpose |
|---|---|
| `DB_HOST/PORT/NAME/USER/PASSWORD` | PostgreSQL connection (never hard-coded, never returned by the API) |
| `JWT_SECRET`, `JWT_EXPIRE_MINUTES` | token signing |
| `SEED_USER_PASSWORD` | password given to demo users by the seed script |
| `LLM_PROVIDER` = `none` \| `anthropic` \| `ollama` | optional GenAI prose in discharge documents |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | needed only for `anthropic` — **backend-only, never in frontend code** |
| `OLLAMA_URL`, `OLLAMA_MODEL` | free local alternative (`ollama`) |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` | SMS reminders (backend-only; patient phones must be in +country-code format) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS` | email reminders |
| `HOSPITAL_NAME` | name shown in reminder messages |

### External dependencies
| Dependency | Needed for | Required? |
|---|---|---|
| PostgreSQL | all persistence | yes |
| UCI dataset (public, CC BY 4.0) | model training + historical records | yes (download script included) |
| Anthropic API key **or** local Ollama | AI-written plain-language prose in the Care Passport | **optional** — without it the passport is a fixed template and is labelled "template (no LLM configured)" |
| Twilio account (SMS) and/or an SMTP server (email) | patient reminder messages | **optional** — set the `TWILIO_*` / `SMTP_*` variables in `.env`. Without them messages are still prepared and listed in the outbox as `not configured`; nothing is reported as sent. |

## Documentation
* Interactive API docs: `http://localhost:8000/docs` (OpenAPI) — every endpoint is implemented and role-protected.
* Model report: [docs/MODEL_EVALUATION.md](docs/MODEL_EVALUATION.md) · Demo script: [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) · Status/backlog: [docs/PROGRESS.md](docs/PROGRESS.md)

## Safety & design notes
* Backend enforces roles (admin / clinician / coordinator) and row-level scope; the UI hiding is cosmetic only. Important actions go to `audit_logs`.
* Risk probabilities come only from the trained model; if inference fails the API returns `503` — no placeholder score. Thresholds are configurable and explicitly *not clinically validated*.
* SHAP values are statistical contributions, not causal explanations. Interventions come from a configurable rules engine (no LLM prescribing). Nothing becomes an active task without clinician approval; rejected plans never create tasks.
* Care Gap Radar reports **operational** gaps only — it never declares a patient medically unfit for discharge.
* Passport facts (diagnosis, medicines, doses, appointments) are rendered from DB records; the optional LLM may add only prose, which is validated (unsupported numbers rejected) before display. Unconfirmed items show "to be confirmed". Translations of headings/standard messages are fixed phrase templates and should be checked by a qualified translator.
* Analytics distinguish **observed** (historical UCI) from **predicted** values; readmission *prevention* rates are deliberately not computed. The bed-capacity simulator is a labelled hypothetical estimate.
