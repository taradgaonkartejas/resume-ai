"""Plain CRUD for JobMatch (PART-01). Scoring lives in services (Part 3)."""

import uuid

from sqlalchemy import select

from app.models import JobMatch
from app.repositories.base import BaseRepository


class JobMatchRepository(BaseRepository):
    def get(self, match_id: uuid.UUID) -> JobMatch | None:
        return self.db.get(JobMatch, match_id)

    def get_for_posting(
        self, profile_id: uuid.UUID, posting_id: uuid.UUID
    ) -> JobMatch | None:
        return self.db.scalar(
            select(JobMatch).where(
                JobMatch.profile_id == profile_id,
                JobMatch.posting_id == posting_id,
            )
        )

    def list_for_profile(
        self, profile_id: uuid.UUID, statuses: list[str] | None = None, limit: int = 200
    ) -> list[JobMatch]:
        q = select(JobMatch).where(JobMatch.profile_id == profile_id)
        if statuses:
            q = q.where(JobMatch.status.in_(statuses))
        return list(self.db.scalars(q.order_by(JobMatch.score.desc()).limit(limit)))

    def create(
        self, user_id: uuid.UUID, profile_id: uuid.UUID, posting_id: uuid.UUID, **fields
    ) -> JobMatch:
        match = JobMatch(
            user_id=user_id, profile_id=profile_id, posting_id=posting_id, **fields
        )
        self.db.add(match)
        self.db.flush()
        return match
