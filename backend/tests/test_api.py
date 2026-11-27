"""API / workflow tests against a real PostgreSQL test database and the real trained model."""
from pathlib import Path

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample_patients.csv"


def pid_by_mrn(client, h, mrn):
    r = client.get("/api/patients", params={"search": mrn, "include_historical": True}, headers=h)
    assert r.status_code == 200
    return r.json()["items"][0]["patient"]["id"]


# ---------- authentication / authorization ----------
def test_login_rejects_bad_password(client):
    assert client.post("/api/auth/login", json={"email": "admin@recare360.demo", "password": "wrong-password"}).status_code == 401


def test_requires_token(client):
    assert client.get("/api/patients").status_code == 401


def test_me_and_logout_revokes_token(client, pw):
    r = client.post("/api/auth/login", json={"email": "arun.coord@recare360.demo", "password": pw})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=h).json()["role"] == "coordinator"
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_rbac_enforced_on_backend(client, priya, rao):
    assert client.get("/api/analytics/overview", headers=priya).status_code == 403
    body = {"email": "x@y.demo", "full_name": "Xx", "password": "longenough123", "role": "admin"}
    assert client.post("/api/users", headers=rao, json=body).status_code == 403
    assert client.get("/api/reviews/pending", headers=priya).status_code == 403
    assert client.get("/api/audit-logs", headers=rao).status_code == 403


def test_clinician_row_level_scope(client, iyer, rao):
    codes_iyer = {i["encounter"]["encounter_code"] for i in client.get("/api/patients", headers=iyer).json()["items"]}
    assert "SYN-ENC-A" in codes_iyer and "SYN-ENC-B" not in codes_iyer     # B belongs to Dr. Rao
    pb = pid_by_mrn(client, rao, "SYN-B")
    assert client.get(f"/api/patients/{pb}", headers=iyer).status_code == 404


# ---------- ML + explainability ----------
def test_model_info_has_real_metrics(client, admin):
    m = client.get("/api/predictions/model/info", headers=admin).json()
    assert m["algorithm"] in ("logistic_regression", "random_forest", "xgboost")
    assert set(m["candidates"]) == {"logistic_regression", "random_forest", "xgboost"}
    assert 0.5 < m["selected_test_metrics"]["roc_auc"] < 1


def test_prediction_and_shap(client, admin):
    p = client.get(f"/api/predictions/{pid_by_mrn(client, admin, 'SYN-A')}", headers=admin).json()["latest"]
    assert 0 <= p["probability"] <= 1 and p["risk_category"] in ("low", "medium", "high", "critical")
    assert p["explanations"] and all("shap_value" in e for e in p["explanations"])
    assert "causation" in p["explanation_note"].lower()


def test_three_scenarios_are_distinguishable(client, admin):
    probs = {m: client.get(f"/api/predictions/{pid_by_mrn(client, admin, m)}", headers=admin).json()["latest"]["probability"]
             for m in ("SYN-A", "SYN-B", "SYN-C")}
    assert probs["SYN-A"] > probs["SYN-B"] > probs["SYN-C"]


def test_thresholds_validated(client, admin):
    r = client.put("/api/settings/thresholds", headers=admin, json={"medium": 0.3, "high": 0.2, "critical": 0.5})
    assert r.status_code == 422


# ---------- CSV import ----------
def test_csv_missing_columns_rejected(client, admin):
    r = client.post("/api/patients/import", headers=admin, files={"file": ("x.csv", b"mrn,full_name\n1,a\n", "text/csv")})
    assert r.status_code == 422


def test_csv_preview_then_import(client, admin):
    data = SAMPLE.read_bytes()
    prev = client.post("/api/patients/import", headers=admin, files={"file": ("s.csv", data, "text/csv")}, data={"commit": "false"}).json()
    assert prev["summary"]["valid"] == 12 and prev["summary"]["invalid"] + prev["summary"]["duplicate"] == 2
    assert prev["committed"] is False
    bad = [r for r in prev["rows"] if r["status"] != "valid"]
    assert bad and all(r["errors"] for r in bad)
    done = client.post("/api/patients/import", headers=admin, files={"file": ("s.csv", data, "text/csv")}, data={"commit": "true"}).json()
    assert done["committed"] and done["imported"] == 12
    again = client.post("/api/patients/import", headers=admin, files={"file": ("s.csv", data, "text/csv")}, data={"commit": "true"}).json()
    assert again["imported"] == 0 and again["summary"]["duplicate"] >= 12       # duplicate detection


