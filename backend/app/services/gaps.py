"""Care Gap Radar: detects unresolved operational discharge requirements (never a medical fitness judgement)."""
from sqlalchemy.orm import Session

from app.models.core import ClinicianReview, DischargeGap, Encounter, Intervention
from app.services.common import now


def _required(db: Session, enc: Encounter) -> list[dict]:
    g = []
    if not enc.med_reconciliation_done:
        g.append(dict(category="medication_reconciliation", description="Medication reconciliation not completed",
                      severity="high" if (enc.num_medications or 0) >= 10 else "medium",
                      responsible_department="Pharmacy", suggested_action="Complete medication reconciliation and record it"))
    if not enc.followup_confirmed:
        g.append(dict(category="followup_appointment", description="Follow-up appointment not confirmed",
                      severity="high", responsible_department="Care Coordination",
                      suggested_action="Book a follow-up appointment and confirm date/provider with the patient"))
    if not enc.education_acknowledged:
        g.append(dict(category="patient_education", description="Patient education not acknowledged",
                      severity="medium", responsible_department="Nursing",
                      suggested_action="Deliver teach-back education and record patient acknowledgement"))
    if enc.patient.caregiver_available and not enc.caregiver_coordinated:
        g.append(dict(category="caregiver_coordination", description="Caregiver not yet coordinated",
                      severity="medium", responsible_department="Care Coordination",
                      suggested_action="Contact caregiver and confirm home-care responsibilities"))
    if not enc.discharge_docs_complete:
        g.append(dict(category="discharge_documentation", description="Required discharge documentation incomplete",
                      severity="medium", responsible_department="Clinical Documentation",
                      suggested_action="Complete and sign discharge documentation"))
    pending = db.query(ClinicianReview).filter_by(encounter_id=enc.id, status="pending").count()
    if pending:
        g.append(dict(category="clinician_approval", description="Outstanding clinician approval of risk flag / care plan",
                      severity="high", responsible_department="Clinical Review",
                      suggested_action="Clinician to review the plan on the Clinician Review screen"))
    return g


def sync_gaps(db: Session, enc: Encounter) -> list[DischargeGap]:
    """Idempotent: open missing gaps, auto-close gaps whose requirement is now satisfied."""
    if enc.is_historical:
        return []
    req = {r["category"]: r for r in _required(db, enc)}
    existing = db.query(DischargeGap).filter_by(encounter_id=enc.id).all()
    open_by_cat = {g.category: g for g in existing if g.status == "open"}
    for cat, r in req.items():
        if cat not in open_by_cat:
            prior = next((g for g in existing if g.category == cat and g.description == r["description"]), None)
            if prior:
                prior.status, prior.resolved_at, prior.resolved_by, prior.resolution_note = "open", None, None, None
            else:
                db.add(DischargeGap(encounter_id=enc.id, **r))
    for cat, g in open_by_cat.items():
        if cat not in req:
            g.status, g.resolved_at, g.resolution_note = "resolved", now(), "Auto-closed: requirement now satisfied"
    db.flush()
    return db.query(DischargeGap).filter_by(encounter_id=enc.id).order_by(DischargeGap.id).all()


def resolve(db: Session, enc: Encounter, gap: DischargeGap, user, note: str | None, followup_date=None, followup_provider=None):
    """Resolution is a real workflow action: it updates the underlying encounter record, then re-syncs."""
    c = gap.category
    if c == "clinician_approval":
        raise ValueError("Clinician approvals can only be resolved by a clinician decision on the review screen")
    if c == "medication_reconciliation":
        enc.med_reconciliation_done = True
    elif c == "followup_appointment":
        if not (followup_date or enc.followup_date):
            raise ValueError("Provide followup_date to confirm the appointment")
        enc.followup_date = followup_date or enc.followup_date
        enc.followup_provider = followup_provider or enc.followup_provider
        enc.followup_confirmed = True
    elif c == "patient_education":
        enc.education_acknowledged = True
    elif c == "caregiver_coordination":
        enc.caregiver_coordinated = True
    elif c == "discharge_documentation":
        enc.discharge_docs_complete = True
    gap.status, gap.resolved_by, gap.resolved_at, gap.resolution_note = "resolved", user.id, now(), note
    db.flush()
    sync_gaps(db, enc)
