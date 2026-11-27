"""Feature schema shared by training and inference.

Only information known at (or before) the intended prediction time -- the day of
discharge -- is used. Post-discharge information and the target are never inputs.
"""
import math

import numpy as np
import pandas as pd

NUMERIC = [
    "age_years", "time_in_hospital", "num_lab_procedures", "num_procedures", "num_medications",
    "number_outpatient", "number_emergency", "number_inpatient", "number_diagnoses",
]
CATEGORICAL = [
    "gender", "race", "admission_type", "admission_source", "discharge_group",
    "max_glu_serum", "a1c_result", "insulin", "med_change", "diabetes_med", "diag1_group",
]
RAW_FEATURES = NUMERIC + CATEGORICAL

LABELS = {
    "age_years": "Age", "time_in_hospital": "Length of stay", "num_lab_procedures": "Lab procedures",
    "num_procedures": "Procedures", "num_medications": "Number of medications",
    "number_outpatient": "Prior outpatient visits", "number_emergency": "Prior emergency visits",
    "number_inpatient": "Prior inpatient admissions", "number_diagnoses": "Number of diagnoses",
    "gender": "Gender", "race": "Race", "admission_type": "Admission type", "admission_source": "Admission source",
    "discharge_group": "Discharge destination", "max_glu_serum": "Glucose serum test",
    "a1c_result": "HbA1c result", "insulin": "Insulin status", "med_change": "Medication change",
    "diabetes_med": "Diabetes medication", "diag1_group": "Primary diagnosis group",
}

AGE_BUCKETS = {f"[{i}-{i+10})": i + 5 for i in range(0, 100, 10)}


def age_from_bucket(b: str) -> float:
    return float(AGE_BUCKETS.get(b, np.nan))


def diag_group(code) -> str:
    if code is None or (isinstance(code, float) and math.isnan(code)) or str(code) in ("?", ""):
        return "Unknown"
    s = str(code)
    if s.startswith(("V", "E")):
        return "Other"
    try:
        v = float(s)
    except ValueError:
        return "Other"
    if 250 <= v < 251:
        return "Diabetes"
    if 390 <= v <= 459 or v == 785:
        return "Circulatory"
    if 460 <= v <= 519 or v == 786:
        return "Respiratory"
    if 520 <= v <= 579 or v == 787:
        return "Digestive"
    if 800 <= v <= 999:
        return "Injury"
    if 710 <= v <= 739:
        return "Musculoskeletal"
    if 580 <= v <= 629 or v == 788:
        return "Genitourinary"
    if 140 <= v <= 239:
        return "Neoplasms"
    return "Other"


def discharge_group(i) -> str:
    i = int(i)
    if i == 1:
        return "Home"
    if i in (6, 8):
        return "Home with services"
    if i in (2, 3, 4, 5, 9, 10, 15, 16, 17, 22, 23, 24, 27, 28, 29, 30):
        return "Facility transfer"
    return "Other"


def admission_type_group(i) -> str:
    return {1: "Emergency", 2: "Urgent", 3: "Elective"}.get(int(i), "Other")


def admission_source_group(i) -> str:
    i = int(i)
    if i == 7:
        return "Emergency room"
    if i in (1, 2, 3):
        return "Referral"
    if i in (4, 5, 6, 10, 18, 22, 25, 26):
        return "Transfer"
    return "Other"


def build_from_uci(df: pd.DataFrame) -> pd.DataFrame:
    """Turn raw UCI diabetic_data.csv rows into the model feature frame."""
    out = pd.DataFrame(index=df.index)
    out["age_years"] = df["age"].map(age_from_bucket)
    for c in ["time_in_hospital", "num_lab_procedures", "num_procedures", "num_medications",
              "number_outpatient", "number_emergency", "number_inpatient", "number_diagnoses"]:
        out[c] = pd.to_numeric(df[c], errors="coerce")
    out["gender"] = df["gender"].where(df["gender"].isin(["Male", "Female"]), "Unknown")
    out["race"] = df["race"].replace("?", "Unknown").fillna("Unknown")
    out["admission_type"] = df["admission_type_id"].map(admission_type_group)
    out["admission_source"] = df["admission_source_id"].map(admission_source_group)
    out["discharge_group"] = df["discharge_disposition_id"].map(discharge_group)
    out["max_glu_serum"] = df["max_glu_serum"].fillna("None")
    out["a1c_result"] = df["A1Cresult"].fillna("None")
    out["insulin"] = df["insulin"]
    out["med_change"] = df["change"]
    out["diabetes_med"] = df["diabetesMed"]
    out["diag1_group"] = df["diag_1"].map(diag_group)
    return out


def encode(raw: pd.DataFrame, categories: dict, columns: list[str] | None, medians: dict) -> pd.DataFrame:
    """One-hot encode with categories fixed at training time (unseen category -> all zeros)."""
    X = pd.DataFrame(index=raw.index)
    for c in NUMERIC:
        X[c] = pd.to_numeric(raw[c], errors="coerce").fillna(medians[c]).astype(float)
    for c in CATEGORICAL:
        v = raw[c].astype(str)
        for cat in categories[c]:
            X[f"{c}={cat}"] = (v == cat).astype(float)
    return X if columns is None else X.reindex(columns=columns, fill_value=0.0)


def feature_to_raw(col: str) -> str:
    return col.split("=")[0]