def test_coordinator_cannot_import(client, priya):
    r = client.post("/api/patients/import", headers=priya, files={"file": ("s.csv", SAMPLE.read_bytes(), "text/csv")})
    assert r.status_code == 403


# ---------- the clinician approval gateway ----------
def test_reject_creates_no_tasks_and_requires_reason(client, rao, admin):
    pb = pid_by_mrn(client, rao, "SYN-B")
    rev = next(x for x in client.get("/api/reviews/pending", headers=rao).json() if x["patient_id"] == pb)
    before = client.get("/api/followups", params={"patient_id": pb}, headers=rao).json()["total"]
    assert client.post(f"/api/reviews/{rev['id']}/reject", headers=rao, json={}).status_code == 422
    ok = client.post(f"/api/reviews/{rev['id']}/reject", headers=rao, json={"reason": "Plan not appropriate for this patient"})
    assert ok.status_code == 200
    assert client.get("/api/followups", params={"patient_id": pb}, headers=rao).json()["total"] == before
    ivs = client.get("/api/interventions", params={"patient_id": pb}, headers=rao).json()
    assert ivs and all(i["status"] != "active" and i["approval_status"] == "rejected" for i in ivs)
    assert client.post(f"/api/reviews/{rev['id']}/approve", headers=rao, json={}).status_code == 409   # already decided
    assert any(a["action"] == "review.rejected" for a in client.get("/api/audit-logs", headers=admin).json())


def test_admin_cannot_approve(client, admin):
    assert client.post("/api/reviews/1/approve", headers=admin, json={}).status_code == 403


def test_full_journey_patient_a(client, admin, iyer, priya):
    pa = pid_by_mrn(client, admin, "SYN-A")
    gaps = client.get(f"/api/patients/{pa}/care-gaps", headers=iyer).json()
    assert gaps["unresolved"] >= 4 and "not a determination" in gaps["disclaimer"]
    appr = next(x for x in gaps["gaps"] if x["category"] == "clinician_approval")
    assert client.put(f"/api/care-gaps/{appr['id']}/resolve", headers=priya, json={}).status_code == 409   # only a clinician decision closes it
    rev = next(x for x in client.get("/api/reviews/pending", headers=iyer).json() if x["patient_id"] == pa)
    assert len(rev["interventions"]) >= 3
    ch = [{"intervention_id": rev["interventions"][0]["id"], "priority": "low"},
          {"intervention_id": rev["interventions"][1]["id"], "remove": True}]
    m = client.post(f"/api/reviews/{rev['id']}/modify", headers=iyer, json={"changes": ch, "notes": "Adjusted"}).json()
    assert m["status"] == "modified" and m["tasks_created"] == len(rev["interventions"]) - 1
    tasks = client.get("/api/followups", params={"patient_id": pa}, headers=priya).json()["items"]
    assert len(tasks) == m["tasks_created"]
    t = tasks[0]
    c1 = client.post(f"/api/followups/{t['id']}/contact", headers=priya, json={"channel": "phone", "outcome": "no_answer"})
    assert c1.json()["status"] == "contact_attempted"
    c2 = client.post(f"/api/followups/{t['id']}/contact", headers=priya, json={"channel": "phone", "outcome": "reached", "notes": "ok"})
    assert c2.json()["status"] == "patient_reached"
    assert client.put(f"/api/followups/{t['id']}", headers=priya, json={"status": "completed"}).json()["status"] == "completed"
    hist = client.get(f"/api/followups/{t['id']}/history", headers=priya).json()
    assert len(hist["contacts"]) == 2 and hist["status_history"][-1]["to"] == "completed"
    g = next(x for x in gaps["gaps"] if x["category"] == "medication_reconciliation")
    assert client.put(f"/api/care-gaps/{g['id']}/resolve", headers=priya, json={"note": "Done by pharmacy"}).status_code == 200
    after = client.get(f"/api/patients/{pa}/care-gaps", headers=iyer).json()
    assert after["unresolved"] < gaps["unresolved"]
    assert not any(x["category"] == "clinician_approval" and x["status"] == "open" for x in after["gaps"])
    # completing interventions did NOT change risk (no automatic reassessment)
    assert len(client.get(f"/api/predictions/{pa}", headers=iyer).json()["history"]) == 1


