"""Plain CRUD for AnswerBankEntry (PART-01).

The provenance rule lives in the model docstring and the Part-6 service,
not here: the model may SELECT an answer and reformat it, never ORIGINATE
one. This repository never logs `value` — CTC rides buckets marked
is_sensitive specifically so a repr can't leak it.
"""

import uuid

from sqlalchemy import select

from app.models import AnswerBankEntry
from app.repositories.base import BaseRepository


class AnswerBankRepository(BaseRepository):
    def get(self, entry_id: uuid.UUID) -> AnswerBankEntry | None:
        return self.db.get(AnswerBankEntry, entry_id)

    def list_for_user(self, user_id: uuid.UUID) -> list[AnswerBankEntry]:
        return list(
            self.db.scalars(
                select(AnswerBankEntry)
                .where(AnswerBankEntry.user_id == user_id)
                .order_by(AnswerBankEntry.key)
            )
        )

    def get_by_key(self, user_id: uuid.UUID, key: str) -> AnswerBankEntry | None:
        return self.db.scalar(
            select(AnswerBankEntry).where(
                AnswerBankEntry.user_id == user_id,
                AnswerBankEntry.key == key,
            )
        )

    def create(
        self, user_id: uuid.UUID, key: str, value: str, **fields
    ) -> AnswerBankEntry:
        entry = AnswerBankEntry(user_id=user_id, key=key, value=value, **fields)
        self.db.add(entry)
        self.db.flush()
        return entry

    def delete(self, entry: AnswerBankEntry) -> None:
        self.db.delete(entry)
        self.db.flush()
