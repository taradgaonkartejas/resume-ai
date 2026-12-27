"""PART-03 done-when #1: search from the sample resume, ONE live Remotive
call (its ToS allows ~4/day — this script is that call, never a loop),
top matches printed for the owner's eyeball BEFORE Part 4 starts.

Runs the REAL derive path (parse → rules → profile rows) against throwaway
SQLite so nothing here is a reimplementation of production logic, and then
scores raw postings duck-typed onto the ORM shape the scorer reads.

    python scripts/part3_eyeball.py
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.jobs.adapters.remotive import RemotiveAdapter
from app.models import Base
from app.repositories.job_profile_repository import JobSearchProfileRepository
from app.repositories.resume_repository import ResumeRepository
from app.services import parsing
from app.services.job_match_service import filter_and_score
from app.services.job_profile_service import JobProfileService

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "Tejas_Resume.docx"


def as_orm_shape(raw) -> SimpleNamespace:
    """RawPosting → the exact attributes job_match_service.score() reads."""
    return SimpleNamespace(
        title=raw.title,
        description_text=raw.description_text,
        company_name_raw=raw.company,
        location=raw.location,
        remote_type=raw.remote_type,
    )


def main() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = Session(engine)

    raw_text = parsing.extract_text(SAMPLE.name, SAMPLE.read_bytes())
    user_id = uuid.uuid4()
    resume = ResumeRepository(db).create(
        user_id=user_id,
        title="Tejas eyeball",
        structured_data=parsing.structure_text(raw_text),
        parse_status="ready",
    )
    db.commit()  # requests own commits in prod; scripts behave like routes

    profile = JobProfileService(
        JobSearchProfileRepository(db), ResumeRepository(db)
    ).derive(resume.id, user_id)
    db.commit()

    postings = [as_orm_shape(r) for r in RemotiveAdapter().search(profile, None)]
    decisions = filter_and_score(profile, postings)

    print(f"profile titles      : {profile.titles}")
    print(f"must_have (top)     : {profile.must_have_skills[:8]}")
    print(f"remote_pref         : {profile.remote_pref}")
    print(f"fetched {len(postings)}, survived exclusions {len(decisions)}\n")

    print(f"{'score':>5}  {'title':<42} {'company':<22} {'location':<18} keywords")
    print("-" * 108)
    for d in decisions[:15]:
        p = d.posting
        print(
            f"{d.score:>5}  {(p.title or '')[:41]:<42} "
            f"{(p.company_name_raw or '')[:21]:<22} "
            f"{(p.location or '')[:17]:<18} "
            f"{', '.join(d.matched_keywords[:4]) or '-'}"
        )
    if decisions:
        print("\nbreakdown of the top row:", decisions[0].score_breakdown)


if __name__ == "__main__":
    main()
