import uuid
from datetime import UTC, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import settings
from app.db import Base

# JSONB on Postgres, JSON on SQLite — one model, both backends.
JSONType = JSONB().with_variant(JSON(), "sqlite")
# VECTOR(n) on Postgres (indexable by ivfflat/hnsw), JSON list on SQLite.
EmbeddingType = Vector(settings.embedding_dim).with_variant(JSON(), "sqlite")


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


def _now() -> datetime:
    return datetime.now(UTC)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(120), default="")
    avatar_color: Mapped[str] = mapped_column(String(20), default="#2563eb")
    chat_tokens_left: Mapped[int] = mapped_column(Integer, default=25)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    resumes: Mapped[list["Resume"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Template(Base):
    __tablename__ = "templates"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(300), default="")
    design_tokens: Mapped[dict] = mapped_column(JSONType, default=dict)


class Resume(Base):
    __tablename__ = "resumes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    structured_data: Mapped[dict] = mapped_column(JSONType, default=dict)
    raw_text: Mapped[str] = mapped_column(Text, default="")
    storage_key: Mapped[str] = mapped_column(String(400), default="")
    parse_status: Mapped[str] = mapped_column(String(20), default="pending")
    parse_note: Mapped[str] = mapped_column(Text, default="")
    # Facts about the UPLOADED ORIGINAL that are destroyed by parsing: image
    # count, table count, text found in the page's header band, distinct font
    # count, detected column count. PLAN-ATS-COMPAT's document-level checks
    # need them and cannot recover them from structured_data, because
    # structured_data is precisely the thing that survived.
    #
    # ONE JSON column rather than five scalars, deliberately. The analysis
    # commentary shipped three features with no migration by riding in
    # `AnalysisReport.trace`, a JSONType blob; the sixth fact this grows will
    # cost nothing. Five typed columns would buy query-ability nobody needs
    # (these are read for one resume at a time, never filtered on) at the
    # price of a reset per fact.
    parse_facts: Mapped[dict] = mapped_column(JSONType, default=dict)
    template_key: Mapped[str] = mapped_column(
        String(40), ForeignKey("templates.key"), default="modern"
    )
    # "base" = uploaded or created directly; "tailored" = forked for a job.
    # Drives the All / Base / Tailored tabs in the library.
    kind: Mapped[str] = mapped_column(String(20), default="base", index=True)
    # Provenance. SET NULL, not CASCADE: deleting a base resume must never
    # silently delete the tailored versions the user already sent to employers.
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True
    )
    # Denormalised JD label ("Senior Engineer at Cognizant") for the card
    # subtitle. Joining sessions -> job_descriptions for every row of a list
    # view is a lot of machinery for one string.
    tailored_for: Mapped[str] = mapped_column(String(200), default="")
    version_cursor: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )

    user: Mapped["User"] = relationship(back_populates="resumes")
    versions: Mapped[list["ResumeVersion"]] = relationship(
        back_populates="resume", cascade="all, delete-orphan"
    )
    analyses: Mapped[list["AnalysisReport"]] = relationship(
        back_populates="resume", cascade="all, delete-orphan"
    )
    sessions: Mapped[list["TailoringSession"]] = relationship(
        back_populates="resume", cascade="all, delete-orphan"
    )
    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="resume", cascade="all, delete-orphan"
    )


class ResumeVersion(Base):
    __tablename__ = "resume_versions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    resume_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("resumes.id", ondelete="CASCADE"), index=True
    )
    seq: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSONType, default=dict)
    change_source: Mapped[str] = mapped_column(String(40), default="manual")
    label: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    resume: Mapped["Resume"] = relationship(back_populates="versions")

    __table_args__ = (
        Index("ux_resume_versions_seq", "resume_id", "seq", unique=True),
    )


class AnalysisReport(Base):
    __tablename__ = "analysis_reports"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    resume_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("resumes.id", ondelete="CASCADE"), index=True
    )
    overall_score: Mapped[int] = mapped_column(Integer, default=0)
    category_scores: Mapped[dict] = mapped_column(JSONType, default=dict)
    role_tags: Mapped[list] = mapped_column(JSONType, default=list)
    trace: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    resume: Mapped["Resume"] = relationship(back_populates="analyses")


