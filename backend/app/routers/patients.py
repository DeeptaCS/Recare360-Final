from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import ADMIN, CLINICIAN, COORDINATOR, current_user, require_roles
from app.models.core import (ClinicianReview, DischargeGap, FollowupTask, Intervention, Diagnosis, Encounter, Medication, Patient, PatientBarrier, PatientEvent, User)
from app.services import csvimport, gaps, risk
from app.services.common import audit, current_encounter, event, get_encounter_for, notify, scope_encounters
from app.services.serialize import (encounter_dict, patient_dict, pred_brief, latest_prediction, row)

router = APIRouter(prefix="/api/patients", tags=["patients"])

MODEL_INPUT_FIELDS = {"length_of_stay", "num_lab_procedures", "num_procedures", "num_medications", "number_outpatient",
                      "number_emergency", "number_inpatient", "number_diagnoses", "max_glu_serum", "a1c_result", "insulin",
                      "med_change", "diabetes_med", "admission_type", "admission_source", "discharge_group", "primary_diagnosis_code"}


def page(q, page_no: int, size: int):
    total = q.count()
    return total, q.offset((page_no - 1) * size).limit(size).all()


@router.get("")
def list_patients(search: str | None = None, department_id: int | None = None, risk: str | None = None,
                  include_historical: bool = False, synthetic_only: bool = False, page_no: int = 1, size: int = 25,
                  db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = scope_encounters(db.query(Encounter).join(Patient), user)
    if not include_historical:
        q = q.filter(Encounter.is_historical.is_(False))
    if search:
        like = f"%{search}%"
        q = q.filter(or_(Patient.full_name.ilike(like), Patient.mrn.ilike(like), Encounter.encounter_code.ilike(like)))
    if department_id:
        q = q.filter(Encounter.department_id == department_id)
    if synthetic_only:
        q = q.filter(Patient.is_synthetic.is_(True))
    encs = q.order_by(Encounter.admission_date.desc().nullslast(), Encounter.id.desc()).all() if risk else None
    if risk:
        rows = [row(db, e) for e in encs]
        rows = [r for r in rows if r["prediction"] and r["prediction"]["risk_category"] == risk]
        total = len(rows)
        return {"total": total, "page": page_no, "size": size, "items": rows[(page_no - 1) * size: page_no * size]}
    total, encs = page(q.order_by(Encounter.admission_date.desc().nullslast(), Encounter.id.desc()), page_no, size)
    return {"total": total, "page": page_no, "size": size, "items": [row(db, e) for e in encs]}


class BarrierIn(BaseModel):
    barrier_type: str = Field(min_length=2, max_length=40)
    description: str | None = Field(None, max_length=300)


class MedIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    dose: str | None = None
    frequency: str | None = None
    status: str = "continued"


class PatientIn(BaseModel):
    mrn: str = Field(min_length=2, max_length=40)
    full_name: str = Field(min_length=2, max_length=120)
    age: int = Field(ge=0, le=120)
    gender: str | None = None
    race: str | None = None
    preferred_language: str = "English"
    contact_phone: str | None = None
    contact_email: str | None = Field(None, max_length=160, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    caregiver_available: bool | None = None
    caregiver_name: str | None = None
    is_synthetic: bool = True
    encounter_code: str = Field(min_length=2, max_length=40)
    department_id: int
    admission_date: date
    expected_discharge_date: date | None = None
    length_of_stay: int = Field(ge=0, le=365)
    primary_diagnosis_code: str
    primary_diagnosis_text: str | None = None
    secondary_diagnoses: list[str] = []
    admission_type: str | None = None
    admission_source: str | None = None
    discharge_group: str | None = None
    number_inpatient: int | None = Field(None, ge=0)
    number_outpatient: int | None = Field(None, ge=0)
    number_emergency: int | None = Field(None, ge=0)
    num_lab_procedures: int | None = Field(None, ge=0)
    num_procedures: int | None = Field(None, ge=0)
    num_medications: int | None = Field(None, ge=0)
    number_diagnoses: int | None = Field(None, ge=0)
    max_glu_serum: str | None = None
    a1c_result: str | None = None
    insulin: str | None = None
    med_change: str | None = None
    diabetes_med: str | None = None
    medications: list[MedIn] = []
    barriers: list[BarrierIn] = []
    assigned_clinician_id: int | None = None
    assigned_coordinator_id: int | None = None


ENC_KEYS = ["encounter_code", "department_id", "admission_date", "expected_discharge_date", "length_of_stay",
            "primary_diagnosis_code", "primary_diagnosis_text", "admission_type", "admission_source", "discharge_group",
            "number_inpatient", "number_outpatient", "number_emergency", "num_lab_procedures", "num_procedures",
            "num_medications", "number_diagnoses", "max_glu_serum", "a1c_result", "insulin", "med_change", "diabetes_med",
            "assigned_clinician_id", "assigned_coordinator_id"]


@router.post("", status_code=201)
def create_patient(body: PatientIn, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN, CLINICIAN))):
    if db.query(Encounter).filter_by(encounter_code=body.encounter_code).first():
        raise HTTPException(409, "encounter_code already exists")
    pt = db.query(Patient).filter_by(mrn=body.mrn).first()
    if not pt:
        pt = Patient(mrn=body.mrn, full_name=body.full_name, age=body.age, gender=body.gender, race=body.race,
                     preferred_language=body.preferred_language, contact_phone=body.contact_phone, contact_email=body.contact_email,
                     caregiver_available=body.caregiver_available, caregiver_name=body.caregiver_name,
                     data_source="manual", is_synthetic=body.is_synthetic)
        db.add(pt)
        db.flush()
    enc = Encounter(patient_id=pt.id, **{k: getattr(body, k) for k in ENC_KEYS})
    if user.role.name == CLINICIAN and not enc.assigned_clinician_id:
        enc.assigned_clinician_id = user.id
    db.add(enc)
    db.flush()
    db.add(Diagnosis(encounter_id=enc.id, code=body.primary_diagnosis_code, description=body.primary_diagnosis_text or f"ICD-9 {body.primary_diagnosis_code}", is_primary=True))
    for s in body.secondary_diagnoses:
        db.add(Diagnosis(encounter_id=enc.id, description=s))
    for m in body.medications:
        db.add(Medication(encounter_id=enc.id, **m.model_dump()))
    for b in body.barriers:
        db.add(PatientBarrier(patient_id=pt.id, barrier_type=b.barrier_type, description=b.description))
    event(db, pt.id, enc.id, "admission", f"Encounter {enc.encounter_code} created", None, user)
    audit(db, user, "patient.create", "patient", pt.id, {"encounter": enc.encounter_code})
    gaps.sync_gaps(db, enc)
    db.commit()
    return row(db, enc)


