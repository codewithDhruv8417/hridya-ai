"""
Database engine built from backend/.env (db_hostName, db_port, db_username,
db_pwd, db_name). The .env path is absolute so the engine does not depend on the
directory uvicorn was started from.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent
CA_FILE = BACKEND_DIR / "isrgrootx1.pem"  # TiDB Cloud / MySQL root CA

load_dotenv(dotenv_path=BACKEND_DIR / ".env")


def _require(name: str) -> str:
    value = (os.getenv(name) or "").strip()
    if not value:
        raise RuntimeError(
            f"{name} is missing from backend/.env - see backend/.env.example."
        )
    return value


DATABASE_URL = URL.create(
    drivername="mysql+pymysql",
    username=_require("db_username"),
    password=_require("db_pwd"),
    host=_require("db_hostName"),
    port=int(os.getenv("db_port") or 3306),
    database=_require("db_name"),
)

# Only attach the CA when it exists, otherwise PyMySQL fails with a TLS error.
connect_args = {"ssl": {"ca": str(CA_FILE)}} if CA_FILE.exists() else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
    pool_recycle=1800,  # TiDB drops idle connections
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