class JobDescription(Base):
    __tablename__ = "job_descriptions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    extracted_keywords: Mapped[list] = mapped_column(JSONType, default=list)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TailoringSession(Base):
    __tablename__ = "tailoring_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    resume_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("resumes.id", ondelete="CASCADE"), index=True
    )
    job_description_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("job_descriptions.id", ondelete="CASCADE")
    )
    match_percent: Mapped[float] = mapped_column(Float, default=0.0)
    baseline_percent: Mapped[float] = mapped_column(Float, default=0.0)
    matched_keywords: Mapped[list] = mapped_column(JSONType, default=list)
    gap_keywords: Mapped[list] = mapped_column(JSONType, default=list)
    all_keywords: Mapped[list] = mapped_column(JSONType, default=list)
    thread_id: Mapped[str] = mapped_column(String(80), default="")
    graph_state: Mapped[str] = mapped_column(String(40), default="created")
    trace: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    resume: Mapped["Resume"] = relationship(back_populates="sessions")
    job_description: Mapped["JobDescription"] = relationship()
    suggestions: Mapped[list["Suggestion"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class Suggestion(Base):
    __tablename__ = "suggestions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tailoring_sessions.id", ondelete="CASCADE"),
        nullable=True, index=True,
    )
    resume_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("resumes.id", ondelete="CASCADE"), index=True
    )
    origin: Mapped[str] = mapped_column(String(20), default="tailor")
    section: Mapped[str] = mapped_column(String(40), default="")
    target_ref: Mapped[str] = mapped_column(String(80), default="")
    placement: Mapped[str] = mapped_column(String(200), default="")
    original_text: Mapped[str] = mapped_column(Text, default="")
    suggested_text: Mapped[str] = mapped_column(Text, default="")
    edited_text: Mapped[str] = mapped_column(Text, default="")
    keywords: Mapped[list] = mapped_column(JSONType, default=list)
    reasoning: Mapped[str] = mapped_column(Text, default="")
    # pending | accepted | rejected | needs_input
    #
    # `needs_input` is a QUESTION, not a draft: suggested_text is "" and the
    # draft is written only after the answer arrives, because the answer is an
    # input to it. It is deliberately NOT in TERMINAL -- a question is a state
    # the user can still act on.
    status: Mapped[str] = mapped_column(String(20), default="pending")
    # Supported by text ALREADY IN THE RESUME. Stays narrow on purpose: a
    # user-attested fact is a different provenance and gets `attested` below.
    # Widening this to mean "trustworthy" would make the flag lie to the
    # critic path, which is the one reader that must not be lied to.
    grounded: Mapped[bool] = mapped_column(Boolean, default=True)

    # --- clarifying-question flow (PLAN-8 Inc 6) ---
    # Stored, not recomputed, so the answer can always be read next to the
    # exact question it was given for.
    question: Mapped[str] = mapped_column(Text, default="")
    # What the user typed, VERBATIM. Never normalised, never paraphrased by a
    # model: this is the audit record of the attestation, and a paraphrase
    # stops being evidence of what the user actually said.
    answer: Mapped[str] = mapped_column(Text, default="")
    # True once this rests on a fact the user supplied rather than on resume
    # text. The provenance question -- "did this sentence come from the
    # resume, or from a box someone typed into?" -- must stay answerable from
    # the row after acceptance.
    attested: Mapped[bool] = mapped_column(Boolean, default=False)
    # Whether a bare "Yes" is enough. False for plain tool familiarity (a
    # skills-list entry claims no employer, no duration, no outcome); True
    # when the job description attaches a duration to the keyword, because
    # "yes" to "3+ years of X" is an attestation the user has not actually
    # made.
    requires_text: Mapped[bool] = mapped_column(Boolean, default=False)

    critic_notes: Mapped[str] = mapped_column(Text, default="")
    revisions: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    session: Mapped["TailoringSession"] = relationship(back_populates="suggestions")

    __table_args__ = (
        Index("ix_suggestions_session_status", "session_id", "status"),
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    resume_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("resumes.id", ondelete="CASCADE"), index=True
    )
    #: "user" | "assistant" | "event".
    #:
    #: `event` records something that happened in ANOTHER pane -- a Fix with
    #: AI draft, an accepted suggestion, a score move -- so the transcript is
    #: a log as well as an input. It is deliberately not "assistant":
    #: ChatPane's standing rule is that chat never edits the resume and the
    #: assistant must never claim it applied a change. An event says "this
    #: happened", not "I did this".
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    suggestion_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    #: Structured payload for `event` rows: {"kind", "target_ref", "score_before",
    #: "score_after", ...}. Kept OUT of `content` because the LLM history
    #: builder replays `content` into the prompt, and JSON there would be fed
    #: to the model as if it were conversation.
    meta: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    resume: Mapped["Resume"] = relationship(back_populates="messages")

    __table_args__ = (
        Index("ix_chat_messages_resume_created", "resume_id", "created_at"),
    )


