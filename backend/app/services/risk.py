"""Prediction orchestration: score -> explain -> categorize -> interventions -> review case -> care gaps."""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.ml import features as F
from app.ml import inference
from app.models.core import ClinicianReview, Encounter, ModelVersion, RiskPrediction, PredictionExplanation
from app.services import gaps, rules
from app.services.common import audit, categorize, event, notify, notify_role, now, thresholds


def register_active_model(db: Session) -> ModelVersion:
    b = inference.load_bundle()
    mv = db.query(ModelVersion).filter_by(version=b["version"]).first()
    if not mv:
        db.query(ModelVersion).update({"is_active": False})
        mv = ModelVersion(version=b["version"], algorithm=b["algorithm"], metrics=inference.evaluation_report(), is_active=True)
        db.add(mv)
        db.flush()
    return mv


def _diff(prev: dict | None, cur: dict) -> list[dict]:
    if not prev:
        return []
    out = []
    for k in F.RAW_FEATURES:
        a, b = prev.get(k), cur.get(k)
        if a != b:
            out.append({"feature": k, "label": F.LABELS[k], "from": a, "to": b})
    return out


def run_prediction(db: Session, enc: Encounter, user, trigger: str = "initial") -> RiskPrediction:
    vals, completeness = inference.encounter_to_raw(enc)
    try:
        mv = register_active_model(db)
        res = inference.predict(vals)
    except inference.ModelUnavailable as e:
        raise HTTPException(503, f"Risk model unavailable: {e}")
    th = thresholds(db)
    cat = categorize(res["probability"], th)
    prev = db.query(RiskPrediction).filter_by(encounter_id=enc.id).order_by(RiskPrediction.id.desc()).first()
    changed = _diff(prev.input_snapshot, vals) if prev else None
    pred = RiskPrediction(encounter_id=enc.id, model_version_id=mv.id, probability=res["probability"], risk_category=cat,
                          thresholds={k: th[k] for k in ("medium", "high", "critical")}, completeness=completeness,
                          input_snapshot=vals, trigger=trigger, previous_prediction_id=prev.id if prev else None,
                          changed_features=changed, created_by=user.id)
    db.add(pred)
    db.flush()
    for e in res["explanations"]:
        db.add(PredictionExplanation(prediction_id=pred.id, **e))
    db.flush()

    ivs = rules.generate(db, enc, pred, res["explanations"], cat, user.id)
    for r in db.query(ClinicianReview).filter_by(encounter_id=enc.id, status="pending"):
        r.status, r.notes = "superseded", "Superseded by a newer prediction/plan"
    review = None
    if ivs or cat in ("high", "critical"):
        review = ClinicianReview(encounter_id=enc.id, prediction_id=pred.id, status="pending",
                                 original_recommendation=[{"intervention_id": i.id, "title": i.title, "type": i.intervention_type,
                                                           "priority": i.priority, "due_date": str(i.due_date)} for i in ivs])
        db.add(review)
        db.flush()
        for i in ivs:
            i.review_id = review.id
        msg = f"{enc.patient.full_name}: {cat} risk plan awaiting review"
        if enc.assigned_clinician_id:
            notify(db, enc.assigned_clinician_id, "approval", "Clinician approval needed", msg, f"/review/{review.id}", f"approval:{review.id}")
        else:
            notify_role(db, "clinician", "approval", "Clinician approval needed", msg, f"/review/{review.id}", f"approval:{review.id}")
    gaps.sync_gaps(db, enc)
    summary = f"{'Reassessment' if trigger != 'initial' else 'Risk prediction'}: {res['probability']:.1%} ({cat}), model {res['version']}"
    event(db, enc.patient_id, enc.id, "prediction", summary, {"prediction_id": pred.id, "changed": changed}, user)
    audit(db, user, "prediction.create", "encounter", enc.id, {"prediction_id": pred.id, "trigger": trigger, "category": cat})
    db.flush()
    return pred


def prediction_dict(p: RiskPrediction, with_expl: bool = True) -> dict:
    d = {"id": p.id, "encounter_id": p.encounter_id, "probability": p.probability, "risk_category": p.risk_category,
         "model_version": p.model_version.version, "algorithm": p.model_version.algorithm,
         "created_at": p.created_at, "thresholds": p.thresholds, "completeness": p.completeness,
         "trigger": p.trigger, "changed_features": p.changed_features, "previous_prediction_id": p.previous_prediction_id}
    if with_expl:
        ex = [{"feature": e.feature, "label": e.label, "value": e.feature_value, "shap_value": e.shap_value, "rank": e.rank}
              for e in p.explanations]
        d["explanations"] = ex
        d["narrative"] = inference.narrate(ex)
        d["explanation_note"] = ("Contributions are SHAP values (log-odds units of the uncalibrated model score). They describe "
                                 "statistical associations learned from historical data and are not clinical causation.")
    d["limitations"] = ["Trained on 1999-2008 US diabetes encounters", "Thresholds are configurable and not clinically validated",
                        "Decision support only; clinician judgement prevails"]
    return d