@router.get("/import/template")
def template(user: User = Depends(current_user)):
    return {"required_columns": csvimport.REQUIRED, "optional_columns": csvimport.OPTIONAL,
            "enums": {k: sorted(v) for k, v in csvimport.ENUMS.items()}, "date_format": "YYYY-MM-DD"}


@router.post("/import")
async def import_csv(file: UploadFile = File(...), commit: bool = Form(False), synthetic: bool = Form(True),
                     db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN))):
    """commit=false returns a validation preview only. commit=true imports valid rows and reports the rest."""
    raw = await file.read()
    if len(raw) > 5_000_000:
        raise HTTPException(413, "File too large (limit 5 MB)")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "File must be UTF-8 encoded CSV")
    result = csvimport.parse(text, db)
    if not result["ok"]:
        raise HTTPException(422, {"message": "CSV column validation failed", "errors": result["column_errors"]})
    result["committed"] = False
    if commit:
        created = csvimport.commit(db, result["rows"], user, synthetic, file.filename or "upload.csv")
        for e in created:
            gaps.sync_gaps(db, e)
        audit(db, user, "patient.import", "patients", None, {"file": file.filename, **result["summary"], "imported": len(created)})
        db.commit()
        result["committed"], result["imported"] = True, len(created)
        result["imported_encounter_ids"] = [e.id for e in created]
    result["rows"] = [{k: v for k, v in r.items() if k != "data"} for r in result["rows"]]
    return result