class VectorDoc(Base):
    __tablename__ = "vector_docs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    # NULL for global corpora (skill_taxonomy, ats_rules).
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    corpus: Mapped[str] = mapped_column(String(40), index=True)
    # Not a FK: global rows have no resume.
    resume_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    target_ref: Mapped[str] = mapped_column(String(80), default="")
    placement: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text)
    doc_metadata: Mapped[dict] = mapped_column(JSONType, default=dict)
    embedding: Mapped[list] = mapped_column(EmbeddingType)

    __table_args__ = (
        CheckConstraint(
            "(corpus IN ('skill_taxonomy','ats_rules') AND user_id IS NULL)"
            " OR (corpus NOT IN ('skill_taxonomy','ats_rules') AND user_id IS NOT NULL)",
            name="ck_vector_docs_scope",
        ),
        Index("ix_vector_docs_scope", "user_id", "corpus"),
    )


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    thread_id: Mapped[str] = mapped_column(String(80), default="")
    agent: Mapped[str] = mapped_column(String(40))
    task: Mapped[str] = mapped_column(String(80), default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(20), default="ok")
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    __table_args__ = (Index("ix_agent_runs_user_thread", "user_id", "thread_id"),)


# ---------------------------------------------------------------------------
# Job Discovery & Auto-Apply (DESIGN-JOBS.md §4, §7, §10).
#
# Everything below is deliberately INERT: schema plus flags, no services or
# routers (docs/jobs/steps/PART-01.md). The two tables whose shape carries a
# design decision — AnswerBankEntry and SourceAccount — keep the design's
# own docstrings so the reasoning survives next to the columns it protects.
# ---------------------------------------------------------------------------


class JobSearchProfile(Base):
    """What to look for, DERIVED from a resume but editable.

    Generated once from structured_data, then owned by the user. Kept separate
    from Resume because the search you want is not always the resume you have:
    a backend engineer may be hunting platform roles. Regenerating must never
    silently discard the user's edits -- hence `is_user_edited`.
    """

    __tablename__ = "job_search_profiles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # Nullable + SET NULL: the search survives the resume it was derived from.
    resume_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True
    )
    titles: Mapped[list] = mapped_column(JSONType, default=list)
    must_have_skills: Mapped[list] = mapped_column(JSONType, default=list)
    nice_to_have_skills: Mapped[list] = mapped_column(JSONType, default=list)
    locations: Mapped[list] = mapped_column(JSONType, default=list)
    remote_pref: Mapped[str] = mapped_column(String(20), default="any")
    min_salary: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="INR")
    experience_years: Mapped[float] = mapped_column(Float, default=0.0)
    exclude_companies: Mapped[list] = mapped_column(JSONType, default=list)
    exclude_keywords: Mapped[list] = mapped_column(JSONType, default=list)
    is_user_edited: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class Company(Base):
    """ATS registry. This is what makes Tier A crawlable at all."""

    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200), index=True)
    website: Mapped[str] = mapped_column(String(400), default="")
    careers_url: Mapped[str] = mapped_column(String(400), default="")
    ats_vendor: Mapped[str] = mapped_column(String(40), default="")
    # Public board token for the vendor's endpoint (e.g. "acme" in
    # boards.greenhouse.io/acme) — a locator, NOT a credential.
    ats_token: Mapped[str] = mapped_column(String(120), default="")
    last_crawled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    crawl_status: Mapped[str] = mapped_column(String(20), default="never")


