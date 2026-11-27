"""Repeatable seed / reset script.

  python -m scripts.seed            # seed if empty (idempotent)
  python -m scripts.seed --reset    # wipe all application data first, then seed

Contents
  * roles, departments, demo users (password from SEED_USER_PASSWORD)
  * intervention rules
  * UCI Diabetes 130-US historical encounters (model TEST split only) with observed outcomes + back-test predictions
  * clearly-labelled SYNTHETIC patients A, B, C (+ D with a pre-recorded follow-up journey) processed through the
    real prediction / rules / care-gap pipeline
  * a sample CSV (backend/data/sample_patients.csv) of further synthetic patients for the upload demo
"""
import argparse
import csv
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import text

from app.core.config import settings
from app.core.db import Base, SessionLocal, check_connection, engine
from app.core.security import hash_password
from app.ml import features as F
from app.ml import inference
from app.models.core import (ContactLog, Department, Diagnosis, Encounter, Medication, Patient, PatientBarrier, RiskPrediction, Role, User,
                             ClinicianReview, Intervention, FollowupTask)
from app.routers.clinical import _activate
from app.services import gaps, risk, rules, tasks
from app.services.common import categorize, event, now, thresholds
from app.services.csvimport import REQUIRED, OPTIONAL

DEPTS = ["Internal Medicine", "Cardiology", "Emergency Medicine", "Surgery", "Family Medicine", "Nephrology", "Orthopedics",
         "General Medicine"]
SPEC_MAP = {"InternalMedicine": "Internal Medicine", "Cardiology": "Cardiology", "Emergency/Trauma": "Emergency Medicine",
            "Family/GeneralPractice": "Family Medicine", "Nephrology": "Nephrology", "Orthopedics": "Orthopedics",
            "Orthopedics-Reconstructive": "Orthopedics"}
HIST_SAMPLE = 3000


def spec_to_dept(s):
    if isinstance(s, str) and s.startswith("Surgery"):
        return "Surgery"
    return SPEC_MAP.get(s, "General Medicine")


def reset(db):
    names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    db.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    db.commit()
    print("All application tables truncated.")


def seed_base(db):
    roles = {n: Role(name=n, label=l) for n, l in [("admin", "Hospital Administrator"), ("clinician", "Clinician"), ("coordinator", "Care Coordinator")]}
    db.add_all(roles.values())
    depts = {n: Department(name=n) for n in DEPTS}
    db.add_all(depts.values())
    db.flush()
    pw = hash_password(settings.SEED_USER_PASSWORD or "ChangeMe-Demo-1")
    users = {}
    for key, (email, name, role, dept) in {
        "admin": ("admin@recare360.demo", "Anita Sharma (Admin)", "admin", None),
        "rao": ("dr.rao@recare360.demo", "Dr. Kiran Rao", "clinician", "Internal Medicine"),
        "iyer": ("dr.iyer@recare360.demo", "Dr. Meera Iyer", "clinician", "Cardiology"),
        "priya": ("priya.coord@recare360.demo", "Priya Nair (Coordinator)", "coordinator", "General Medicine"),
        "arun": ("arun.coord@recare360.demo", "Arun Kumar (Coordinator)", "coordinator", "General Medicine"),
    }.items():
        u = User(email=email, full_name=name, password_hash=pw, role_id=roles[role].id, department_id=depts[dept].id if dept else None)
        db.add(u)
        users[key] = u
    db.flush()
    rules.seed_rules(db)
    return users, depts


