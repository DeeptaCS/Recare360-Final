from sqlalchemy.orm import Session

from app.models.core import (DischargeGap, Encounter, FollowupTask, Intervention, Patient, RiskPrediction, User)


def user_dict(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role.name, "role_label": u.role.label,
            "department": u.department.name if u.department else None, "department_id": u.department_id, "is_active": u.is_active}


def latest_prediction(db: Session, enc_id: int) -> RiskPrediction | None:
    return db.query(RiskPrediction).filter_by(encounter_id=enc_id).order_by(RiskPrediction.id.desc()).first()


def encounter_dict(e: Encounter) -> dict:
    cols = ["id", "encounter_code", "patient_id", "department_id", "assigned_clinician_id", "assigned_coordinator_id",
            "admission_date", "expected_discharge_date", "actual_discharge_date", "length_of_stay", "discharge_status",
            "is_historical", "observed_readmit_30d", "admission_type", "admission_source", "discharge_group", "number_inpatient",
            "number_outpatient", "number_emergency", "num_lab_procedures", "num_procedures", "num_medications",
            "number_diagnoses", "max_glu_serum", "a1c_result", "insulin", "med_change", "diabetes_med",
            "primary_diagnosis_code", "primary_diagnosis_text", "followup_date", "followup_provider", "followup_confirmed",
            "med_reconciliation_done", "education_acknowledged", "discharge_docs_complete", "caregiver_coordinated",
            "clinical_notes"]
    d = {c: getattr(e, c) for c in cols}
    d["department"] = e.department.name if e.department else None
    d["diagnoses"] = [{"id": x.id, "code": x.code, "description": x.description, "is_primary": x.is_primary} for x in e.diagnoses]
    d["medications"] = [{"id": m.id, "name": m.name, "dose": m.dose, "frequency": m.frequency, "status": m.status,
                         "clinician_approved": m.clinician_approved} for m in e.medications]
    return d


def patient_dict(p: Patient) -> dict:
    return {"id": p.id, "mrn": p.mrn, "full_name": p.full_name, "gender": p.gender, "age": p.age, "race": p.race,
            "preferred_language": p.preferred_language, "contact_phone": p.contact_phone, "contact_email": p.contact_email,
            "caregiver_available": p.caregiver_available, "caregiver_name": p.caregiver_name,
            "data_source": p.data_source, "is_synthetic": p.is_synthetic, "created_at": p.created_at,
            "barriers": [{"id": b.id, "type": b.barrier_type, "description": b.description, "resolved": b.resolved} for b in p.barriers]}


def pred_brief(p: RiskPrediction | None) -> dict | None:
    return None if not p else {"id": p.id, "probability": p.probability, "risk_category": p.risk_category,
                               "model_version": p.model_version.version, "created_at": p.created_at, "completeness": p.completeness}


def row(db: Session, e: Encounter) -> dict:
    return {"patient": patient_dict(e.patient), "encounter": {k: v for k, v in encounter_dict(e).items()
                                                               if k not in ("diagnoses", "medications")},
            "prediction": pred_brief(latest_prediction(db, e.id)),
            "open_gaps": db.query(DischargeGap).filter_by(encounter_id=e.id, status="open").count()}


def intervention_dict(i: Intervention) -> dict:
    return {"id": i.id, "encounter_id": i.encounter_id, "patient_id": i.encounter.patient_id,
            "patient_name": i.encounter.patient.full_name, "intervention_type": i.intervention_type, "title": i.title,
            "reason": i.reason, "risk_driver": i.risk_driver, "suggested_owner": i.suggested_owner,
            "due_date": i.due_date, "priority": i.priority, "protocol_ref": i.protocol_ref,
            "approval_status": i.approval_status, "status": i.status, "source": i.source, "review_id": i.review_id}


def gap_dict(g: DischargeGap) -> dict:
    return {"id": g.id, "encounter_id": g.encounter_id, "category": g.category, "description": g.description,
            "severity": g.severity, "responsible_department": g.responsible_department, "suggested_action": g.suggested_action,
            "status": g.status, "resolved_at": g.resolved_at, "resolution_note": g.resolution_note}


def task_dict(t: FollowupTask) -> dict:
    return {"id": t.id, "encounter_id": t.encounter_id, "patient_id": t.encounter.patient_id,
            "patient_name": t.encounter.patient.full_name, "intervention_id": t.intervention_id, "title": t.title,
            "task_type": t.task_type, "assigned_to": t.assigned_to, "assignee": t.assignee.full_name if t.assignee else None,
            "due_date": t.due_date, "scheduled_for": t.scheduled_for, "priority": t.priority, "status": t.status,
            "escalated": t.escalated, "notes": t.notes, "completed_at": t.completed_at}