@router.get("/{pid}")
def get_patient(pid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    pt = db.get(Patient, pid)
    if not pt:
        raise HTTPException(404, "Patient not found")
    enc = current_encounter(db, user, pid)
    audit(db, user, "patient.view", "patient", pid)
    db.commit()
    prior = [{"id": e.id, "encounter_code": e.encounter_code, "admission_date": e.admission_date, "is_historical": e.is_historical}
             for e in pt.encounters if e.id != enc.id]
    return {"patient": patient_dict(pt), "encounter": encounter_dict(enc), "prediction": pred_brief(latest_prediction(db, enc.id)),
            "other_encounters": prior}


class PatientUpdate(BaseModel):
    full_name: str | None = None
    age: int | None = Field(None, ge=0, le=120)
    gender: str | None = None
    preferred_language: str | None = None
    contact_phone: str | None = None
    caregiver_available: bool | None = None
    contact_email: str | None = Field(None, max_length=160, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    caregiver_name: str | None = None
    # encounter fields
    length_of_stay: int | None = Field(None, ge=0, le=365)
    expected_discharge_date: date | None = None
    actual_discharge_date: date | None = None
    num_lab_procedures: int | None = Field(None, ge=0)
    num_procedures: int | None = Field(None, ge=0)
    num_medications: int | None = Field(None, ge=0)
    number_inpatient: int | None = Field(None, ge=0)
    number_outpatient: int | None = Field(None, ge=0)
    number_emergency: int | None = Field(None, ge=0)
    number_diagnoses: int | None = Field(None, ge=0)
    max_glu_serum: str | None = None
    a1c_result: str | None = None
    insulin: str | None = None
    med_change: str | None = None
    diabetes_med: str | None = None
    followup_date: date | None = None
    followup_provider: str | None = None
    followup_confirmed: bool | None = None
    assigned_clinician_id: int | None = None
    assigned_coordinator_id: int | None = None
    observed_readmit_30d: bool | None = None
    clinical_notes: str | None = None
    new_barrier: BarrierIn | None = None
    new_medication: MedIn | None = None


@router.put("/{pid}")
def update_patient(pid: int, body: PatientUpdate, db: Session = Depends(get_db),
                   user: User = Depends(require_roles(ADMIN, CLINICIAN, COORDINATOR))):
    pt = db.get(Patient, pid)
    if not pt:
        raise HTTPException(404, "Patient not found")
    enc = current_encounter(db, user, pid)
    data = body.model_dump(exclude_unset=True)
    barrier, med = data.pop("new_barrier", None), data.pop("new_medication", None)
    changed, model_changed = {}, False
    for k, v in data.items():
        tgt = pt if hasattr(Patient, k) and not hasattr(Encounter, k) else enc
        if user.role.name == COORDINATOR and k in ("clinical_notes", "observed_readmit_30d"):
            raise HTTPException(403, "Coordinators cannot edit clinical fields")
        old = getattr(tgt, k)
        if old != v:
            changed[k] = {"from": str(old), "to": str(v)}
            setattr(tgt, k, v)
            model_changed |= k in MODEL_INPUT_FIELDS or k in ("age",)
    if barrier:
        db.add(PatientBarrier(patient_id=pid, **barrier))
        changed["barrier_added"] = barrier["barrier_type"]
    if med:
        db.add(Medication(encounter_id=enc.id, **med))
        changed["medication_added"] = med["name"]
        enc.med_reconciliation_done = False
        model_changed = True
    if not changed:
        return row(db, enc)
    event(db, pid, enc.id, "update", "Patient information updated: " + ", ".join(changed), changed, user)
    if model_changed:
        event(db, pid, enc.id, "reassessment_suggested", "Model inputs changed - risk reassessment recommended", None, user)
    audit(db, user, "patient.update", "patient", pid, changed)
    db.flush()
    gaps.sync_gaps(db, enc)
    db.commit()
    out = row(db, enc)
    out["reassessment_suggested"] = model_changed
    return out


class DischargeIn(BaseModel):
    discharge_date: date | None = None


@router.post("/{pid}/discharge")
def discharge_patient(pid: int, body: DischargeIn, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN, CLINICIAN))):
    """Record the actual discharge. This starts the 30-day post-discharge window used by Likely to Return and follow-up tracking."""
    enc = current_encounter(db, user, pid)
    if enc.is_historical:
        raise HTTPException(409, "Historical records cannot be discharged")
    if enc.discharge_status == "discharged":
        raise HTTPException(409, "This encounter is already discharged")
    d = body.discharge_date or date.today()
    if d > date.today():
        raise HTTPException(422, "Discharge date cannot be in the future")
    if enc.admission_date and d < enc.admission_date:
        raise HTTPException(422, "Discharge date cannot be before the admission date")
    enc.discharge_status, enc.actual_discharge_date = "discharged", d
    if enc.admission_date:
        enc.length_of_stay = (d - enc.admission_date).days
    warnings = []
    if not latest_prediction(db, enc.id):
        warnings.append("No risk prediction exists yet - run one so this patient appears in Likely to Return.")
    if db.query(ClinicianReview).filter_by(encounter_id=enc.id, status="pending").count():
        warnings.append("A clinician review is still pending; follow-up tasks are not created until it is decided.")
    window_end = d + timedelta(days=30)
    event(db, pid, enc.id, "discharge", f"Discharged on {d}. 30-day readmission window runs to {window_end}.", {"warnings": warnings}, user)
    audit(db, user, "patient.discharge", "encounter", enc.id, {"date": str(d)})
    notify(db, enc.assigned_coordinator_id, "info", "Patient discharged", f"{enc.patient.full_name} discharged {d}; follow-up window ends {window_end}",
           f"/patients/{pid}", f"disch:{enc.id}")
    db.flush()
    gaps.sync_gaps(db, enc)
    db.commit()
    return {**row(db, enc), "window_end": window_end, "warnings": warnings}