def seed_uci(db, depts, admin):
    b = inference.load_bundle()
    risk.register_active_model(db)
    path = Path(settings.DATA_DIR) / "diabetic_data.csv"
    df = pd.read_csv(path, na_values=[], keep_default_na=False).replace("", np.nan)
    df = df[df["encounter_id"].isin(set(b["test_encounter_ids"]))]
    df = df.sample(min(HIST_SAMPLE, len(df)), random_state=7)
    raw = F.build_from_uci(df)
    X = F.encode(raw, b["categories"], b["columns"], b["medians"])
    Xm = b["scaler"].transform(X) if b["scaler"] is not None else X
    probs = b["calibrator"].predict(b["model"].predict_proba(Xm)[:, 1])
    th = thresholds(db)
    from app.models.core import ModelVersion
    mv = db.query(ModelVersion).filter_by(version=b["version"]).one()
    sym = lambda v: None if pd.isna(v) else v
    for (_, r), (_, rr), p in zip(df.iterrows(), raw.iterrows(), probs):
        nbr = int(r["patient_nbr"])
        pt = db.query(Patient).filter_by(mrn=f"UCI-{nbr}").first()
        if not pt:
            pt = Patient(mrn=f"UCI-{nbr}", full_name=f"UCI historical patient {nbr}", gender=rr["gender"], age=int(rr["age_years"]) if not pd.isna(rr["age_years"]) else None,
                         race=rr["race"], data_source="uci_historical", is_synthetic=False)
            db.add(pt)
            db.flush()
        e = Encounter(encounter_code=f"UCI-ENC-{int(r['encounter_id'])}", patient_id=pt.id, department_id=depts[spec_to_dept(sym(r["medical_specialty"]))].id,
                      length_of_stay=int(r["time_in_hospital"]), discharge_status="discharged", is_historical=True,
                      observed_readmit_30d=(r["readmitted"] == "<30"), admission_type=rr["admission_type"], admission_source=rr["admission_source"],
                      discharge_group=rr["discharge_group"], number_inpatient=int(r["number_inpatient"]), number_outpatient=int(r["number_outpatient"]),
                      number_emergency=int(r["number_emergency"]), num_lab_procedures=int(r["num_lab_procedures"]), num_procedures=int(r["num_procedures"]),
                      num_medications=int(r["num_medications"]), number_diagnoses=int(r["number_diagnoses"]), max_glu_serum=rr["max_glu_serum"],
                      a1c_result=rr["a1c_result"], insulin=rr["insulin"], med_change=rr["med_change"], diabetes_med=rr["diabetes_med"],
                      primary_diagnosis_code=None if pd.isna(r["diag_1"]) else str(r["diag_1"]))
        db.add(e)
        db.flush()
        db.add(RiskPrediction(encounter_id=e.id, model_version_id=mv.id, probability=float(p), risk_category=categorize(float(p), th),
                              thresholds={k: th[k] for k in ("medium", "high", "critical")}, completeness=1.0,
                              input_snapshot={}, trigger="historical_backtest"))
    db.flush()
    print(f"Loaded {len(df)} UCI historical encounters (held-out test split) with observed outcomes and back-test predictions.")


def make_patient(db, users, depts, *, mrn, name, age, gender, lang, dept, code, clin, coord, los, discharge_in, diag, diag_text, secondary,
                 meds, barriers=(), caregiver=None, **enc_kw):
    today = date.today()
    pt = Patient(mrn=mrn, full_name=name, age=age, gender=gender, race="Unknown", preferred_language=lang, data_source="synthetic_demo",
                 is_synthetic=True, caregiver_available=caregiver, caregiver_name="Family member" if caregiver else None)
    db.add(pt)
    db.flush()
    disch = today + timedelta(days=discharge_in)
    e = Encounter(encounter_code=code, patient_id=pt.id, department_id=depts[dept].id, assigned_clinician_id=users[clin].id,
                  assigned_coordinator_id=users[coord].id if coord else None, length_of_stay=los, admission_date=disch - timedelta(days=los),
                  expected_discharge_date=disch if discharge_in >= 0 else None, actual_discharge_date=disch if discharge_in < 0 else None,
                  discharge_status="discharged" if discharge_in < 0 else "admitted", is_historical=False, primary_diagnosis_code=diag,
                  primary_diagnosis_text=diag_text, **enc_kw)
    db.add(e)
    db.flush()
    db.add(Diagnosis(encounter_id=e.id, code=diag, description=diag_text, is_primary=True))
    for s in secondary:
        db.add(Diagnosis(encounter_id=e.id, description=s))
    for n, d, f in meds:
        db.add(Medication(encounter_id=e.id, name=n, dose=d, frequency=f))
    for bt, desc in barriers:
        db.add(PatientBarrier(patient_id=pt.id, barrier_type=bt, description=desc))
    event(db, pt.id, e.id, "admission", f"SYNTHETIC demo encounter {code} created by seed script", None, None)
    db.flush()
    return e


