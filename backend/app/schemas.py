import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

ORM = ConfigDict(from_attributes=True)


# ---------- users / templates ----------
class UserOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    email: str
    name: str
    title: str
    avatar_color: str
    chat_tokens_left: int


class TemplateOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    key: str
    name: str
    description: str
    design_tokens: dict = Field(default_factory=dict)


# ---------- resumes ----------
class ResumeOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    structured_data: dict = Field(default_factory=dict)
    storage_key: str
    parse_status: str
    parse_note: str
    template_key: str
    kind: str = "base"
    parent_id: uuid.UUID | None = None
    tailored_for: str = ""
    version_cursor: int
    updated_at: datetime


class ResumeSummaryOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    title: str
    template_key: str
    parse_status: str
    kind: str = "base"
    parent_id: uuid.UUID | None = None
    tailored_for: str = ""
    version_cursor: int
    updated_at: datetime
    # Latest analysis score, or None when never analysed. None is NOT 0:
    # a card showing 0% would read as a terrible resume rather than an
    # unmeasured one.
    overall_score: int | None = None
    # Enough content to render the card thumbnail without a fetch per card.
    structured_data: dict = Field(default_factory=dict)


class ResumeForkIn(BaseModel):
    title: str = ""
    tailored_for: str = ""


class ResumeRenameIn(BaseModel):
    title: str


class ResumeCreateIn(BaseModel):
    title: str = "Untitled resume"


class ResumeDataIn(BaseModel):
    structured_data: dict


class TemplateIn(BaseModel):
    template_key: str


class ParseStatusOut(BaseModel):
    resume_id: str
    parse_status: str
    parse_note: str
    #: Advisories about the UPLOADED FILE's machine-readability.
    #:
    #: Distinct from `parse_note`, which reports that reading FAILED. These
    #: accompany a successful parse and say the reading may have been shaky
    #: -- two columns, a scan, a heading we did not recognise. Advisory
    #: only: none of them is a scored finding.
    parse_advisories: list[str] = []


# ---------- analysis ----------
class AtsExpansionOut(BaseModel):
    acronym: str = ""
    expanded: str = ""


class AtsReviewOut(BaseModel):
    """Advisory machine-readability notes. Never affects the score."""

    expansions: list[AtsExpansionOut] = Field(default_factory=list)
    note: str = ""


class CommentaryOut(BaseModel):
    headline: str = ""
    category_notes: dict = Field(default_factory=dict)


class AnalysisOut(BaseModel):
    """The analysis result as the client sees it.

    `trace` is carried but excluded: it holds node names, model ids and
    latencies, which are operator data rather than user data. What the user
    is owed is the prose those nodes produced -- the ScoringAgent headline
    and the ATS review -- so those are lifted out as first-class fields.

    They were previously computed, persisted and then never returned by any
    endpoint, which made the whole LLM commentary layer write-only: it cost a
    model call per analysis and nobody could read the result.
    """

    model_config = ORM
    id: uuid.UUID
    resume_id: uuid.UUID
    # Recomputed from the CURRENT structured_data on every read, not read
    # back from the stored row -- see AnalysisService.latest(). `created_at`
    # therefore dates the prose below, not these numbers.
    overall_score: int
    category_scores: dict = Field(default_factory=dict)
    role_tags: list = Field(default_factory=list)
    trace: dict = Field(default_factory=dict, exclude=True)
    created_at: datetime
    # True when the resume changed after the prose was written. Mirrors
    # AnalysisStepsOut.commentary_stale so both screens stamp it the same way.
    commentary_stale: bool = False

    @computed_field  # type: ignore[prop-decorator]
    @property
    def commentary(self) -> CommentaryOut:
        raw = self.trace.get("commentary") or {}
        return CommentaryOut.model_validate(raw if isinstance(raw, dict) else {})

    @computed_field  # type: ignore[prop-decorator]
    @property
    def ats_review(self) -> AtsReviewOut:
        raw = self.trace.get("ats_review") or {}
        return AtsReviewOut.model_validate(raw if isinstance(raw, dict) else {})


# ---------- guided step editor ----------
class FindingOut(BaseModel):
    """One actionable recommendation.

    `points` is a promise: fixing this raises overall_score by exactly that
    much (tests/test_findings.py enforces it).
    """

    id: str
    category: str
    target_ref: str
    severity: str
    points: int
    message: str
    fix_hint: str
    action: str = ""
    meta: dict = Field(default_factory=dict)