class OutcomeIn(BaseModel):
    readmitted: bool
    readmission_date: date | None = None


@router.post("/{pid}/outcome")
def record_outcome(pid: int, body: OutcomeIn, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN, CLINICIAN))):
    """Record the observed 30-day outcome so analytics can compare predicted with observed."""
    enc = current_encounter(db, user, pid)
    if enc.discharge_status != "discharged" or not enc.actual_discharge_date:
        raise HTTPException(409, "Outcome can only be recorded after discharge")
    if body.readmitted and body.readmission_date:
        gap = (body.readmission_date - enc.actual_discharge_date).days
        if gap < 0:
            raise HTTPException(422, "Readmission date cannot be before discharge")
        if gap > 30:
            raise HTTPException(422, "Readmission was more than 30 days after discharge - it does not count as a 30-day readmission. Record 'not readmitted'.")
    if not body.readmitted and date.today() < enc.actual_discharge_date + timedelta(days=30):
        raise HTTPException(409, f"The 30-day window is still open until {enc.actual_discharge_date + timedelta(days=30)}; "
                                 "'not readmitted' can only be recorded once it has closed.")
    enc.observed_readmit_30d = body.readmitted
    msg = "Readmitted within 30 days" + (f" ({body.readmission_date})" if body.readmission_date else "") if body.readmitted else "Not readmitted within 30 days"
    event(db, pid, enc.id, "outcome", f"Observed outcome recorded: {msg}", {"readmission_date": str(body.readmission_date) if body.readmission_date else None}, user)
    audit(db, user, "patient.outcome", "encounter", enc.id, {"readmitted": body.readmitted})
    db.commit()
    return row(db, enc)


