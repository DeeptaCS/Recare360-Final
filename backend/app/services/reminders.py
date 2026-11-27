"""Patient reminder messages over SMS (Twilio) and email (SMTP).

Honesty rules: a message is only reported `sent` when the provider accepted it. If a channel has no credentials the message is
still recorded in the outbox with status `not_configured` so staff can see what WOULD have been sent; nothing is faked.
Message facts (date, provider) come from the encounter record; the wording is a fixed, translator-reviewable template.
"""
import smtplib
from datetime import date, timedelta
from email.message import EmailMessage

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.core import Encounter, MessageDelivery, Patient
from app.services.common import audit, event

TEMPLATES = {
    "appointment": {
        "English": "Reminder from {hospital}: your follow-up appointment is on {date} with {provider}. Please bring your medicines and discharge papers. If you feel very unwell, seek emergency care.",
        "Hindi": "{hospital} की ओर से अनुस्मारक: आपका फॉलो-अप अपॉइंटमेंट {date} को {provider} के साथ है। कृपया अपनी दवाएं और डिस्चार्ज के कागज़ात साथ लाएं। यदि आप बहुत अस्वस्थ महसूस करें तो तुरंत आपातकालीन सेवा लें।",
        "Tamil": "{hospital} நினைவூட்டல்: உங்கள் தொடர் சிகிச்சை சந்திப்பு {date} அன்று {provider} உடன் உள்ளது. உங்கள் மருந்துகளையும் டிஸ்சார்ஜ் ஆவணங்களையும் கொண்டு வாருங்கள். மிகவும் உடல்நிலை சரியில்லை என்றால் உடனடியாக அவசர சிகிச்சை பெறுங்கள்.",
        "Telugu": "{hospital} నుండి రిమైండర్: మీ ఫాలో-అప్ అపాయింట్‌మెంట్ {date} న {provider} వద్ద ఉంది. దయచేసి మీ మందులు మరియు డిశ్చార్జ్ పత్రాలను తీసుకురండి. మీకు చాలా అనారోగ్యంగా అనిపిస్తే వెంటనే అత్యవసర సేవలు పొందండి.",
    },
    "check_in": {
        "English": "{hospital}: our care team will call you to check how you are doing after discharge. Please keep your phone nearby.",
        "Hindi": "{hospital}: हमारी देखभाल टीम डिस्चार्ज के बाद आपका हाल जानने के लिए आपको फोन करेगी। कृपया अपना फोन पास रखें।",
        "Tamil": "{hospital}: டிஸ்சார்ஜுக்குப் பிறகு உங்கள் நலம் அறிய எங்கள் பராமரிப்புக் குழு உங்களை அழைக்கும். தயவுசெய்து உங்கள் தொலைபேசியை அருகில் வைத்திருங்கள்.",
        "Telugu": "{hospital}: డిశ్చార్జ్ తర్వాత మీ ఆరోగ్యం గురించి తెలుసుకోవడానికి మా సంరక్షణ బృందం మీకు కాల్ చేస్తుంది. దయచేసి మీ ఫోన్‌ను దగ్గర ఉంచుకోండి.",
    },
}
SUBJECT = {"English": "Your care reminder", "Hindi": "आपकी देखभाल का अनुस्मारक", "Tamil": "உங்கள் பராமரிப்பு நினைவூட்டல்",
           "Telugu": "మీ సంరక్షణ రిమైండర్"}
UNCONFIRMED = {"English": "your care team", "Hindi": "आपकी देखभाल टीम", "Tamil": "உங்கள் பராமரிப்புக் குழு", "Telugu": "మీ సంరక్షణ బృందం"}
KINDS = tuple(TEMPLATES)


def channel_status() -> dict:
    """Booleans only - credentials are never returned."""
    return {
        "in_app": True,
        "sms": bool(settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN and settings.TWILIO_FROM_NUMBER),
        "email": bool(settings.SMTP_HOST and settings.SMTP_FROM),
    }


def mask(channel: str, value: str) -> str:
    if channel == "sms":
        return value[:3] + "•" * max(len(value) - 6, 2) + value[-3:] if len(value) > 6 else "•••"
    name, _, dom = value.partition("@")
    return name[:1] + "•••@" + dom


