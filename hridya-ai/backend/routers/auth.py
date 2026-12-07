"""Auth routes: mobile + password in, JWT out."""

from fastapi import APIRouter, Depends, HTTPException
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from pwdlib.hashers.bcrypt import BcryptHasher
from sqlalchemy.orm import Session

from database import get_db
from models import User
from schemas import TokenResponse, UserCreate, UserLogin, UserOut
from security import create_access_token, ensure_secret_key, get_current_user

router = APIRouter(prefix="/auth", tags=["auth"])

# Verifies Argon2 (hashes this app creates) and bcrypt (rows seeded by
# database/seed_data.sql). New passwords are hashed with the first hasher.
password_hash = PasswordHash((Argon2Hasher(), BcryptHasher()))

HASH_PREFIXES = ("$argon2", "$2a$", "$2b$", "$2y$")

# Public signup must not be able to create an admin.
ALLOWED_ROLES = {"patient", "therapist"}
MIN_PASSWORD_LENGTH = 8


def _mobile(raw: str) -> str:
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if not 10 <= len(digits) <= 15:
        raise HTTPException(
            422, "Please enter a valid mobile number (10 to 15 digits)."
        )
    return digits


def _is_hash(value: str) -> bool:
    return value.startswith(HASH_PREFIXES)


def _password_ok(plain: str, stored: str | None) -> bool:
    if not stored:
        return False
    if not _is_hash(stored):
        # Rows created before hashing was added hold plain text.
        return plain == stored
    try:
        return password_hash.verify(plain, stored)
    except Exception:
        # Malformed hashes (seed_data.sql ships placeholders such as
        # "$2b$12$demo_hash_aarav") cannot match any password.
        return False


def _token_for(user: User) -> dict:
    return {
        "access_token": create_access_token({"sub": str(user.id), "role": user.role}),
        "token_type": "bearer",
        "user": user,
    }


@router.post("/register", response_model=TokenResponse)
def register(data: UserCreate, db: Session = Depends(get_db)):
    role = (data.role or "patient").strip().lower()
    if role not in ALLOWED_ROLES:
        raise HTTPException(422, "Role must be either 'patient' or 'therapist'.")

    if len(data.password or "") < MIN_PASSWORD_LENGTH:
        raise HTTPException(
            422, f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
        )

    # Checked before the INSERT: a token that cannot be signed would leave a
    # real account behind and still return an error.
    ensure_secret_key()

    mobile = _mobile(data.mobile)
    if db.query(User).filter(User.mobile == mobile).first():
        raise HTTPException(400, "Ye mobile number already registered hai")

    user = User(
        name=data.name.strip(),
        mobile=mobile,
        password=password_hash.hash(data.password),
        role=role,
        license_no=(data.license_no or "").strip() or None
        if role == "therapist"
        else None,
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    # Returning a token logs the user in straight after signup.
    return _token_for(user)


@router.post("/login", response_model=TokenResponse)
def login(data: UserLogin, db: Session = Depends(get_db)):
    # Login may rewrite a legacy password hash, so fail here too if no key.
    ensure_secret_key()

    user = db.query(User).filter(User.mobile == _mobile(data.mobile)).first()

    if user is None or not _password_ok(data.password, user.password):
        raise HTTPException(401, "Mobile number ya password galat hai")

    # Upgrade legacy plain-text passwords on the first successful login.
    # Existing bcrypt rows keep working and are left as they are.
    if not _is_hash(user.password):
        user.password = password_hash.hash(data.password)
        db.commit()

    return _token_for(user)


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user
