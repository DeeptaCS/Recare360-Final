from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import ADMIN, current_user, require_roles
from app.models.core import ClinicianReview, DischargeGap, Encounter, FollowupTask, Patient, PredictionExplanation, User
from app.services.common import (DEFAULT_WEIGHTS, PRIORITY_NOTE, audit, get_setting, scope_encounters, set_setting, thresholds)
from app.services.serialize import latest_prediction, pred_brief
from app.services.tasks import OPEN

router = APIRouter(prefix="/api", tags=["worklist"])


def weights(db):
    return {**DEFAULT_WEIGHTS, **get_setting(db, "priority_weights", {})}


def components(db, enc, pred, th, today):
    crit = th["critical"]
    days = (enc.expected_discharge_date - today).days if enc.expected_discharge_date and enc.discharge_status != "discharged" else None
    if enc.discharge_status == "discharged" and enc.actual_discharge_date:
        urgency = max(0.0, 1 - (today - enc.actual_discharge_date).days / 14)   # recently discharged stays urgent
    elif days is None:
        urgency = 0.2
    else:
        urgency = 1.0 if days <= 0 else max(0.0, 1 - days / 7)
    open_gaps = db.query(DischargeGap).filter_by(encounter_id=enc.id, status="open").count()
    tasks = db.query(FollowupTask).filter(FollowupTask.encounter_id == enc.id, FollowupTask.status.in_(OPEN)).all()
    overdue = [t for t in tasks if t.status in ("overdue", "escalated") or (t.due_date and t.due_date < today)]
    dues = [(t.due_date - today).days for t in tasks if t.due_date]
    deadline = 0.0 if not dues else (1.0 if min(dues) <= 0 else max(0.0, 1 - min(dues) / 7))
    return {"risk": min(pred.probability / crit, 1.0) if pred else 0.0, "urgency": urgency,
            "gaps": min(open_gaps / 5, 1.0), "overdue": min(len(overdue) / 3, 1.0), "deadline": deadline}, open_gaps, len(overdue)


def priority_reason(db, item, today) -> str:
    """One plain-language line built only from stored facts (risk, top model driver, gaps, overdue work, discharge timing)."""
    parts = [f"{item['risk_category'].capitalize()} risk ({item['probability'] * 100:.0f}%)"]
    pred = latest_prediction(db, item["encounter_id"])
    top = db.query(PredictionExplanation).filter(PredictionExplanation.prediction_id == pred.id, PredictionExplanation.shap_value > 0)         .order_by(PredictionExplanation.rank).first() if pred else None
    if top:
        parts.append(f"main driver: {top.label.lower()}" + (f" ({top.feature_value})" if top.feature_value not in (None, "Unknown") else ""))
    if item["open_gaps"]:
        parts.append(f"{item['open_gaps']} open care gap{'s' if item['open_gaps'] != 1 else ''}")
    if item["overdue_tasks"]:
        parts.append(f"{item['overdue_tasks']} overdue follow-up{'s' if item['overdue_tasks'] != 1 else ''}")
    if item["pending_approval"]:
        parts.append("plan awaiting clinician approval")
    if item["actual_discharge_date"]:
        parts.append(f"discharged {(today - item['actual_discharge_date']).days} day(s) ago")
    elif item["expected_discharge_date"]:
        d = (item["expected_discharge_date"] - today).days
        parts.append("discharge today" if d == 0 else f"discharge in {d} day(s)" if d > 0 else f"discharge overdue by {-d} day(s)")
    return " · ".join(parts)