class JobPosting(Base):
    """One posting, canonical. NOT one row per source — see dedup in §4."""

    __tablename__ = "job_postings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    source: Mapped[str] = mapped_column(String(40))
    source_job_id: Mapped[str] = mapped_column(String(120), default="")
    url: Mapped[str] = mapped_column(String(600))
    apply_url: Mapped[str] = mapped_column(String(600), default="")
    apply_kind: Mapped[str] = mapped_column(String(20), default="unknown")
    ats_vendor: Mapped[str] = mapped_column(String(40), default="")
    title: Mapped[str] = mapped_column(String(240))
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("companies.id", ondelete="SET NULL"), nullable=True
    )
    company_name_raw: Mapped[str] = mapped_column(String(240), default="")
    location: Mapped[str] = mapped_column(String(200), default="")
    remote_type: Mapped[str] = mapped_column(String(20), default="")
    description_text: Mapped[str] = mapped_column(Text, default="")
    description_html: Mapped[str] = mapped_column(Text, default="")
    salary_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_currency: Mapped[str] = mapped_column(String(8), default="")
    salary_is_predicted: Mapped[bool] = mapped_column(Boolean, default=False)
    posted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    content_hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    # Dedup pass 3 (§4: pgvector cosine > 0.93 on the description embedding,
    # same company) needs somewhere to live; nullable so the column costs
    # nothing until Part 4 starts filling it, and every durable shape lands
    # in the one Part-1 migration rather than a follow-up.
    description_embedding: Mapped[list | None] = mapped_column(
        EmbeddingType, nullable=True
    )
    # Provenance after merge: which sources this canonical row was seen on.
    seen_on: Mapped[list] = mapped_column(JSONType, default=list)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )
    is_stale: Mapped[bool] = mapped_column(Boolean, default=False)

    matches: Mapped[list["JobMatch"]] = relationship(
        back_populates="posting", cascade="all, delete-orphan"
    )

    __table_args__ = (
        # Same job ID from the same source twice = one row, updated.
        Index("ix_job_postings_source_job", "source", "source_job_id", unique=True),
    )


class JobMatch(Base):
    """profile x posting. Reuses the tailoring keyword machinery."""

    __tablename__ = "job_matches"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("job_search_profiles.id", ondelete="CASCADE"), index=True
    )
    posting_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("job_postings.id", ondelete="CASCADE"), index=True
    )
    score: Mapped[int] = mapped_column(Integer, default=0)  # RULE ENGINE, not the LLM
    score_breakdown: Mapped[dict] = mapped_column(JSONType, default=dict)
    matched_keywords: Mapped[list] = mapped_column(JSONType, default=list)
    gap_keywords: Mapped[list] = mapped_column(JSONType, default=list)
    # The LLM writes THIS field, never the number (DESIGN-JOBS §5).
    reasoning: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(
        String(20), default="new", index=True
    )  # new | shortlisted | dismissed | queued | applied
    dismissed_reason: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )

    posting: Mapped["JobPosting"] = relationship(back_populates="matches")

    __table_args__ = (
        Index("ix_job_matches_profile_posting", "profile_id", "posting_id", unique=True),
    )


class Application(Base):
    """The state machine. One row per (user, posting) — unique index.

    State machine in DESIGN-JOBS §4. `awaiting_review` and `needs_input` are
    durable graph interrupts, not polling states; `blocked` is
    terminal-until-user-acts: a CAPTCHA is never retried automatically and
    never solved (§7).
    """

    __tablename__ = "applications"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # NO CASCADE here (PART-01 don't): a stale posting must never delete the
    # record that you applied to it — same reasoning as DESIGN.md §4.2.1.
    posting_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("job_postings.id", ondelete="RESTRICT"), index=True
    )
    match_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("job_matches.id", ondelete="SET NULL"), nullable=True
    )
    # The TAILORED FORK actually sent (Part 6 forks, never edits in place).
    resume_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True
    )
    tailoring_session_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tailoring_sessions.id", ondelete="SET NULL"), nullable=True
    )
    cover_letter: Mapped[str] = mapped_column(Text, default="")
    # [{question, answer, source: bank|user|skipped}] — never source: model.
    answers: Mapped[list] = mapped_column(JSONType, default=list)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    confirmation_ref: Mapped[str] = mapped_column(String(200), default="")
    evidence_keys: Mapped[list] = mapped_column(JSONType, default=list)
    failure_reason: Mapped[str] = mapped_column(Text, default="")
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )

    events: Mapped[list["ApplicationEvent"]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )

    __table_args__ = (
        # Double-applying is structurally impossible, not a service-layer
        # convention (PART-01 done-when).
        Index("ix_applications_user_posting", "user_id", "posting_id", unique=True),
    )