@router.get("/{pid}/summary")
def patient_summary(pid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """One-page clinical summary assembled only from stored records: risk, drivers, plan, approval, gaps, follow-up."""
    enc = current_encounter(db, user, pid)
    pt = enc.patient
    pred = latest_prediction(db, enc.id)
    pd_ = risk.prediction_dict(pred) if pred else None
    ivs = db.query(Intervention).filter_by(encounter_id=enc.id).order_by(Intervention.id).all()
    rev = db.query(ClinicianReview).filter(ClinicianReview.encounter_id == enc.id, ClinicianReview.status != "superseded")         .order_by(ClinicianReview.id.desc()).first()
    open_gaps = db.query(DischargeGap).filter_by(encounter_id=enc.id, status="open").all()
    tasks = db.query(FollowupTask).filter_by(encounter_id=enc.id).all()
    window = None
    if enc.actual_discharge_date:
        end = enc.actual_discharge_date + timedelta(days=30)
        window = {"discharge_date": enc.actual_discharge_date, "window_end": end, "days_left": max((end - date.today()).days, 0)}
    audit(db, user, "patient.summary", "encounter", enc.id)
    db.commit()
    return {
        "generated_at": datetime.now(timezone.utc), "generated_by": user.full_name,
        "patient": {"name": pt.full_name, "mrn": pt.mrn, "age": pt.age, "gender": pt.gender, "language": pt.preferred_language, "is_synthetic": pt.is_synthetic},
        "encounter": {"code": enc.encounter_code, "department": enc.department.name if enc.department else None, "admission_date": enc.admission_date,
                      "expected_discharge_date": enc.expected_discharge_date, "actual_discharge_date": enc.actual_discharge_date,
                      "length_of_stay": enc.length_of_stay, "status": enc.discharge_status, "primary_diagnosis": enc.primary_diagnosis_text or enc.primary_diagnosis_code,
                      "clinician": getattr(db.get(User, enc.assigned_clinician_id), "full_name", None) if enc.assigned_clinician_id else None,
                      "coordinator": getattr(db.get(User, enc.assigned_coordinator_id), "full_name", None) if enc.assigned_coordinator_id else None,
                      "followup": {"date": enc.followup_date, "provider": enc.followup_provider, "confirmed": enc.followup_confirmed},
                      "observed_readmit_30d": enc.observed_readmit_30d},
        "risk": None if not pd_ else {"probability": pd_["probability"], "category": pd_["risk_category"], "model_version": pd_["model_version"],
                                      "scored_at": pd_["created_at"], "completeness": pd_["completeness"], "thresholds": pd_["thresholds"],
                                      "drivers": pd_["explanations"][:5], "narrative": pd_["narrative"]},
        "interventions": [{"title": i.title, "reason": i.reason, "owner": i.suggested_owner, "due_date": i.due_date, "priority": i.priority,
                           "approval_status": i.approval_status} for i in ivs],
        "review": None if not rev else {"status": rev.status, "clinician": rev.clinician.full_name if rev.clinician else None, "decided_at": rev.decided_at,
                                        "notes": rev.notes, "rejection_reason": rev.rejection_reason},
        "open_gaps": [{"description": g.description, "severity": g.severity, "action": g.suggested_action} for g in open_gaps],
        "tasks": {"total": len(tasks), "completed": sum(t.status == "completed" for t in tasks),
                  "overdue": sum(t.status in ("overdue", "escalated") for t in tasks)},
        "window": window,
        "disclaimer": ("Decision-support summary generated from stored records. Risk is a model estimate, not a diagnosis; SHAP drivers are statistical "
                       "associations, not causes. Interventions take effect only after clinician approval."),
    }


@router.get("/{pid}/timeline")
def timeline(pid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    current_encounter(db, user, pid)  # enforces access
    evs = db.query(PatientEvent).filter_by(patient_id=pid).order_by(PatientEvent.created_at.desc(), PatientEvent.id.desc()).limit(300).all()
    return [{"id": e.id, "type": e.event_type, "summary": e.summary, "payload": e.payload, "created_at": e.created_at,
             "encounter_id": e.encounter_id} for e in evs]
