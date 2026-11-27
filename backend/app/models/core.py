from datetime import date, datetime

from sqlalchemy import (JSON, Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Index, Integer, String,
                        Text, UniqueConstraint, func)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

J = JSON().with_variant(JSONB, "postgresql")


class TS:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(30), unique=True)
    label: Mapped[str] = mapped_column(String(60))


class Department(Base):
    __tablename__ = "departments"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)


class User(Base, TS):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(200))
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    role: Mapped[Role] = relationship(lazy="joined")
    department: Mapped[Department | None] = relationship(lazy="joined")


class RevokedToken(Base, TS):
    __tablename__ = "revoked_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(String(600), unique=True)


class Patient(Base, TS):
    __tablename__ = "patients"
    id: Mapped[int] = mapped_column(primary_key=True)
    mrn: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    gender: Mapped[str | None] = mapped_column(String(12))
    age: Mapped[int | None] = mapped_column(Integer)
    race: Mapped[str | None] = mapped_column(String(40))
    preferred_language: Mapped[str] = mapped_column(String(20), default="English")
    contact_phone: Mapped[str | None] = mapped_column(String(30))
    contact_email: Mapped[str | None] = mapped_column(String(160))
    caregiver_available: Mapped[bool | None] = mapped_column(Boolean)
    caregiver_name: Mapped[str | None] = mapped_column(String(120))
    data_source: Mapped[str] = mapped_column(String(30), default="csv_import")  # uci_historical|synthetic_demo|csv_import|manual
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (CheckConstraint("age IS NULL OR (age >= 0 AND age <= 120)", name="ck_patient_age"),)
    encounters: Mapped[list["Encounter"]] = relationship(back_populates="patient", order_by="Encounter.admission_date.desc()")
    barriers: Mapped[list["PatientBarrier"]] = relationship(back_populates="patient")


class Encounter(Base, TS):
    __tablename__ = "encounters"
    id: Mapped[int] = mapped_column(primary_key=True)
    encounter_code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), index=True)
    assigned_clinician_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    assigned_coordinator_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    admission_date: Mapped[date | None] = mapped_column(Date)
    expected_discharge_date: Mapped[date | None] = mapped_column(Date, index=True)
    actual_discharge_date: Mapped[date | None] = mapped_column(Date, index=True)
    length_of_stay: Mapped[int | None] = mapped_column(Integer)
    discharge_status: Mapped[str] = mapped_column(String(20), default="admitted")  # admitted|discharged
    is_historical: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    observed_readmit_30d: Mapped[bool | None] = mapped_column(Boolean)  # observed outcome, only where known
    # model inputs
    admission_type: Mapped[str | None] = mapped_column(String(20))
    admission_source: Mapped[str | None] = mapped_column(String(30))
    discharge_group: Mapped[str | None] = mapped_column(String(30))
    number_inpatient: Mapped[int | None] = mapped_column(Integer)   # prior inpatient admissions
    number_outpatient: Mapped[int | None] = mapped_column(Integer)
    number_emergency: Mapped[int | None] = mapped_column(Integer)
    num_lab_procedures: Mapped[int | None] = mapped_column(Integer)
    num_procedures: Mapped[int | None] = mapped_column(Integer)
    num_medications: Mapped[int | None] = mapped_column(Integer)
    number_diagnoses: Mapped[int | None] = mapped_column(Integer)
    max_glu_serum: Mapped[str | None] = mapped_column(String(10))
    a1c_result: Mapped[str | None] = mapped_column(String(10))
    insulin: Mapped[str | None] = mapped_column(String(10))
    med_change: Mapped[str | None] = mapped_column(String(10))
    diabetes_med: Mapped[str | None] = mapped_column(String(10))
    primary_diagnosis_code: Mapped[str | None] = mapped_column(String(20))
    primary_diagnosis_text: Mapped[str | None] = mapped_column(String(200))
    # follow-up appointment
    followup_date: Mapped[date | None] = mapped_column(Date)
    followup_provider: Mapped[str | None] = mapped_column(String(120))
    followup_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    # discharge documentation flags
    med_reconciliation_done: Mapped[bool] = mapped_column(Boolean, default=False)
    education_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    discharge_docs_complete: Mapped[bool] = mapped_column(Boolean, default=False)
    caregiver_coordinated: Mapped[bool] = mapped_column(Boolean, default=False)
    clinical_notes: Mapped[str | None] = mapped_column(Text)
    patient: Mapped[Patient] = relationship(back_populates="encounters", lazy="joined")
    department: Mapped[Department | None] = relationship(lazy="joined")
    diagnoses: Mapped[list["Diagnosis"]] = relationship(back_populates="encounter", cascade="all, delete-orphan")
    medications: Mapped[list["Medication"]] = relationship(back_populates="encounter", cascade="all, delete-orphan")
    __table_args__ = (CheckConstraint("length_of_stay IS NULL OR length_of_stay >= 0", name="ck_los"),
                      Index("ix_enc_hist_dept", "is_historical", "department_id"))


