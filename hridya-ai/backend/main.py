
import os
import json
import re
from collections import deque
from pathlib import Path
from threading import Lock
from time import monotonic

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db
from security import get_current_user
from models import User, Appointment, ChatMessage, Screening
from routers.auth import router as auth_router
from ml_service import ml_service


# =========================================================
# ENVIRONMENT CONFIGURATION
# =========================================================

ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=ENV_PATH)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
# Overridable from backend/.env so the model can be changed without a code edit.
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


# =========================================================
# FASTAPI APPLICATION
# =========================================================

app = FastAPI(
    title="Hridaya AI API",
    version="2.0.0"
)

app.include_router(auth_router)

# Deployed frontend origins, comma separated. Localhost always works via the
# regex below, so CORS_ORIGINS is only needed once the UI is hosted.
CORS_ORIGINS = [
    origin.strip()
    for origin in (os.getenv("CORS_ORIGINS") or "").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# =========================================================
# REQUEST / RESPONSE MODELS
# =========================================================

class ChatTurn(BaseModel):
    role: str
    text: str


class ChatRequest(BaseModel):
    message: str
    language: str = "hi"
    history: list[ChatTurn] = Field(default_factory=list)


class ScreeningRequest(BaseModel):
    answers: list[int]


# The role-specific columns are nullable because the CSV contains NaN
# for fields that do not apply to the selected role.
class MLScreeningIn(BaseModel):
    age: float
    work_study_hours: float
    academic_pressure: float | None = None
    work_pressure: float | None = None
    study_satisfaction: float | None = None
    job_satisfaction: float | None = None
    cgpa: float | None = None
    financial_stress: float
    dietary_habits: str
    sleep_duration: str
    family_history: str
    working_or_student: str


class MLScreeningOut(BaseModel):
    prediction: int
    risk_probability: float
    severity: str
    recommendation: dict
    # Without this field the response_model silently dropped the disclaimer
    # that /api/screening/predict returns below.
    notice: str | None = None


class BookingRequest(BaseModel):
    therapist_id: int
    slot: str
    share_screening: bool = False


class ChatHistoryRequest(BaseModel):
    user_message: str
    assistant_message: str


# =========================================================
# CRISIS SUPPORT CONFIGURATION
# =========================================================

CRISIS_WORDS = [
    "suicide",
    "kill myself",
    "end my life",
    "self harm",
    "self-harm",
    "want to die",
    "आत्महत्या",
    "मरना चाहता",
    "खुद को मार",
    "खुदकुशी",
    "जीना नहीं चाहता",
    "खुद को नुकसान",
]

CRISIS_REPLY = {
    "hi": (
        "मैं आपकी बात बहुत गंभीरता से सुन रही हूँ। "
        "आपको इस समय अकेले इससे नहीं गुजरना है। "
        "कृपया अभी किसी भरोसेमंद व्यक्ति को अपने पास बुलाएँ। "
        "भारत में Tele-MANAS की मुफ्त सहायता के लिए 14416 पर "
        "कॉल कर सकते हैं। अगर तत्काल खतरा है, तो नजदीकी "
        "अस्पताल या स्थानीय emergency service से संपर्क करें।"
    ),
    "en": (
        "I'm really glad you told me. Your safety matters. "
        "Please reach out to someone you trust and ask them "
        "to stay with you. In India, you can contact "
        "Tele-MANAS at 14416 for mental health support. "
        "If you may act on these thoughts or are in immediate "
        "danger, contact local emergency services or go to "
        "the nearest emergency department now."
    ),
}


# =========================================================
# BASIC ROUTES
# =========================================================

@app.get("/")
def root():
    return {
        "message": (
            "Hridaya AI API is running. "
            "Visit /docs for interactive API documentation."
        )
    }


@app.get("/health")
def health():
    # Config flags so a broken deployment is obvious at a glance.
    return {
        "status": "ok",
        "ml_model_loaded": ml_service.model is not None,
        "gemini_api_key_set": bool(GEMINI_API_KEY),
        "secret_key_set": bool(os.getenv("SECRET_KEY")),
    }


# =========================================================
# GEMINI CHAT API
# =========================================================

# Every chat turn costs Gemini quota, so each signed-in user gets a rolling
# per-minute budget. State is per process: with several uvicorn workers each
# worker keeps its own window, which is acceptable for credit protection (it
# is not a billing-grade limiter).
CHAT_RATE_LIMIT_PER_MINUTE = int(os.getenv("CHAT_RATE_LIMIT_PER_MINUTE") or 20)
CHAT_WINDOW_SECONDS = 60

_chat_hits: dict[int, deque] = {}
_chat_lock = Lock()


def _enforce_chat_rate_limit(user_id: int) -> None:
    now = monotonic()

    with _chat_lock:
        hits = _chat_hits.setdefault(user_id, deque())

        while hits and now - hits[0] > CHAT_WINDOW_SECONDS:
            hits.popleft()

        if len(hits) >= CHAT_RATE_LIMIT_PER_MINUTE:
            retry_after = int(CHAT_WINDOW_SECONDS - (now - hits[0])) + 1
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Too many messages ({CHAT_RATE_LIMIT_PER_MINUTE} per "
                    f"minute). Please try again in {retry_after}s."
                ),
                headers={"Retry-After": str(retry_after)},
            )

        hits.append(now)


