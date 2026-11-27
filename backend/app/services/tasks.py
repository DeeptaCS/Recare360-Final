"""Follow-up task lifecycle, overdue detection, escalation and reminders."""
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.core import FollowupTask, TaskStatusHistory, User
from app.services import reminders
from app.services.common import audit, event, notify, notify_role, now

STATUSES = ["scheduled", "pending", "contact_attempted", "patient_reached", "completed", "overdue", "escalated",
            "unable_to_contact", "cancelled"]
OPEN = ("scheduled", "pending", "contact_attempted", "patient_reached", "overdue", "escalated")
ESCALATE_AFTER_DAYS = 2
MAX_ATTEMPTS = 3


def set_status(db: Session, task: FollowupTask, new: str, user, note: str | None = None):
    if new not in STATUSES:
        raise HTTPException(422, f"Invalid status '{new}'")
    old = task.status
    if old == new:
        return
    if old in ("completed", "cancelled"):
        raise HTTPException(409, f"Task is already {old}")
    task.status = new
    if new == "completed":
        task.completed_at = now()
    if new == "escalated":
        task.escalated = True
    db.add(TaskStatusHistory(task_id=task.id, old_status=old, new_status=new, changed_by=getattr(user, "id", None), note=note))
    event(db, task.encounter.patient_id, task.encounter_id, "task_status", f"Task '{task.title}': {old} → {new}",
          {"task_id": task.id, "note": note}, user)
    audit(db, user, "task.status", "followup_task", task.id, {"from": old, "to": new})


def escalate(db: Session, task: FollowupTask, user, reason: str):
    set_status(db, task, "escalated", user, reason)
    enc = task.encounter
    msg = f"{enc.patient.full_name}: '{task.title}' escalated — {reason}"
    for uid in {enc.assigned_clinician_id}:
        notify(db, uid, "escalation", "Task escalated", msg, f"/patients/{enc.patient_id}", f"esc:{task.id}:{uid}")
    notify_role(db, "admin", "escalation", "Task escalated", msg, f"/patients/{enc.patient_id}", f"esc:{task.id}")


def scan(db: Session, today: date | None = None, user=None) -> dict:
    """Idempotent scan: due reminders, overdue marking, escalation."""
    today = today or date.today()
    out = {"reminders": 0, "overdue": 0, "escalated": 0}
    tasks = db.query(FollowupTask).filter(FollowupTask.status.in_(OPEN), FollowupTask.due_date.isnot(None)).all()
    for t in tasks:
        link = f"/patients/{t.encounter.patient_id}"
        if t.due_date >= today and t.due_date <= today + timedelta(days=1) and t.status != "escalated":
            notify(db, t.assigned_to, "reminder", "Follow-up due soon",
                   f"{t.encounter.patient.full_name}: '{t.title}' due {t.due_date}", link, f"rem:{t.id}:{t.due_date}")
            out["reminders"] += 1
        if t.due_date < today:
            if t.status in ("scheduled", "pending", "contact_attempted", "patient_reached"):
                set_status(db, t, "overdue", user, "Past due date (auto-detected)")
                notify(db, t.assigned_to, "overdue", "Task overdue",
                       f"{t.encounter.patient.full_name}: '{t.title}' was due {t.due_date}", link, f"od:{t.id}")
                out["overdue"] += 1
            if t.status == "overdue" and (today - t.due_date).days >= ESCALATE_AFTER_DAYS:
                escalate(db, t, user, f"Overdue by {(today - t.due_date).days} days")
                out["escalated"] += 1
    out["patient_messages"] = reminders.run_auto(db, today)
    db.flush()
    return out