class Diagnosis(Base):
    __tablename__ = "diagnoses"
    id: Mapped[int] = mapped_column(primary_key=True)
    encounter_id: Mapped[int] = mapped_column(ForeignKey("encounters.id", ondelete="CASCADE"), index=True)
    code: Mapped[str | None] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(String(200))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    encounter: Mapped[Encounter] = relationship(back_populates="diagnoses")


class Medication(Base):
    __tablename__ = "medications"
    id: Mapped[int] = mapped_column(primary_key=True)
    encounter_id: Mapped[int] = mapped_column(ForeignKey("encounters.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    dose: Mapped[str | None] = mapped_column(String(60))
    frequency: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(15), default="continued")  # new|changed|continued|stopped
    clinician_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    encounter: Mapped[Encounter] = relationship(back_populates="medications")


class PatientBarrier(Base, TS):
    __tablename__ = "patient_barriers"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), index=True)
    barrier_type: Mapped[str] = mapped_column(String(40))  # medication_confusion|transport|caregiver|financial|language|...
    description: Mapped[str | None] = mapped_column(String(300))
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    patient: Mapped[Patient] = relationship(back_populates="barriers")


class ModelVersion(Base, TS):
    __tablename__ = "model_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(String(80), unique=True)
    algorithm: Mapped[str] = mapped_column(String(40))
    metrics: Mapped[dict] = mapped_column(J)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class RiskPrediction(Base, TS):
    __tablename__ = "risk_predictions"
    id: Mapped[int] = mapped_column(primary_key=True)
    encounter_id: Mapped[int] = mapped_column(ForeignKey("encounters.id", ondelete="CASCADE"), index=True)
    model_version_id: Mapped[int] = mapped_column(ForeignKey("model_versions.id"))
    probability: Mapped[float] = mapped_column(Float)
    risk_category: Mapped[str] = mapped_column(String(10), index=True)
    thresholds: Mapped[dict] = mapped_column(J)
    completeness: Mapped[float] = mapped_column(Float)
    input_snapshot: Mapped[dict] = mapped_column(J)
    trigger: Mapped[str] = mapped_column(String(30), default="initial")
    previous_prediction_id: Mapped[int | None] = mapped_column(ForeignKey("risk_predictions.id"))
    changed_features: Mapped[list | None] = mapped_column(J)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    model_version: Mapped[ModelVersion] = relationship(lazy="joined")
    explanations: Mapped[list["PredictionExplanation"]] = relationship(cascade="all, delete-orphan", order_by="PredictionExplanation.rank")
    __table_args__ = (CheckConstraint("probability >= 0 AND probability <= 1", name="ck_prob"),)


