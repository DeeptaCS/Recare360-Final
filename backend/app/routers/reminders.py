from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import current_user
from app.models.core import Encounter, MessageDelivery, Patient, User
from app.services import reminders
from app.services.common import current_encounter, scope_encounters

router = APIRouter(prefix="/api/reminders", tags=["reminders"])


@router.get("/status")
def status(user: User = Depends(current_user)):
    ch = reminders.channel_status()
    return {"channels": ch, "note": "Channels without credentials in the server environment are reported as not configured. "
                                    "Messages for them are still prepared and recorded in the outbox, but nothing is delivered."}


@router.get("/outbox")
def outbox(patient_id: int | None = None, limit: int = 100, db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.query(MessageDelivery)
    if patient_id:
        current_encounter(db, user, patient_id)   # enforces access
        q = q.filter_by(patient_id=patient_id)
    elif user.role.name != "admin":
        ids = [e.patient_id for e in scope_encounters(db.query(Encounter), user)]
        q = q.filter(MessageDelivery.patient_id.in_(ids or [0]))
    names = {p.id: p.full_name for p in db.query(Patient).filter(Patient.id.in_({d.patient_id for d in q.limit(limit)} or {0}))}
    return [{**reminders.delivery_dict(d), "patient_name": names.get(d.patient_id)} for d in q.order_by(MessageDelivery.id.desc()).limit(limit)]


class SendIn(BaseModel):
    patient_id: int
    kind: str = "appointment"


@router.post("/send", status_code=201)
def send(body: SendIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if body.kind not in reminders.KINDS:
        raise HTTPException(422, f"kind must be one of {', '.join(reminders.KINDS)}")
    enc = current_encounter(db, user, body.patient_id)
    if body.kind == "appointment" and not enc.followup_date:
        raise HTTPException(409, "No follow-up appointment is recorded for this patient, so there is nothing to remind about.")
    rows = reminders.send_for_encounter(db, enc, body.kind, user, "manual")
    if not rows:
        raise HTTPException(409, "No phone number or email address is on file for this patient. Add one under Update information.")
    db.commit()
    return {"items": [reminders.delivery_dict(d) for d in rows]}
