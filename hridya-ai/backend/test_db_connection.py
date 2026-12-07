"""
Checks the deployed database against models.py. Run from backend/:

    python test_db_connection.py

Uses backend/database.py, so it tests the same connection the API uses and
never prints credentials. Exit code 1 means the API cannot work as deployed.
"""

from sqlalchemy import inspect, text

from database import engine

# Columns the SQLAlchemy models query. max_score/risk_level/result_state and
# appointments.status were added 2026-12-06 (database/migrations/).
EXPECTED = {
    "users": ["id", "name", "mobile", "password", "role", "license_no"],
    "screenings": [
        "id",
        "user_id",
        "total_score",
        "wellness_score",
        "severity",
        "max_score",
        "risk_level",
        "result_state",
        "created_at",
    ],
    "chat_messages": ["id", "user_id", "sender", "message_text", "created_at"],
    "therapists": ["id", "name", "specialty", "fee", "languages", "mode"],
    "appointments": [
        "id",
        "user_id",
        "therapist_id",
        "therapist_name",
        "slot",
        "share_screening",
        "status",
        "created_at",
    ],
}


def main() -> int:
    print("Driver:", engine.dialect.name, engine.dialect.driver)

    try:
        with engine.connect() as connection:
            print("Connection: PASS")
            print("Server    :", connection.execute(text("SELECT VERSION()")).scalar())
    except Exception as error:
        print("Connection: FAIL -", type(error).__name__, str(error)[:300])
        return 1

    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    print("Tables    :", ", ".join(sorted(existing)) or "(none)")

    problems = 0
    for table, columns in EXPECTED.items():
        if table not in existing:
            print(f"MISSING TABLE: {table}")
            problems += 1
            continue

        actual = {column["name"] for column in inspector.get_columns(table)}
        missing = [column for column in columns if column not in actual]
        if missing:
            print(f"MISSING COLS : {table} -> {', '.join(missing)}")
            problems += 1
        else:
            print(f"OK           : {table}")

    if problems:
        print(f"\n{problems} schema problem(s). Run database/migrations/*.sql.")
        return 1

    print("\nSchema matches models.py.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
