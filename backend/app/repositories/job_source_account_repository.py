"""Plain CRUD for SourceAccount (PART-01). Part 8 owns the flow that fills it.

There is no password field on the model, and nothing may be added later
that resembles one — test_no_credential_columns.py polices that forever.
"""

import uuid

from sqlalchemy import select

from app.models import SourceAccount
from app.repositories.base import BaseRepository


class SourceAccountRepository(BaseRepository):
    def get_for_user(self, user_id: uuid.UUID, source: str) -> SourceAccount | None:
        return self.db.scalar(
            select(SourceAccount).where(
                SourceAccount.user_id == user_id,
                SourceAccount.source == source,
            )
        )

    def list_for_user(self, user_id: uuid.UUID) -> list[SourceAccount]:
        return list(
            self.db.scalars(select(SourceAccount).where(SourceAccount.user_id == user_id))
        )

    def create(self, user_id: uuid.UUID, source: str, **fields) -> SourceAccount:
        account = SourceAccount(user_id=user_id, source=source, **fields)
        self.db.add(account)
        self.db.flush()
        return account

    def delete(self, account: SourceAccount) -> None:
        """Disconnect. The caller (Part 8 service) also deletes the stored
        storage_state blob from MinIO — a row delete alone would strand it."""
        self.db.delete(account)
        self.db.flush()
