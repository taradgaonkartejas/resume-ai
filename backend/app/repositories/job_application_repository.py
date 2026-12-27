"""Plain CRUD for Application + its append-only event trail (PART-01).

The double-apply guard is TWO layers on purpose: the unique index makes it
structurally impossible; the `get_for_posting` lookup turns that 500-wards
IntegrityError into a 409 the UX can translate. Neither is redundant.
"""

import uuid

from sqlalchemy import select

from app.models import Application, ApplicationEvent
from app.repositories.base import BaseRepository


class ApplicationRepository(BaseRepository):
    def get(self, application_id: uuid.UUID) -> Application | None:
        return self.db.get(Application, application_id)

    def get_for_posting(
        self, user_id: uuid.UUID, posting_id: uuid.UUID
    ) -> Application | None:
        return self.db.scalar(
            select(Application).where(
                Application.user_id == user_id,
                Application.posting_id == posting_id,
            )
        )

    def list_for_user(
        self, user_id: uuid.UUID, statuses: list[str] | None = None, limit: int = 200
    ) -> list[Application]:
        q = select(Application).where(Application.user_id == user_id)
        if statuses:
            q = q.where(Application.status.in_(statuses))
        return list(self.db.scalars(q.order_by(Application.updated_at.desc()).limit(limit)))

    def count_submitted_today(self, user_id: uuid.UUID, since) -> int:
        """The daily budget's read side (DESIGN-JOBS §7): the governor counts
        with this before approving; MAX_APPLICATIONS_PER_DAY is the outer
        bound, Tier C services clamp lower."""
        q = (
            select(Application.id)
            .where(
                Application.user_id == user_id,
                Application.submitted_at.is_not(None),
                Application.submitted_at >= since,
            )
        )
        return len(list(self.db.scalars(q)))

    def create(
        self, user_id: uuid.UUID, posting_id: uuid.UUID, **fields
    ) -> Application:
        application = Application(user_id=user_id, posting_id=posting_id, **fields)
        self.db.add(application)
        self.db.flush()
        return application


class ApplicationEventRepository(BaseRepository):
    """Append-only by construction: there is intentionally no update method,
    mirroring AgentRun's role — 'why did this fail' must stay answerable."""

    def list_for_application(self, application_id: uuid.UUID) -> list[ApplicationEvent]:
        return list(
            self.db.scalars(
                select(ApplicationEvent)
                .where(ApplicationEvent.application_id == application_id)
                .order_by(ApplicationEvent.at)
            )
        )

    def append(
        self,
        application_id: uuid.UUID,
        kind: str,
        detail: dict | None = None,
        screenshot_key: str = "",
    ) -> ApplicationEvent:
        event = ApplicationEvent(
            application_id=application_id,
            kind=kind,
            detail=detail or {},
            screenshot_key=screenshot_key,
        )
        self.db.add(event)
        self.db.flush()
        return event