def _gemini_text(prompt: str, max_tokens: int = 850) -> str:
    if not GEMINI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail=(
                "GEMINI_API_KEY is empty in backend/.env, so the assistant "
                "cannot answer. Add a key from https://aistudio.google.com/."
            ),
        )
    try:
        response = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
            headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.35,
                    "maxOutputTokens": max_tokens,
                    "responseMimeType": "application/json"
                }
            },
            timeout=(15, 120)
        )
        if not response.ok:
            print("GEMINI API ERROR:", response.status_code, response.text)
            raise HTTPException(status_code=502, detail="Gemini service returned an error.")
        return response.json()["candidates"][0]["content"]["parts"][0]["text"]
    except HTTPException:
        raise
    except requests.RequestException as error:
        print("GEMINI CONNECTION ERROR:", type(error).__name__, str(error))
        raise HTTPException(status_code=503, detail="Could not connect to Gemini. Please try again.")
    except (KeyError, IndexError, TypeError):
        raise HTTPException(status_code=502, detail="Gemini returned an unexpected response.")


def _json_from_gemini(raw: str) -> dict:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        raise HTTPException(status_code=502, detail="Gemini returned invalid structured data.")
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=502, detail="Gemini returned an invalid response format.")
    return parsed


def _build_transcript(history: list[ChatTurn], latest: str) -> str:
    lines = []
    for turn in history[-80:]:
        speaker = "User" if turn.role.lower() == "user" else "Nurse Ananya"
        text = turn.text.strip()
        if text:
            lines.append(f"{speaker}: {text[:1800]}")
    lines.append(f"User: {latest[:1800]}")
    return "\n".join(lines)


def _build_support_recommendation(prediction: int) -> dict:
    """
    Convert the model's binary research-screening class into a cautious
    support suggestion. This is not a diagnosis or clinical triage rule.
    """
    if int(prediction) == 1:
        return {
            "level": "professional_support_suggested",
            "therapist_recommended": True,
            "title": "Consider speaking with a mental-health professional",
            "message": (
                "The research model returned its positive screening class. "
                "A conversation with a qualified mental-health professional "
                "may help you discuss what you are experiencing."
            ),
        }

    return {
        "level": "support_optional",
        "therapist_recommended": False,
        "title": "Continue looking after your well-being",
        "message": (
            "The research model did not return its positive screening class. "
            "This does not rule out mental-health concerns. If you are worried, "
            "your feelings persist, or you would simply like support, speaking "
            "with a qualified mental-health professional is still a valid option."
        ),
    }