# ---------- reassessment ----------
def test_reassessment_records_changed_features(client, rao):
    pd_ = pid_by_mrn(client, rao, "SYN-D")
    u = client.put(f"/api/patients/{pd_}", headers=rao, json={"number_emergency": 6, "num_medications": 22}).json()
    assert u["reassessment_suggested"] is True
    assert client.post(f"/api/predictions/{pd_}/reassess", headers=rao).status_code == 201
    h = client.get(f"/api/predictions/{pd_}", headers=rao).json()
    assert len(h["history"]) == 2 and h["comparison"]["delta"] != 0
    assert {c["feature"] for c in h["latest"]["changed_features"]} == {"number_emergency", "num_medications"}


# ---------- overdue / escalation / notifications ----------
def test_overdue_scan_escalates_and_notifies(client, priya):
    r = client.post("/api/followups/scan", headers=priya).json()
    assert r["overdue"] + r["escalated"] >= 1
    notes = client.get("/api/notifications", headers=priya).json()["items"]
    assert any(n["kind"] == "overdue" for n in notes)
    assert client.post("/api/followups/scan", headers=priya).json()["overdue"] == 0      # idempotent
    assert client.put(f"/api/notifications/{notes[0]['id']}/read", headers=priya).json()["is_read"] is True


# ---------- discharge / passport ----------
def test_discharge_languages_and_pdf(client, admin, rao):
    pc = pid_by_mrn(client, admin, "SYN-C")
    g = client.post(f"/api/discharge/{pc}/generate", headers=rao).json()
    assert g["status"] == "draft" and g["generator"].startswith("template") and "Insulin aspart" in g["text"]
    t = client.post(f"/api/discharge/{pc}/translate", headers=rao, json={"language": "Tamil"}).json()
    assert "உங்கள் மருந்துகள்" in t["text"] and "Insulin aspart" in t["text"]
    for lang in ("Hindi", "Telugu"):
        assert client.post(f"/api/discharge/{pc}/translate", headers=rao, json={"language": lang}).status_code == 201
    assert client.post(f"/api/discharge/{pc}/approve", headers=rao).json()["status"] == "clinician_approved"
    for lang in ("English", "Tamil", "Hindi", "Telugu"):
        pdf = client.get(f"/api/discharge/{pc}/pdf", params={"language": lang}, headers=rao)
        assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_unapproved_medication_details_hidden(client, admin, rao):
    pb = pid_by_mrn(client, admin, "SYN-B")
    g = client.post(f"/api/discharge/{pb}/generate", headers=rao).json()
    assert "20 units" not in g["text"] and "To be confirmed" in g["text"]
    assert g["needs_confirmation"] == [] or isinstance(g["needs_confirmation"], list)


# ---------- analytics ----------
def test_analytics_are_database_derived(client, admin):
    o = client.get("/api/analytics/overview", headers=admin).json()
    assert o["current"]["total_patients"] >= 4
    assert "not calculated" in o["notes"][0]
    d = client.get("/api/analytics/departments", headers=admin).json()["items"]
    assert sum(x["current_encounters"] for x in d) == o["current"]["total_encounters"]


def test_capacity_estimate_math(client, admin):
    c = client.get("/api/analytics/capacity", params={"readmissions": 100, "avg_los": 4, "beds": 100, "occupancy_pct": 80,
                                                       "period_days": 100, "reach_pct": 50, "reduction_pct": 10}, headers=admin).json()
    assert c["result"]["historical_readmission_bed_days"] == 400
    assert c["result"]["hypothetical_avoided_bed_days"] == 20.0
    assert c["result"]["equivalent_beds_freed"] == 0.2
    assert "ESTIMATE" in c["disclaimer"]


def test_likely_to_return_window(client, admin, priya):
    r = client.get("/api/likely-to-return", headers=admin)
    assert r.status_code == 200
    d = r.json()
    assert d["window_days"] == 30
    probs = [i["probability"] for i in d["items"]]
    assert probs == sorted(probs, reverse=True)
    assert all(0 <= i["days_since_discharge"] <= 30 and i["days_left"] == 30 - i["days_since_discharge"] for i in d["items"])
    assert any(i["mrn"] == "SYN-D-1004" for i in d["items"])          # seeded: discharged 6 days ago
    assert d["expected_readmissions"] == round(sum(probs), 2)
    assert client.get("/api/likely-to-return", headers=priya).status_code == 200