def seed_synthetic(db, users, depts):
    admin = users["admin"]
    A = make_patient(db, users, depts, mrn="SYN-A-1001", name="Ramesh Kulkarni (synthetic)", age=78, gender="Male", lang="Hindi",
                     dept="Cardiology", code="SYN-ENC-A", clin="iyer", coord="priya", los=11, discharge_in=1, diag="428",
                     diag_text="Congestive heart failure", secondary=["Type 2 diabetes mellitus", "Chronic kidney disease", "Hypertension"],
                     meds=[("Furosemide", "40 mg", "once daily"), ("Metformin", "500 mg", "twice daily"), ("Lisinopril", "10 mg", "once daily")],
                     caregiver=True, admission_type="Emergency", admission_source="Emergency room", discharge_group="Home",
                     number_inpatient=4, number_outpatient=2, number_emergency=3, num_lab_procedures=62, num_procedures=3, num_medications=24,
                     number_diagnoses=9, max_glu_serum="None", a1c_result=">8", insulin="Up", med_change="Ch", diabetes_med="Yes")
    B = make_patient(db, users, depts, mrn="SYN-B-1002", name="Lakshmi Sundaram (synthetic)", age=62, gender="Female", lang="Tamil",
                     dept="Internal Medicine", code="SYN-ENC-B", clin="rao", coord="arun", los=5, discharge_in=1, diag="250.8",
                     diag_text="Diabetes with other specified manifestations", secondary=["Hypertension", "Hyperlipidemia"],
                     meds=[("Insulin glargine", "20 units", "at bedtime"), ("Metformin", "1000 mg", "twice daily"), ("Atorvastatin", "20 mg", "once daily"),
                           ("Amlodipine", "5 mg", "once daily"), ("Glimepiride", "2 mg", "once daily")],
                     barriers=[("medication_confusion", "Patient unsure which tablets changed after this admission"), ("transport", "Lives far from clinic")],
                     caregiver=True, admission_type="Urgent", admission_source="Referral", discharge_group="Home",
                     number_inpatient=1, number_outpatient=1, number_emergency=1, num_lab_procedures=45, num_procedures=1, num_medications=19,
                     number_diagnoses=7, max_glu_serum=">200", a1c_result=">8", insulin="Steady", med_change="Ch", diabetes_med="Yes")
    C = make_patient(db, users, depts, mrn="SYN-C-1003", name="Anjali Reddy (synthetic)", age=41, gender="Female", lang="Telugu",
                     dept="Family Medicine", code="SYN-ENC-C", clin="rao", coord="priya", los=2, discharge_in=2, diag="250.01",
                     diag_text="Type 1 diabetes without complication", secondary=[], meds=[("Insulin aspart", "per sliding scale", "with meals")],
                     caregiver=False, admission_type="Elective", admission_source="Referral", discharge_group="Home",
                     number_inpatient=0, number_outpatient=0, number_emergency=0, num_lab_procedures=20, num_procedures=0, num_medications=6,
                     number_diagnoses=2, max_glu_serum="Norm", a1c_result="Norm", insulin="Steady", med_change="No", diabetes_med="Yes",
                     followup_date=date.today() + timedelta(days=2), followup_provider="Dr. Rao - Family Medicine OPD", followup_confirmed=True,
                     med_reconciliation_done=True, education_acknowledged=True, discharge_docs_complete=True, caregiver_coordinated=False)
    D = make_patient(db, users, depts, mrn="SYN-D-1004", name="Mohan Das (synthetic)", age=69, gender="Male", lang="English",
                     dept="Internal Medicine", code="SYN-ENC-D", clin="rao", coord="priya", los=8, discharge_in=-6, diag="486",
                     diag_text="Pneumonia", secondary=["Type 2 diabetes mellitus", "COPD"],
                     meds=[("Amoxicillin-clavulanate", "625 mg", "three times daily"), ("Metformin", "500 mg", "twice daily")],
                     barriers=[("caregiver", "Lives alone")], caregiver=False, admission_type="Emergency", admission_source="Emergency room",
                     discharge_group="Home", number_inpatient=2, number_outpatient=3, number_emergency=2, num_lab_procedures=51, num_procedures=1,
                     num_medications=14, number_diagnoses=6, max_glu_serum="None", a1c_result=">7", insulin="No", med_change="Ch", diabetes_med="Yes")
    if settings.DEMO_CONTACT_PHONE or settings.DEMO_CONTACT_EMAIL:      # lets the owner receive test reminders; set in .env only
        for e in (A, B, C, D):
            e.patient.contact_phone = settings.DEMO_CONTACT_PHONE or None
            e.patient.contact_email = settings.DEMO_CONTACT_EMAIL or None
    for e in (A, B, C, D):
        risk.run_prediction(db, e, admin)
    # Patient D: a pre-recorded post-discharge journey (synthetic), driven through the real service functions
    rev = db.query(ClinicianReview).filter_by(encounter_id=D.id, status="pending").one()
    for iv in db.query(Intervention).filter_by(review_id=rev.id, approval_status="pending"):
        _activate(db, iv, "approved", users["rao"], users["priya"].id)
    rev.status, rev.clinician_id, rev.decided_at, rev.notes = "approved", users["rao"].id, now(), "SYNTHETIC seed: plan approved"
    db.flush()
    gaps.sync_gaps(db, D)
    ts = db.query(FollowupTask).filter_by(encounter_id=D.id).order_by(FollowupTask.id).all()
    for i, t in enumerate(ts):
        t.due_date = date.today() - timedelta(days=5 - i)   # I.e. some already past due
    if ts:
        db.add(ContactLog(task_id=ts[0].id, user_id=users["priya"].id, channel="phone", outcome="no_answer", notes="SYNTHETIC: no answer"))
        tasks.set_status(db, ts[0], "contact_attempted", users["priya"], "no_answer")
        db.add(ContactLog(task_id=ts[0].id, user_id=users["priya"].id, channel="phone", outcome="reached", notes="SYNTHETIC: reached, medicines reviewed"))
        tasks.set_status(db, ts[0], "patient_reached", users["priya"], "reached")
        tasks.set_status(db, ts[0], "completed", users["priya"], "Call completed")
    db.flush()
    print("Synthetic patients A-D created and processed through the real pipeline.")
    return [A, B, C, D]


