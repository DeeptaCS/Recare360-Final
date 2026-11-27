# Development progress report

Status legend: ✅ implemented and verified here · 🟡 implemented, not verified in a live browser/Docker · ⛔ not done

## Verification actually performed
* Backend: `pytest` — **21 tests pass** against real PostgreSQL (`recare360_test`) and the real trained model (auth, RBAC, row-level scope, CSV validation/duplicates, SHAP, scenario ordering, review reject/modify/approve, task lifecycle, care-gap resolution, reassessment, overdue scan, discharge in 4 languages + PDFs, analytics, capacity maths).
* Frontend: `tsc --noEmit` clean; `vite build` succeeds; **9 Vitest tests pass**.
* Live: API + Vite proxy started against the demo DB; login, analytics and worklist calls return DB-derived data.
* **Not performed:** clicking through the UI in a browser (no browser tool in this session), responsive-layout visual checks, Docker image build/run, a real LLM call (no API key supplied).

## Model (from `docs/MODEL_EVALUATION.md`)
XGBoost selected by validation PR-AUC over logistic regression and random forest (patient-grouped split; no patient in two partitions). Performance is modest, as is typical for this dataset (test ROC-AUC ≈ 0.66, PR-AUC ≈ 0.20, base rate 11.4 %). Thresholds are model-derived defaults and **not clinically validated**.

## Backlog (by phase)
| Phase | Item | Status |
|---|---|---|
| 1 | Repo, React, FastAPI, PostgreSQL, Docker, env config, auth, RBAC, design system, sidebar/routing, migrations | ✅ (Docker 🟡) |
| 2 | UCI download, preprocessing, model comparison/eval, serialization, prediction API, SHAP, CSV import, registry, profile | ✅ |
| 3 | Risk classes, worklist + configurable weights, rules engine, interventions, Care Gap Radar, action plan | ✅ |
| 4 | Review queue, approve/modify/reject/reassess, notes, history, task generation, audit | ✅ |
| 5 | Scheduling, assignment, contact logs, status history, overdue detection, escalation, notifications, timeline, reassessment history | ✅ |
| 6 | Summary generation, Tamil/Hindi/Telugu, PDF, template fallback, clinician approval | ✅ (LLM path 🟡 — unexercised without a key) |
| 7 | Overview, department analytics, observed-vs-predicted, capacity simulator, filters | ✅ |
| 8 | Unit/API/auth/authz/approval/follow-up/CSV tests, seed/reset, README | ✅ |
| 8 | Browser E2E + responsive testing | ⛔ not automated; manual check required |

## Known limitations / honest notes
* UCI data has no admission dates, so historical metrics are by department/age band, not time trends; the monthly trend only covers recorded current discharges.
* Translations: headings and standard messages use fixed phrase templates (written for this prototype, not professionally reviewed). Medicine names/doses/dates are copied verbatim. When an LLM is configured it may translate only the optional prose, and that output is validated.
* LLM validation checks numbers and structure; it cannot prove semantic correctness — hence the "AI-generated, verify" label.
* Warning signs and emergency text in the passport are generic, hospital-configurable defaults awaiting clinical sign-off; no hospital phone number is invented ("call your local emergency number").
* Intervention rule protocol references (`RC360-PROT-*`) are placeholder demo protocols pending local clinical governance.
* SMS (Twilio) and email (SMTP) reminders are implemented but **unverified against a live provider** (no credentials supplied). Without credentials messages are prepared and recorded as `not configured`. Non-English reminder wording is a fixed template, not professionally reviewed.
* Time trends use only discharges recorded in ReCare 360 (UCI has no dates). The demo cohort of 40 dated patients is synthetic, and its outcomes (recorded only where the 30-day window has closed) are synthetic draws from each patient's own predicted probability, labelled as such in the timeline.
* What-if is a model-sensitivity check, not an estimate of what an intervention would achieve. Subgroup/calibration figures are descriptive back-test results on UCI data and do not establish fairness on a local population.
* Added after the first review: Likely to Return, Mark discharged, Record outcome, what-if, patient reminders + outbox, weekly/monthly trends, calibration and subgroup report, end-to-end flow test (`tests/test_flow.py`).
* Also added: printable one-page patient summary (Patient profile → Print summary → Print / Save as PDF) and a "Today's priorities" card on Overview with a one-line, fact-based reason per patient.
* Live email was attempted with a Gmail account and failed with an SMTP timeout on the development network (outbound SMTP appears blocked); delivery is therefore still unverified. Gmail also requires an app password, not the account password.
* Logout revokes tokens server-side; tokens are kept in `sessionStorage` (session only), never business data.
