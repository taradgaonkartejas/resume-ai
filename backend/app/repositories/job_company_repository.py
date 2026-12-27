"""Plain CRUD for the Company ATS registry (PART-01)."""

import uuid

from sqlalchemy import select

from app.models import Company
from app.repositories.base import BaseRepository


class CompanyRepository(BaseRepository):
    def get(self, company_id: uuid.UUID) -> Company | None:
        return self.db.get(Company, company_id)

    def get_by_normalized_name(self, normalized_name: str) -> Company | None:
        """normalized_name is the dedup key (DESIGN-JOBS §4)."""
        return self.db.scalar(
            select(Company).where(Company.normalized_name == normalized_name).limit(1)
        )

    def list_for_crawl(self) -> list[Company]:
        return list(
            self.db.scalars(select(Company).where(Company.crawl_status != "never"))
        )

    def create(self, name: str, normalized_name: str, **fields) -> Company:
        company = Company(name=name, normalized_name=normalized_name, **fields)
        self.db.add(company)
        self.db.flush()
        return company
