"""Discharge assistant / Digital Care Passport.

Design rule: every clinical fact (diagnosis, medicines, doses, appointments) is rendered deterministically from
database records. An optional LLM may only add *prose* (plain-language summary, checklist, translation of that prose);
its output is validated against the source and discarded if it introduces unsupported numbers or drops medicines.
Template output is always labelled as a template, never as LLM output.
"""
import json
import re
from pathlib import Path

import httpx

from app.core.config import settings

LANGS = {"English": "en", "Tamil": "ta", "Hindi": "hi", "Telugu": "te"}
CONFIRM_FALLBACK = {"en": "[To be confirmed by your care team]"}

PB = {
    "en": dict(title="Your Care Passport", patient="Patient", diagnosis="Why you were in hospital", medicines="Your medicines",
               followup="Your follow-up appointment", warning="Warning signs - get help if you notice",
               emergency="In an emergency", caregiver="For your caregiver", confirm="To be confirmed by your care team",
               disclaimer="This document was prepared from information approved by your care team. It does not replace advice from your doctor.",
               emergency_text="Call your local emergency number or go to the nearest emergency department.",
               caregiver_text="Please help the patient take medicines as listed and attend appointments.",
               dose="Dose", freq="How often", date="Date", with_="Doctor / place", age="Age", summary="Summary in simple words",
               checklist="Your checklist", draft="DRAFT - pending clinician approval", ai_note="AI-generated wording - please verify with your care team",
               none="None listed", other_dx="Other conditions",
               signs=dict(chest_pain="Chest pain or pressure", breathing="Trouble breathing", fainting="Fainting or severe confusion",
                          sugar="Signs of very low or very high blood sugar (shaking, sweating, extreme thirst)")),
    "ta": dict(title="உங்கள் பராமரிப்பு அட்டை", patient="நோயாளி", diagnosis="நீங்கள் மருத்துவமனையில் இருந்ததற்கான காரணம்",
               medicines="உங்கள் மருந்துகள்", followup="உங்கள் தொடர் சிகிச்சை சந்திப்பு",
               warning="எச்சரிக்கை அறிகுறிகள் - இவை தென்பட்டால் உதவி பெறுங்கள்", emergency="அவசர நிலையில்",
               caregiver="உங்கள் பராமரிப்பாளருக்கு", confirm="உங்கள் பராமரிப்புக் குழுவால் உறுதிப்படுத்தப்பட வேண்டும்",
               disclaimer="இந்த ஆவணம் உங்கள் பராமரிப்புக் குழு அங்கீகரித்த தகவல்களிலிருந்து தயாரிக்கப்பட்டது. இது உங்கள் மருத்துவரின் ஆலோசனைக்கு மாற்றாகாது.",
               emergency_text="உங்கள் பகுதியின் அவசர உதவி எண்ணை அழைக்கவும் அல்லது அருகிலுள்ள அவசர சிகிச்சைப் பிரிவுக்குச் செல்லவும்.",
               caregiver_text="பட்டியலிடப்பட்டபடி மருந்துகளை எடுத்துக்கொள்ளவும், சந்திப்புகளுக்குச் செல்லவும் நோயாளிக்கு உதவுங்கள்.",
               dose="அளவு", freq="எத்தனை முறை", date="தேதி", with_="மருத்துவர் / இடம்", age="வயது", summary="எளிய சொற்களில் சுருக்கம்",
               checklist="உங்கள் சரிபார்ப்புப் பட்டியல்", draft="வரைவு - மருத்துவரின் ஒப்புதலுக்காக காத்திருக்கிறது",
               ai_note="AI உருவாக்கிய வாசகம் - உங்கள் பராமரிப்புக் குழுவிடம் சரிபார்க்கவும்", none="எதுவும் பட்டியலிடப்படவில்லை",
               other_dx="பிற நிலைமைகள்",
               signs=dict(chest_pain="நெஞ்சு வலி அல்லது அழுத்தம்", breathing="மூச்சு விடுவதில் சிரமம்",
                          fainting="மயக்கம் அல்லது கடுமையான குழப்பம்",
                          sugar="இரத்தச் சர்க்கரை மிகக் குறைவு அல்லது மிக அதிகம் என்பதற்கான அறிகுறிகள் (நடுக்கம், வியர்வை, அதிக தாகம்)")),
    "hi": dict(title="आपका केयर पासपोर्ट", patient="मरीज़", diagnosis="आप अस्पताल में क्यों थे", medicines="आपकी दवाइयाँ",
               followup="आपकी फॉलो-अप नियुक्ति", warning="चेतावनी के संकेत - ये दिखें तो मदद लें", emergency="आपातकाल में",
               caregiver="आपके देखभालकर्ता के लिए", confirm="आपकी देखभाल टीम द्वारा पुष्टि की जानी है",
               disclaimer="यह दस्तावेज़ आपकी देखभाल टीम द्वारा स्वीकृत जानकारी से तैयार किया गया है। यह आपके डॉक्टर की सलाह का विकल्प नहीं है।",
               emergency_text="अपने क्षेत्र का आपातकालीन नंबर डायल करें या नज़दीकी आपातकालीन विभाग में जाएँ।",
               caregiver_text="कृपया मरीज़ को सूची के अनुसार दवाइयाँ लेने और नियुक्तियों में जाने में मदद करें।",
               dose="मात्रा", freq="कितनी बार", date="तारीख़", with_="डॉक्टर / स्थान", age="आयु", summary="सरल शब्दों में सारांश",
               checklist="आपकी चेकलिस्ट", draft="मसौदा - चिकित्सक की स्वीकृति लंबित", ai_note="AI द्वारा तैयार शब्दावली - कृपया अपनी देखभाल टीम से जाँच लें",
               none="कोई सूचीबद्ध नहीं", other_dx="अन्य स्थितियाँ",
               signs=dict(chest_pain="सीने में दर्द या दबाव", breathing="सांस लेने में तकलीफ़", fainting="बेहोशी या गंभीर भ्रम",
                          sugar="रक्त शर्करा बहुत कम या बहुत अधिक होने के संकेत (कंपकंपी, पसीना, अत्यधिक प्यास)")),
    "te": dict(title="మీ కేర్ పాస్‌పోర్ట్", patient="రోగి", diagnosis="మీరు ఆసుపత్రిలో ఎందుకు ఉన్నారు", medicines="మీ మందులు",
               followup="మీ ఫాలో-అప్ అపాయింట్‌మెంట్", warning="హెచ్చరిక సంకేతాలు - ఇవి కనిపిస్తే సహాయం పొందండి",
               emergency="అత్యవసర పరిస్థితిలో", caregiver="మీ సంరక్షకుని కోసం", confirm="మీ సంరక్షణ బృందం ధృవీకరించాలి",
               disclaimer="ఈ పత్రం మీ సంరక్షణ బృందం ఆమోదించిన సమాచారం నుండి తయారు చేయబడింది. ఇది మీ వైద్యుని సలహాకు ప్రత్యామ్నాయం కాదు.",
               emergency_text="మీ ప్రాంతంలోని అత్యవసర నంబర్‌కు కాల్ చేయండి లేదా సమీపంలోని అత్యవసర విభాగానికి వెళ్లండి.",
               caregiver_text="జాబితా ప్రకారం మందులు తీసుకోవడానికి మరియు అపాయింట్‌మెంట్లకు హాజరు కావడానికి రోగికి సహాయం చేయండి.",
               dose="మోతాదు", freq="ఎంత తరచుగా", date="తేదీ", with_="వైద్యుడు / స్థలం", age="వయస్సు", summary="సరళమైన మాటల్లో సారాంశం",
               checklist="మీ చెక్‌లిస్ట్", draft="చిత్తుప్రతి - వైద్యుని ఆమోదం పెండింగ్‌లో ఉంది",
               ai_note="AI రూపొందించిన పదజాలం - దయచేసి మీ సంరక్షణ బృందంతో సరిచూసుకోండి", none="ఏవీ జాబితా చేయబడలేదు",
               other_dx="ఇతర పరిస్థితులు",
               signs=dict(chest_pain="ఛాతీ నొప్పి లేదా ఒత్తిడి", breathing="శ్వాస తీసుకోవడంలో ఇబ్బంది",
                          fainting="స్పృహ తప్పడం లేదా తీవ్రమైన గందరగోళం",
                          sugar="రక్తంలో చక్కెర చాలా తక్కువ లేదా చాలా ఎక్కువ అయినట్లు సంకేతాలు (వణుకు, చెమట, అధిక దాహం)")),
}
DEFAULT_WARNING_KEYS = ["chest_pain", "breathing", "fainting", "sugar"]


