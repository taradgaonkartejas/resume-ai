"""jobs: nine tables for Job Discovery & Auto-Apply (DESIGN-JOBS.md §4/§7/§10).

Revision ID: 0001_jobs
Revises:
Create Date: 2026-10-25

First revision in the repo: every table the application already owns is
created by `create_all()` at startup (dbinit.py), so this revision creates
ONLY the nine new tables and their indexes/FKs. Foreign keys on user-owned
rows (users/resumes/tailoring_sessions) are RESTRICT or SET NULL per the
design's rule that a deleting a resume or a posting must never delete the
record that you applied to it.

Deliberately no credential columns: test_no_credential_columns.py polices
this schema forever; sessions travel as encrypted storage_state blobs in
MinIO whose KEY lives here (SourceAccount.session_state_key).
"""

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001_jobs"
down_revision = None
branch_labels = None
depends_on = None

# Same dual-backend contract as app/models.py: JSONB on Postgres, JSON on
# SQLite — one definition, both backends.
JSONType = JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("normalized_name", sa.String(200), nullable=False),
        sa.Column("website", sa.String(400), server_default="", nullable=False),
        sa.Column("careers_url", sa.String(400), server_default="", nullable=False),
        sa.Column("ats_vendor", sa.String(40), server_default="", nullable=False),
        sa.Column("ats_token", sa.String(120), server_default="", nullable=False),
        sa.Column("last_crawled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("crawl_status", sa.String(20), server_default="never", nullable=False),
    )
    op.create_index("ix_companies_normalized_name", "companies", ["normalized_name"])

    op.create_table(
        "job_search_profiles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("resume_id", sa.Uuid(), sa.ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("titles", JSONType, nullable=False),
        sa.Column("must_have_skills", JSONType, nullable=False),
        sa.Column("nice_to_have_skills", JSONType, nullable=False),
        sa.Column("locations", JSONType, nullable=False),
        sa.Column("remote_pref", sa.String(20), server_default="any", nullable=False),
        sa.Column("min_salary", sa.Integer(), nullable=True),
        sa.Column("currency", sa.String(8), server_default="INR", nullable=False),
        sa.Column("experience_years", sa.Float(), server_default="0", nullable=False),
        sa.Column("exclude_companies", JSONType, nullable=False),
        sa.Column("exclude_keywords", JSONType, nullable=False),
        sa.Column("is_user_edited", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_job_search_profiles_user_id", "job_search_profiles", ["user_id"])

    op.create_table(
        "job_postings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("source_job_id", sa.String(120), server_default="", nullable=False),
        sa.Column("url", sa.String(600), nullable=False),
        sa.Column("apply_url", sa.String(600), server_default="", nullable=False),
        sa.Column("apply_kind", sa.String(20), server_default="unknown", nullable=False),
        sa.Column("ats_vendor", sa.String(40), server_default="", nullable=False),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("company_name_raw", sa.String(240), server_default="", nullable=False),
        sa.Column("location", sa.String(200), server_default="", nullable=False),
        sa.Column("remote_type", sa.String(20), server_default="", nullable=False),
        sa.Column("description_text", sa.Text(), server_default="", nullable=False),
        sa.Column("description_html", sa.Text(), server_default="", nullable=False),
        sa.Column("salary_min", sa.Integer(), nullable=True),
        sa.Column("salary_max", sa.Integer(), nullable=True),
        sa.Column("salary_currency", sa.String(8), server_default="", nullable=False),
        sa.Column("salary_is_predicted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content_hash", sa.String(64), server_default="", nullable=False),
        # Vector(384) on Postgres, JSON list on SQLite — mirrors the model's
        # EmbeddingType. 384 pinned here because it is embeddings' width at
        # creation time (settings.embedding_dim); a change there is already
        # a documented "reset the db" event, so a fixed history is safe.
        sa.Column("description_embedding", Vector(384).with_variant(sa.JSON(), "sqlite"), nullable=True),
        sa.Column("seen_on", JSONType, nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_stale", sa.Boolean(), server_default="false", nullable=False),
    )
    op.create_index("ix_job_postings_content_hash", "job_postings", ["content_hash"])
    op.create_index(
        "ix_job_postings_source_job", "job_postings", ["source", "source_job_id"], unique=True
    )

    op.create_table(
        "job_matches",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("profile_id", sa.Uuid(), sa.ForeignKey("job_search_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("posting_id", sa.Uuid(), sa.ForeignKey("job_postings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("score", sa.Integer(), server_default="0", nullable=False),
        sa.Column("score_breakdown", JSONType, nullable=False),
        sa.Column("matched_keywords", JSONType, nullable=False),
        sa.Column("gap_keywords", JSONType, nullable=False),
        sa.Column("reasoning", sa.Text(), server_default="", nullable=False),
        sa.Column("status", sa.String(20), server_default="new", nullable=False),
        sa.Column("dismissed_reason", sa.String(80), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_job_matches_user_id", "job_matches", ["user_id"])
    op.create_index("ix_job_matches_profile_id", "job_matches", ["profile_id"])
    op.create_index("ix_job_matches_posting_id", "job_matches", ["posting_id"])
    op.create_index("ix_job_matches_status", "job_matches", ["status"])
    op.create_index(
        "ix_job_matches_profile_posting", "job_matches", ["profile_id", "posting_id"], unique=True
    )

    op.create_table(
        "applications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        # RESTRICT, NEVER CASCADE: a stale posting must not delete the record
        # that you applied to it (PART-01 don't; DESIGN.md §4.2.1 cousin rule).
        sa.Column("posting_id", sa.Uuid(), sa.ForeignKey("job_postings.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("match_id", sa.Uuid(), sa.ForeignKey("job_matches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resume_id", sa.Uuid(), sa.ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("tailoring_session_id", sa.Uuid(), sa.ForeignKey("tailoring_sessions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("cover_letter", sa.Text(), server_default="", nullable=False),
        sa.Column("answers", JSONType, nullable=False),
        sa.Column("status", sa.String(20), server_default="queued", nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmation_ref", sa.String(200), server_default="", nullable=False),
        sa.Column("evidence_keys", JSONType, nullable=False),
        sa.Column("failure_reason", sa.Text(), server_default="", nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_applications_user_id", "applications", ["user_id"])
    op.create_index("ix_applications_posting_id", "applications", ["posting_id"])
    op.create_index("ix_applications_status", "applications", ["status"])
    op.create_index(
        # Double-applying is structurally impossible, not a service convention.
        "ix_applications_user_posting", "applications", ["user_id", "posting_id"], unique=True
    )

    op.create_table(
        "application_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("application_id", sa.Uuid(), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("detail", JSONType, nullable=False),
        sa.Column("screenshot_key", sa.String(400), server_default="", nullable=False),
    )
    op.create_index("ix_application_events_application_id", "application_events", ["application_id"])

    op.create_table(
        "answer_bank",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column("question_patterns", JSONType, nullable=False),
        sa.Column("value", sa.Text(), server_default="", nullable=False),
        sa.Column("kind", sa.String(20), server_default="text", nullable=False),
        sa.Column("attested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_sensitive", sa.Boolean(), server_default="false", nullable=False),
    )
    op.create_index("ix_answer_bank_user_id", "answer_bank", ["user_id"])
    op.create_index("ix_answer_bank_key", "answer_bank", ["key"])

    op.create_table(
        "source_accounts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("auth_kind", sa.String(20), server_default="none", nullable=False),
        sa.Column("profile_dir", sa.String(400), server_default="", nullable=False),
        sa.Column("session_state_key", sa.String(400), server_default="", nullable=False),
        sa.Column("status", sa.String(20), server_default="never", nullable=False),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("session_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("daily_budget_used", sa.Integer(), server_default="0", nullable=False),
        sa.Column("budget_reset_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consent_accepted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_source_accounts_user_id", "source_accounts", ["user_id"])
    op.create_index("ix_source_accounts_status", "source_accounts", ["status"])
    op.create_index(
        "ix_source_accounts_user_source", "source_accounts", ["user_id", "source"], unique=True
    )

    op.create_table(
        "job_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),  # search | apply
        sa.Column("status", sa.String(20), server_default="queued", nullable=False),
        sa.Column("payload", JSONType, nullable=False),
        sa.Column("counts_per_source", JSONType, nullable=False),
        sa.Column("errors", JSONType, nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_job_runs_user_id", "job_runs", ["user_id"])
    op.create_index("ix_job_runs_status", "job_runs", ["status"])


def downgrade() -> None:
    # Reverse dependency order; each drop_index targets the explicit name.
    op.drop_index("ix_job_runs_status", table_name="job_runs")
    op.drop_index("ix_job_runs_user_id", table_name="job_runs")
    op.drop_table("job_runs")

    op.drop_index("ix_source_accounts_user_source", table_name="source_accounts")
    op.drop_index("ix_source_accounts_status", table_name="source_accounts")
    op.drop_index("ix_source_accounts_user_id", table_name="source_accounts")
    op.drop_table("source_accounts")

    op.drop_index("ix_answer_bank_key", table_name="answer_bank")
    op.drop_index("ix_answer_bank_user_id", table_name="answer_bank")
    op.drop_table("answer_bank")

    op.drop_index("ix_application_events_application_id", table_name="application_events")
    op.drop_table("application_events")

    op.drop_index("ix_applications_user_posting", table_name="applications")
    op.drop_index("ix_applications_status", table_name="applications")
    op.drop_index("ix_applications_posting_id", table_name="applications")
    op.drop_index("ix_applications_user_id", table_name="applications")
    op.drop_table("applications")

    op.drop_index("ix_job_matches_profile_posting", table_name="job_matches")
    op.drop_index("ix_job_matches_status", table_name="job_matches")
    op.drop_index("ix_job_matches_posting_id", table_name="job_matches")
    op.drop_index("ix_job_matches_profile_id", table_name="job_matches")
    op.drop_index("ix_job_matches_user_id", table_name="job_matches")
    op.drop_table("job_matches")

    op.drop_index("ix_job_postings_source_job", table_name="job_postings")
    op.drop_index("ix_job_postings_content_hash", table_name="job_postings")
    op.drop_table("job_postings")

    op.drop_index("ix_job_search_profiles_user_id", table_name="job_search_profiles")
    op.drop_table("job_search_profiles")

    op.drop_index("ix_companies_normalized_name", table_name="companies")
    op.drop_table("companies")