RECENT_N = 80


def seed_recent_discharges(db, users, depts):
    """SYNTHETIC cohort discharged over the last ~14 weeks so the time trends and the 30-day window have something real to show.

    Inputs are randomly generated; scores come from the real model. Outcomes are recorded only where the 30-day window has closed and are
    SYNTHETIC draws from each patient's own predicted probability (clearly labelled in the timeline); none are recorded for open windows.
    """
    rng = np.random.default_rng(23)
    th = thresholds(db)
    mv = risk.register_active_model(db)
    admin = users["admin"]
    dx = {"Cardiology": [("428", "Congestive heart failure"), ("414", "Coronary atherosclerosis")],
          "Internal Medicine": [("250.8", "Diabetes with other manifestations"), ("486", "Pneumonia"), ("585", "Chronic kidney disease")],
          "Surgery": [("574", "Cholelithiasis"), ("540", "Acute appendicitis")],
          "Family Medicine": [("250.01", "Type 1 diabetes without complication"), ("401", "Essential hypertension")],
          "Emergency Medicine": [("786", "Respiratory symptoms"), ("789", "Abdominal pain")]}
    names = ["Arjun", "Meena", "Rahul", "Sunita", "Farhan", "Lata", "Dev", "Bhavna", "Kiran", "Rohini", "Tarun", "Usha", "Naveen", "Geeta",
             "Prakash", "Zoya", "Mahesh", "Radha", "Sameer", "Indira"]
    closed = 0
    for i in range(RECENT_N):
        dept = list(dx)[i % len(dx)]
        code, text = dx[dept][int(rng.integers(0, len(dx[dept])))]
        days_ago = int(rng.integers(1, 181))      # spread from about 1 June to today
        los = int(rng.integers(1, 12))
        age = int(rng.integers(30, 88))
        fu = bool(rng.random() < 0.6)
        confirmed = fu and bool(rng.random() < 0.7)
        e = make_patient(db, users, depts, mrn=f"SYN-R-{3000+i}", name=f"{names[i % len(names)]} R{i+1} (synthetic)", age=age, gender=["Male", "Female"][i % 2],
                         lang=["English", "Tamil", "Hindi", "Telugu"][i % 4], dept=dept, code=f"SYN-ENC-R{i+1:02d}",
                         clin="iyer" if dept == "Cardiology" else "rao", coord=["priya", "arun"][i % 2], los=los, discharge_in=-days_ago, diag=code,
                         diag_text=text, secondary=["Hypertension"] if rng.random() < 0.5 else [], meds=[("Metformin", "500 mg", "twice daily")],
                         caregiver=bool(rng.random() < 0.6), admission_type=["Emergency", "Urgent", "Elective"][int(rng.integers(0, 3))],
                         admission_source=["Emergency room", "Referral"][int(rng.integers(0, 2))], discharge_group="Home",
                         number_inpatient=int(rng.poisson(1.0)), number_outpatient=int(rng.poisson(1.2)), number_emergency=int(rng.poisson(0.8)),
                         num_lab_procedures=int(rng.integers(10, 70)), num_procedures=int(rng.integers(0, 4)), num_medications=int(rng.integers(5, 28)),
                         number_diagnoses=int(rng.integers(2, 10)), max_glu_serum=["None", "Norm", ">200"][int(rng.integers(0, 3))],
                         a1c_result=["None", ">7", ">8", "Norm"][int(rng.integers(0, 4))], insulin=["No", "Steady", "Up", "Down"][int(rng.integers(0, 4))],
                         med_change=["No", "Ch"][int(rng.integers(0, 2))], diabetes_med="Yes",
                         followup_date=date.today() - timedelta(days=days_ago) + timedelta(days=int(rng.integers(5, 14))) if fu else None,
                         followup_provider=f"{dept} OPD" if fu else None, followup_confirmed=confirmed,
                         med_reconciliation_done=bool(rng.random() < 0.6), education_acknowledged=bool(rng.random() < 0.6),
                         discharge_docs_complete=bool(rng.random() < 0.6))
        if days_ago <= 30:
            pred = risk.run_prediction(db, e, admin)           # inside the window: full pipeline (plan, review, gaps)
        else:                                                  # window closed: score only, no new plan or review
            res = inference.predict(inference.encounter_to_raw(e)[0])
            pred = RiskPrediction(encounter_id=e.id, model_version_id=mv.id, probability=res["probability"], risk_category=categorize(res["probability"], th),
                                  thresholds={k: th[k] for k in ("medium", "high", "critical")}, completeness=1.0,
                                  input_snapshot=inference.encounter_to_raw(e)[0], trigger="initial")
            db.add(pred)
            e.observed_readmit_30d = bool(rng.random() < pred.probability)
            event(db, e.patient_id, e.id, "outcome", f"SYNTHETIC demo outcome ({'readmitted' if e.observed_readmit_30d else 'not readmitted'} within 30 days) "
                  "drawn from the patient's own predicted probability", None, None)
            closed += 1
    db.flush()
    print(f"Created {RECENT_N} synthetic discharged patients ({closed} with closed 30-day windows and synthetic outcomes).")