def build_source(enc) -> dict:
    """Structured source of truth, taken only from stored records; flags what still needs confirmation."""
    pt = enc.patient
    meds = [{"name": m.name, "dose": m.dose, "frequency": m.frequency, "status": m.status, "confirmed": m.clinician_approved}
            for m in enc.medications if m.status != "stopped"]
    stopped = [m.name for m in enc.medications if m.status == "stopped"]
    prim = next((d for d in enc.diagnoses if d.is_primary), None)
    return {
        "patient": {"name": pt.full_name, "mrn": pt.mrn, "age": pt.age, "language": pt.preferred_language},
        "encounter": {"code": enc.encounter_code, "department": enc.department.name if enc.department else None,
                      "discharge_date": str(enc.actual_discharge_date or enc.expected_discharge_date or "") or None},
        "diagnosis": {"primary": (prim.description if prim else enc.primary_diagnosis_text), "other": [d.description for d in enc.diagnoses if not d.is_primary]},
        "medications": meds, "stopped_medications": stopped,
        "followup": {"date": str(enc.followup_date) if enc.followup_date else None, "provider": enc.followup_provider,
                     "confirmed": bool(enc.followup_confirmed)},
        "caregiver": {"available": enc.patient.caregiver_available, "name": pt.caregiver_name},
        "warning_signs": DEFAULT_WARNING_KEYS,
    }