def build_body(kind: str, enc: Encounter) -> tuple[str, str]:
    lang = enc.patient.preferred_language if enc.patient.preferred_language in SUBJECT else "English"
    tpl = TEMPLATES[kind][lang]
    return lang, tpl.format(hospital=settings.HOSPITAL_NAME, date=enc.followup_date.isoformat() if enc.followup_date else "—",
                            provider=enc.followup_provider or UNCONFIRMED[lang])


def _send_sms(to: str, body: str) -> None:
    if not to.startswith("+"):
        raise ValueError("phone number must be in international format, e.g. +919876543210")
    r = httpx.post(f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}/Messages.json",
                   auth=(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN),
                   data={"To": to, "From": settings.TWILIO_FROM_NUMBER, "Body": body}, timeout=15)
    if r.status_code >= 300:
        try:
            msg = r.json().get("message", "")
        except ValueError:
            msg = ""
        raise RuntimeError(f"Twilio HTTP {r.status_code}: {msg[:200]}")


def _send_email(to: str, subject: str, body: str) -> None:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = settings.SMTP_FROM, to, subject
    m.set_content(body)
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as s:
        if settings.SMTP_STARTTLS:
            s.starttls()
        if settings.SMTP_USER:
            s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        s.send_message(m)


def send_for_encounter(db: Session, enc: Encounter, kind: str, user=None, trigger: str = "manual", ref: str = "") -> list[MessageDelivery]:
    """Prepare and deliver one reminder per channel the patient has a recipient for. Returns the outbox rows created."""
    pt: Patient = enc.patient
    status_map = channel_status()
    lang, body = build_body(kind, enc)
    out = []
    for channel, recipient in (("sms", pt.contact_phone), ("email", pt.contact_email)):
        if not recipient:
            continue
        key = f"{kind}:{enc.id}:{ref}:{channel}" if trigger == "auto" else None
        if key and db.query(MessageDelivery).filter_by(dedupe_key=key).first():
            continue
        status, provider, error = "not_configured", "none", None
        if status_map[channel]:
            provider = "twilio" if channel == "sms" else "smtp"
            try:
                _send_sms(recipient, body) if channel == "sms" else _send_email(recipient, SUBJECT[lang], body)
                status = "sent"
            except Exception as e:  # noqa: BLE001 - provider failures must be recorded, never raised into the scan
                status, error = "failed", str(e)[:300]
        d = MessageDelivery(patient_id=pt.id, encounter_id=enc.id, kind=kind, channel=channel, recipient=mask(channel, recipient),
                            language=lang, body=body, status=status, provider=provider, error=error, trigger=trigger,
                            sent_by=getattr(user, "id", None), dedupe_key=key)
        db.add(d)
        db.flush()
        event(db, pt.id, enc.id, "reminder_message", f"{channel.upper()} {kind.replace('_', ' ')} reminder: {status}",
              {"delivery_id": d.id, "status": status}, user)
        audit(db, user, "reminder.send", "message_delivery", d.id, {"channel": channel, "kind": kind, "status": status, "trigger": trigger})
        out.append(d)
    return out


def run_auto(db: Session, today: date | None = None) -> dict:
    """Idempotent: appointment reminders for confirmed follow-ups in the next 2 days, and a check-in notice the day after discharge."""
    today = today or date.today()
    n = {"appointment": 0, "check_in": 0}
    q = db.query(Encounter).filter(Encounter.is_historical.is_(False))
    for e in q.filter(Encounter.followup_confirmed.is_(True), Encounter.followup_date >= today,
                      Encounter.followup_date <= today + timedelta(days=2)).all():
        n["appointment"] += len(send_for_encounter(db, e, "appointment", None, "auto", str(e.followup_date)))
    for e in q.filter(Encounter.discharge_status == "discharged", Encounter.actual_discharge_date >= today - timedelta(days=1),
                      Encounter.actual_discharge_date <= today).all():
        n["check_in"] += len(send_for_encounter(db, e, "check_in", None, "auto", str(e.actual_discharge_date)))
    return n


def delivery_dict(d: MessageDelivery) -> dict:
    return {"id": d.id, "patient_id": d.patient_id, "kind": d.kind, "channel": d.channel, "recipient": d.recipient, "language": d.language,
            "body": d.body, "status": d.status, "provider": d.provider, "error": d.error, "trigger": d.trigger, "created_at": d.created_at}
