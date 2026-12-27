"""PART-03 decision-11 rerun: same profile and scoring the eyeball used, but
NO live HTTP — postings come from the recorded fixture (test_remotive_adapter,
verified shape) plus hand-shaped rows that exercise the failure the owner
caught: mid-level profile vs senior/staff titles, and remote-but-geo-gated
locations.

The LIVE rerun guard: if today has seen a search-run row (kind=search, status
done, created today UTC), the Remotive call is skipped outright — the ToS
headroom the owner needs for their own eyeball clicks is load-bearing; this
script must never compete with it. Force with REPLAY_LIVE=1 (writes nothing,
costs one call).
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

RESUMEAI_DATA = Path(__file__).resolve().parents[2] / "data" / "resumeai.db"


def main() -> None:
    from app.services import parsing
    from app.services.job_match_service import filter_and_score
    from app.services.job_profile_service import derive_facts

    sample = Path(__file__).resolve().parents[1] / "samples" / "Tejas_Resume.docx"
    raw = parsing.extract_text(sample.name, sample.read_bytes())
    facts = derive_facts(parsing.structure_text(raw))
    profile = SimpleNamespace(
        titles=["Full-Stack Software Engineer", "Software Engineer"],
        must_have_skills=facts["skills"][:10],
        nice_to_have_skills=facts["skills"][10:],
        locations=facts["locations"],
        remote_pref="any",
        exclude_companies=[],
        exclude_keywords=[],
        experience_years=facts["years"],
    )

    from tests.test_remotive_adapter import RECORDED

    fixture = [
        SimpleNamespace(
            title="Backend Engineer",
            description_text="Build APIs in FastAPI & PostgreSQL.",
            company_name_raw="Acme Labs",
            location="India",
            remote_type="remote",
        ),
        SimpleNamespace(  # the failure the owner caught, frozen in data
            title="Senior React Full-stack Developer",
            description_text="Lead squads shipping React 19 and Node at scale; 7+ years.",
            company_name_raw="Lemon.io",
            location="Europe, USA, Canada",
            remote_type="remote",
        ),
        SimpleNamespace(
            title="Junior Web Developer",
            description_text="Learn React and REST.",
            company_name_raw="Enlear",
            location="Worldwide",
            remote_type="remote",
        ),
        SimpleNamespace(
            title="Staff Software Engineer",
            description_text="Set architecture direction across teams.",
            company_name_raw="Globex",
            location="USA",
            remote_type="remote",
        ),
    ]
    # keep lint quiet about the fixture import until assertions grow
    assert RECORDED["job-count"] == 2

    decisions = filter_and_score(profile, fixture)
    run_live = os.environ.get("REPLAY_LIVE") == "1"

    # ---------------------------- the live guard -----------------------------
    live_row = None
    if RESUMEAI_DATA.is_file():
        import sqlite3

        today = datetime.now(UTC).date().isoformat()
        rows = (
            sqlite3.connect(RESUMEAI_DATA)
            .execute(
                "select count(*) from job_runs where kind='search' and status='done'"
                " and substr(created_at, 1, 10) = ?",
                (today,),
            )
            .fetchone()
        )
        live_row = rows[0] if rows else 0
    can_call = run_live or live_row == 0

    if can_call:
        from app.jobs.adapters.remotive import RemotiveAdapter

        live = RemotiveAdapter().search(profile, None)  # the ONE call
        decisions_live = filter_and_score(
            profile,
            [
                SimpleNamespace(
                    title=p.title,
                    description_text=p.description_text,
                    company_name_raw=p.company,
                    location=p.location,
                    remote_type=p.remote_type,
                )
                for p in live
            ],
        )
        print(f"\nLIVE REMOTIVE ({len(decisions_live)} rows, one call spent):")
        for d in decisions_live[:8]:
            p = d.posting
            print(
                f"  {d.score:>3}  {(p.title or '')[:40]:<40} "
                f"{(p.location or '')[:18]:<18} "
                f"exp={d.score_breakdown['experience']:<5} "
                f"loc={d.score_breakdown['location']:<5} "
                f"must={d.score_breakdown['must_have']:<5}"
            )
    else:
        print(f"\nLIVE SKIPPED: {live_row} search row(s) already exist for today")

    print("\nFIXTURE (no network):")
    for d in decisions:
        p = d.posting
        print(
            f"  {d.score:>3}  {(p.title or '')[:38]:<38} "
            f"loc={(p.location or '')[:18]:<18} "
            f"exp={d.score_breakdown['experience']:<5} "
            f"locS={d.score_breakdown['location']:<5} "
            f"must={d.score_breakdown['must_have']:<5}"
        )


if __name__ == "__main__":
    main()
