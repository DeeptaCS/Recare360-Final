"""End-to-end flow on a fresh patient: admit -> score -> discharge -> likely-to-return -> what-if -> reminders -> outcome -> analytics."""
from datetime import date, timedelta

import pytest

TODAY = date.today()


@pytest.fixture(scope="module")
def pid(client, admin):
    dept = client.get("/api/departments", headers=admin).json()[0]["id"]
    body = {"mrn": "FLOW-1", "full_name": "Flow Test (synthetic)", "age": 67, "gender": "Female", "preferred_language": "Tamil",
            "encounter_code": "FLOW-ENC-1", "department_id": dept, "admission_date": str(TODAY - timedelta(days=6)), "length_of_stay": 6,
            "primary_diagnosis_code": "428", "admission_type": "Emergency", "admission_source": "Emergency room", "discharge_group": "Home",
            "number_inpatient": 2, "number_outpatient": 1, "number_emergency": 2, "num_lab_procedures": 40, "num_procedures": 1,
            "num_medications": 16, "number_diagnoses": 7, "max_glu_serum": "None", "a1c_result": ">7", "insulin": "Steady",
            "med_change": "Ch", "diabetes_med": "Yes"}
    r = client.post("/api/patients", headers=admin, json=body)
    assert r.status_code == 201, r.text
    p = r.json()["patient"]["id"]
    assert client.post(f"/api/predictions/{p}", headers=admin).status_code == 201
    return p


def test_discharge_validation_and_window(client, admin, priya, pid):
    assert client.post(f"/api/patients/{pid}/discharge", headers=priya, json={}).status_code == 403
    assert client.post(f"/api/patients/{pid}/discharge", headers=admin, json={"discharge_date": str(TODAY + timedelta(days=1))}).status_code == 422
    assert client.post(f"/api/patients/{pid}/discharge", headers=admin, json={"discharge_date": str(TODAY - timedelta(days=30))}).status_code == 422
    r = client.post(f"/api/patients/{pid}/discharge", headers=admin, json={"discharge_date": str(TODAY - timedelta(days=2))})
    assert r.status_code == 200, r.text
    assert r.json()["window_end"] == str(TODAY - timedelta(days=2) + timedelta(days=30))
    assert client.post(f"/api/patients/{pid}/discharge", headers=admin, json={}).status_code == 409
    item = next(i for i in client.get("/api/likely-to-return", headers=admin).json()["items"] if i["patient_id"] == pid)
    assert item["days_since_discharge"] == 2 and item["days_left"] == 28


def test_what_if_is_a_sensitivity_check_and_saves_nothing(client, admin, priya, pid):
    before = len(client.get(f"/api/predictions/{pid}", headers=admin).json()["history"])
    opts = client.get(f"/api/predictions/{pid}/what-if/options", headers=admin).json()
    assert any(f["feature"] == "discharge_group" and "Home with services" in f["options"] for f in opts["fields"])
    r = client.post(f"/api/predictions/{pid}/what-if", headers=admin, json={"overrides": {"num_medications": 40, "discharge_group": "Home with services"}})
    assert r.status_code == 200, r.text
    d = r.json()
    assert abs(d["delta"] - (d["scenario"]["probability"] - d["baseline"]["probability"])) < 1e-9 and d["delta"] != 0
    assert "not a prediction of what an intervention" in d["note"]
    assert client.post(f"/api/predictions/{pid}/what-if", headers=admin, json={"overrides": {"age_years": 30}}).status_code == 422
    assert client.post(f"/api/predictions/{pid}/what-if", headers=admin, json={"overrides": {"insulin": "Banana"}}).status_code == 422
    assert client.post(f"/api/predictions/{pid}/what-if", headers=admin, json={"overrides": {"num_medications": -1}}).status_code == 422
    assert client.post(f"/api/predictions/{pid}/what-if", headers=priya, json={"overrides": {"num_medications": 3}}).status_code == 403
    assert len(client.get(f"/api/predictions/{pid}", headers=admin).json()["history"]) == before