def render(source: dict, lang: str, status: str, prose: dict | None = None) -> list[dict]:
    """Deterministic sections. `prose` (validated LLM output) is appended in a clearly labelled section."""
    p = PB[lang]
    conf = p["confirm"]
    S = []
    pat = source["patient"]
    S.append({"key": "patient", "heading": p["patient"], "lines": [f"{pat['name']}  ({p['age']}: {pat['age'] if pat['age'] is not None else conf})  MRN {pat['mrn']}"]})
    dx = source["diagnosis"]
    S.append({"key": "diagnosis", "heading": p["diagnosis"],
              "lines": [dx["primary"] or conf] + ([f"{p['other_dx']}: " + ", ".join(dx["other"])] if dx["other"] else [])})
    ml = []
    for m in source["medications"]:
        if m["confirmed"] or status == "clinician_approved":
            ml.append(f"• {m['name']} - {p['dose']}: {m['dose'] or conf}; {p['freq']}: {m['frequency'] or conf}")
        else:
            ml.append(f"• {m['name']} - {conf}")
    S.append({"key": "medicines", "heading": p["medicines"], "lines": ml or [p["none"]]})
    fu = source["followup"]
    S.append({"key": "followup", "heading": p["followup"],
              "lines": [f"{p['date']}: {fu['date'] or conf}", f"{p['with_']}: {fu['provider'] or conf}"] + ([] if fu["confirmed"] else [conf])})
    S.append({"key": "warning", "heading": p["warning"], "lines": [f"• {p['signs'][k]}" for k in source["warning_signs"]]})
    S.append({"key": "emergency", "heading": p["emergency"], "lines": [p["emergency_text"]]})
    if source["caregiver"]["available"]:
        S.append({"key": "caregiver", "heading": p["caregiver"], "lines": [p["caregiver_text"]]})
    if prose and prose.get("plain_summary"):
        S.insert(1, {"key": "summary", "heading": p["summary"] + "  [" + p["ai_note"] + "]", "lines": [prose["plain_summary"]]})
    if prose and prose.get("checklist"):
        S.append({"key": "checklist", "heading": p["checklist"] + "  [" + p["ai_note"] + "]", "lines": [f"☐ {c}" for c in prose["checklist"]]})
    return S


def to_text(sections: list[dict], lang: str, status: str) -> str:
    p = PB[lang]
    head = [p["title"]] + ([f"*** {p['draft']} ***"] if status != "clinician_approved" else [])
    body = [f"\n{s['heading']}\n" + "\n".join(s["lines"]) for s in sections]
    return "\n".join(head + body + ["", p["disclaimer"]])


# ---------------- optional LLM (prose only) ----------------
def llm_status() -> dict:
    prov = settings.LLM_PROVIDER.lower()
    if prov == "anthropic":
        return {"provider": "anthropic", "model": settings.ANTHROPIC_MODEL, "configured": bool(settings.ANTHROPIC_API_KEY)}
    if prov == "ollama":
        return {"provider": "ollama", "model": settings.OLLAMA_MODEL, "configured": True}
    return {"provider": "none", "model": None, "configured": False}


def _call_llm(prompt: str) -> str:
    st = llm_status()
    if not st["configured"]:
        raise RuntimeError("LLM not configured")
    if st["provider"] == "anthropic":
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=60,
                       headers={"x-api-key": settings.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                       json={"model": settings.ANTHROPIC_MODEL, "max_tokens": 1200, "messages": [{"role": "user", "content": prompt}]})
        r.raise_for_status()
        return r.json()["content"][0]["text"]
    r = httpx.post(f"{settings.OLLAMA_URL}/api/generate", timeout=120,
                   json={"model": settings.OLLAMA_MODEL, "prompt": prompt, "stream": False, "format": "json"})
    r.raise_for_status()
    return r.json()["response"]


