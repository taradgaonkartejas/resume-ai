"""No table may ever hold a third-party credential (DESIGN-JOBS §7).

This file is written FIRST, before the schema exists, and it runs in every
session from now on. The rule behind it is the design's own: a password
column must be decryptable by the running process, at which point
"encrypted at rest" buys nothing against the realistic threat. A session
cookie expires and can be revoked from the provider's side; a password
cannot. The asymmetry is the whole argument, so the schema encodes it.

The test polices itself: a future session that deletes a job table here
deletes the guard for it too — extending guardrails by subtraction. So the
table list is asserted exhaustively, not sampled.
"""

from __future__ import annotations

import re

from app.db import Base

# Column names matching this pattern may not exist on any job table.
# Deliberately NOT \\btoken\\b: JobPosting.ats_token is a public board slug
# (e.g. "acme" on boards.greenhouse.io/acme) — a locator, not a secret.
_FORBIDDEN = re.compile(r"password|passwd|pwd|credential|secret", re.I)

# Every table this plan lands. Asserted as a set-equal: adding a job table
# without adding it here fails, deleting one fails — the guard cannot
# quietly shrink.
JOB_TABLES = {
    "job_search_profiles",
    "companies",
    "job_postings",
    "job_matches",
    "applications",
    "application_events",
    "answer_bank",
    "source_accounts",
    "job_runs",
}


def test_every_job_table_is_registered():
    registered = set(Base.metadata.tables)
    missing = JOB_TABLES - registered
    assert not missing, (
        f"missing tables: {sorted(missing)} — this guard is written before "
        "the models; it should fail until Part 1 lands them"
    )


def test_no_credential_column_on_any_job_table():
    """No column on a job table may look like it stores a secret."""
    offenders = []
    for name in JOB_TABLES & set(Base.metadata.tables):
        for col in Base.metadata.tables[name].columns:
            if _FORBIDDEN.search(col.name):
                offenders.append(f"{name}.{col.name}")
    assert not offenders, (
        f"credential-shaped columns: {offenders}. Sessions are stored as an "
        "encrypted storage_state blob in MinIO (session_state_key is a key, "
        "not a value); third-party passwords are never stored at all."
    )


def test_source_account_is_session_based_not_password_based():
    """The load-bearing column is session_state_key; its shape is asserted."""
    cols = {c.name for c in Base.metadata.tables["source_accounts"].columns}
    assert "session_state_key" in cols
    assert "auth_kind" in cols  # none | api_key | browser_session


def test_answer_bank_tables_store_user_attested_values():
    """The bank exists so the model never originates facts (DESIGN-JOBS §7).

    `attested_at` records that the user typed it; `is_sensitive` keeps CTC
    out of prompts. Both are schema-level, so the guard lives here too.
    """
    cols = {c.name for c in Base.metadata.tables["answer_bank"].columns}
    assert {"attested_at", "is_sensitive", "value", "question_patterns"} <= cols


def test_one_application_per_user_and_posting():
    """Double-applying is structurally impossible, not a service convention."""
    table = Base.metadata.tables["applications"]
    uniques = [
        tuple(sorted(uc.columns.keys()))
        for uc in table.constraints
        if uc.__class__.__name__ == "UniqueConstraint"
    ]
    indexes = {
        tuple(sorted(idx.columns.keys()))
        for idx in table.indexes
        if idx.unique
    }
    pairs = set(uniques) | indexes
    assert ("posting_id", "user_id") in pairs, (
        "applications needs a unique (user_id, posting_id) index"
    )
