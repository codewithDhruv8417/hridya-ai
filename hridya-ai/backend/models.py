from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String
from database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    mobile = Column(String, unique=True, index=True)
    password = Column(String, nullable=False)
    role = Column(String, default="patient")
    license_no = Column(String, nullable=True)


class Screening(Base):
    __tablename__ = "screenings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True)
    total_score = Column(Integer)
    wellness_score = Column(Integer)
    severity = Column(String)
    # Columns added 2026-12-06, see database/migrations/.
    max_score = Column(Integer, default=15)
    risk_level = Column(String)
    result_state = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True)
    sender = Column(String)
    message_text = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)


class Therapist(Base):
    __tablename__ = "therapists"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    specialty = Column(String)
    fee = Column(String)
    languages = Column(String)
    mode = Column(String)


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    therapist_id = Column(Integer, nullable=False)
    therapist_name = Column(String, nullable=False)
    slot = Column(String, nullable=False)
    share_screening = Column(Boolean, default=False)
    # Column added 2026-12-06, see database/migrations/.
    status = Column(String, default="confirmed", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