@app.post("/api/chat")
def chat(
    data: ChatRequest,
    current_user: User = Depends(get_current_user),
):
    msg = data.message.strip()
    if not msg:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    lang = data.language if data.language in ["hi", "en"] else "en"
    msg_lower = msg.casefold()

    # Safety takes priority over screening. Crisis replies are local text and
    # cost no Gemini quota, so they also bypass the rate limit.
    if any(term in msg_lower for term in CRISIS_WORDS):
        return {
            "reply": CRISIS_REPLY[lang],
            "language": lang,
            "crisis": True,
            "screening_status": "paused",
            "screening_result": None
        }

    # Only signed-in users reach this point, and only up to the budget above.
    _enforce_chat_rate_limit(current_user.id)

    language_rule = (
        "Reply in natural Hindi using Devanagari script."
        if lang == "hi" else "Reply in clear, natural English."
    )
    transcript = _build_transcript(data.history, msg)

    prompt = f"""
You are Nurse Ananya, a compassionate mental-wellness support assistant.
Return ONLY valid JSON with exactly these keys:
{{
 "reply": "string",
 "screening_consent": false,
 "features": {{
  "Age": null,
  "Work/Study Hours": null,
  "Academic Pressure": null,
  "Work Pressure": null,
  "Study Satisfaction": null,
  "Job Satisfaction": null,
  "CGPA": null,
  "Financial Stress": null,
  "Dietary Habits": null,
  "Sleep Duration": null,
  "Family History of Mental Illness": null,
  "Working Professional or Student": null
 }}
}}

CONSENT:
- This is optional research screening. Set screening_consent=true ONLY if the user
  clearly and explicitly agreed to screening in their own messages.
- Discussing stress, exams, sleep or therapy is NOT consent.
- Until explicit consent, keep every feature null and continue supportive chat.
- If suitable, gently ask whether the user wants an optional screening. Never pressure them.
- Respect a decline.

EXTRACTION (only after explicit consent):
- Use ONLY facts explicitly stated by the USER. Never infer or guess values.
- Assistant messages are not evidence. Keep unknown values null; never use zero as a default.
- Exact categories:
  Dietary Habits: Healthy, Moderate, Unhealthy.
  Sleep Duration: Less than 5 hours, 5-6 hours, 7-8 hours, More than 8 hours.
  Family History of Mental Illness: Yes, No.
  Working Professional or Student: Student, Working Professional.
- Age 18-60; Work/Study Hours 0-12; pressure/satisfaction/financial stress 1-5;
  CGPA 0-10. Extract numeric values only if the user explicitly gave them.
- For Student, Work Pressure and Job Satisfaction must be null.
- For Working Professional, Academic Pressure, Study Satisfaction and CGPA must be null.
- Ask at most ONE natural follow-up question in reply, only for the next missing value.
- Never turn this into a checklist or demand sensitive information.
- User can skip or stop.

SUPPORT:
- Warm, concise, non-judgmental. No diagnosis, medication advice, or claims to
  replace a licensed professional.
- If the user indicates self-harm risk, stop screening and prioritize immediate human support.
{language_rule}

Conversation (only User messages may supply features):
{transcript}
"""
    parsed = _json_from_gemini(_gemini_text(prompt))
    reply = parsed.get("reply")
    if not isinstance(reply, str) or not reply.strip():
        raise HTTPException(status_code=502, detail="Gemini did not return a valid reply.")

    if parsed.get("screening_consent") is not True:
        return {
            "reply": reply.strip(), "language": lang, "crisis": False,
            "screening_status": "not_started", "screening_result": None
        }

    raw_features = parsed.get("features") if isinstance(parsed.get("features"), dict) else {}
    features = {
        "Age": raw_features.get("Age"),
        "Work/Study Hours": raw_features.get("Work/Study Hours"),
        "Academic Pressure": raw_features.get("Academic Pressure"),
        "Work Pressure": raw_features.get("Work Pressure"),
        "Study Satisfaction": raw_features.get("Study Satisfaction"),
        "Job Satisfaction": raw_features.get("Job Satisfaction"),
        "CGPA": raw_features.get("CGPA"),
        "Financial Stress": raw_features.get("Financial Stress"),
        "Dietary Habits": raw_features.get("Dietary Habits"),
        "Sleep Duration": raw_features.get("Sleep Duration"),
        "Family History of Mental Illness": raw_features.get("Family History of Mental Illness"),
        "Working Professional or Student": raw_features.get("Working Professional or Student"),
    }

    if ml_service.model is None:
        return {
            "reply": reply.strip(), "language": lang, "crisis": False,
            "screening_status": "model_unavailable", "screening_result": None
        }

    missing = ml_service.missing_features(features)
    if missing:
        return {
            "reply": reply.strip(), "language": lang, "crisis": False,
            "screening_status": "collecting",
            "missing_features": missing,
            "screening_result": None
        }

    try:
        prediction = ml_service.predict(features)
    except (ValueError, RuntimeError) as error:
        print("SCREENING INPUT VALIDATION:", str(error))
        return {
            "reply": reply.strip(), "language": lang, "crisis": False,
            "screening_status": "needs_clarification", "screening_result": None
        }

    recommendation = _build_support_recommendation(prediction["prediction"])

    explanation_prompt = f"""
You are Nurse Ananya. Explain this optional research screening estimate in
supportive plain language. {language_rule}
Model class: {prediction["prediction"]}
Model probability-like output for class 1: {prediction["risk_probability"]:.4f}
Support suggestion title: {recommendation["title"]}
Support suggestion: {recommendation["message"]}

Clearly state this is a research model estimate, NOT a diagnosis or a validated
individual clinical probability. Do not describe the score as a person's
certainty or chance of having a condition. Do not make treatment decisions.
If the model returned its positive class, gently say that speaking with a
qualified mental-health professional may be helpful; do not say that therapy
is compulsory or that the user has depression. If it returned the other class,
do not discourage help-seeking. Ask one gentle question about what support
the user would find helpful.
Return ONLY JSON: {{"reply":"..."}}
"""
    try:
        explanation = _json_from_gemini(_gemini_text(explanation_prompt, max_tokens=350))
        final_reply = explanation.get("reply")
        if not isinstance(final_reply, str) or not final_reply.strip():
            final_reply = reply.strip()
    except HTTPException:
        final_reply = reply.strip()

    return {
        "reply": final_reply.strip(),
        "language": lang,
        "crisis": False,
        "screening_status": "completed",
        "screening_result": {
            "prediction": prediction["prediction"],
            "risk_probability": round(prediction["risk_probability"], 4),
            "severity": (
                "Positive model class (research screening)"
                if int(prediction["prediction"]) == 1
                else "Negative model class (research screening)"
            ),
            "recommendation": recommendation,
            "notice": (
                "Research screening estimate only. This is not a diagnosis "
                "or a validated individual clinical probability."
            )
        }
    }