class StepOut(BaseModel):
    id: str
    index: int
    title: str
    description: str
    score: int
    max: int
    points_available: int
    finding_count: int
    status: str
    #: Advisory (0-point) gate steps — the contact knockout filter and the
    #: pass/fail format parser blocker, 2026-10-25 ruling. Findings yes,
    #: points no.
    advisory: bool = False
    findings: list[FindingOut] = Field(default_factory=list)


class AnalysisStepsOut(BaseModel):
    resume_id: uuid.UUID
    overall_score: int
    max_score: int
    points_available: int
    steps: list[StepOut] = Field(default_factory=list)

    # The ScoringAgent's prose, carried alongside the live steps. Already
    # generated and persisted on every analysis; until now no screen read it.
    commentary: CommentaryOut = Field(default_factory=CommentaryOut)
    # True when the resume has changed since that prose was written. The
    # steps beside it are recomputed live, so the two CAN disagree, and the
    # UI must be able to say so rather than presenting stale prose as fact.
    commentary_stale: bool = False


# ---------- tailoring ----------
class TailorIn(BaseModel):
    jd_title: str = ""
    jd_content: str
    # Tailoring edits the resume IN PLACE so the Analysis and Tailor tabs
    # always describe the same document.
    #
    # This used to default to True. Forking produced a child row, the
    # session pointed at the child, and the two tabs silently edited
    # DIFFERENT resumes: accept a suggestion in Tailor and Analysis would
    # go on showing the untouched original. Opt in per request to keep a
    # pristine base alongside per-job variants.
    fork: bool = False


class TailorSessionOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    resume_id: uuid.UUID
    job_description_id: uuid.UUID
    match_percent: float
    baseline_percent: float
    matched_keywords: list = Field(default_factory=list)
    gap_keywords: list = Field(default_factory=list)
    thread_id: str
    graph_state: str
    created_at: datetime


class SuggestionOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    session_id: uuid.UUID | None = None
    resume_id: uuid.UUID
    origin: str
    section: str
    target_ref: str
    placement: str
    original_text: str
    suggested_text: str
    edited_text: str
    keywords: list = Field(default_factory=list)
    reasoning: str
    status: str
    grounded: bool
    critic_notes: str
    revisions: int

    # --- clarifying-question flow ---
    # `question` is non-empty only on a needs_input card. `attested` stays
    # True after answering, which is how the UI keeps showing "you told us
    # this" on a card whose status has moved on to pending.
    question: str = ""
    answer: str = ""
    attested: bool = False
    requires_text: bool = False

    # What accepting this would do to the RESUME score -- the same currency
    # the Analysis tab prints on its cards, so the two tabs can be compared.
    #
    # Deterministic and free: apply the patch to a copy, rescore with the
    # same rule engine the UI shows, subtract. `introduced_findings` was
    # already computing the patched score during review and throwing the
    # number away.
    #
    # Usually 0 -- a keyword swap that neither helps nor hurts the rule
    # engine is the common case, and saying "no score change" is more
    # honest than hiding the field. It should never be negative: the
    # review gate rejects any draft that introduces a finding, and
    # `Delta score == points` holds, so a negative here means that gate has
    # a hole. Surfaced rather than clamped, so the hole would be visible.
    score_delta: int = 0

    # True when the resume text this was written against has since changed.
    #
    # `act()` already blocks applying one of these -- it would overwrite newer
    # work -- but it blocks at click time, after the user has read the card
    # and decided. Surfacing it on the card turns a 409 into a state the UI
    # can show. Only ever true for pending suggestions.
    is_stale: bool = False


class SuggestionBuckets(BaseModel):
    active: list[SuggestionOut]
    matched: list[SuggestionOut]
    rejected: list[SuggestionOut]


class RewriteRequest(BaseModel):
    """Body for POST /resumes/{id}/sections/{ref}/rewrite. All optional."""

    finding_id: str = ""
    # Supersede the existing pending draft for this ref instead of returning it.
    regenerate: bool = False


class SuggestionAnswer(BaseModel):
    """Answering a clarifying question.

    Two fields because the reference offers two affordances and they attest
    different amounts. `answer` is the user's own sentence. `confirmed` is
    the bare Yes button, which is accepted ONLY on a question with no
    duration attached -- see Suggestion.requires_text.
    """

    answer: str = ""
    confirmed: bool = False


class SuggestionAction(BaseModel):
    action: Literal["accept", "reject", "edit"]
    edited_text: str | None = None


# ---------- chat ----------
class ChatMessageOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    resume_id: uuid.UUID
    #: "user" | "assistant" | "event" -- see models.ChatMessage.role.
    role: str
    content: str
    suggestion_id: uuid.UUID | None = None
    #: Structured payload for `event` rows; empty for conversation turns.
    meta: dict = Field(default_factory=dict)
    created_at: datetime