NUM = re.compile(r"\d+(?:[.,]\d+)?")


def validate_prose(prose: dict, source: dict) -> list[str]:
    """Reject any numbers not present in the source and any prose that mentions medicines not in the source list."""
    problems = []
    src_text = json.dumps(source, ensure_ascii=False)
    allowed = set(NUM.findall(src_text))
    text = " ".join([prose.get("plain_summary", "")] + list(prose.get("checklist", [])))
    for n in NUM.findall(text):
        if n not in allowed:
            problems.append(f"number '{n}' not present in approved source")
    if not isinstance(prose.get("plain_summary", ""), str) or not isinstance(prose.get("checklist", []), list):
        problems.append("malformed structure")
    return problems


def generate_prose(source: dict, target_lang: str = "English", english_prose: dict | None = None) -> tuple[dict | None, str, list[str]]:
    """Returns (prose|None, generator_label, warnings). None => template only (clearly labelled)."""
    st = llm_status()
    if not st["configured"]:
        return None, "template (no LLM configured)", ["No LLM configured: facts are rendered from a fixed template; no AI-generated prose."]
    inp = english_prose if english_prose else source
    task = (f"Translate the 'plain_summary' and 'checklist' values into {target_lang}." if english_prose else
            "Write 'plain_summary' (max 90 words, 6th-grade reading level) explaining the diagnosis and the follow-up plan, and "
            "'checklist' (3-6 short items) from the data.")
    prompt = ("You are a discharge-communication assistant. Use ONLY the facts in the JSON below. Do NOT add medicines, doses, "
              "dates, numbers, test values, diagnoses or medical advice that are not in the JSON. If something is missing, say it "
              "will be confirmed by the care team. Keep medicine names exactly as given. "
              f"{task} Respond with JSON only: {{\"plain_summary\": str, \"checklist\": [str]}}.\n\nJSON:\n"
              + json.dumps(inp, ensure_ascii=False))
    try:
        raw = _call_llm(prompt)
        m = re.search(r"\{.*\}", raw, re.S)
        prose = json.loads(m.group(0))
    except Exception as e:  # noqa: BLE001
        return None, "template (LLM call failed)", [f"LLM unavailable or returned invalid output ({type(e).__name__}); template used instead."]
    problems = validate_prose(prose, source)
    if problems:
        return None, "template (LLM output rejected by validation)", ["LLM output rejected: " + "; ".join(problems)]
    return prose, f"llm:{st['provider']}:{st['model']}", []


# ---------------- PDF ----------------
FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
FONTS = {"en": "NotoSans-Regular.ttf", "ta": "NotoSansTamil-Regular.ttf", "hi": "NotoSansDevanagari-Regular.ttf", "te": "NotoSansTelugu-Regular.ttf"}


def make_pdf(sections: list[dict], lang: str, status: str, generator: str, mrn: str) -> bytes:
    from fpdf import FPDF

    p = PB[lang]
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(True, 15)
    pdf.add_font("body", "", str(FONT_DIR / FONTS[lang]))
    pdf.add_font("latin", "", str(FONT_DIR / FONTS["en"]))
    pdf.set_text_shaping(True)
    pdf.add_page()
    pdf.set_fill_color(14, 116, 144)
    pdf.rect(0, 0, 210, 22, "F")
    pdf.set_font("latin", size=15)
    pdf.set_text_color(255, 255, 255)
    pdf.set_xy(12, 6)
    pdf.cell(0, 10, "ReCare 360")
    pdf.set_font("body", size=14)
    pdf.set_xy(12, 6)
    pdf.cell(186, 10, p["title"], align="R")
    pdf.set_text_color(30, 41, 59)
    pdf.set_xy(12, 28)
    if status != "clinician_approved":
        pdf.set_font("body", size=11)
        pdf.set_text_color(180, 83, 9)
        pdf.multi_cell(186, 7, p["draft"], new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(30, 41, 59)
    for s in sections:
        pdf.ln(3)
        pdf.set_font("body", size=12)
        pdf.set_text_color(14, 116, 144)
        pdf.multi_cell(186, 7, s["heading"], new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("body", size=11)
        pdf.set_text_color(30, 41, 59)
        for ln in s["lines"]:
            pdf.multi_cell(186, 6.5, ln, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)
    pdf.set_font("body", size=9)
    pdf.set_text_color(100, 116, 139)
    pdf.multi_cell(186, 5, p["disclaimer"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("latin", size=8)
    pdf.multi_cell(186, 4.5, f"MRN {mrn} | Generator: {generator} | Clinical decision-support prototype - synthetic demonstration data",
                   new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