# =========================================================
# EXISTING RULE-BASED SCREENING API
# =========================================================

@app.post("/api/screening/submit")
def submit_screening(
    data: ScreeningRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):

    if len(data.answers) != 5:
        raise HTTPException(
            status_code=400,
            detail="Please submit 5 answers."
        )

    for answer in data.answers:
        if answer < 0 or answer > 3:
            raise HTTPException(
                status_code=400,
                detail="Answers must be between 0 and 3."
            )

    total = sum(data.answers)
    max_score = 15

    wellness = max(
        10,
        round((1 - total / max_score) * 100)
    )

    if total >= 10:
        risk_level = "severe"
        result_state = "urgent"

    elif total >= 5:
        risk_level = "moderate"
        result_state = "therapist"

    else:
        risk_level = "minimal"
        result_state = "self-care"

    # Persist the result (columns from database/migrations/2026_12_06_*).
    try:
        db.add(
            Screening(
                user_id=current_user.id,
                total_score=total,
                max_score=max_score,
                wellness_score=wellness,
                severity=risk_level,
                risk_level=risk_level,
                result_state=result_state,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not save your screening result. Please try again.",
        )

    return {
        "total_score": total,
        "max_score": max_score,
        "wellness_score": wellness,
        "risk_level": risk_level,
        "result_state": result_state,
    }


# =========================================================
# CUSTOM 12-FEATURE ML PREDICTION API
# =========================================================

@app.post(
    "/api/screening/predict",
    response_model=MLScreeningOut
)
def predict_ml_screening(
    data: MLScreeningIn,
    current_user: User = Depends(get_current_user)
):
    if ml_service.model is None:
        raise HTTPException(
            status_code=503,
            detail="Custom ML model is not loaded. Train the model first."
        )

    answers = {
        "Age": data.age,
        "Work/Study Hours": data.work_study_hours,
        "Academic Pressure": data.academic_pressure,
        "Work Pressure": data.work_pressure,
        "Study Satisfaction": data.study_satisfaction,
        "Job Satisfaction": data.job_satisfaction,
        "CGPA": data.cgpa,
        "Financial Stress": data.financial_stress,
        "Dietary Habits": data.dietary_habits,
        "Sleep Duration": data.sleep_duration,
        "Family History of Mental Illness": data.family_history,
        "Working Professional or Student": data.working_or_student,
    }

    try:
        result = ml_service.predict(answers)
    except (ValueError, RuntimeError) as error:
        raise HTTPException(status_code=422, detail=str(error))

    probability = result["risk_probability"]
    prediction = int(result["prediction"])
    recommendation = _build_support_recommendation(prediction)

    return {
        "prediction": prediction,
        "risk_probability": round(probability, 4),
        "severity": (
            "Positive model class (research screening)"
            if prediction == 1
            else "Negative model class (research screening)"
        ),
        "recommendation": recommendation,
        "notice": (
            "Research screening estimate only. This is not a diagnosis "
            "or a validated individual clinical probability."
        ),
    }


# =========================================================
# THERAPIST DATA
# =========================================================

THERAPISTS = [
    {
        "id": 1,
        "name": "Dr. Ananya Sharma",
        "credentials": "Ph.D., M.Phil (NIMHANS)",
        "role_title": "Consultant Clinical Psychologist",
        "experience": "9+ Years Clinical Practice",
        "rating": 4.9,
        "category": "student",
        "languages": ["Hindi", "English"],
        "specialties": [
            "Student Exam Anxiety",
            "Academic Burnout",
            "CBT"
        ],
        "fee": 750,
        "initials": "AS",
        "next_slot": "Available Today, 4:00 PM",
    },
    {
        "id": 2,
        "name": "Dr. Vikramaditya Rao",
        "credentials": "Psy.D., Licensed Psychotherapist",
        "role_title": "Senior Neuropsychologist",
        "experience": "12+ Years Experience",
        "rating": 5.0,
        "category": "mood",
        "languages": ["English", "Hindi", "Kannada"],
        "specialties": [
            "Depressive Episodes",
            "Mindfulness (MBSR)",
            "Sleep & Somatic Health"
        ],
        "fee": 900,
        "initials": "VR",
        "next_slot": "Available Tomorrow, 11:30 AM",
    },
    {
        "id": 3,
        "name": "Meera Deshmukh, LMFT",
        "credentials": "M.Sc. Counseling Psychology, RCI Registered",
        "role_title": "Counseling Psychologist & Family Specialist",
        "experience": "7+ Years Experience",
        "rating": 4.9,
        "category": "relationships",
        "languages": ["Hindi", "Marathi", "English"],
        "specialties": [
            "Young Adult Transitions",
            "Interpersonal Conflict",
            "ACT"
        ],
        "fee": 700,
        "initials": "MD",
        "next_slot": "Available Thursday, 2:00 PM",
    },
]


@app.get("/api/therapists")
def list_therapists(category: str = "all"):

    if category == "all":
        return THERAPISTS

    return [
        therapist
        for therapist in THERAPISTS
        if therapist["category"] == category
    ]


# =========================================================
# BOOKING API
# =========================================================

@app.post("/api/bookings")
def create_booking(
    payload: BookingRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    therapist = next(
        (
            therapist
            for therapist in THERAPISTS
            if therapist["id"] == payload.therapist_id
        ),
        None
    )

    if therapist is None:
        raise HTTPException(
            status_code=404,
            detail="Therapist not found."
        )

    if not (payload.slot or "").strip():
        raise HTTPException(status_code=422, detail="Please choose a time slot.")

    booking = Appointment(
        user_id=current_user.id,
        therapist_id=therapist["id"],
        therapist_name=therapist["name"],
        slot=payload.slot,
        share_screening=payload.share_screening,
    )

    try:
        db.add(booking)
        db.commit()
        db.refresh(booking)

    except Exception:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail="Could not save booking. Please try again."
        )

    return {
        "id": booking.id,
        "user_id": booking.user_id,
        "therapist_id": booking.therapist_id,
        "therapist_name": booking.therapist_name,
        "slot": booking.slot,
        "share_screening": booking.share_screening,
        "status": booking.status,
        "created_at": booking.created_at,
    }


@app.get("/api/bookings")
def list_my_bookings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    bookings = (
        db.query(Appointment)
        .filter(Appointment.user_id == current_user.id)
        .order_by(
            Appointment.created_at.desc()
        )
        .all()
    )

    return [
        {
            "id": booking.id,
            "user_id": booking.user_id,
            "therapist_id": booking.therapist_id,
            "therapist_name": booking.therapist_name,
            "slot": booking.slot,
            "share_screening": booking.share_screening,
            "status": booking.status,
            "created_at": booking.created_at,
        }
        for booking in bookings
    ]


# =========================================================
# CHAT HISTORY APIs
# =========================================================

@app.post("/api/chat/history")
def save_chat_history(
    data: ChatHistoryRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):

    user_message = data.user_message.strip()
    assistant_message = data.assistant_message.strip()

    if not user_message or not assistant_message:
        raise HTTPException(
            status_code=400,
            detail="Both messages are required."
        )

    try:
        user_chat = ChatMessage(
            user_id=current_user.id,
            sender="user",
            message_text=user_message
        )

        assistant_chat = ChatMessage(
            user_id=current_user.id,
            sender="assistant",
            message_text=assistant_message
        )

        db.add_all([
            user_chat,
            assistant_chat
        ])

        db.commit()

        return {
            "message": "Chat history saved successfully"
        }

    except Exception:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail="Could not save chat history."
        )


@app.get("/api/chat/history")
def get_chat_history(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):

    chats = (
        db.query(ChatMessage)
        .filter(ChatMessage.user_id == current_user.id)
        .order_by(
            ChatMessage.created_at.asc(),
            ChatMessage.id.asc()
        )
        .all()
    )

    return [
        {
            "id": chat.id,
            "sender": chat.sender,
            "message": chat.message_text,
            "created_at": chat.created_at
        }
        for chat in chats
    ]
