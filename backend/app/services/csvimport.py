"""CSV validation and import. Invalid rows are never silently accepted: every row gets an explicit status."""
import csv
import io
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.models.core import (Department, Diagnosis, Encounter, Medication, Patient, PatientBarrier)
from app.services.common import event

REQUIRED = ["mrn", "encounter_code", "full_name", "age", "department", "admission_date", "length_of_stay", "primary_diagnosis_code"]
OPTIONAL = ["gender", "race", "preferred_language", "caregiver_available", "caregiver_name", "contact_phone",
            "expected_discharge_date", "actual_discharge_date", "admission_type", "admission_source", "discharge_group",
            "number_inpatient", "number_outpatient", "number_emergency", "num_lab_procedures", "num_procedures",
            "num_medications", "number_diagnoses", "max_glu_serum", "a1c_result", "insulin", "med_change", "diabetes_med",
            "primary_diagnosis_text", "secondary_diagnoses", "medications", "barriers", "followup_date", "followup_provider",
            "followup_confirmed", "observed_readmit_30d"]
INT_COLS = {"age": (0, 120), "length_of_stay": (0, 365), "number_inpatient": (0, 100), "number_outpatient": (0, 500),
            "number_emergency": (0, 500), "num_lab_procedures": (0, 500), "num_procedures": (0, 50),
            "num_medications": (0, 150), "number_diagnoses": (0, 50)}
DATE_COLS = ["admission_date", "expected_discharge_date", "actual_discharge_date", "followup_date"]
BOOL_COLS = ["caregiver_available", "followup_confirmed", "observed_readmit_30d"]
ENUMS = {
    "gender": {"Male", "Female", "Other", "Unknown"}, "preferred_language": {"English", "Tamil", "Hindi", "Telugu"},
    "admission_type": {"Emergency", "Urgent", "Elective", "Other"},
    "admission_source": {"Emergency room", "Referral", "Transfer", "Other"},
    "discharge_group": {"Home", "Home with services", "Facility transfer", "Other"},
    "max_glu_serum": {"None", "Norm", ">200", ">300"}, "a1c_result": {"None", "Norm", ">7", ">8"},
    "insulin": {"No", "Steady", "Up", "Down"}, "med_change": {"Ch", "No"}, "diabetes_med": {"Yes", "No"},
}
TRUE, FALSE = {"true", "yes", "y", "1"}, {"false", "no", "n", "0"}


def parse(text: str, db: Session) -> dict:
    reader = csv.DictReader(io.StringIO(text))
    cols = [c.strip() for c in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in cols]
    unknown = [c for c in cols if c not in REQUIRED + OPTIONAL]
    if missing:
        return {"ok": False, "column_errors": [f"Missing required column: {c}" for c in missing], "unknown_columns": unknown, "rows": []}
    depts = {d.name.lower(): d for d in db.query(Department)}
    existing_codes = {c for (c,) in db.query(Encounter.encounter_code)}
    seen, rows = set(), []
    for n, raw in enumerate(reader, start=2):
        r = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in raw.items() if k}
        errors, clean = [], {}
        for c in REQUIRED:
            if not r.get(c):
                errors.append(f"{c}: required value missing")
        for c, (lo, hi) in INT_COLS.items():
            v = r.get(c)
            if v in (None, ""):
                clean[c] = None
                continue
            try:
                iv = int(float(v))
                if iv != float(v) or not lo <= iv <= hi:
                    raise ValueError
                clean[c] = iv
            except ValueError:
                errors.append(f"{c}: '{v}' must be a whole number between {lo} and {hi}")
        for c in DATE_COLS:
            v = r.get(c)
            if not v:
                clean[c] = None
                continue
            try:
                clean[c] = datetime.strptime(v, "%Y-%m-%d").date()
            except ValueError:
                errors.append(f"{c}: '{v}' is not a valid YYYY-MM-DD date")
        for c in BOOL_COLS:
            v = (r.get(c) or "").lower()
            if v == "":
                clean[c] = None
            elif v in TRUE:
                clean[c] = True
            elif v in FALSE:
                clean[c] = False
            else:
                errors.append(f"{c}: '{r.get(c)}' must be true/false")
        for c, allowed in ENUMS.items():
            v = r.get(c)
            if v in (None, ""):
                clean[c] = None
            elif v not in allowed:
                errors.append(f"{c}: '{v}' not in {sorted(allowed)}")
            else:
                clean[c] = v
        for c in ["mrn", "encounter_code", "full_name", "race", "caregiver_name", "contact_phone", "primary_diagnosis_code",
                  "primary_diagnosis_text", "followup_provider", "secondary_diagnoses", "medications", "barriers"]:
            clean[c] = r.get(c) or None
        d = depts.get((r.get("department") or "").lower())
        if r.get("department") and not d:
            errors.append(f"department: '{r['department']}' is unknown (known: {sorted(x.name for x in depts.values())})")
        clean["department_id"] = d.id if d else None
        if clean.get("admission_date") and clean.get("actual_discharge_date") and clean["actual_discharge_date"] < clean["admission_date"]:
            errors.append("actual_discharge_date is before admission_date")
        status, code = "valid", clean.get("encounter_code")
        if code in existing_codes:
            status = "duplicate"
            errors.append(f"encounter_code '{code}' already exists in the database")
        elif code in seen:
            status = "duplicate"
            errors.append(f"encounter_code '{code}' is repeated in this file")
        elif errors:
            status = "invalid"
        if code:
            seen.add(code)
        warnings = [f"{c} missing (model will impute; completeness reduced)" for c in
                    ["number_inpatient", "num_medications", "number_diagnoses", "insulin"] if clean.get(c) in (None, "")] if status == "valid" else []
        rows.append({"row": n, "status": status, "errors": errors, "warnings": warnings, "data": clean if status == "valid" else None,
                     "preview": {k: r.get(k) for k in ("mrn", "encounter_code", "full_name", "age", "department", "admission_date")}})
    summary = {s: sum(1 for x in rows if x["status"] == s) for s in ("valid", "invalid", "duplicate")}
    return {"ok": True, "column_errors": [], "unknown_columns": unknown, "summary": summary, "rows": rows}


