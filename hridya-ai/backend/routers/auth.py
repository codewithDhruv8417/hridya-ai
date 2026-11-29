from security import create_access_token, get_current_user
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models import User
from schemas import UserCreate, UserLogin, UserOut, TokenResponse
from pwdlib import PasswordHash
from security import create_access_token

router = APIRouter(prefix="/auth", tags=["auth"])

password_hash = PasswordHash.recommended()


@router.post("/register", response_model=UserOut)
def register(data: UserCreate, db: Session = Depends(get_db)):

    existing_user = db.query(User).filter(
        User.mobile == data.mobile
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=400,
            detail="Ye mobile number already registered hai"
        )

    user_data = data.model_dump()
    user_data["password"] = password_hash.hash(data.password)

    user = User(**user_data)

    db.add(user)
    db.commit()
    db.refresh(user)

    return user


@router.post("/login", response_model=TokenResponse)
def login(data: UserLogin, db: Session = Depends(get_db)):

    user = db.query(User).filter(
        User.mobile == data.mobile
    ).first()

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Mobile number ya password galat hai"
        )

    stored_password = user.password

    if stored_password.startswith("$argon2"):
        password_valid = password_hash.verify(
            data.password,
            stored_password
        )
    else:
        password_valid = stored_password == data.password

        if password_valid:
            user.password = password_hash.hash(data.password)
            db.commit()

    if not password_valid:
        raise HTTPException(
            status_code=401,
            detail="Mobile number ya password galat hai"
        )

    access_token = create_access_token({
        "sub": str(user.id),
        "role": user.role
    })

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user
    }
@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user
