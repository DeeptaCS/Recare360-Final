"""Model loading, scoring and SHAP explanations. Never fabricates a score: failures raise ModelUnavailable."""
import json
import threading
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import shap

from app.core.config import settings
from app.ml import features as F


class ModelUnavailable(RuntimeError):
    pass


_lock = threading.Lock()
_cache: dict = {}


def artifact_path() -> Path:
    return Path(settings.ARTIFACT_DIR) / "model.joblib"


def load_bundle() -> dict:
    with _lock:
        if "bundle" not in _cache:
            p = artifact_path()
            if not p.exists():
                raise ModelUnavailable("No trained model found. Run `python -m app.ml.train` first.")
            try:
                b = joblib.load(p)
                if b["algorithm"] == "logistic_regression":
                    expl = shap.LinearExplainer(b["model"], b["scaler"].transform(b["background"]))
                else:
                    expl = shap.TreeExplainer(b["model"])
            except Exception as e:  # noqa: BLE001
                raise ModelUnavailable(f"Model artifact could not be loaded: {e}") from e
            _cache["bundle"], _cache["explainer"] = b, expl
        return _cache["bundle"]


def evaluation_report() -> dict:
    p = Path(settings.ARTIFACT_DIR) / "metrics.json"
    if not p.exists():
        raise ModelUnavailable("metrics.json missing; train the model first.")
    return json.loads(p.read_text())


def encounter_to_raw(enc) -> tuple[dict, float]:
    """Map a DB encounter to the model's raw feature dict and return data completeness (0-1)."""
    pt = enc.patient
    vals = {
        "age_years": pt.age, "time_in_hospital": enc.length_of_stay, "num_lab_procedures": enc.num_lab_procedures,
        "num_procedures": enc.num_procedures, "num_medications": enc.num_medications,
        "number_outpatient": enc.number_outpatient, "number_emergency": enc.number_emergency,
        "number_inpatient": enc.number_inpatient, "number_diagnoses": enc.number_diagnoses,
        "gender": pt.gender, "race": pt.race, "admission_type": enc.admission_type,
        "admission_source": enc.admission_source, "discharge_group": enc.discharge_group,
        "max_glu_serum": enc.max_glu_serum, "a1c_result": enc.a1c_result, "insulin": enc.insulin,
        "med_change": enc.med_change, "diabetes_med": enc.diabetes_med,
        "diag1_group": F.diag_group(enc.primary_diagnosis_code) if enc.primary_diagnosis_code else None,
    }
    present = sum(v is not None and v != "" for v in vals.values())
    return vals, present / len(vals)


def predict(raw_vals: dict, top_n: int = 8) -> dict:
    b = load_bundle()
    expl = _cache["explainer"]
    row = {k: (np.nan if v is None else v) for k, v in raw_vals.items()}
    for c in F.CATEGORICAL:
        if pd.isna(row[c]):
            row[c] = "Unknown"
    df = pd.DataFrame([row])
    try:
        X = F.encode(df, b["categories"], b["columns"], b["medians"])
        Xm = b["scaler"].transform(X) if b["scaler"] is not None else X
        raw_score = float(b["model"].predict_proba(Xm)[:, 1][0])
        prob = float(b["calibrator"].predict([raw_score])[0])
        sv = expl.shap_values(Xm)
        sv = np.asarray(sv[1] if isinstance(sv, list) else sv)[0]
    except Exception as e:  # noqa: BLE001
        raise ModelUnavailable(f"Inference failed: {e}") from e
    # aggregate one-hot columns back to the raw clinical feature
    agg: dict[str, float] = {}
    for col, v in zip(b["columns"], sv):
        agg[F.feature_to_raw(col)] = agg.get(F.feature_to_raw(col), 0.0) + float(v)
    items = sorted(agg.items(), key=lambda kv: -abs(kv[1]))[:top_n]
    return {
        "probability": prob, "raw_score": raw_score, "version": b["version"], "algorithm": b["algorithm"],
        "explanations": [{"feature": k, "label": F.LABELS[k], "feature_value": None if pd.isna(row[k]) else str(row[k]),
                          "shap_value": v, "rank": i + 1} for i, (k, v) in enumerate(items)],
        "base_value": float(np.ravel(expl.expected_value)[0]),
    }


def narrate(explanations: list[dict]) -> str:
    pos = [e["label"].lower() for e in explanations if e["shap_value"] > 0][:3]
    neg = [e["label"].lower() for e in explanations if e["shap_value"] < 0][:2]
    parts = []
    if pos:
        parts.append(f"{_join(pos).capitalize()} contributed positively (raised) this model's prediction")
    if neg:
        parts.append(f"{_join(neg)} contributed negatively (lowered) it")
    if not parts:
        return "No feature contributions were available."
    return "; ".join(parts) + ". These are statistical contributions within the model, not clinical causation."


def _join(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]
