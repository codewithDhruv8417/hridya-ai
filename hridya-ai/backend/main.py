import os
from pathlib import Path

import requests
import joblib
import pandas as pd
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Depends
from sqlalchemy.orm import Session
from database import get_db
from security import get_current_user
from models import User, Appointment
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from models import User, Screening, ChatMessage, Therapist, Appointment
from routers.auth import router as auth_router
from database import get_db

# Load environment variables from backend/.env
ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=ENV_PATH)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = "gemini-3.5-flash-lite"

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException, Depends
from sqlalchemy.orm import Session
from database import get_db
from security import get_current_user
from models import User, Appointment
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from routers.auth import router as auth_router


app = FastAPI(title="Hridaya AI API", version="1.0.0")

# Authentication routes
app.include_router(auth_router)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Load ML model
PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = PROJECT_ROOT / "ml" / "models" / "hridya_screening_model.joblib"

try:
    ml_model = joblib.load(MODEL_PATH)
except Exception as e:
    ml_model = None
    print(f"Failed to load ML model from {MODEL_PATH}: {e}")


# Request Models

class ChatRequest(BaseModel):
    message: str
    language: str = "hi"


class ScreeningRequest(BaseModel):
    answers: list[int]


class MLScreeningIn(BaseModel):
    family_history: int
    work_study_hours: float
    academic_pressure: float
    dietary_habits: int
    work_pressure: float
    sleep_duration: float
    financial_stress: float
    study_satisfaction: float
    cgpa: float
    job_satisfaction: float
    gender: int
    working_or_student: int
    age: float
    city: int
    profession: int
    suicidal_thoughts: int
    degree: int


class MLScreeningOut(BaseModel):
    prediction: int
    risk_probability: float
    severity: str


class BookingRequest(BaseModel):
    therapist_id: int
    slot: str
    share_screening: bool = False

class ChatHistoryRequest(BaseModel):
    user_message: str
    assistant_message: str


# Chat Configuration

CRISIS_WORDS = [
    "suicide",
    "kill myself",
    "end my life",
    "self harm",
    "आत्महत्या",
    "मरना चाहता",
    "खुद को मार",
]

CHAT_REPLIES = {
    "hi": {
        "crisis": "मैं आपकी बात बहुत गंभीरता से सुन रही हूँ और आप अकेले नहीं हैं। कृपया अभी Tele-MANAS (14416) पर कॉल करें या किसी भरोसेमंद व्यक्ति को तुरंत बताएं। मैं यहाँ आपके साथ हूँ।",
        "sleep": "नींद की कमी मन और मस्तिष्क को और थका देती है। क्या आप 4-7-8 शांत सांस लेने की तकनीक आजमाना चाहेंगे, या हम एक छोटा तनाव मूल्यांकन करें?",
        "exam": "परीक्षा और भविष्य का दबाव स्वाभाविक है। अपनी भावनाओं को शब्दों में कहना ही सुधार का पहला कदम है। आप हमारे 2-मिनट के कल्याण मूल्यांकन से अपना तनाव स्तर समझ सकते हैं।",
        "general": "मैं आपकी बात पूरी संवेदनशीलता से सुन रही हूँ। आपकी भावनाएं महत्वपूर्ण हैं। क्या आप चाहेंगे कि हम आपके कल्याण स्तर की जांच करें ताकि सही मार्गदर्शन मिल सके?",
    },
    "en": {
        "crisis": "I hear you, and you are not alone. Please call Tele-MANAS (14416) right now or tell someone you trust immediately. I am here with you.",
        "sleep": "Disrupted sleep amplifies emotional fatigue. Would you like to try a calming 4-7-8 breathing exercise together, or do a brief stress screening?",
        "exam": "Academic and future pressure is heavy to carry alone, and naming it is the first step. A 2-minute screening can help clarify your stress level.",
        "general": "I hear you with complete empathy, and your emotions are valid. Would you like us to do a 2-minute wellness screening to chart your next steps?",
    },
}


# Basic Routes

@app.get("/")
def root():
    return {
        "message": "Hridaya AI API is running. Visit /docs for interactive API documentation."
    }


@app.get("/health")
def health():
    return {
        "status": "ok",
        "ml_model_loaded": ml_model is not None
    }


# Gemini-powered Chat API