class PredictionExplanation(Base):
    __tablename__ = "prediction_explanations"
    id: Mapped[int] = mapped_column(primary_key=True)
    prediction_id: Mapped[int] = mapped_column(ForeignKey("risk_predictions.id", ondelete="CASCADE"), index=True)
    feature: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(80))
    feature_value: Mapped[str | None] = mapped_column(String(60))
    shap_value: Mapped[float] = mapped_column(Float)
    rank: Mapped[int] = mapped_column(Integer)


class InterventionRule(Base):
    __tablename__ = "intervention_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    intervention_type: Mapped[str] = mapped_column(String(40))
    driver: Mapped[str] = mapped_column(String(60))          # risk driver this rule responds to
    trigger: Mapped[dict] = mapped_column(J)                  # {"source":"shap|encounter|barrier", ...}
    suggested_owner_role: Mapped[str] = mapped_column(String(30), default="coordinator")
    due_in_days: Mapped[int] = mapped_column(Integer, default=3)
    priority: Mapped[str] = mapped_column(String(10), default="medium")
    protocol_ref: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Intervention(Base, TS):
    __tablename__ = "interventions"
    id: Mapped[int] = mapped_column(primary_key=True)
    encounter_id: Mapped[int] = mapped_column(ForeignKey("encounters.id", ondelete="CASCADE"), index=True)
    prediction_id: Mapped[int | None] = mapped_column(ForeignKey("risk_predictions.id"))
    review_id: Mapped[int | None] = mapped_column(ForeignKey("clinician_reviews.id"), index=True)
    rule_id: Mapped[int | None] = mapped_column(ForeignKey("intervention_rules.id"))
    intervention_type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(160))
    reason: Mapped[str] = mapped_column(Text)
    risk_driver: Mapped[str] = mapped_column(String(80))
    suggested_owner: Mapped[str] = mapped_column(String(40))
    due_date: Mapped[date | None] = mapped_column(Date)
    priority: Mapped[str] = mapped_column(String(10))
    protocol_ref: Mapped[str | None] = mapped_column(String(200))
    approval_status: Mapped[str] = mapped_column(String(12), default="pending", index=True)  # pending|approved|modified|rejected
    status: Mapped[str] = mapped_column(String(12), default="proposed")  # proposed|active|cancelled
    source: Mapped[str] = mapped_column(String(10), default="rule")  # rule|manual
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    encounter: Mapped[Encounter] = relationship(lazy="joined")


class ClinicianReview(Base, TS):
    __tablename__ = "clinician_reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    encounter_id: Mapped[int] = mapped_column(ForeignKey("encounters.id", ondelete="CASCADE"), index=True)
    prediction_id: Mapped[int | None] = mapped_column(ForeignKey("risk_predictions.id"))
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)  # pending|approved|modified|rejected|reassessment_requested
    clinician_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    original_recommendation: Mapped[list | None] = mapped_column(J)
    modified_recommendation: Mapped[list | None] = mapped_column(J)
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    encounter: Mapped[Encounter] = relationship(lazy="joined")
    clinician: Mapped[User | None] = relationship(lazy="joined")


class DischargeGap(Base, TS):
    __tablename__ = "discharge_gaps"
    id: Mapped[int] = mapped_column(primary_key=True)
    encounter_id: Mapped[int] = mapped_column(ForeignKey("encounters.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(String(300))
    severity: Mapped[str] = mapped_column(String(10))
    responsible_department: Mapped[str] = mapped_column(String(60))
    suggested_action: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(12), default="open", index=True)  # open|resolved
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_note: Mapped[str | None] = mapped_column(String(300))
    __table_args__ = (UniqueConstraint("encounter_id", "category", "description", name="uq_gap"),)


class FollowupTask(Base, TS):
    __tablename__ = "followup_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    encounter_id: Mapped[int] = mapped_column(ForeignKey("encounters.id", ondelete="CASCADE"), index=True)
    intervention_id: Mapped[int | None] = mapped_column(ForeignKey("interventions.id"))
    title: Mapped[str] = mapped_column(String(160))
    task_type: Mapped[str] = mapped_column(String(40))
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    due_date: Mapped[date | None] = mapped_column(Date, index=True)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    priority: Mapped[str] = mapped_column(String(10), default="medium")
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    encounter: Mapped[Encounter] = relationship(lazy="joined")
    assignee: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[assigned_to])