def test_reminders_are_honest_and_idempotent(client, admin, pid):
    st = client.get("/api/reminders/status", headers=admin).json()["channels"]
    assert client.post("/api/reminders/send", headers=admin, json={"patient_id": pid, "kind": "appointment"}).status_code == 409   # no follow-up yet
    up = {"followup_date": str(TODAY + timedelta(days=1)), "followup_provider": "Dr. Test", "followup_confirmed": True}
    assert client.put(f"/api/patients/{pid}", headers=admin, json=up).status_code == 200
    assert client.post("/api/reminders/send", headers=admin, json={"patient_id": pid, "kind": "appointment"}).status_code == 409   # no phone/email
    assert client.put(f"/api/patients/{pid}", headers=admin, json={"contact_phone": "+910000000000", "contact_email": "x@example.org"}).status_code == 200
    assert client.put(f"/api/patients/{pid}", headers=admin, json={"contact_email": "not-an-email"}).status_code == 422
    r = client.post("/api/reminders/send", headers=admin, json={"patient_id": pid, "kind": "appointment"})
    assert r.status_code == 201, r.text
    items = r.json()["items"]
    assert {i["channel"] for i in items} == {"sms", "email"}
    for i in items:
        assert "நினைவூட்டல்" in i["body"] and "Dr. Test" in i["body"]                # Tamil template, facts from the record
        assert "0000000" not in i["recipient"]                                       # masked
        if not st[i["channel"]]:
            assert i["status"] == "not_configured" and i["provider"] == "none"       # never reported as sent without a provider
    n1 = client.post("/api/followups/scan", headers=admin).json()
    assert n1["patient_messages"]["appointment"] >= 2
    n2 = client.post("/api/followups/scan", headers=admin).json()
    assert n2["patient_messages"]["appointment"] == 0                                # idempotent
    out = client.get("/api/reminders/outbox", params={"patient_id": pid}, headers=admin).json()
    assert len([o for o in out if o["trigger"] == "auto" and o["kind"] == "appointment"]) == 2


def test_outcome_rules(client, admin, pid):
    assert client.post(f"/api/patients/{pid}/outcome", headers=admin, json={"readmitted": False}).status_code == 409          # window still open
    late = str(TODAY + timedelta(days=60))
    assert client.post(f"/api/patients/{pid}/outcome", headers=admin, json={"readmitted": True, "readmission_date": late}).status_code == 422
    ok = client.post(f"/api/patients/{pid}/outcome", headers=admin, json={"readmitted": True, "readmission_date": str(TODAY)})
    assert ok.status_code == 200 and ok.json()["encounter"]["observed_readmit_30d"] is True


def test_trends_and_model_quality(client, admin, rao):
    t = client.get("/api/analytics/trends", params={"period": "week"}, headers=admin).json()
    assert t["total_discharged"] >= 1 and all(s["scored"] <= s["discharged"] for s in t["series"])
    assert any(s["recorded_readmissions"] >= 1 for s in t["series"])                  # the outcome recorded above
    assert client.get("/api/analytics/trends", params={"period": "year"}, headers=admin).status_code == 422
    q = client.get("/api/analytics/model-quality", headers=rao).json()
    assert "available" in q
    if q["available"]:
        assert len(q["reliability"]) == 8 and {"gender", "age band", "race"} <= set(q["subgroups"])


def test_summary_and_priority_reason(client, admin, rao, priya, pid):
    s = client.get(f"/api/patients/{pid}/summary", headers=admin)
    assert s.status_code == 200, s.text
    d = s.json()
    assert d["patient"]["mrn"] == "FLOW-1" and d["risk"]["category"] and len(d["risk"]["drivers"]) >= 3
    assert d["window"]["days_left"] == 28 and d["review"] is not None and "not a diagnosis" in d["disclaimer"]
    assert client.get(f"/api/patients/{pid}/summary", headers=priya).status_code in (200, 404)   # scope-enforced, never a leak
    items = client.get("/api/worklist", params={"size": 5}, headers=rao).json()["items"]
    assert items and all(i["reason"] and "risk" in i["reason"] for i in items)