@router.get("/worklist")
def worklist(category: str | None = None, department_id: int | None = None, discharge_from: date | None = None,
             discharge_to: date | None = None, coordinator_id: int | None = None, pending_approval: bool | None = None,
             overdue_action: bool | None = None, page_no: int = 1, size: int = 25,
             db: Session = Depends(get_db), user: User = Depends(current_user)):
    today, th, w = date.today(), thresholds(db), weights(db)
    q = scope_encounters(db.query(Encounter).join(Patient).filter(Encounter.is_historical.is_(False)), user)
    if department_id:
        q = q.filter(Encounter.department_id == department_id)
    if coordinator_id:
        q = q.filter(Encounter.assigned_coordinator_id == coordinator_id)
    if discharge_from:
        q = q.filter(func.coalesce(Encounter.actual_discharge_date, Encounter.expected_discharge_date) >= discharge_from)
    if discharge_to:
        q = q.filter(func.coalesce(Encounter.actual_discharge_date, Encounter.expected_discharge_date) <= discharge_to)
    pending_ids = {r for (r,) in db.query(ClinicianReview.encounter_id).filter_by(status="pending")}
    items = []
    for e in q.all():
        pred = latest_prediction(db, e.id)
        if not pred:
            continue   # unscored patients are listed on the Patients page until a prediction exists
        comp, gaps_n, overdue_n = components(db, e, pred, th, today)
        score = round(sum(w[k] * comp[k] for k in comp), 1)
        items.append({"patient_id": e.patient_id, "encounter_id": e.id, "patient_name": e.patient.full_name, "mrn": e.patient.mrn,
                      "is_synthetic": e.patient.is_synthetic, "department": e.department.name if e.department else None,
                      "age": e.patient.age, "risk_category": pred.risk_category, "probability": pred.probability,
                      "expected_discharge_date": e.expected_discharge_date, "actual_discharge_date": e.actual_discharge_date,
                      "open_gaps": gaps_n, "overdue_tasks": overdue_n, "pending_approval": e.id in pending_ids,
                      "coordinator_id": e.assigned_coordinator_id, "priority_score": score, "components": comp})
    if category:
        items = [i for i in items if i["risk_category"] == category]
    if pending_approval is not None:
        items = [i for i in items if i["pending_approval"] == pending_approval]
    if overdue_action:
        items = [i for i in items if i["overdue_tasks"] > 0]
    items.sort(key=lambda i: -i["priority_score"])
    total = len(items)
    page_items = items[(page_no - 1) * size: page_no * size]
    for i in page_items:
        i["reason"] = priority_reason(db, i, today)
    return {"total": total, "page": page_no, "size": size, "items": page_items,
            "weights": w, "explanation": PRIORITY_NOTE, "thresholds": th}


RETURN_WINDOW_DAYS = 30


@router.get("/likely-to-return")
def likely_to_return(category: str | None = None, department_id: int | None = None,
                     db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Discharged patients still inside the 30-day readmission window, highest predicted risk first."""
    today = date.today()
    base = scope_encounters(db.query(Encounter).join(Patient).filter(Encounter.is_historical.is_(False)), user)
    if department_id:
        base = base.filter(Encounter.department_id == department_id)
    awaiting = base.filter(Encounter.discharge_status != "discharged").count()
    items, unscored = [], 0
    for e in base.filter(Encounter.discharge_status == "discharged", Encounter.actual_discharge_date.isnot(None)).all():
        since = (today - e.actual_discharge_date).days
        if since < 0 or since > RETURN_WINDOW_DAYS:
            continue
        pred = latest_prediction(db, e.id)
        if not pred:
            unscored += 1
            continue
        items.append({"patient_id": e.patient_id, "encounter_id": e.id, "patient_name": e.patient.full_name, "mrn": e.patient.mrn,
                      "is_synthetic": e.patient.is_synthetic, "department": e.department.name if e.department else None,
                      "age": e.patient.age, "risk_category": pred.risk_category, "probability": pred.probability,
                      "discharge_date": e.actual_discharge_date, "window_end": e.actual_discharge_date + timedelta(days=RETURN_WINDOW_DAYS),
                      "days_since_discharge": since, "days_left": RETURN_WINDOW_DAYS - since,
                      "open_gaps": db.query(DischargeGap).filter_by(encounter_id=e.id, status="open").count(),
                      "open_tasks": db.query(FollowupTask).filter(FollowupTask.encounter_id == e.id, FollowupTask.status.in_(OPEN)).count()})
    if category:
        items = [i for i in items if i["risk_category"] == category]
    items.sort(key=lambda i: (-i["probability"], i["days_left"]))
    return {"window_days": RETURN_WINDOW_DAYS, "total": len(items), "items": items,
            "expected_readmissions": round(sum(i["probability"] for i in items), 2),
            "still_admitted": awaiting, "discharged_unscored": unscored,
            "note": "Probabilities are model estimates of readmission within 30 days of discharge. The expected count is the sum of "
                    "those probabilities across the listed patients — an estimate, not a forecast of dates or a guarantee."}


@router.put("/worklist/weights")
def set_weights(body: dict, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN))):
    new = {}
    for k in DEFAULT_WEIGHTS:
        try:
            new[k] = float(body[k])
        except (KeyError, TypeError, ValueError):
            raise HTTPException(422, f"Provide numeric weight for '{k}'")
        if new[k] < 0 or new[k] > 100:
            raise HTTPException(422, "Weights must be between 0 and 100")
    if sum(new.values()) <= 0:
        raise HTTPException(422, "At least one weight must be positive")
    set_setting(db, "priority_weights", new)
    audit(db, user, "settings.priority_weights", "settings", "priority_weights", new)
    db.commit()
    return new