def commit(db: Session, rows: list[dict], user, is_synthetic: bool, source_name: str) -> list[Encounter]:
    created = []
    for r in rows:
        if r["status"] != "valid":
            continue
        d = r["data"]
        pt = db.query(Patient).filter_by(mrn=d["mrn"]).first()
        if not pt:
            pt = Patient(mrn=d["mrn"], full_name=d["full_name"], gender=d["gender"], age=d["age"], race=d["race"],
                         preferred_language=d["preferred_language"] or "English", contact_phone=d["contact_phone"],
                         caregiver_available=d["caregiver_available"], caregiver_name=d["caregiver_name"],
                         data_source="csv_import", is_synthetic=is_synthetic)
            db.add(pt)
            db.flush()
        for b in (d["barriers"] or "").split(";"):
            if b.strip() and not any(x.barrier_type == b.strip() for x in pt.barriers):
                db.add(PatientBarrier(patient_id=pt.id, barrier_type=b.strip(), description="Reported at import"))
        enc_fields = {k: d[k] for k in ["department_id", "admission_date", "expected_discharge_date", "actual_discharge_date",
                                        "length_of_stay", "admission_type", "admission_source", "discharge_group", "number_inpatient",
                                        "number_outpatient", "number_emergency", "num_lab_procedures", "num_procedures",
                                        "num_medications", "number_diagnoses", "max_glu_serum", "a1c_result", "insulin",
                                        "med_change", "diabetes_med", "primary_diagnosis_code", "primary_diagnosis_text",
                                        "followup_date", "followup_provider", "observed_readmit_30d", "encounter_code"]}
        enc = Encounter(patient_id=pt.id, is_historical=False, followup_confirmed=bool(d["followup_confirmed"]),
                        discharge_status="discharged" if d["actual_discharge_date"] else "admitted", **enc_fields)
        db.add(enc)
        db.flush()
        db.add(Diagnosis(encounter_id=enc.id, code=d["primary_diagnosis_code"], description=d["primary_diagnosis_text"] or f"ICD-9 {d['primary_diagnosis_code']}", is_primary=True))
        for s in (d["secondary_diagnoses"] or "").split(";"):
            if s.strip():
                db.add(Diagnosis(encounter_id=enc.id, description=s.strip()))
        for m in (d["medications"] or "").split(";"):
            if m.strip():
                name, dose, freq = (m.split("|") + [None, None])[:3]
                db.add(Medication(encounter_id=enc.id, name=name.strip(), dose=dose and dose.strip(), frequency=freq and freq.strip()))
        event(db, pt.id, enc.id, "import", f"Encounter {enc.encounter_code} imported from {source_name}", None, user)
        created.append(enc)
    db.flush()
    return created
