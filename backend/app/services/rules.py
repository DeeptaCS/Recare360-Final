"""Configurable rules engine mapping risk drivers to candidate interventions (no LLM involved)."""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models.core import Intervention, InterventionRule

PROTOCOL_NOTE = "Configured demo protocol; requires local clinical governance sign-off"

DEFAULT_RULES = [
    dict(code="MEDREC-01", name="Medication reconciliation before discharge", intervention_type="medication_reconciliation",
         driver="Number of medications", trigger={"any": [{"type": "field", "field": "num_medications", "op": ">=", "value": 15},
                                                         {"type": "barrier", "barrier": "medication_confusion"}]},
         suggested_owner_role="clinician", due_in_days=1, priority="high", protocol_ref=f"RC360-PROT-MEDREC v1 ({PROTOCOL_NOTE})"),
    dict(code="PHARM-01", name="Pharmacist medication review", intervention_type="pharmacist_review",
         driver="Medication complexity", trigger={"any": [{"type": "all", "conds": [{"type": "field", "field": "med_change", "op": "==", "value": "Ch"},
                                                                                    {"type": "field", "field": "num_medications", "op": ">=", "value": 10}]},
                                                         {"type": "barrier", "barrier": "medication_confusion"}]},
         suggested_owner_role="clinician", due_in_days=2, priority="high", protocol_ref=f"RC360-PROT-PHARM v1 ({PROTOCOL_NOTE})"),
    dict(code="CALL-01", name="48-hour post-discharge follow-up call", intervention_type="followup_phone_call",
         driver="Overall predicted risk", trigger={"any": [{"type": "risk", "in": ["high", "critical"]}]},
         suggested_owner_role="coordinator", due_in_days=2, priority="high", protocol_ref=f"RC360-PROT-CALL v1 ({PROTOCOL_NOTE})"),
    dict(code="APPT-01", name="Schedule and confirm follow-up appointment", intervention_type="followup_appointment_scheduling",
         driver="Follow-up not confirmed", trigger={"any": [{"type": "field", "field": "followup_confirmed", "op": "is_false"}]},
         suggested_owner_role="coordinator", due_in_days=2, priority="high", protocol_ref=f"RC360-PROT-APPT v1 ({PROTOCOL_NOTE})"),
    dict(code="HOME-01", name="Home-care needs assessment", intervention_type="home_care_assessment",
         driver="Prior inpatient admissions", trigger={"all": [{"type": "shap", "feature": "number_inpatient", "min": 0.02},
                                                               {"type": "risk", "in": ["high", "critical"]}]},
         suggested_owner_role="coordinator", due_in_days=3, priority="medium", protocol_ref=f"RC360-PROT-HOME v1 ({PROTOCOL_NOTE})"),
    dict(code="HOME-02", name="Home-care needs assessment (extended stay)", intervention_type="home_care_assessment",
         driver="Length of stay", trigger={"all": [{"type": "shap", "feature": "time_in_hospital", "min": 0.02},
                                                   {"type": "risk", "in": ["high", "critical"]}]},
         suggested_owner_role="coordinator", due_in_days=3, priority="medium", protocol_ref=f"RC360-PROT-HOME v1 ({PROTOCOL_NOTE})"),
    dict(code="CARE-01", name="Caregiver education session", intervention_type="caregiver_education",
         driver="Caregiver involvement", trigger={"all": [{"type": "field", "field": "caregiver_available", "op": "is_true"},
                                                          {"type": "risk", "in": ["medium", "high", "critical"]}]},
         suggested_owner_role="coordinator", due_in_days=3, priority="medium", protocol_ref=f"RC360-PROT-CARE v1 ({PROTOCOL_NOTE})"),
    dict(code="EDU-01", name="Patient education on condition and medicines", intervention_type="patient_education",
         driver="Number of diagnoses", trigger={"any": [{"type": "shap", "feature": "number_diagnoses", "min": 0.02},
                                                        {"type": "barrier", "barrier": "health_literacy"},
                                                        {"type": "barrier", "barrier": "language"}]},
         suggested_owner_role="coordinator", due_in_days=3, priority="medium", protocol_ref=f"RC360-PROT-EDU v1 ({PROTOCOL_NOTE})"),
    dict(code="TELE-01", name="Telehealth follow-up visit", intervention_type="telehealth_followup",
         driver="Access / transport barrier", trigger={"any": [{"type": "barrier", "barrier": "transport"}]},
         suggested_owner_role="clinician", due_in_days=5, priority="medium", protocol_ref=f"RC360-PROT-TELE v1 ({PROTOCOL_NOTE})"),
]


