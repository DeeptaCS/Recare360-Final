from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import ADMIN, CLINICIAN, current_user, require_roles
from app.models.core import DischargeSummary, DischargeTranslation, User
from app.services import genai
from app.services.common import audit, current_encounter, event, now

router = APIRouter(prefix="/api/discharge", tags=["discharge & care passport"])


def latest(db: Session, enc_id: int) -> DischargeSummary | None:
    return db.query(DischargeSummary).filter_by(encounter_id=enc_id).order_by(DischargeSummary.id.desc()).first()


def view(db: Session, s: DischargeSummary, lang_name: str = "English") -> dict:
    code = genai.LANGS[lang_name]
    if lang_name == "English":
        prose, gen, validation = s.source.get("_prose"), s.generator, None
    else:
        tr = next((t for t in s.translations if t.language == lang_name), None)
        if not tr:
            return {"available": False, "language": lang_name}
        prose, gen, validation = (tr.validation or {}).get("prose"), tr.generator, tr.validation
    src = {k: v for k, v in s.source.items() if not k.startswith("_")}
    sections = genai.render(src, code, s.status, prose)
    return {"available": True, "id": s.id, "language": lang_name, "status": s.status, "generator": gen, "sections": sections,
            "text": genai.to_text(sections, code, s.status), "warnings": s.warnings or [],
            "needs_confirmation": _missing(src), "approved_at": s.approved_at,
            "translations": sorted({"English", *[t.language for t in s.translations]}),
            "validation": {k: v for k, v in (validation or {}).items() if k != "prose"} or None}


def _missing(src: dict) -> list[str]:
    out = []
    if not src["diagnosis"]["primary"]:
        out.append("Primary diagnosis")
    for m in src["medications"]:
        if not m["dose"] or not m["frequency"]:
            out.append(f"Dose/frequency for {m['name']}")
    if not src["followup"]["date"] or not src["followup"]["provider"]:
        out.append("Follow-up appointment date/provider")
    elif not src["followup"]["confirmed"]:
        out.append("Follow-up appointment confirmation")
    if not src["medications"]:
        out.append("Medication list")
    return out


@router.post("/{pid}/generate", status_code=201)
def generate(pid: int, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN, CLINICIAN))):
    enc = current_encounter(db, user, pid)
    src = genai.build_source(enc)
    prose, gen, warns = genai.generate_prose(src)
    src_store = {**src, "_prose": prose}
    s = DischargeSummary(encounter_id=enc.id, source=src_store, plain_text="", generator=gen, status="draft", warnings=warns)
    db.add(s)
    db.flush()
    s.plain_text = genai.to_text(genai.render(src, "en", "draft", prose), "en", "draft")
    event(db, enc.patient_id, enc.id, "discharge_summary", f"Discharge summary draft generated ({gen})", {"summary_id": s.id}, user)
    audit(db, user, "discharge.generate", "discharge_summary", s.id, {"generator": gen})
    db.commit()
    return view(db, s)


@router.get("/{pid}")
def get_summary(pid: int, language: str = "English", db: Session = Depends(get_db), user: User = Depends(current_user)):
    if language not in genai.LANGS:
        raise HTTPException(422, f"language must be one of {list(genai.LANGS)}")
    enc = current_encounter(db, user, pid)
    s = latest(db, enc.id)
    if not s:
        raise HTTPException(404, "No discharge summary generated yet")
    return {**view(db, s, language), "llm": genai.llm_status()}


class TranslateIn(BaseModel):
    language: str


@router.post("/{pid}/translate", status_code=201)
def translate(pid: int, body: TranslateIn, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN, CLINICIAN))):
    if body.language not in genai.LANGS or body.language == "English":
        raise HTTPException(422, "language must be Tamil, Hindi or Telugu")
    enc = current_encounter(db, user, pid)
    s = latest(db, enc.id)
    if not s:
        raise HTTPException(404, "Generate the discharge summary first")
    src = {k: v for k, v in s.source.items() if not k.startswith("_")}
    eng_prose = s.source.get("_prose")
    prose, gen, warns = (None, "template-phrasebook (fixed phrases, not LLM)", [])
    if eng_prose:
        p2, g2, w2 = genai.generate_prose(src, body.language, eng_prose)
        if p2:
            prose, gen = p2, g2
        else:
            warns += w2
    validation = {"prose": prose, "warnings": warns,
                  "checks": ["Facts (names, doses, dates) rendered from approved source, not translated by a model",
                             "Please have a qualified translator or clinician verify before patient hand-out"]}
    tr = db.query(DischargeTranslation).filter_by(summary_id=s.id, language=body.language).first()
    if tr:
        tr.generator, tr.validation, tr.text = gen, validation, ""
    else:
        tr = DischargeTranslation(summary_id=s.id, language=body.language, text="", generator=gen, validation=validation)
        db.add(tr)
    db.flush()
    db.refresh(s)
    tr.text = genai.to_text(genai.render(src, genai.LANGS[body.language], s.status, prose), genai.LANGS[body.language], s.status)
    event(db, enc.patient_id, enc.id, "discharge_translation", f"Discharge instructions prepared in {body.language}", {"generator": gen}, user)
    audit(db, user, "discharge.translate", "discharge_summary", s.id, {"language": body.language, "generator": gen})
    db.commit()
    return view(db, s, body.language)


@router.post("/{pid}/approve")
def approve(pid: int, db: Session = Depends(get_db), user: User = Depends(require_roles(CLINICIAN))):
    """Clinician confirms the medication list / diagnosis / follow-up shown in the draft are correct."""
    enc = current_encounter(db, user, pid)
    s = latest(db, enc.id)
    if not s:
        raise HTTPException(404, "No summary to approve")
    missing = _missing({k: v for k, v in s.source.items() if not k.startswith("_")})
    if any("Primary diagnosis" in m or "Medication list" in m for m in missing):
        raise HTTPException(409, f"Cannot approve while information is missing: {', '.join(missing)}")
    for m in enc.medications:
        m.clinician_approved = True
    s.source = {**genai.build_source(enc), "_prose": s.source.get("_prose")}
    s.status, s.approved_by, s.approved_at = "clinician_approved", user.id, now()
    event(db, enc.patient_id, enc.id, "discharge_approved", "Clinician approved discharge instructions", {"summary_id": s.id}, user)
    audit(db, user, "discharge.approve", "discharge_summary", s.id)
    db.commit()
    return view(db, s)


@router.get("/{pid}/pdf")
def pdf(pid: int, language: str = "English", db: Session = Depends(get_db), user: User = Depends(current_user)):
    if language not in genai.LANGS:
        raise HTTPException(422, "Unsupported language")
    enc = current_encounter(db, user, pid)
    s = latest(db, enc.id)
    if not s:
        raise HTTPException(404, "No discharge summary generated yet")
    v = view(db, s, language)
    if not v["available"]:
        raise HTTPException(404, f"No {language} version yet; translate first")
    data = genai.make_pdf(v["sections"], genai.LANGS[language], s.status, v["generator"], enc.patient.mrn)
    audit(db, user, "discharge.pdf", "discharge_summary", s.id, {"language": language})
    db.commit()
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="care-passport-{enc.patient.mrn}-{genai.LANGS[language]}.pdf"'})