class ChatHistoryOut(BaseModel):
    messages: list[ChatMessageOut]
    quick_actions: list[str]
    tokens_left: int


class ChatIn(BaseModel):
    content: str


class ChatReplyOut(BaseModel):
    message: ChatMessageOut
    suggestion: SuggestionOut | None = None
    tokens_left: int


# ---------- versions ----------
class VersionOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    resume_id: uuid.UUID
    seq: int
    change_source: str
    label: str
    created_at: datetime


class AcceptAllIn(BaseModel):
    """Scope for a document-level Accept All.

    Omitting `session_id` means every pending suggestion on the resume,
    which is what the Analysis pane wants; the Tailor pane passes its
    session so one job's run cannot sweep up another's.
    """

    session_id: uuid.UUID | None = None


class SkippedSuggestion(BaseModel):
    id: str
    reason: str


class AcceptAllOut(BaseModel):
    applied: list[str]
    applied_count: int
    skipped: list[SkippedSuggestion]
    skipped_count: int
    #: The cursor BEFORE the batch -- the seq Decline All restores to.
    undo_to_version: int
    version_cursor: int


# ---------- misc ----------
class JobDescriptionOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    title: str
    content: str
    extracted_keywords: list = Field(default_factory=list)


class AgentRunOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    thread_id: str
    agent: str
    task: str
    model: str
    status: str
    latency_ms: int
    tokens_in: int
    tokens_out: int
    created_at: datetime


class HealthOut(BaseModel):
    status: str
    database: str
    pgvector: bool
    storage: str
    llm_configured: bool
    model: str
    users: int


class DeleteOut(BaseModel):
    deleted: str
    vectors_removed: int
    objects_removed: int
    # Forks are detached, not cascaded: deleting a base must never silently
    # delete the tailored versions already sent to employers.
    children_orphaned: int = 0


class MessageOut(BaseModel):
    detail: str
    data: Any | None = None


# ---------- job search profiles (PART-02; DESIGN-JOBS §4/§8) ----------
class JobProfileOut(BaseModel):
    """Search targets derived from a resume, editable afterwards.

    `seniority` is COMPUTED from the stored experience_years at read time
    (seniority_for_years) — never stored, never taken from the model: years
    are the fact and a fact is not overridable by prose.
    """

    model_config = ORM
    id: uuid.UUID
    resume_id: uuid.UUID | None
    titles: list[str] = Field(default_factory=list)
    must_have_skills: list[str] = Field(default_factory=list)
    nice_to_have_skills: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    remote_pref: str
    min_salary: int | None = None
    currency: str
    experience_years: float
    exclude_companies: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    is_user_edited: bool
    is_active: bool
    # Not an ORM column: computed by the route from experience_years AFTER
    # validation (see class docstring). Default keeps model_validate honest.
    seniority: str = ""
    updated_at: datetime


class JobProfilePatchIn(BaseModel):
    """Only editable fields are present; unknown keys are ignored by the
    service's _EDITABLE set rather than 422-ing, so the UI can PATCH a whole
    form state and the server keeps what it owns."""

    model_config = ConfigDict(extra="ignore")
    titles: list[str] | None = None
    must_have_skills: list[str] | None = None
    nice_to_have_skills: list[str] | None = None
    locations: list[str] | None = None
    remote_pref: Literal["onsite", "hybrid", "remote", "any"] | None = None
    min_salary: int | None = None
    currency: str | None = None
    experience_years: float | None = None
    exclude_companies: list[str] | None = None
    exclude_keywords: list[str] | None = None
    is_active: bool | None = None


# ---------- job search + matches (PART-03; DESIGN-JOBS §8) ----------
class SourceStatusOut(BaseModel):
    """Per-adapter outcome — a degraded source is shown, not hidden."""

    source: str
    count: int = 0
    error: str = ""


class JobSearchOut(BaseModel):
    profile_id: str
    postings_fetched: int
    matches_created: int
    matches_updated: int
    sources: list[SourceStatusOut] = Field(default_factory=list)


class JobSearchQueued(BaseModel):
    """PART-04 queue contract: POST search answers 202 + run_id; the actual
    outcome lives on the run row the frontend polls."""

    run_id: str


class JobRunOut(BaseModel):
    """The poll record — §10 says the column names ARE the wire fields:
    counts per source and errors, never a summary invented for the UI."""

    run_id: str
    kind: str
    status: str  # queued | running | done | failed
    counts_per_source: dict[str, int] = Field(default_factory=dict)
    errors: list[dict] = Field(default_factory=list)
    attempt_count: int = 0
    created_at: str
    updated_at: str
    heartbeat_at: str | None = None


