from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import ADMIN, CLINICIAN, COORDINATOR, current_user
from app.models.core import ContactLog, Encounter, FollowupTask, Intervention, TaskStatusHistory, User
from app.services import tasks as T
from app.services.common import audit, event, get_encounter_for, scope_encounters
from app.services.serialize import task_dict

router = APIRouter(prefix="/api/followups", tags=["follow-up"])


def get_task(db: Session, user: User, tid: int) -> FollowupTask:
    t = db.get(FollowupTask, tid)
    if not t:
        raise HTTPException(404, "Task not found")
    get_encounter_for(db, user, t.encounter_id)
    if user.role.name == COORDINATOR and t.assigned_to not in (None, user.id):
        raise HTTPException(403, "Task is assigned to another coordinator")
    return t


@router.get("")
def list_tasks(status: str | None = None, assigned_to: int | None = None, mine: bool = False, overdue: bool = False,
               patient_id: int | None = None, encounter_id: int | None = None, unassigned: bool = False,
               page_no: int = 1, size: int = 50, db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = scope_encounters(db.query(FollowupTask).join(Encounter, FollowupTask.encounter_id == Encounter.id), user)
    if user.role.name == COORDINATOR:
        q = q.filter((FollowupTask.assigned_to == user.id) | (FollowupTask.assigned_to.is_(None)))
    if status:
        q = q.filter(FollowupTask.status == status)
    if mine:
        q = q.filter(FollowupTask.assigned_to == user.id)
    if assigned_to:
        q = q.filter(FollowupTask.assigned_to == assigned_to)
    if unassigned:
        q = q.filter(FollowupTask.assigned_to.is_(None))
    if overdue:
        q = q.filter(FollowupTask.status.in_(T.OPEN), (FollowupTask.status.in_(["overdue", "escalated"])) | (FollowupTask.due_date < date.today()))
    if patient_id:
        q = q.filter(Encounter.patient_id == patient_id)
    if encounter_id:
        q = q.filter(FollowupTask.encounter_id == encounter_id)
    total = q.count()
    rows = q.order_by(FollowupTask.due_date.asc().nullslast(), FollowupTask.id).offset((page_no - 1) * size).limit(size).all()
    return {"total": total, "page": page_no, "size": size, "items": [task_dict(t) for t in rows]}


class TaskIn(BaseModel):
    encounter_id: int
    title: str = Field(min_length=3, max_length=160)
    task_type: str = "followup_phone_call"
    assigned_to: int | None = None
    due_date: date | None = None
    scheduled_for: datetime | None = None
    priority: str = "medium"
    notes: str | None = None


@router.post("", status_code=201)
def create_task(body: TaskIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Ad-hoc coordination task (e.g. a scheduled call). Intervention-driven tasks are created only on clinician approval."""
    enc = get_encounter_for(db, user, body.encounter_id)
    t = FollowupTask(**body.model_dump(), status="scheduled" if body.scheduled_for else "pending")
    if user.role.name == COORDINATOR and t.assigned_to is None:
        t.assigned_to = user.id
    db.add(t)
    db.flush()
    db.add(TaskStatusHistory(task_id=t.id, new_status=t.status, changed_by=user.id, note="Created manually"))
    event(db, enc.patient_id, enc.id, "task_created", f"Task created: {t.title}", {"task_id": t.id}, user)
    audit(db, user, "task.create", "followup_task", t.id)
    db.commit()
    return task_dict(t)


class TaskPatch(BaseModel):
    assigned_to: int | None = None
    due_date: date | None = None
    scheduled_for: datetime | None = None
    priority: str | None = None
    status: str | None = None
    notes: str | None = None
    note: str | None = Field(None, description="reason recorded in status history")


@router.put("/{tid}")
def update_task(tid: int, body: TaskPatch, db: Session = Depends(get_db), user: User = Depends(current_user)):
    t = get_task(db, user, tid)
    data = body.model_dump(exclude_unset=True)
    note, status = data.pop("note", None), data.pop("status", None)
    if "assigned_to" in data and data["assigned_to"] is not None:
        a = db.get(User, data["assigned_to"])
        if not a or a.role.name != COORDINATOR:
            raise HTTPException(422, "assigned_to must be an active coordinator")
    for k, v in data.items():
        setattr(t, k, v)
    if data.get("scheduled_for") and t.status == "pending" and not status:
        status = "scheduled"
    if status:
        if status == "escalated":
            T.escalate(db, t, user, note or "Escalated by coordinator")
        else:
            T.set_status(db, t, status, user, note)
        if status == "completed" and t.intervention_id:
            iv = db.get(Intervention, t.intervention_id)
            if iv:
                iv.status = "completed"
    audit(db, user, "task.update", "followup_task", tid, {**{k: str(v) for k, v in data.items()}, "status": status})
    db.commit()
    return task_dict(t)


class ContactIn(BaseModel):
    channel: str = Field(pattern="^(phone|visit|telehealth|message)$")
    outcome: str = Field(pattern="^(reached|no_answer|voicemail|refused|wrong_number)$")
    notes: str | None = Field(None, max_length=1000)


@router.post("/{tid}/contact", status_code=201)
def record_contact(tid: int, body: ContactIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    t = get_task(db, user, tid)
    if t.status in ("completed", "cancelled"):
        raise HTTPException(409, f"Task is already {t.status}")
    db.add(ContactLog(task_id=t.id, user_id=user.id, **body.model_dump()))
    db.flush()
    attempts = db.query(ContactLog).filter_by(task_id=t.id).count()
    enc = t.encounter
    event(db, enc.patient_id, enc.id, "contact", f"Contact attempt #{attempts} ({body.channel}): {body.outcome}",
          {"task_id": t.id, "notes": body.notes}, user)
    if body.outcome == "reached":
        T.set_status(db, t, "patient_reached", user, "Patient reached")
    elif attempts >= T.MAX_ATTEMPTS and not db.query(ContactLog).filter_by(task_id=t.id, outcome="reached").count():
        T.set_status(db, t, "unable_to_contact", user, f"{attempts} unsuccessful attempts")
        T.escalate(db, t, user, f"Unable to contact patient after {attempts} attempts")
    elif t.status in ("pending", "scheduled", "overdue"):
        T.set_status(db, t, "contact_attempted", user, body.outcome)
    audit(db, user, "task.contact", "followup_task", tid, {"outcome": body.outcome, "attempt": attempts})
    db.commit()
    return {**task_dict(t), "attempts": attempts}


class EscalateIn(BaseModel):
    reason: str = Field(min_length=5, max_length=300)


@router.post("/{tid}/escalate")
def escalate(tid: int, body: EscalateIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    t = get_task(db, user, tid)
    T.escalate(db, t, user, body.reason)
    db.commit()
    return task_dict(t)


@router.get("/{tid}/history")
def history(tid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    t = get_task(db, user, tid)
    contacts = db.query(ContactLog).filter_by(task_id=tid).order_by(ContactLog.id).all()
    hist = db.query(TaskStatusHistory).filter_by(task_id=tid).order_by(TaskStatusHistory.id).all()
    return {"task": task_dict(t),
            "contacts": [{"id": c.id, "channel": c.channel, "outcome": c.outcome, "notes": c.notes, "created_at": c.created_at,
                          "by": db.get(User, c.user_id).full_name} for c in contacts],
            "status_history": [{"from": h.old_status, "to": h.new_status, "note": h.note, "created_at": h.created_at} for h in hist]}


@router.post("/scan")
def run_scan(db: Session = Depends(get_db), user: User = Depends(current_user)):
    res = T.scan(db, user=user)
    audit(db, user, "tasks.scan", "followup_task", None, res)
    db.commit()
    return res