def write_sample_csv():
    rng = np.random.default_rng(11)
    path = Path(settings.DATA_DIR) / "sample_patients.csv"
    cols = REQUIRED + ["gender", "preferred_language", "caregiver_available", "expected_discharge_date", "admission_type", "admission_source",
                       "discharge_group", "number_inpatient", "number_outpatient", "number_emergency", "num_lab_procedures", "num_procedures",
                       "num_medications", "number_diagnoses", "max_glu_serum", "a1c_result", "insulin", "med_change", "diabetes_med",
                       "secondary_diagnoses", "medications", "barriers"]
    names = ["Suresh", "Kavya", "Imran", "Divya", "Joseph", "Fatima", "Ganesh", "Pooja", "Harish", "Nandini", "Vikram", "Sana"]
    today = date.today()
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for i, n in enumerate(names):
            los = int(rng.integers(1, 12))
            w.writerow({
                "mrn": f"SYN-H-{2000+i}", "encounter_code": f"SYN-ENC-H{i+1:02d}", "full_name": f"{n} (synthetic)", "age": int(rng.integers(30, 88)),
                "department": ["Internal Medicine", "Cardiology", "Surgery", "Family Medicine"][i % 4], "admission_date": (today - timedelta(days=los)).isoformat(),
                "length_of_stay": los, "primary_diagnosis_code": ["250.8", "428", "414", "486", "585"][i % 5],
                "gender": ["Male", "Female"][i % 2], "preferred_language": ["English", "Tamil", "Hindi", "Telugu"][i % 4],
                "caregiver_available": ["true", "false"][i % 2], "expected_discharge_date": (today + timedelta(days=int(rng.integers(0, 4)))).isoformat(),
                "admission_type": ["Emergency", "Urgent", "Elective"][i % 3], "admission_source": ["Emergency room", "Referral"][i % 2],
                "discharge_group": "Home", "number_inpatient": int(rng.integers(0, 5)), "number_outpatient": int(rng.integers(0, 4)),
                "number_emergency": int(rng.integers(0, 4)), "num_lab_procedures": int(rng.integers(10, 70)), "num_procedures": int(rng.integers(0, 4)),
                "num_medications": int(rng.integers(5, 26)), "number_diagnoses": int(rng.integers(2, 10)), "max_glu_serum": ["None", "Norm", ">200"][i % 3],
                "a1c_result": ["None", ">7", ">8", "Norm"][i % 4], "insulin": ["No", "Steady", "Up", "Down"][i % 4], "med_change": ["No", "Ch"][i % 2],
                "diabetes_med": "Yes", "secondary_diagnoses": "Hypertension", "medications": "Metformin|500 mg|twice daily;Aspirin|75 mg|once daily",
                "barriers": ["", "medication_confusion", "transport", ""][i % 4]})
    # Deliberate defects so the validation UI has something real to report
    with open(path, "a", newline="", encoding="utf-8") as f:
        f.write('SYN-H-2099,SYN-ENC-H01,Duplicate Code (synthetic),55,Cardiology,' + today.isoformat() + ',3,414' + ',' * (len(cols) - 8) + "\n")
        f.write('SYN-H-2098,SYN-ENC-H98,Bad Age (synthetic),abc,Cardiology,2026-13-45,3,414' + ',' * (len(cols) - 8) + "\n")
    print(f"Wrote {path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--skip-uci", action="store_true")
    a = ap.parse_args()
    try:
        check_connection()
    except RuntimeError as e:
        print(e, file=sys.stderr)
        sys.exit(1)
    db = SessionLocal()
    try:
        if a.reset:
            reset(db)
        elif db.query(User).count():
            print("Database already seeded (use --reset to rebuild). Rewriting sample CSV only.")
            write_sample_csv()
            return
        users, depts = seed_base(db)
        if not a.skip_uci:
            seed_uci(db, depts, users["admin"])
        seed_synthetic(db, users, depts)
        seed_recent_discharges(db, users, depts)
        write_sample_csv()
        db.commit()
        print("Seed complete. Demo logins: admin@recare360.demo, dr.rao@recare360.demo, dr.iyer@recare360.demo, "
              "priya.coord@recare360.demo, arun.coord@recare360.demo  (password = SEED_USER_PASSWORD in .env)")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
