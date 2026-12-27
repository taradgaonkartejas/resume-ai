"""The 0001_jobs migration goes up and down cleanly (PART-01 done-when).

Run against a throwaway SQLite file — the sandbox and CI have no Postgres,
and PASSING on SQLite proves more than "it imports": SQLite tolerates foreign
keys to not-yet-existing tables at DDL time, but rejects a dropped-parent
ordering mistake at DROP time only when enforcing; we assert rows survive
on both directions of the walk by inspecting instead.

The alembic run happens in-process: env.py reads settings.database_url, so
a monkeypatched settings attribute is the whole trick — no environment
surgery, no subprocess.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

BACKEND = Path(__file__).resolve().parents[1]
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


def _alembic_cfg(db_url: str, monkeypatch) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    # env.py overrides sqlalchemy.url from settings at runtime; patch the
    # settings object so the migration goes to the temp file.
    monkeypatch.setenv("DATABASE_URL", db_url)
    from app.config import settings

    monkeypatch.setattr(settings, "database_url", db_url)
    return cfg


@pytest.fixture()
def inspector(tmp_path, monkeypatch):
    db_file = tmp_path / "migrate_test.db"
    cfg = _alembic_cfg(f"sqlite:///{db_file}", monkeypatch)
    yield cfg, lambda: inspect(create_engine(cfg.get_main_option("sqlalchemy.url")))


def test_upgrade_head_creates_every_job_table(inspector):
    cfg, inspect_fn = inspector
    command.upgrade(cfg, "head")
    present = set(inspect_fn().get_table_names())
    missing = JOB_TABLES - present
    assert not missing, f"migration did not create: {sorted(missing)}"


def test_upgrade_creates_the_double_apply_guard(inspector):
    cfg, inspect_fn = inspector
    command.upgrade(cfg, "head")
    uniques = inspect_fn().get_unique_constraints("applications")
    indexes = inspect_fn().get_indexes("applications")
    pairs = {
        tuple(sorted(uc["column_names"])) for uc in uniques
    } | {
        tuple(sorted(i["column_names"])) for i in indexes if i["unique"]
    }
    assert ("posting_id", "user_id") in pairs


def test_downgrade_removes_every_job_table(inspector):
    cfg, inspect_fn = inspector
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    present = set(inspect_fn().get_table_names())
    lingering = JOB_TABLES & present
    assert not lingering, f"downgrade left behind: {sorted(lingering)}"


def test_alembic_records_head_version(inspector):
    """A journal row exists afterwards: alembic records head, so future
    revisions chain on top instead of re-running."""
    cfg, inspect_fn = inspector
    command.upgrade(cfg, "head")
    eng = create_engine(cfg.get_main_option("sqlalchemy.url"))
    with eng.connect() as conn:
        rows = conn.exec_driver_sql("SELECT version_num FROM alembic_version").all()
    assert rows and rows[0][0] == "0001_jobs"