class TaskStatusHistory(Base, TS):
    __tablename__ = "task_status_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("followup_tasks.id", ondelete="CASCADE"), index=True)
    old_status: Mapped[str | None] = mapped_column(String(20))
    new_status: Mapped[str] = mapped_column(String(20))
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str | None] = mapped_column(String(300))


class ContactLog(Base, TS):
    __tablename__ = "contact_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("followup_tasks.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    channel: Mapped[str] = mapped_column(String(20))  # phone|visit|telehealth|message
    outcome: Mapped[str] = mapped_column(String(20))  # reached|no_answer|voicemail|refused|wrong_number
    notes: Mapped[str | None] = mapped_column(Text)


class Notification(Base, TS):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))  # reminder|overdue|approval|escalation|info
    title: Mapped[str] = mapped_column(String(160))
    message: Mapped[str] = mapped_column(String(400))
    link: Mapped[str | None] = mapped_column(String(160))
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    dedupe_key: Mapped[str | None] = mapped_column(String(120))
    __table_args__ = (UniqueConstraint("user_id", "dedupe_key", name="uq_notif_dedupe"),)


class DischargeSummary(Base, TS):
    __tablename__ = "discharge_summaries"
    id: Mapped[int] = mapped_column(primary_key=True)
    encounter_id: Mapped[int] = mapped_column(ForeignKey("encounters.id", ondelete="CASCADE"), index=True)
    source: Mapped[dict] = mapped_column(J)           # structured, clinician-approved source data
    plain_text: Mapped[str] = mapped_column(Text)
    generator: Mapped[str] = mapped_column(String(60))  # "llm:<model>" | "template"
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|clinician_approved
    warnings: Mapped[list | None] = mapped_column(J)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    translations: Mapped[list["DischargeTranslation"]] = relationship(cascade="all, delete-orphan")


class DischargeTranslation(Base, TS):
    __tablename__ = "discharge_translations"
    id: Mapped[int] = mapped_column(primary_key=True)
    summary_id: Mapped[int] = mapped_column(ForeignKey("discharge_summaries.id", ondelete="CASCADE"), index=True)
    language: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    generator: Mapped[str] = mapped_column(String(60))
    validation: Mapped[dict | None] = mapped_column(J)
    __table_args__ = (UniqueConstraint("summary_id", "language", name="uq_trans"),)


class PatientEvent(Base, TS):
    __tablename__ = "patient_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), index=True)
    encounter_id: Mapped[int | None] = mapped_column(ForeignKey("encounters.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(40))
    summary: Mapped[str] = mapped_column(String(300))
    payload: Mapped[dict | None] = mapped_column(J)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class AuditLog(Base, TS):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(40))
    detail: Mapped[dict | None] = mapped_column(J)


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(J)


class MessageDelivery(Base, TS):
    """Outbox of patient reminders. `status` says what really happened: sent | failed | not_configured (message prepared, nothing delivered)."""
    __tablename__ = "message_deliveries"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), index=True)
    encounter_id: Mapped[int | None] = mapped_column(ForeignKey("encounters.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))        # appointment | check_in
    channel: Mapped[str] = mapped_column(String(10))     # sms | email
    recipient: Mapped[str] = mapped_column(String(80))   # masked
    language: Mapped[str] = mapped_column(String(20))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), index=True)
    provider: Mapped[str] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(Text)
    trigger: Mapped[str] = mapped_column(String(10))     # auto | manual
    sent_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    dedupe_key: Mapped[str | None] = mapped_column(String(120))
    __table_args__ = (UniqueConstraint("dedupe_key", name="uq_delivery_dedupe"),)
