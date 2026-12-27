"""Owner-eyeball demo seed: one user + the sample resume, parsed for real.

Idempotent by user email; safe to re-run. Pair with part3_eyeball.py:
that script prints scores for the terminal; THIS one populates the running
app so the owner can eyeball the same thing as cards in the Jobs tab.

    python scripts/demo_seed.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.db import SessionLocal, init_db  # SessionLocal is the BOUND factory;
from app.models import Resume, User  # app.db.Session is just the ORM class.
from app.repositories.resume_repository import ResumeRepository
from app.services import parsing

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "Tejas_Resume.docx"
DEMO_EMAIL = "tejas.eyeball@example.com"


def main() -> None:
    init_db()
    db = SessionLocal()

    user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
    if user is None:
        user = User(name="Tejas (eyeball demo)", email=DEMO_EMAIL)
        db.add(user)
        db.flush()
        print(f"created user {user.id}  ({DEMO_EMAIL})")
    else:
        print(f"reusing user {user.id}")

    existing = db.scalar(select(Resume).where(Resume.user_id == user.id))
    if existing is None:
        raw = parsing.extract_text(SAMPLE.name, SAMPLE.read_bytes())
        resume = ResumeRepository(db).create(
            user_id=user.id,
            title="Tejas sample (eyeball)",
            structured_data=parsing.structure_text(raw),
            parse_status="ready",
            parse_note="",
        )
        db.commit()
        print(f"created resume {resume.id} — parse_status=ready")
    else:
        print(f"user already has resume {existing.id}; leaving it alone")

    print("\nNext: open the app preview (port 5173), pick this user in the")
    print("switcher, open the resume, switch to the Jobs tab, Derive, then")
    print("'Find matching jobs'. Eyeball budget: a handful of clicks — Remotive")
    print("asks ~4 calls/day, and each search click is one live call.")


if __name__ == "__main__":
    main()
