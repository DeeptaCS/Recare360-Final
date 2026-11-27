# ReCare 360 — Hackathon demo guide

Start fresh: `python -m scripts.seed --reset` (backend folder), then run API + UI. Password for all demo users is `SEED_USER_PASSWORD`.

Seeded synthetic patients (all labelled *synthetic*, scored by the real model and rules engine):

| Patient | Scenario | Model result* |
|---|---|---|
| **A** Ramesh Kulkarni (Cardiology) | 4 prior admissions, 11-day stay, 9 diagnoses, 24 meds | critical, many gaps |
| **B** Lakshmi Sundaram (Internal Med.) | 19 meds, medication confusion + transport barrier, follow-up unconfirmed | medium |
| **C** Anjali Reddy (Family Med.) | 2-day elective stay, 6 meds, follow-up confirmed, docs complete | low, 0 gaps |
| **D** Mohan Das | discharged 6 days ago; pre-recorded synthetic follow-up journey (contact attempts, overdue tasks) | high |

*values come from the trained model at seed time — read them in the UI, don't trust this table.

## 20-step acceptance walk-through
1. **Admin** signs in → Overview shows KPIs computed from the DB (3,000 UCI historical encounters + 4 synthetic).
2. **Patients → Import CSV** → choose `backend/data/sample_patients.csv`.
3. **Validate & preview**: 12 valid rows, 1 duplicate encounter code, 1 invalid row (bad age/date) with row-level errors → *Import 12 valid rows*.
4. Open an imported patient → **Run prediction** (or *Score unscored* on the Patients page).
5. **Risk & explanation** tab: probability, category, model version, completeness, SHAP bar chart, plain-language narrative.
6. **Care Worklist**: patient appears ranked; expand the row to see the transparent score breakdown (weights editable by admin).
7. **Action plan** tab: rule-generated interventions with reason, driver, owner, due date, protocol reference, approval status = pending.
8. **Care gaps** tab / **Discharge Readiness**: unresolved items with severity, responsible department and next action.
9. Sign in as **Dr. Rao / Dr. Iyer** → **Clinician Review** → open a plan (SHAP, interventions, gaps, notes).
10. **Modify** (change a due date, remove one) or **Approve**; try **Reject** on another patient (reason required) — no tasks are created.
11. Sign in as **Priya (Coordinator)** → **Care Coordination**: approved tasks are listed.
12. **Manage** a task: assign, schedule, change status.
13. **Patient Companion**: select patient → *Generate discharge summary* → draft shows unconfirmed medicines as "to be confirmed".
14. Clinician **Approve** → medicine details appear; click **Tamil / Hindi / Telugu** (*prepare*) and **Download PDF**.
15. Coordinator **Log contact** attempts (no answer → reached); three failures auto-mark *unable to contact* and escalate.
16. **Run reminder & overdue scan**: Patient D's past-due tasks become *overdue*/*escalated*; bell icon shows notifications (idempotent).
17. Patient profile → **Update information** (e.g. more emergency visits) → **Reassess risk**: new prediction, changed-feature table, previous vs latest.
18. **Timeline** tab shows the complete history (predictions, decisions, contacts, status changes).
19. **Analytics / Overview** reflect the activity; capacity simulator shows labelled hypothetical estimates.
20. **Settings → Audit log** (admin) lists every action above.

## Extended flow (discharge → return window → outcome)
21. Open Patient A (or B/C) → **Mark discharged** (clinician/admin). The patient now appears in **Likely to Return** with days since discharge and days left.
22. Patient profile → **What-if**: set "Number of medications" lower or "Discharge destination" to *Home with services* → compare current vs scenario score. Nothing is saved.
23. Patient profile → **Update information**: add a phone (+91…) and/or email, and a confirmed follow-up date → **Reminders** tab → *Send appointment reminder*. The outbox shows the real status (`not configured` unless Twilio/SMTP are set in `.env`).
24. Care Coordination → **Run reminder & overdue scan**: confirmed appointments within 2 days get an automatic reminder (idempotent), and the outbox at the bottom lists them.
25. After 30 days (or on the seeded synthetic patients with closed windows) → **Record outcome**. **Analytics → Readmission trends** shows weekly/monthly discharges, mean predicted risk and observed rate separately.
26. **Risk Intelligence → Calibration & subgroup performance** shows whether predicted risk matches observed outcomes overall and by gender, age band and race.

27. Patient profile → **Print summary**: a one-page summary (risk, drivers, plan, who approved, gaps, follow-up) → **Print / Save as PDF**.
28. **Overview → Today's priorities** lists the top patients with a one-line reason for each.

Completing an intervention never lowers risk — only a reassessment with new inputs does.