class ApplicationEvent(Base):
    """Append-only. Mirrors AgentRun's role: makes 'why did this fail' answerable."""

    __tablename__ = "application_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    application_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("applications.id", ondelete="CASCADE"), index=True
    )
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    kind: Mapped[str] = mapped_column(String(40))
    detail: Mapped[dict] = mapped_column(JSONType, default=dict)
    screenshot_key: Mapped[str] = mapped_column(String(400), default="")

    application: Mapped["Application"] = relationship(back_populates="events")


class AnswerBankEntry(Base):
    """The answer bank — why the model must never guess (DESIGN-JOBS §7).

    The matching rule is load-bearing: the model may SELECT an answer from
    the bank and reformat it to the field's type. It may never ORIGINATE
    one. A question with no bank match interrupts the graph and asks.
    """

    __tablename__ = "answer_bank"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    key: Mapped[str] = mapped_column(String(60), index=True)
    question_patterns: Mapped[list] = mapped_column(JSONType, default=list)
    # VERBATIM as the user typed it — reformatting is an engine concern only.
    value: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(20), default="text")
    attested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # CTC et al.: masked in the UI, handled by the form-fill engine only,
    # NEVER placed in an LLM prompt (README decision 5).
    is_sensitive: Mapped[bool] = mapped_column(Boolean, default=False)


class SourceAccount(Base):
    """Per user, per source. There is deliberately NO password column.

    A password column would be read by the browser engine on every run,
    which means it must be decryptable at rest by the running process -- at
    which point 'encrypted' buys nothing against the realistic threat (this
    repo has no auth; see DESIGN.md §12). A session cookie expires on its
    own and can be revoked from the provider's side. A password cannot. The
    asymmetry is the whole argument.
    """

    __tablename__ = "source_accounts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    source: Mapped[str] = mapped_column(String(40))  # linkedin | naukri | ...
    auth_kind: Mapped[str] = mapped_column(String(20), default="none")
    profile_dir: Mapped[str] = mapped_column(String(400), default="")
    # MinIO key of the ENCRYPTED Playwright storage_state.json. A key, never
    # the value: the blob lives in object storage because it can be large.
    session_state_key: Mapped[str] = mapped_column(String(400), default="")
    status: Mapped[str] = mapped_column(
        String(20), default="never", index=True
    )  # connected | expired | blocked | never
    last_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    session_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    daily_budget_used: Mapped[int] = mapped_column(Integer, default=0)
    budget_reset_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # §7 consent: accepted once, stored with its timestamp, on the record.
    consent_accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        Index("ix_source_accounts_user_source", "user_id", "source", unique=True),
    )


class JobRun(Base):
    """The durable queue + poll record (DESIGN-JOBS §10, §8).

    Durable state lives in `applications.status` and THIS table. A worker
    polls Postgres with SELECT ... FOR UPDATE SKIP LOCKED; Redis is only a
    wake-up nudge (may be down: at most ~5 s of latency). Reconciler
    re-queues rows stuck in `running` past `heartbeat_at`'s timeout.

    The frontend polls GET /api/job-runs/{run_id} — returned fields are
    `counts_per_source` and `errors`; search (Part 4) and apply (Part 6)
    reuse this one runner shape, mirroring how `parse_status` already works
    on Resume rather than inventing a second polling pattern.
    """

    __tablename__ = "job_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20))  # search | apply
    # queued | running | done | failed — claimed via SKIP LOCKED (Part 4).
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    # What to run: {"profile_id": ...} for search, {"application_id": ...}
    # for apply. JSONType so the two kinds share one table — the alternative,
    # two queues, buys type purity at twice the polling code.
    payload: Mapped[dict] = mapped_column(JSONType, default=dict)
    counts_per_source: Mapped[dict] = mapped_column(JSONType, default=dict)
    errors: Mapped[list] = mapped_column(JSONType, default=list)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )
