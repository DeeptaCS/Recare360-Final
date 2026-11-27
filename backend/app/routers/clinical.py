"""Interventions, clinician approval gateway and care gaps."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import ADMIN, CLINICIAN, COORDINATOR, current_user, require_roles
from app.ml import inference
from app.models.core import (ClinicianReview, DischargeGap, Encounter, FollowupTask, Intervention, RiskPrediction, TaskStatusHistory, User)
from app.services import gaps as gapsvc
from app.services import risk
from app.services.common import (audit, current_encounter, event, get_encounter_for, notify, now, scope_encounters)
from app.services.serialize import gap_dict, intervention_dict

router = APIRouter(prefix="/api", tags=["clinical workflow"])

TYPES = ["followup_phone_call", "medication_reconciliation", "pharmacist_review", "home_care_assessment", "caregiver_education",
         "followup_appointment_scheduling", "patient_education", "telehealth_followup"]


# ---------------- interventions ----------------
@router.get("/interventions")
def list_interventions(encounter_id: int | None = None, patient_id: int | None = None, approval_status: str | None = None,
                       status: str | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = scope_encounters(db.query(Intervention).join(Encounter, Intervention.encounter_id == Encounter.id), user)
    if encounter_id:
        q = q.filter(Intervention.encounter_id == encounter_id)
    if patient_id:
        q = q.filter(Encounter.patient_id == patient_id)
    if approval_status:
        q = q.filter(Intervention.approval_status == approval_status)
    if status:
        q = q.filter(Intervention.status == status)
    return [intervention_dict(i) for i in q.order_by(Intervention.id.desc()).limit(500)]


class InterventionIn(BaseModel):
    encounter_id: int
    intervention_type: str
    title: str = Field(min_length=3, max_length=160)
    reason: str = Field(min_length=3)
    risk_driver: str = "Clinician-identified"
    suggested_owner: str = "coordinator"
    due_date: date | None = None
    priority: str = "medium"


@router.post("/interventions", status_code=201)
def create_intervention(body: InterventionIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if body.intervention_type not in TYPES:
        raise HTTPException(422, f"intervention_type must be one of {TYPES}")
    if body.priority not in ("low", "medium", "high"):
        raise HTTPException(422, "priority must be low, medium or high")
    enc = get_encounter_for(db, user, body.encounter_id)
    review = db.query(ClinicianReview).filter_by(encounter_id=enc.id, status="pending").first()
    if not review:
        review = ClinicianReview(encounter_id=enc.id, status="pending", original_recommendation=[])
        db.add(review)
        db.flush()
    iv = Intervention(**body.model_dump(), review_id=review.id, source="manual", protocol_ref="Manually proposed (no rule reference)",
                      approval_status="pending", status="proposed", created_by=user.id)
    db.add(iv)
    db.flush()
    event(db, enc.patient_id, enc.id, "intervention_proposed", f"Intervention proposed manually: {iv.title}", {"id": iv.id}, user)
    audit(db, user, "intervention.create", "intervention", iv.id)
    gapsvc.sync_gaps(db, enc)
    db.commit()
    return intervention_dict(iv)


class InterventionPatch(BaseModel):
    title: str | None = None
    due_date: date | None = None
    priority: str | None = None
    suggested_owner: str | None = None
    cancel: bool = False


@router.put("/interventions/{iid}")
def update_intervention(iid: int, body: InterventionPatch, db: Session = Depends(get_db),
                        user: User = Depends(require_roles(ADMIN, CLINICIAN))):
    iv = db.get(Intervention, iid)
    if not iv:
        raise HTTPException(404, "Intervention not found")
    get_encounter_for(db, user, iv.encounter_id)
    if iv.approval_status != "pending" and not body.cancel:
        raise HTTPException(409, "Approved/decided interventions can only be changed through a clinician review decision or cancelled")
    for k in ("title", "due_date", "priority", "suggested_owner"):
        v = getattr(body, k)
        if v is not None:
            setattr(iv, k, v)
    if body.cancel:
        iv.status = "cancelled"
        for t in db.query(FollowupTask).filter_by(intervention_id=iv.id).filter(FollowupTask.status.notin_(["completed", "cancelled"])):
            t.status = "cancelled"
            db.add(TaskStatusHistory(task_id=t.id, old_status="pending", new_status="cancelled", changed_by=user.id, note="Intervention cancelled"))
    audit(db, user, "intervention.update", "intervention", iid, body.model_dump(exclude_none=True, mode="json"))
    db.commit()
    return intervention_dict(iv)


# ---------------- clinician review ----------------
def review_dict(r: ClinicianReview, db: Session, full: bool = False) -> dict:
    ivs = db.query(Intervention).filter_by(review_id=r.id).order_by(Intervention.id).all()
    from app.services.serialize import latest_prediction
    pred = db.get(RiskPrediction, r.prediction_id) if r.prediction_id else latest_prediction(db, r.encounter_id)
    d = {"id": r.id, "encounter_id": r.encounter_id, "patient_id": r.encounter.patient_id, "patient_name": r.encounter.patient.full_name,
         "mrn": r.encounter.patient.mrn, "department": r.encounter.department.name if r.encounter.department else None,
         "status": r.status, "created_at": r.created_at, "decided_at": r.decided_at,
         "clinician": r.clinician.full_name if r.clinician else None, "clinician_id": r.clinician_id,
         "rejection_reason": r.rejection_reason, "notes": r.notes,
         "risk_category": pred.risk_category if pred else None, "probability": pred.probability if pred else None,
         "interventions": [intervention_dict(i) for i in ivs]}
    if full:
        d["original_recommendation"], d["modified_recommendation"] = r.original_recommendation, r.modified_recommendation
        d["prediction"] = risk.prediction_dict(pred) if pred else None
        d["care_gaps"] = [gap_dict(g) for g in gapsvc.sync_gaps(db, r.encounter)]
        d["history"] = [{"id": h.id, "status": h.status, "clinician": h.clinician.full_name if h.clinician else None,
                         "decided_at": h.decided_at, "reason": h.rejection_reason, "notes": h.notes}
                        for h in db.query(ClinicianReview).filter_by(encounter_id=r.encounter_id).order_by(ClinicianReview.id.desc())]
        d["clinical_notes"] = r.encounter.clinical_notes
    return d


def get_review(db: Session, user: User, rid: int) -> ClinicianReview:
    r = db.get(ClinicianReview, rid)
    if not r:
        raise HTTPException(404, "Review not found")
    get_encounter_for(db, user, r.encounter_id)
    return r


@router.get("/reviews/pending")
def pending_reviews(db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN, CLINICIAN))):
    q = scope_encounters(db.query(ClinicianReview).join(Encounter, ClinicianReview.encounter_id == Encounter.id), user)
    return [review_dict(r, db) for r in q.filter(ClinicianReview.status == "pending").order_by(ClinicianReview.id)]


@router.get("/reviews/history")
def review_history(db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN, CLINICIAN))):
    q = scope_encounters(db.query(ClinicianReview).join(Encounter, ClinicianReview.encounter_id == Encounter.id), user)
    return [review_dict(r, db) for r in q.filter(ClinicianReview.status != "pending").order_by(ClinicianReview.id.desc()).limit(200)]


@router.get("/reviews/{rid}")
def review_detail(rid: int, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN, CLINICIAN))):
    return review_dict(get_review(db, user, rid), db, full=True)


class Decision(BaseModel):
    notes: str | None = Field(None, max_length=2000)
    reason: str | None = Field(None, max_length=2000)
    assigned_to: int | None = None


class Change(BaseModel):
    intervention_id: int
    title: str | None = None
    due_date: date | None = None
    priority: str | None = None
    suggested_owner: str | None = None
    remove: bool = False


class ModifyIn(Decision):
    changes: list[Change] = Field(min_length=1)


def _require_pending(r: ClinicianReview):
    if r.status != "pending":
        raise HTTPException(409, f"Review already decided ({r.status})")


def _activate(db: Session, iv: Intervention, status: str, user: User, assigned_to: int | None) -> FollowupTask:
    enc = iv.encounter
    iv.approval_status, iv.status = status, "active"
    owner = assigned_to or enc.assigned_coordinator_id
    task = FollowupTask(encounter_id=enc.id, intervention_id=iv.id, title=iv.title, task_type=iv.intervention_type,
                        assigned_to=owner, due_date=iv.due_date, priority=iv.priority, status="pending")
    db.add(task)
    db.flush()
    db.add(TaskStatusHistory(task_id=task.id, old_status=None, new_status="pending", changed_by=user.id, note="Created on clinician approval"))
    if owner:
        notify(db, owner, "info", "New care task", f"{enc.patient.full_name}: {iv.title} (due {iv.due_date})",
               f"/coordination", f"newtask:{task.id}")
    return task


def _finish(db, r, status, user, body: Decision, reason=None):
    r.status, r.clinician_id, r.decided_at, r.notes = status, user.id, now(), body.notes
    r.rejection_reason = reason
    enc = r.encounter
    event(db, enc.patient_id, enc.id, f"review_{status}", f"Clinician {status} the care plan" + (f": {reason}" if reason else ""),
          {"review_id": r.id}, user)
    audit(db, user, f"review.{status}", "clinician_review", r.id, {"notes": body.notes, "reason": reason})
    db.flush()
    gapsvc.sync_gaps(db, enc)
    db.commit()


@router.post("/reviews/{rid}/approve")
def approve(rid: int, body: Decision, db: Session = Depends(get_db), user: User = Depends(require_roles(CLINICIAN))):
    r = get_review(db, user, rid)
    _require_pending(r)
    ivs = db.query(Intervention).filter_by(review_id=r.id, approval_status="pending").all()
    tasks = [_activate(db, iv, "approved", user, body.assigned_to) for iv in ivs]
    _finish(db, r, "approved", user, body)
    return {**review_dict(r, db), "tasks_created": len(tasks)}


@router.post("/reviews/{rid}/modify")
def modify(rid: int, body: ModifyIn, db: Session = Depends(get_db), user: User = Depends(require_roles(CLINICIAN))):
    r = get_review(db, user, rid)
    _require_pending(r)
    ivs = {i.id: i for i in db.query(Intervention).filter_by(review_id=r.id, approval_status="pending")}
    snapshot, changed = [], {}
    for c in body.changes:
        if c.intervention_id not in ivs:
            raise HTTPException(422, f"Intervention {c.intervention_id} is not pending in this review")
        if c.priority and c.priority not in ("low", "medium", "high"):
            raise HTTPException(422, "priority must be low, medium or high")
        changed[c.intervention_id] = c
    created = 0
    for iid, iv in ivs.items():
        c = changed.get(iid)
        if c and c.remove:
            iv.approval_status, iv.status = "rejected", "cancelled"
            snapshot.append({"intervention_id": iid, "removed": True})
            continue
        if c:
            for k in ("title", "due_date", "priority", "suggested_owner"):
                v = getattr(c, k)
                if v is not None:
                    setattr(iv, k, v)
        _activate(db, iv, "modified" if c else "approved", user, body.assigned_to)
        created += 1
        snapshot.append({"intervention_id": iid, "title": iv.title, "priority": iv.priority, "due_date": str(iv.due_date),
                         "modified": bool(c)})
    r.modified_recommendation = snapshot
    _finish(db, r, "modified", user, body)
    return {**review_dict(r, db), "tasks_created": created}


@router.post("/reviews/{rid}/reject")
def reject(rid: int, body: Decision, db: Session = Depends(get_db), user: User = Depends(require_roles(CLINICIAN))):
    r = get_review(db, user, rid)
    _require_pending(r)
    if not body.reason or len(body.reason.strip()) < 5:
        raise HTTPException(422, "A rejection reason (min 5 characters) is required")
    for iv in db.query(Intervention).filter_by(review_id=r.id, approval_status="pending"):
        iv.approval_status, iv.status = "rejected", "cancelled"      # never becomes an active intervention / task
    _finish(db, r, "rejected", user, body, body.reason.strip())
    return {**review_dict(r, db), "tasks_created": 0}


@router.post("/reviews/{rid}/reassess")
def request_reassessment(rid: int, body: Decision, db: Session = Depends(get_db), user: User = Depends(require_roles(CLINICIAN))):
    r = get_review(db, user, rid)
    _require_pending(r)
    for iv in db.query(Intervention).filter_by(review_id=r.id, approval_status="pending"):
        iv.status = "cancelled"
        iv.approval_status = "rejected"
    r.status, r.clinician_id, r.decided_at, r.notes = "reassessment_requested", user.id, now(), body.notes
    audit(db, user, "review.reassessment_requested", "clinician_review", r.id, {"notes": body.notes})
    db.flush()
    pred = risk.run_prediction(db, r.encounter, user, "reassessment")
    db.commit()
    return {"review": review_dict(r, db), "new_prediction": risk.prediction_dict(pred, with_expl=False)}


class NoteIn(BaseModel):
    note: str = Field(min_length=2, max_length=2000)


@router.post("/reviews/{rid}/notes")
def add_note(rid: int, body: NoteIn, db: Session = Depends(get_db), user: User = Depends(require_roles(CLINICIAN))):
    r = get_review(db, user, rid)
    enc = r.encounter
    stamp = f"[{now():%Y-%m-%d %H:%M} {user.full_name}] {body.note}"
    enc.clinical_notes = (enc.clinical_notes + "\n" if enc.clinical_notes else "") + stamp
    event(db, enc.patient_id, enc.id, "clinical_note", body.note[:200], None, user)
    audit(db, user, "clinical_note.add", "encounter", enc.id)
    db.commit()
    return {"clinical_notes": enc.clinical_notes}


# ---------------- care gaps ----------------
@router.get("/patients/{pid}/care-gaps")
def care_gaps(pid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    enc = current_encounter(db, user, pid)
    gs = gapsvc.sync_gaps(db, enc)
    db.commit()
    open_ = [g for g in gs if g.status == "open"]
    return {"encounter_id": enc.id, "unresolved": len(open_), "total": len(gs), "gaps": [gap_dict(g) for g in gs],
            "disclaimer": "Operational gaps for clinician review - not a determination of medical fitness for discharge."}


class GapIn(BaseModel):
    encounter_id: int
    category: str = Field(min_length=3, max_length=40)
    description: str = Field(min_length=3, max_length=300)
    severity: str = "medium"
    responsible_department: str = "Care Coordination"
    suggested_action: str = Field(min_length=3, max_length=300)


@router.post("/care-gaps", status_code=201)
def add_gap(body: GapIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if body.severity not in ("low", "medium", "high"):
        raise HTTPException(422, "severity must be low, medium or high")
    enc = get_encounter_for(db, user, body.encounter_id)
    if db.query(DischargeGap).filter_by(encounter_id=enc.id, category=body.category, description=body.description).first():
        raise HTTPException(409, "Gap already recorded")
    g = DischargeGap(**body.model_dump())
    db.add(g)
    event(db, enc.patient_id, enc.id, "care_gap_added", f"Care gap added: {g.description}", None, user)
    audit(db, user, "care_gap.create", "discharge_gap", None, body.model_dump())
    db.commit()
    return gap_dict(g)


class ResolveIn(BaseModel):
    note: str | None = Field(None, max_length=300)
    followup_date: date | None = None
    followup_provider: str | None = None


@router.put("/care-gaps/{gid}/resolve")
def resolve_gap(gid: int, body: ResolveIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    g = db.get(DischargeGap, gid)
    if not g:
        raise HTTPException(404, "Gap not found")
    enc = get_encounter_for(db, user, g.encounter_id)
    if g.status == "resolved":
        raise HTTPException(409, "Gap already resolved")
    try:
        gapsvc.resolve(db, enc, g, user, body.note, body.followup_date, body.followup_provider)
    except ValueError as e:
        raise HTTPException(409, str(e))
    event(db, enc.patient_id, enc.id, "care_gap_resolved", f"Care gap resolved: {g.description}", {"note": body.note}, user)
    audit(db, user, "care_gap.resolve", "discharge_gap", gid, {"category": g.category})
    db.commit()
    return gap_dict(g)