def seed_rules(db: Session):
    for r in DEFAULT_RULES:
        if not db.query(InterventionRule).filter_by(code=r["code"]).first():
            db.add(InterventionRule(**r))
    db.flush()


def _field(enc, name):
    pt = enc.patient
    return getattr(enc, name) if hasattr(enc, name) else getattr(pt, name, None)


def _cmp(v, op, ref):
    if op == "is_true":
        return v is True
    if op == "is_false":
        return v is False or v is None
    if v is None:
        return False
    return {"==": v == ref, "!=": v != ref, ">=": v >= ref, ">": v > ref, "<=": v <= ref, "<": v < ref}[op]


def _eval(cond, ctx, evidence) -> bool:
    t = cond["type"]
    if t == "all":
        return all(_eval(c, ctx, evidence) for c in cond["conds"])
    if t == "risk":
        ok = ctx["category"] in cond["in"]
        ok and evidence.append(f"risk category '{ctx['category']}'")
        return ok
    if t == "shap":
        v = ctx["shap"].get(cond["feature"], 0.0)
        ok = v >= cond.get("min", 0.0) and v > 0
        ok and evidence.append(f"model contribution for {cond['feature']} = {v:+.3f}")
        return ok
    if t == "barrier":
        ok = cond["barrier"] in ctx["barriers"]
        ok and evidence.append(f"patient-reported barrier '{cond['barrier']}'")
        return ok
    if t == "field":
        v = _field(ctx["enc"], cond["field"])
        ok = _cmp(v, cond["op"], cond.get("value"))
        ok and evidence.append(f"{cond['field']} {cond['op']} {cond.get('value', '')} (value: {v})")
        return ok
    return False


def generate(db: Session, enc, prediction_row, explanations: list[dict], category: str, created_by=None) -> list[Intervention]:
    ctx = {"enc": enc, "category": category, "shap": {e["feature"]: e["shap_value"] for e in explanations},
           "barriers": {b.barrier_type for b in enc.patient.barriers if not b.resolved}}
    # supersede earlier un-actioned proposals for this encounter so the queue shows one current plan
    for old in db.query(Intervention).filter_by(encounter_id=enc.id, approval_status="pending"):
        old.status, old.approval_status = "cancelled", "rejected"
    active = {i.intervention_type for i in db.query(Intervention).filter_by(encounter_id=enc.id, status="active")}
    out, seen = [], set()
    for rule in db.query(InterventionRule).filter_by(is_active=True).order_by(InterventionRule.id):
        trig, ev = rule.trigger, []
        ok = (all(_eval(c, ctx, ev) for c in trig["all"]) if "all" in trig else any(_eval(c, ctx, ev) for c in trig.get("any", [])))
        key = rule.intervention_type  # one proposal per type; first matching rule wins
        if not ok or key in seen or rule.intervention_type in active:
            continue
        seen.add(key)
        iv = Intervention(encounter_id=enc.id, prediction_id=prediction_row.id, rule_id=rule.id,
                          intervention_type=rule.intervention_type, title=rule.name,
                          reason=f"Rule {rule.code} matched: " + "; ".join(dict.fromkeys(ev)) + ".",
                          risk_driver=rule.driver, suggested_owner=rule.suggested_owner_role,
                          due_date=date.today() + timedelta(days=rule.due_in_days), priority=rule.priority,
                          protocol_ref=rule.protocol_ref, approval_status="pending", status="proposed",
                          source="rule", created_by=created_by)
        db.add(iv)
        out.append(iv)
    db.flush()
    return out
