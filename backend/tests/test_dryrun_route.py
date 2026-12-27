"""PART-05 admin dry-run route guard tests (offline — service is stubbed).

The engine never runs here: the route's JOB is classification + honest
errors, so those get unit-tested against a stubbed dryrun service.
"""



def test_admin_route_imports_and_engine_has_no_submit():
    """The PART-05 contract pin: the fill API has NO submit parameter —
    not as a flag, not as dead code. Introspection, not grep."""
    import inspect

    from app.jobs import engine

    sig = inspect.signature(engine.fill)
    assert "submit" not in sig.parameters
    params = list(sig.parameters)
    assert params[:3] == ["playbook", "packet", "url"]


def test_no_playbook_defined_for_tier_c_sites():
    """LinkedIn/Naukri playbooks are Part 8 (sessions). Their absence from
    the shipped set is the load-bearing claim, so pin it."""
    import pytest

    from app.jobs.playbooks.base import PLAYBOOK_DIR, PlaybookMissingError, load_playbook

    for banned in ("linkedin", "naukri", "indeed"):
        with pytest.raises(PlaybookMissingError):
            load_playbook(banned, base_dir=PLAYBOOK_DIR)


def test_dryrun_service_rejects_non_http_and_unknown_site():
    import pytest

    from app.services.dryrun_service import DryRunError, run_dry_run

    with pytest.raises(DryRunError, match="http"):
        run_dry_run(None, None, "ftp://x", __import__("pathlib").Path("/tmp"))  # type: ignore[arg-type]
    with pytest.raises(DryRunError, match="playbooks exist for"):
        run_dry_run(None, None, "https://example.com/jobs/1", __import__("pathlib").Path("/tmp"))  # type: ignore[arg-type]


def test_answer_bank_prefix_only_matching():
    """The packet's question matcher: exact/lower-normalized or TRUE prefix —
    fuzzy nearest-neighbour matching is the guardrail hazard, not a feature."""
    from app.jobs.packet import ApplicationPacket

    p = ApplicationPacket(answers={"Are you authorized to work in India": "Yes"})
    assert p.answer_for("Are you authorized to work in India?") == "Yes"
    assert p.answer_for("are you authorized to work in india?") == "Yes"
    assert p.answer_for("Will you relocate for this role?") is None
    assert p.answer_for("") is None
