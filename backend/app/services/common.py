from datetime import date, datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.security import ADMIN, COORDINATOR, CLINICIAN
from app.models.core import (AppSetting, AuditLog, Encounter, Notification, Patient, PatientEvent, User)

DEFAULT_WEIGHTS = {"risk": 50, "urgency": 20, "gaps": 15, "overdue": 10, "deadline": 5}
PRIORITY_NOTE = "Priority score = Σ weight × component (each component 0-1). Weights are configurable in Settings."


def now():
    return datetime.now(timezone.utc)


def audit(db: Session, user, action: str, entity: str, entity_id=None, detail: dict | None = None):
    db.add(AuditLog(user_id=getattr(user, "id", None), action=action, entity=entity,
                    entity_id=str(entity_id) if entity_id is not None else None, detail=detail))


def event(db: Session, patient_id: int, encounter_id: int | None, etype: str, summary: str, payload=None, user=None):
    db.add(PatientEvent(patient_id=patient_id, encounter_id=encounter_id, event_type=etype, summary=summary,
                        payload=payload, created_by=getattr(user, "id", None)))


def notify(db: Session, user_id: int | None, kind: str, title: str, message: str, link: str | None = None,
           dedupe: str | None = None):
    if not user_id:
        return
    if dedupe and db.query(Notification).filter_by(user_id=user_id, dedupe_key=dedupe).first():
        return
    db.add(Notification(user_id=user_id, kind=kind, title=title, message=message, link=link, dedupe_key=dedupe))
    db.flush()


def notify_role(db: Session, role: str, kind, title, message, link=None, dedupe=None):
    for u in db.query(User).filter(User.is_active).all():
        if u.role.name == role:
            notify(db, u.id, kind, title, message, link, dedupe and f"{dedupe}:{u.id}")


def get_setting(db: Session, key: str, default):
    row = db.get(AppSetting, key)
    return row.value if row else default


def set_setting(db: Session, key: str, value: dict):
    row = db.get(AppSetting, key)
    if row:
        row.value = value
    else:
        db.add(AppSetting(key=key, value=value))


def validate_thresholds(t: dict) -> dict:
    try:
        m, h, c = float(t["medium"]), float(t["high"]), float(t["critical"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(422, "thresholds must contain numeric medium, high and critical")
    if not (0 < m < h < c < 1):
        raise HTTPException(422, "Thresholds must satisfy 0 < medium < high < critical < 1")
    return {"medium": m, "high": h, "critical": c}


def thresholds(db: Session) -> dict:
    t = get_setting(db, "risk_thresholds", None)
    if t:
        return {**t, "source": "configured"}
    from app.ml.inference import load_bundle
    b = load_bundle()
    return {"medium": round(b["base_rate"], 4), "high": round(b["default_threshold"], 4),
            "critical": round(b["critical_threshold"], 4),
            "source": "model-derived defaults (medium = training base rate, high = F1-optimal on validation, "
                      "critical = 95th percentile of validation scores). NOT clinically validated."}


def categorize(p: float, t: dict) -> str:
    return "critical" if p >= t["critical"] else "high" if p >= t["high"] else "medium" if p >= t["medium"] else "low"


def scope_encounters(q, user: User):
    """Backend row-level access: clinicians/coordinators see their assigned encounters plus unassigned ones (so they can claim them)."""
    if user.role.name == CLINICIAN:
        return q.filter((Encounter.assigned_clinician_id == user.id) | (Encounter.assigned_clinician_id.is_(None)))
    if user.role.name == COORDINATOR:
        return q.filter((Encounter.assigned_coordinator_id == user.id) | (Encounter.assigned_coordinator_id.is_(None)))
    return q


def get_encounter_for(db: Session, user: User, enc_id: int) -> Encounter:
    q = scope_encounters(db.query(Encounter).filter(Encounter.id == enc_id), user)
    enc = q.first()
    if not enc:
        raise HTTPException(404, "Encounter not found or not assigned to you")
    return enc


def current_encounter(db: Session, user: User, patient_id: int) -> Encounter:
    q = scope_encounters(db.query(Encounter).filter(Encounter.patient_id == patient_id), user)
    enc = q.filter(Encounter.is_historical.is_(False)).order_by(Encounter.admission_date.desc().nullslast(), Encounter.id.desc()).first() \
        or q.order_by(Encounter.admission_date.desc().nullslast(), Encounter.id.desc()).first()
    if not enc:
        raise HTTPException(404, "Patient not found or no accessible encounter")
    return enc
