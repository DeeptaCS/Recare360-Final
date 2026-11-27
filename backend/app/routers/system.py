"""Notifications, settings (thresholds, rules) and audit log."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import ADMIN, current_user, require_roles
from app.models.core import AuditLog, InterventionRule, Notification, User
from app.services import genai, reminders
from app.services.common import audit, set_setting, thresholds, validate_thresholds

router = APIRouter(prefix="/api", tags=["system"])


def notif(n: Notification) -> dict:
    return {"id": n.id, "kind": n.kind, "title": n.title, "message": n.message, "link": n.link, "is_read": n.is_read, "created_at": n.created_at}


@router.get("/notifications")
def notifications(unread: bool = False, limit: int = 50, db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.query(Notification).filter_by(user_id=user.id)
    unread_n = q.filter_by(is_read=False).count()
    if unread:
        q = q.filter_by(is_read=False)
    return {"unread": unread_n, "items": [notif(n) for n in q.order_by(Notification.id.desc()).limit(limit)]}


@router.put("/notifications/read-all")
def read_all(db: Session = Depends(get_db), user: User = Depends(current_user)):
    db.query(Notification).filter_by(user_id=user.id, is_read=False).update({"is_read": True})
    db.commit()
    return {"ok": True}


@router.put("/notifications/{nid}/read")
def mark_read(nid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    n = db.query(Notification).filter_by(id=nid, user_id=user.id).first()
    if not n:
        raise HTTPException(404, "Notification not found")
    n.is_read = True
    db.commit()
    return notif(n)


# ---- settings ----
@router.get("/settings")
def get_settings(db: Session = Depends(get_db), user: User = Depends(current_user)):
    from app.routers.worklist import weights
    return {"risk_thresholds": thresholds(db), "priority_weights": weights(db), "llm": genai.llm_status(),
            "notification_channels": {**reminders.channel_status(),
                                     "note": "SMS (Twilio) and email (SMTP) are active only when their credentials are set in the server environment."}}


class Thr(BaseModel):
    medium: float
    high: float
    critical: float


@router.put("/settings/thresholds")
def put_thresholds(body: Thr, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN))):
    t = validate_thresholds(body.model_dump())
    set_setting(db, "risk_thresholds", t)
    audit(db, user, "settings.thresholds", "settings", "risk_thresholds", t)
    db.commit()
    return thresholds(db)


@router.get("/settings/rules")
def rules(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [{"id": r.id, "code": r.code, "name": r.name, "intervention_type": r.intervention_type, "driver": r.driver,
             "trigger": r.trigger, "suggested_owner_role": r.suggested_owner_role, "due_in_days": r.due_in_days,
             "priority": r.priority, "protocol_ref": r.protocol_ref, "is_active": r.is_active}
            for r in db.query(InterventionRule).order_by(InterventionRule.id)]


class RulePatch(BaseModel):
    is_active: bool | None = None
    due_in_days: int | None = None
    priority: str | None = None


@router.put("/settings/rules/{rid}")
def patch_rule(rid: int, body: RulePatch, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN))):
    r = db.get(InterventionRule, rid)
    if not r:
        raise HTTPException(404, "Rule not found")
    if body.priority and body.priority not in ("low", "medium", "high"):
        raise HTTPException(422, "priority must be low, medium or high")
    if body.due_in_days is not None and not 0 <= body.due_in_days <= 60:
        raise HTTPException(422, "due_in_days must be 0-60")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(r, k, v)
    audit(db, user, "settings.rule", "intervention_rule", rid, body.model_dump(exclude_none=True))
    db.commit()
    return {"id": r.id, "is_active": r.is_active, "due_in_days": r.due_in_days, "priority": r.priority}


@router.get("/audit-logs")
def audit_logs(action: str | None = None, limit: int = 100, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN))):
    q = db.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action.ilike(f"{action}%"))
    users = {u.id: u.full_name for u in db.query(User)}
    return [{"id": a.id, "user": users.get(a.user_id), "action": a.action, "entity": a.entity, "entity_id": a.entity_id,
             "detail": a.detail, "created_at": a.created_at} for a in q.order_by(AuditLog.id.desc()).limit(limit)]
