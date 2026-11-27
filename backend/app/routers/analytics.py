"""All analytics are computed from persisted records. Observed (historical) and predicted values are reported separately."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, extract, func
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import ADMIN, CLINICIAN, require_roles
from app.models.core import (ClinicianReview, Department, DischargeGap, Encounter, FollowupTask, Patient, RiskPrediction, User)
from app.services.tasks import OPEN

router = APIRouter(prefix="/api/analytics", tags=["analytics"])
ALLOWED = require_roles(ADMIN, CLINICIAN)
CATS = ["low", "medium", "high", "critical"]


def latest_pred_ids(db):
    return db.query(func.max(RiskPrediction.id).label("pid")).group_by(RiskPrediction.encounter_id).subquery()


def current_q(db, date_from, date_to, department_id, patient_category, risk, user):
    q = db.query(Encounter).join(Patient).filter(Encounter.is_historical.is_(False))
    if user.role.name == CLINICIAN:
        q = q.filter(Encounter.assigned_clinician_id == user.id)
    if date_from:
        q = q.filter(Encounter.admission_date >= date_from)
    if date_to:
        q = q.filter(Encounter.admission_date <= date_to)
    if department_id:
        q = q.filter(Encounter.department_id == department_id)
    if patient_category == "synthetic":
        q = q.filter(Patient.is_synthetic.is_(True))
    elif patient_category == "imported":
        q = q.filter(Patient.data_source == "csv_import")
    if risk:
        sub = latest_pred_ids(db)
        q = q.join(RiskPrediction, RiskPrediction.encounter_id == Encounter.id).join(sub, sub.c.pid == RiskPrediction.id).filter(RiskPrediction.risk_category == risk)
    return q


def pred_map(db, enc_ids):
    if not enc_ids:
        return {}
    sub = latest_pred_ids(db)
    rows = db.query(RiskPrediction).join(sub, sub.c.pid == RiskPrediction.id).filter(RiskPrediction.encounter_id.in_(enc_ids)).all()
    return {p.encounter_id: p for p in rows}


@router.get("/overview")
def overview(date_from: date | None = None, date_to: date | None = None, department_id: int | None = None,
             patient_category: str | None = None, risk: str | None = None,
             db: Session = Depends(get_db), user: User = Depends(ALLOWED)):
    encs = current_q(db, date_from, date_to, department_id, patient_category, risk, user).all()
    ids = [e.id for e in encs]
    pm = pred_map(db, ids)
    dist = {c: 0 for c in CATS}
    for p in pm.values():
        dist[p.risk_category] += 1
    today = date.today()
    tasks = db.query(FollowupTask).filter(FollowupTask.encounter_id.in_(ids)).all() if ids else []
    active = [t for t in tasks if t.status != "cancelled"]
    done = [t for t in active if t.status == "completed"]
    overdue = [t for t in tasks if t.status in ("overdue", "escalated") or (t.status in OPEN and t.due_date and t.due_date < today)]
    outcomes = [e for e in encs if e.observed_readmit_30d is not None]
    hist = db.query(Encounter).filter(Encounter.is_historical.is_(True))
    if department_id:
        hist = hist.filter(Encounter.department_id == department_id)
    hn = hist.count()
    hr = hist.filter(Encounter.observed_readmit_30d.is_(True)).count()
    return {
        "current": {
            "total_patients": len({e.patient_id for e in encs}), "total_encounters": len(encs),
            "discharged": sum(1 for e in encs if e.discharge_status == "discharged"),
            "scored": len(pm), "high_risk": dist["high"] + dist["critical"], "predicted_distribution": dist,
            "followup_tasks_total": len(active), "followup_completion_pct": round(100 * len(done) / len(active), 1) if active else None,
            "overdue_interventions": len(overdue),
            "pending_clinician_approvals": db.query(ClinicianReview).filter(ClinicianReview.status == "pending", ClinicianReview.encounter_id.in_(ids)).count() if ids else 0,
            "unresolved_care_gaps": db.query(DischargeGap).filter(DischargeGap.status == "open", DischargeGap.encounter_id.in_(ids)).count() if ids else 0,
            "recorded_outcomes": len(outcomes), "observed_30d_readmissions_recorded": sum(1 for e in outcomes if e.observed_readmit_30d),
            "label": "Current operational records. Risk values are MODEL PREDICTIONS, not outcomes.",
        },
        "historical": {
            "encounters": hn, "observed_30d_readmissions": hr, "observed_rate": round(hr / hn, 4) if hn else None,
            "label": "OBSERVED outcomes from the public UCI Diabetes 130-US Hospitals dataset (1999-2008); not from this hospital.",
        },
        "notes": ["Readmission prevention rates are not calculated: no controlled outcome data exists for ReCare 360 interventions."],
    }


@router.get("/departments")
def departments(date_from: date | None = None, date_to: date | None = None, patient_category: str | None = None,
                db: Session = Depends(get_db), user: User = Depends(ALLOWED)):
    out = []
    for d in db.query(Department).order_by(Department.name):
        encs = current_q(db, date_from, date_to, d.id, patient_category, None, user).all()
        ids = [e.id for e in encs]
        pm = pred_map(db, ids)
        tasks = db.query(FollowupTask).filter(FollowupTask.encounter_id.in_(ids)).all() if ids else []
        today = date.today()
        active = [t for t in tasks if t.status != "cancelled"]
        h = db.query(Encounter).filter(Encounter.is_historical.is_(True), Encounter.department_id == d.id)
        hn, hr = h.count(), h.filter(Encounter.observed_readmit_30d.is_(True)).count()
        out.append({
            "department_id": d.id, "department": d.name, "current_encounters": len(encs), "scored": len(pm),
            "mean_predicted_risk": round(sum(p.probability for p in pm.values()) / len(pm), 4) if pm else None,
            "high_risk": sum(1 for p in pm.values() if p.risk_category in ("high", "critical")),
            "open_gaps": db.query(DischargeGap).filter(DischargeGap.status == "open", DischargeGap.encounter_id.in_(ids)).count() if ids else 0,
            "overdue_tasks": sum(1 for t in tasks if t.status in ("overdue", "escalated") or (t.status in OPEN and t.due_date and t.due_date < today)),
            "followup_completion_pct": round(100 * sum(t.status == "completed" for t in active) / len(active), 1) if active else None,
            "historical_encounters": hn, "historical_observed_rate": round(hr / hn, 4) if hn else None})
    return {"items": out, "note": "historical_observed_rate = observed UCI outcomes; mean_predicted_risk = model output on current records"}


@router.get("/readmissions")
def readmissions(department_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(ALLOWED)):
    hist = db.query(Encounter).join(Patient).filter(Encounter.is_historical.is_(True))
    if department_id:
        hist = hist.filter(Encounter.department_id == department_id)
    rows = hist.all()
    bands = {}
    for e in rows:
        a = e.patient.age
        b = "unknown" if a is None else f"{(a // 10) * 10}-{(a // 10) * 10 + 9}"
        x = bands.setdefault(b, [0, 0])
        x[0] += 1
        x[1] += 1 if e.observed_readmit_30d else 0
    pm = pred_map(db, [e.id for e in rows])
    cal = {c: {"n": 0, "observed": 0, "predicted_sum": 0.0} for c in CATS}
    for e in rows:
        p = pm.get(e.id)
        if p:
            c = cal[p.risk_category]
            c["n"] += 1
            c["observed"] += 1 if e.observed_readmit_30d else 0
            c["predicted_sum"] += p.probability
    trend = db.query(extract("year", Encounter.actual_discharge_date).label("y"), extract("month", Encounter.actual_discharge_date).label("m"),
                     func.count(Encounter.id), func.sum(case((Encounter.observed_readmit_30d.is_(True), 1), else_=0))) \
        .filter(Encounter.is_historical.is_(False), Encounter.actual_discharge_date.isnot(None)).group_by("y", "m").order_by("y", "m").all()
    return {
        "historical_by_age": [{"band": k, "encounters": v[0], "observed_readmissions": v[1], "observed_rate": round(v[1] / v[0], 4)} for k, v in sorted(bands.items())],
        "historical_backtest_by_predicted_category": [
            {"category": c, "encounters": v["n"], "observed_rate": round(v["observed"] / v["n"], 4) if v["n"] else None,
             "mean_predicted": round(v["predicted_sum"] / v["n"], 4) if v["n"] else None} for c, v in cal.items()],
        "backtest_note": "Back-test uses only UCI encounters from the model's held-out test split (never seen in training).",
        "current_discharge_trend": [{"month": f"{int(y)}-{int(m):02d}", "discharged": n, "recorded_readmissions": int(r or 0)} for y, m, n, r in trend],
    }


@router.get("/capacity")
def capacity(readmissions: int | None = None, avg_los: float | None = None, beds: int = 300, occupancy_pct: float = 80,
             period_days: int = 365, reach_pct: float = 50, reduction_pct: float = 10, department_id: int | None = None,
             db: Session = Depends(get_db), user: User = Depends(ALLOWED)):
    q = db.query(Encounter).filter(Encounter.is_historical.is_(True))
    if department_id:
        q = q.filter(Encounter.department_id == department_id)
    h_read = q.filter(Encounter.observed_readmit_30d.is_(True)).count()
    h_los = db.query(func.avg(Encounter.length_of_stay)).filter(Encounter.is_historical.is_(True))
    if department_id:
        h_los = h_los.filter(Encounter.department_id == department_id)
    h_los = h_los.scalar()
    inputs = {"readmissions": readmissions if readmissions is not None else h_read, "avg_los": avg_los if avg_los is not None else float(h_los or 0),
              "beds": beds, "occupancy_pct": occupancy_pct, "period_days": period_days, "reach_pct": reach_pct, "reduction_pct": reduction_pct}

    def calc(red):
        base = inputs["readmissions"] * inputs["avg_los"]
        avoided = base * inputs["reach_pct"] / 100 * red / 100
        equiv = avoided / max(period_days, 1)
        occupied = beds * occupancy_pct / 100
        return {"reduction_pct": red, "historical_readmission_bed_days": round(base, 1), "hypothetical_avoided_bed_days": round(avoided, 1),
                "equivalent_beds_freed": round(equiv, 2), "pct_of_occupied_beds": round(100 * equiv / occupied, 2) if occupied else None}

    return {"inputs": inputs, "derived_from_database": {"historical_readmissions": h_read, "avg_length_of_stay": round(float(h_los or 0), 2)},
            "result": calc(reduction_pct), "scenarios": [calc(r) for r in (5, 10, 20)],
            "disclaimer": ("ESTIMATE ONLY. Assumes the stated reach and relative reduction in readmissions; reduction is hypothetical and not "
                           "demonstrated by ReCare 360. Bed-days use the average index length of stay as a proxy for readmission stays. "
                           "Not guaranteed savings.")}


def _band(age):
    return "unknown" if age is None else "<40" if age < 40 else "40-59" if age < 60 else "60-79" if age < 80 else "80+"


def _metrics(rows):
    """rows: [(predicted, observed_bool)] -> n, observed rate, mean predicted, calibration gap, ROC-AUC (when both classes exist)."""
    from sklearn.metrics import roc_auc_score
    n = len(rows)
    obs = sum(o for _, o in rows)
    mp = sum(p for p, _ in rows) / n if n else None
    auc = round(float(roc_auc_score([int(o) for _, o in rows], [p for p, _ in rows])), 3) if n >= 30 and 0 < obs < n else None
    return {"n": n, "observed_rate": round(obs / n, 4) if n else None, "mean_predicted": round(mp, 4) if mp is not None else None,
            "calibration_gap": round(mp - obs / n, 4) if n else None, "roc_auc": auc, "small_sample": n < 30}


@router.get("/model-quality")
def model_quality(db: Session = Depends(get_db), user: User = Depends(ALLOWED)):
    """Calibration and subgroup performance on the held-out UCI test encounters (back-test). Real predictions vs real observed outcomes."""
    sub = latest_pred_ids(db)
    data = db.query(Encounter, Patient, RiskPrediction).join(Patient, Patient.id == Encounter.patient_id) \
        .join(RiskPrediction, RiskPrediction.encounter_id == Encounter.id).join(sub, sub.c.pid == RiskPrediction.id) \
        .filter(Encounter.is_historical.is_(True), Encounter.observed_readmit_30d.isnot(None)).all()
    rows = sorted(((p.probability, bool(e.observed_readmit_30d), pt) for e, pt, p in data), key=lambda r: r[0])
    n = len(rows)
    if n < 100:
        return {"available": False, "reason": f"Only {n} back-tested historical encounters are stored; run the seed script with the UCI data."}
    k = 8
    bins = []
    for i in range(k):
        chunk = rows[i * n // k:(i + 1) * n // k]
        m = _metrics([(p, o) for p, o, _ in chunk])
        bins.append({"bin": i + 1, "n": m["n"], "mean_predicted": m["mean_predicted"], "observed_rate": m["observed_rate"]})
    groups = {}
    for name, fn in (("gender", lambda pt: pt.gender or "unknown"), ("age band", lambda pt: _band(pt.age)), ("race", lambda pt: pt.race or "unknown")):
        g = {}
        for p, o, pt in rows:
            g.setdefault(fn(pt), []).append((p, o))
        groups[name] = [{"group": v, **_metrics(rs)} for v, rs in sorted(g.items())]
    from sklearn.metrics import brier_score_loss
    return {"available": True, "n": n, "overall": {**_metrics([(p, o) for p, o, _ in rows]),
                                                  "brier": round(float(brier_score_loss([int(o) for _, o, _ in rows], [p for p, _, _ in rows])), 4)},
            "reliability": bins, "subgroups": groups,
            "notes": ["Held-out UCI test encounters only (never used in training). Observed outcomes are real; they are not from this hospital.",
                      "calibration_gap = mean predicted - observed rate. Near 0 means probabilities are well calibrated for that group.",
                      "Groups under 30 encounters are flagged small_sample and their figures should not be interpreted.",
                      "Differences between groups are descriptive. They do not by themselves prove or rule out unfair treatment."]}


@router.get("/trends")
def trends(period: str = "week", department_id: int | None = None, patient_category: str | None = None,
           db: Session = Depends(get_db), user: User = Depends(ALLOWED)):
    """Time trends from encounters recorded in THIS system (by actual discharge date). Predicted and observed stay separate."""
    if period not in ("week", "month"):
        raise HTTPException(422, "period must be 'week' or 'month'")
    encs = [e for e in current_q(db, None, None, department_id, patient_category, None, user).all() if e.actual_discharge_date]
    pm = pred_map(db, [e.id for e in encs])

    def key(d):
        return (d - timedelta(days=d.weekday())).isoformat() if period == "week" else f"{d.year}-{d.month:02d}"

    def agg(items):
        ps = [pm[e.id] for e in items if e.id in pm]
        out = [e for e in items if e.observed_readmit_30d is not None]
        return {"discharged": len(items), "scored": len(ps), "mean_predicted_risk": round(sum(p.probability for p in ps) / len(ps), 4) if ps else None,
                "high_risk": sum(p.risk_category in ("high", "critical") for p in ps), "outcomes_recorded": len(out),
                "recorded_readmissions": sum(bool(e.observed_readmit_30d) for e in out),
                "observed_rate": round(sum(bool(e.observed_readmit_30d) for e in out) / len(out), 4) if out else None}

    buckets, dept = {}, {}
    for e in encs:
        buckets.setdefault(key(e.actual_discharge_date), []).append(e)
        dept.setdefault(e.department.name if e.department else "Unassigned", {}).setdefault(key(e.actual_discharge_date), []).append(e)
    return {"period": period, "series": [{"period": k, **agg(v)} for k, v in sorted(buckets.items())],
            "by_department": [{"department": d, **agg([e for v in b.values() for e in v]),
                               "series": [{"period": k, **agg(v)} for k, v in sorted(b.items())]} for d, b in sorted(dept.items())],
            "label": ("Predicted values are model outputs on discharges recorded in ReCare 360. Observed values appear only where an outcome has been "
                      "recorded. Demo patients are synthetic. The UCI dataset has no dates, so it cannot contribute to time trends."),
            "total_discharged": len(encs)}
