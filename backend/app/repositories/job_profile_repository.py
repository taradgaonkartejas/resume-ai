"""Plain CRUD for JobSearchProfile (PART-01). Rules live in services, later."""

import uuid

from sqlalchemy import select

from app.models import JobSearchProfile
from app.repositories.base import BaseRepository


class JobSearchProfileRepository(BaseRepository):
    def get(self, profile_id: uuid.UUID) -> JobSearchProfile | None:
        return self.db.get(JobSearchProfile, profile_id)

    def get_for_resume(self, user_id: uuid.UUID, resume_id: uuid.UUID) -> JobSearchProfile | None:
        """The resume's profile — the OLDEST if a race ever left several.
        Without an order this returned an arbitrary row, so the feed could
        switch between duplicate profiles from one request to the next."""
        return self.db.scalar(
            select(JobSearchProfile)
            .where(
                JobSearchProfile.user_id == user_id,
                JobSearchProfile.resume_id == resume_id,
            )
            .order_by(JobSearchProfile.created_at.asc(), JobSearchProfile.id.asc())
            .limit(1)
        )

    def list_for_resume(self, user_id: uuid.UUID, resume_id: uuid.UUID) -> list[JobSearchProfile]:
        return list(
            self.db.scalars(
                select(JobSearchProfile)
                .where(
                    JobSearchProfile.user_id == user_id,
                    JobSearchProfile.resume_id == resume_id,
                )
                .order_by(JobSearchProfile.created_at.asc(), JobSearchProfile.id.asc())
            )
        )

    def list_active(self) -> list[JobSearchProfile]:
        """The nightly crawl's driving query (Part 4)."""
        return list(
            self.db.scalars(
                select(JobSearchProfile).where(JobSearchProfile.is_active.is_(True))
            )
        )

    def list_for_user(self, user_id: uuid.UUID) -> list[JobSearchProfile]:
        return list(
            self.db.scalars(
                select(JobSearchProfile)
                .where(JobSearchProfile.user_id == user_id)
                .order_by(JobSearchProfile.updated_at.desc())
            )
        )

    def create(
        self, user_id: uuid.UUID, resume_id: uuid.UUID | None = None, **fields
    ) -> JobSearchProfile:
        profile = JobSearchProfile(user_id=user_id, resume_id=resume_id, **fields)
        self.db.add(profile)
        self.db.flush()
        return profile