@app.post("/api/chat")
def chat(data: ChatRequest):
    msg = data.message.strip()

    if not msg:
        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty"
        )

    lang = data.language if data.language in ["hi", "en"] else "en"
    msg_lower = msg.lower()

    # Crisis messages receive an immediate support response.
    # Gemini is not called for these messages.
    for word in CRISIS_WORDS:
        if word in msg_lower:
            return {
                "reply": CHAT_REPLIES[lang]["crisis"],
                "language": lang,
                "crisis": True
            }

    if not GEMINI_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Gemini API key is not configured."
        )

    language_instruction = (
        "Reply in natural Hindi using Devanagari script."
        if lang == "hi"
        else "Reply in clear, natural English."
    )

    prompt = f"""
You are Hridaya AI, a compassionate mental wellness support chatbot.

Your responsibilities:
- Listen empathetically and respond without judging.
- Use simple, warm and supportive language.
- Ask one relevant follow-up question when appropriate.
- Suggest practical, safe coping strategies.
- Never diagnose mental health conditions.
- Never claim to replace a licensed therapist.
- Encourage professional support when appropriate.
- Do not invent medical facts.

{language_instruction}

User message:
{msg}
"""

    try:
        response = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
            headers={
                "x-goog-api-key": GEMINI_API_KEY,
                "Content-Type": "application/json"
            },
            json={
                "contents": [
                    {
                        "parts": [
                            {"text": prompt}
                        ]
                    }
                ],
                "generationConfig": {
                    "temperature": 0.7,
                    "maxOutputTokens": 500
                }
            },
            timeout=(15, 120)
        )

        if not response.ok:
            # Temporary debugging detail: Swagger will show Gemini's response.
            raise HTTPException(
                status_code=response.status_code,
                detail={
                    "gemini_status": response.status_code,
                    "gemini_error": response.text
                }
            )

        result = response.json()
        reply = result["candidates"][0]["content"]["parts"][0]["text"]

        return {
            "reply": reply.strip(),
            "language": lang,
            "crisis": False
        }

    except requests.RequestException as error:
        error_type = type(error).__name__
        error_message = str(error)

        print("GEMINI CONNECTION ERROR:", error_type, error_message)

        # Temporary debugging detail so the exact connection issue appears in Swagger.
        raise HTTPException(
            status_code=503,
            detail={
                "error_type": error_type,
                "error_message": error_message
            }
        )

    except (KeyError, IndexError, TypeError):
        raise HTTPException(
            status_code=502,
            detail="AI returned an unexpected response."
        )


# Rule-Based Screening API
@app.post("/api/screening/submit")
def submit_screening(
    data: ScreeningRequest,
    current_user: User = Depends(get_current_user)
):

    if len(data.answers) != 5:
        raise HTTPException(
            status_code=400,
            detail="Please submit 5 answers"
        )

    for ans in data.answers:
        if ans < 0 or ans > 3:
            raise HTTPException(
                status_code=400,
                detail="Answers must be between 0 and 3"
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

    return {
        "total_score": total,
        "max_score": max_score,
        "wellness_score": wellness,
        "risk_level": risk_level,
        "result_state": result_state,
    }


# ML Screening API
@app.post("/api/screening/predict", response_model=MLScreeningOut)
def predict_ml_screening(
    data: MLScreeningIn,
    current_user: User = Depends(get_current_user)
):

    if ml_model is None:
        raise HTTPException(
            status_code=500,
            detail="ML model is not loaded."
        )

    row = {
        "Family History of Mental Illness": data.family_history,
        "Work/Study Hours": data.work_study_hours,
        "Academic Pressure": data.academic_pressure,
        "Dietary Habits": data.dietary_habits,
        "Work Pressure": data.work_pressure,
        "Sleep Duration": data.sleep_duration,
        "Financial Stress": data.financial_stress,
        "Study Satisfaction": data.study_satisfaction,
        "CGPA": data.cgpa,
        "Job Satisfaction": data.job_satisfaction,
        "Gender": data.gender,
        "Working Professional or Student": data.working_or_student,
        "Age": data.age,
        "City": data.city,
        "Profession": data.profession,
        "Have you ever had suicidal thoughts ?": data.suicidal_thoughts,
        "Degree": data.degree,
    }

    input_df = pd.DataFrame([row])

    pred = int(ml_model.predict(input_df)[0])
    prob = float(ml_model.predict_proba(input_df)[0][1])

    if prob >= 0.70:
        severity = "Elevated Strain (Support Needed)"

    elif prob >= 0.40:
        severity = "Moderate Stress Indication"

    else:
        severity = "Minimal to Mild Strain"

    return {
        "prediction": pred,
        "risk_probability": round(prob, 4),
        "severity": severity,
    }


# Therapist Data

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

    try:
        if category == "all":
            return THERAPISTS

        return [
            t for t in THERAPISTS
            if t["category"] == category
        ]

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=str(exc)
        )


# Booking API - persisted in the appointments table

@app.post("/api/bookings")
def create_booking(
    payload: BookingRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    therapist = next(
        (t for t in THERAPISTS if t["id"] == payload.therapist_id),
        None,
    )

    if therapist is None:
        raise HTTPException(status_code=404, detail="Therapist not found")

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
            detail="Could not save booking. Please try again.",
        )

    return {
        "id": booking.id,
        "user_id": booking.user_id,
        "therapist_id": booking.therapist_id,
        "therapist_name": booking.therapist_name,
        "slot": booking.slot,
        "share_screening": booking.share_screening,
        "status": "confirmed",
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
        .order_by(Appointment.created_at.desc())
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
            "status": "confirmed",
            "created_at": booking.created_at,
        }
        for booking in bookings
    ]
# Chat History APIs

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

        db.add_all([user_chat, assistant_chat])
        db.commit()

        return {"message": "Chat history saved successfully"}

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
        .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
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