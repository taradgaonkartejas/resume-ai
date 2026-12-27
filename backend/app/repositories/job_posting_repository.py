"""Plain CRUD for JobPosting (PART-01). Dedup decisions live in the service."""

import uuid

from sqlalchemy import select

from app.models import JobPosting
from app.repositories.base import BaseRepository


class JobPostingRepository(BaseRepository):
    def get(self, posting_id: uuid.UUID) -> JobPosting | None:
        return self.db.get(JobPosting, posting_id)

    def get_by_source_id(self, source: str, source_job_id: str) -> JobPosting | None:
        """Idempotent re-ingest: same source + same vendor id = same row."""
        return self.db.scalar(
            select(JobPosting).where(
                JobPosting.source == source,
                JobPosting.source_job_id == source_job_id,
            )
        )

    def list_by_apply_url(self, apply_url: str) -> list[JobPosting]:
        """Dedup pass 1 (DESIGN-JOBS §4): identical landing URL."""
        return list(
            self.db.scalars(select(JobPosting).where(JobPosting.apply_url == apply_url))
        )

    def list_by_content_hash(self, content_hash: str) -> list[JobPosting]:
        """Dedup pass 2: same normalised title|company|location."""
        return list(
            self.db.scalars(
                select(JobPosting).where(JobPosting.content_hash == content_hash)
            )
        )

    def create(self, source: str, title: str, url: str, **fields) -> JobPosting:
        posting = JobPosting(source=source, title=title, url=url, **fields)
        self.db.add(posting)
        self.db.flush()
        return posting

    def mark_stale(self, posting: JobPosting) -> JobPosting:
        posting.is_stale = True
        self.db.flush()
        return posting
