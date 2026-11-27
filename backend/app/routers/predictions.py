from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import ADMIN, CLINICIAN, current_user, require_roles
from app.ml import inference
from app.models.core import Encounter, RiskPrediction, User
from app.ml import features as F
from app.services import risk
from app.services.common import audit, categorize
from app.services.common import current_encounter, scope_encounters, thresholds
from app.services.serialize import latest_prediction

router = APIRouter(prefix="/api/predictions", tags=["predictions"])


@router.get("/model/info")
def model_info(db: Session = Depends(get_db), user: User = Depends(current_user)):
    try:
        rep = inference.evaluation_report()
    except inference.ModelUnavailable as e:
        raise HTTPException(503, str(e))
    th = thresholds(db)
    return {**{k: rep[k] for k in ("model_version", "algorithm", "trained_at", "dataset", "cohort_rows", "unique_patients",
                                    "positive_rate", "split", "selection_metric", "features", "excluded_for_leakage", "limitations")},
            "selected_test_metrics": rep["selected_test_metrics"],
            "candidates": {k: {"validation_pr_auc": v["validation_pr_auc"], "validation_roc_auc": v["validation_roc_auc"],
                               "test": v["test_uncalibrated"]} for k, v in rep["candidates"].items()},
            "thresholds": th}


@router.post("/batch/unscored")
def score_unscored(db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN, CLINICIAN))):
    """Score every current (non-historical) encounter in the user's scope that has no prediction yet."""
    encs = scope_encounters(db.query(Encounter).filter(Encounter.is_historical.is_(False)), user).all()
    done = []
    for e in encs:
        if not latest_prediction(db, e.id):
            done.append(risk.run_prediction(db, e, user).id)
    db.commit()
    return {"scored": len(done), "prediction_ids": done}


@router.post("/{patient_id}", status_code=201)
def create_prediction(patient_id: int, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN, CLINICIAN))):
    enc = current_encounter(db, user, patient_id)
    if enc.is_historical:
        raise HTTPException(409, "Historical encounters are not scored operationally")
    first = latest_prediction(db, enc.id) is None
    p = risk.run_prediction(db, enc, user, "initial" if first else "manual_rerun")
    db.commit()
    db.refresh(p)
    return risk.prediction_dict(p)


@router.post("/{patient_id}/reassess", status_code=201)
def reassess(patient_id: int, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN, CLINICIAN))):
    """Re-score after new inputs. Completing interventions never changes risk; only new validated inputs do."""
    enc = current_encounter(db, user, patient_id)
    p = risk.run_prediction(db, enc, user, "reassessment")
    db.commit()
    db.refresh(p)
    return risk.prediction_dict(p)


# Inputs a clinician can meaningfully vary in a what-if. Age, gender, race, diagnosis and admission details are fixed facts.
WHATIF_FIELDS = ["num_medications", "number_emergency", "number_inpatient", "number_outpatient", "time_in_hospital", "num_procedures",
                 "num_lab_procedures", "number_diagnoses", "discharge_group", "insulin", "med_change", "a1c_result", "max_glu_serum", "diabetes_med"]
WHATIF_NOTE = ("What-if shows how THIS MODEL's score responds to a changed input. It is a sensitivity check, not a prediction of what an "
               "intervention would achieve - the model was not trained on intervention outcomes. Nothing is saved.")


@router.get("/{patient_id}/what-if/options")
def whatif_options(patient_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    enc = current_encounter(db, user, patient_id)
    vals, _ = inference.encounter_to_raw(enc)
    try:
        cats = inference.load_bundle()["categories"]
    except inference.ModelUnavailable as e:
        raise HTTPException(503, str(e))
    return {"fields": [{"feature": k, "label": F.LABELS[k], "current": vals[k], "kind": "numeric" if k in F.NUMERIC else "categorical",
                        "options": None if k in F.NUMERIC else [c for c in cats[k] if c != "Unknown"]} for k in WHATIF_FIELDS], "note": WHATIF_NOTE}


class WhatIf(BaseModel):
    overrides: dict[str, str | int | float]


@router.post("/{patient_id}/what-if")
def whatif(patient_id: int, body: WhatIf, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN, CLINICIAN))):
    enc = current_encounter(db, user, patient_id)
    if not body.overrides:
        raise HTTPException(422, "Provide at least one input to change")
    vals, _ = inference.encounter_to_raw(enc)
    try:
        cats = inference.load_bundle()["categories"]
        base = inference.predict(vals)
        new = dict(vals)
        for k, v in body.overrides.items():
            if k not in WHATIF_FIELDS:
                raise HTTPException(422, f"'{k}' cannot be varied in a what-if")
            if k in F.NUMERIC:
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    raise HTTPException(422, f"'{k}' must be a number")
                if v < 0 or v > 400:
                    raise HTTPException(422, f"'{k}' must be between 0 and 400")
            elif str(v) not in cats[k]:
                raise HTTPException(422, f"'{k}' must be one of: {', '.join(c for c in cats[k] if c != 'Unknown')}")
            new[k] = v
        scen = inference.predict(new)
    except inference.ModelUnavailable as e:
        raise HTTPException(503, str(e))
    th = thresholds(db)
    audit(db, user, "prediction.what_if", "encounter", enc.id, {"overrides": body.overrides})
    db.commit()
    delta = scen["probability"] - base["probability"]
    return {"baseline": {"probability": base["probability"], "category": categorize(base["probability"], th)},
            "scenario": {"probability": scen["probability"], "category": categorize(scen["probability"], th), "explanations": scen["explanations"]},
            "delta": delta, "changed": [{"feature": k, "label": F.LABELS[k], "from": vals[k], "to": new[k]} for k in body.overrides if vals[k] != new[k]],
            "note": WHATIF_NOTE}


@router.get("/{patient_id}")
def history(patient_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    enc = current_encounter(db, user, patient_id)
    ps = db.query(RiskPrediction).filter_by(encounter_id=enc.id).order_by(RiskPrediction.id.desc()).all()
    items = [risk.prediction_dict(p, with_expl=False) for p in ps]
    out = {"encounter_id": enc.id, "latest": risk.prediction_dict(ps[0]) if ps else None, "history": items,
           "comparison": None, "thresholds": thresholds(db)}
    if len(ps) >= 2:
        a, b = ps[1], ps[0]
        out["comparison"] = {"previous": {"probability": a.probability, "category": a.risk_category, "at": a.created_at, "model": a.model_version.version},
                             "latest": {"probability": b.probability, "category": b.risk_category, "at": b.created_at, "model": b.model_version.version},
                             "delta": b.probability - a.probability, "changed_features": b.changed_features,
                             "explanation": ("Risk moved because these model inputs changed: " +
                                             ", ".join(f"{c['label']} ({c['from']} → {c['to']})" for c in (b.changed_features or []))
                                             if b.changed_features else "No model inputs changed (re-run with the same inputs).")}
    return out


@router.get("/{patient_id}/explanations")
def explanations(patient_id: int, prediction_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    enc = current_encounter(db, user, patient_id)
    q = db.query(RiskPrediction).filter_by(encounter_id=enc.id)
    p = q.filter_by(id=prediction_id).first() if prediction_id else q.order_by(RiskPrediction.id.desc()).first()
    if not p:
        raise HTTPException(404, "No prediction yet for this patient")
    return risk.prediction_dict(p)