class JobAlertItemOut(BaseModel):
    """One newly found relevant match, with enough to show it in the bell
    and to deep-link into the resume's Jobs tab."""

    match_id: str
    profile_id: str
    posting_id: str = ""
    resume_id: str | None = None
    title: str
    company: str
    location: str = ""
    score: int
    matched_keywords: list[str] = Field(default_factory=list)
    url: str = ""
    found_at: str


class JobAlertsOut(BaseModel):
    """New relevant matches since `since`, across all the user's profiles.
    `count` is the full total; `items` is capped, best score first. Needs a
    must-have skill match and counts each posting once (see the service)."""

    count: int
    min_score: int
    checked_at: str
    items: list[JobAlertItemOut] = Field(default_factory=list)


class JobPostingSummaryOut(BaseModel):
    """The posting fields the feed card+panel read — not the whole row."""

    model_config = ORM
    id: uuid.UUID
    source: str
    url: str
    apply_url: str
    apply_kind: str
    ats_vendor: str = ""  # which ATS when classified (drives the Apply label)
    title: str
    company_name_raw: str
    location: str
    remote_type: str
    description_text: str
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str = ""
    salary_is_predicted: bool = False
    posted_at: datetime | None = None
    seen_on: list[str] = Field(default_factory=list)


class JobMatchOut(BaseModel):
    """Score ring + badges + status; everything the JobCard reads."""

    model_config = ORM
    id: uuid.UUID
    profile_id: uuid.UUID
    posting_id: uuid.UUID
    score: int
    breakdown: dict = Field(default_factory=dict)  # wire name: score_breakdown
    matched_keywords: list[str] = Field(default_factory=list)
    gap_keywords: list[str] = Field(default_factory=list)
    reasoning: str = ""
    status: str
    dismissed_reason: str = ""
    seniority: str = ""  # computed at the route from the profile's years
    posting: JobPostingSummaryOut
    # Set by the cross-resume feed (GET /job-matches): which resume this job
    # matched best through. Empty on the per-profile feed.
    resume_id: uuid.UUID | None = None
    resume_title: str = ""

    @classmethod
    def from_models(cls, match, seniority: str = "") -> "JobMatchOut":
        out = cls.model_validate(match)
        out.seniority = seniority
        out.breakdown = match.score_breakdown or {}
        return out


class JobWatchProfileOut(BaseModel):
    profile_id: str
    resume_id: str
    resume_title: str = ""
    is_active: bool


class JobWatchOut(BaseModel):
    """The Jobs screen header: one watch switch across the user's resumes."""

    enabled: bool
    profiles: list[JobWatchProfileOut] = Field(default_factory=list)
    last_checked_at: str | None = None
    running: bool = False


class JobWatchIn(BaseModel):
    enabled: bool


class JobSearchAllQueued(BaseModel):
    """POST /job-search: one run per resume (in-flight runs reused)."""

    run_ids: list[str] = Field(default_factory=list)
    throttled: int = 0  # resumes searched under a minute ago, skipped


class JobMatchPatchIn(BaseModel):
    """Status transitions are all the feed is allowed to change, and
    dismissals carry a one-click reason that folds back into the profile."""

    status: Literal["new", "shortlisted", "dismissed"]
    dismissed_reason: Literal[
        "", "not_a_fit", "wrong_company", "wrong_location", "wrong_level", "other"
    ] = ""


# ---- answer bank (task A1) -------------------------------------------------
class AnswerOut(BaseModel):
    """One answer-bank row: a catalog slot (answered or not) or a custom
    question the user answered once. `value` is the user's own text; the UI
    masks it when `sensitive`."""

    key: str
    label: str
    kind: str = "text"
    sensitive: bool = False
    hint: str = ""
    custom: bool = False
    value: str = ""
    has_value: bool = False
    attested_at: str | None = None


class AnswerSaveIn(BaseModel):
    value: str
    # Set for a question outside the catalog (PUT key is then ignored).
    question: str | None = None


class AnswerResolveIn(BaseModel):
    questions: list[str] = Field(default_factory=list, max_length=200)


class AnswerResolutionOut(BaseModel):
    question: str
    status: Literal["answered", "missing", "ambiguous", "unknown"]
    key: str = ""
    label: str = ""
    value: str = ""
    sensitive: bool = False
    source: str = ""  # "bank" when answered; never anything else
    candidates: list[str] = Field(default_factory=list)
