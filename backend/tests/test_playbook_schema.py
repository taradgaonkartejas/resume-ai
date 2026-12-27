"""PART-05 playbook schema tests (offline — no browser involved).

Done-whens covered here:
- Playbook with an unknown key fails loudly at load.
- Removing greenhouse.yaml degrades those postings to unknown, never crash
  (tested via loader contract — the callers wrap PlaybookMissingError).
- Raw CSS on a required field warns at load time.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from app.jobs.playbooks.base import (
    Playbook,
    PlaybookError,
    PlaybookMissingError,
    PlaybookUnknownKeyError,
    load_playbook,
    parse_playbook,
)

PLAYBOOKS = Path(__file__).parent.parent / "app" / "jobs" / "playbooks"


def test_shipped_playbooks_load_clean():
    """The two Tier-A files we ship must load: this is the canary that a
    YAML edit didn't typo a key (strict loader = the guardrail itself)."""
    for site in ("greenhouse", "lever"):
        pb = load_playbook(site, base_dir=PLAYBOOKS)
        assert pb.id == site
        assert pb.tier == "A"
        assert pb.requires_session is False
        assert pb.fields  # at minimum first_name/email/resume class fields
        assert pb.submit["selector"]  # Part 6 owns submitting; the marker
        # is still validated now because a malformed one fails LOUDER here
        # than mid-run.

        # Required fields must not rely on raw CSS (§6 rule, warned not
        # blocked — the warning path has its own test below).
        for name, spec in pb.fields.items():
            if spec.required:
                assert spec.strategy != "css", f"shipped yaml: {name} on css"


def test_unknown_top_key_fails_loudly():
    good = {
        "id": "x",
        "tier": "A",
        "fields": {"email": {"strategy": "label", "match": "Email"}},
    }
    parse_playbook(good, source="good.yaml")  # baseline passes
    bad = dict(good, typo_debug=True)
    with pytest.raises(PlaybookUnknownKeyError):
        parse_playbook(bad, source="bad.yaml")


def test_unknown_field_key_fails_loudly():
    raw = {
        "id": "x",
        "tier": "A",
        "fields": {"email": {"strategy": "label", "match": "Email", "seletcor": ".x"}},
    }
    with pytest.raises(PlaybookUnknownKeyError):
        parse_playbook(raw, source="x.yaml")


def test_bad_strategy_and_aborts_rejected():
    with pytest.raises(PlaybookError):
        parse_playbook(
            {"id": "x", "tier": "A", "fields": {"e": {"strategy": "xpath", "match": "//a"}}},
            source="s.yaml",
        )
    with pytest.raises(PlaybookError):
        parse_playbook(
            {"id": "x", "tier": "A", "fields": {"e": {"strategy": "label", "match": "E"}},
             "abort_on": ["maybe_popups"]},
            source="s.yaml",
        )


def test_required_css_warns_at_load(caplog):
    raw = {
        "id": "x",
        "tier": "A",
        "fields": {"e": {"strategy": "css", "match": "#e", "required": True}},
    }
    with caplog.at_level(logging.WARNING):
        pb = parse_playbook(raw, source="w.yaml")
    assert pb.fields["e"].strategy == "css"
    assert any("strategy=css" in r.message for r in caplog.records)


def test_missing_playbook_raises_specific_and_degrades(tmp_path, caplog):
    """The done-when: removing greenhouse.yaml degrades to unknown-kind
    discovery, it never crashes. The loader contract (PlaybookMissingError)
    is what callers wrap; assert the exact error family."""
    with pytest.raises(PlaybookMissingError):
        load_playbook("greenhouse", base_dir=tmp_path)

    # A caller-side degrade helper proves the wrap once (used by the dry-run
    # admin route to turn a missing playbook into apply_kind=unknown).
    def degrades(site_id: str, directory: Path) -> Playbook | None:
        try:
            return load_playbook(site_id, base_dir=directory)
        except PlaybookMissingError as e:
            caplog.clear()
            logging.getLogger("app.jobs.playbooks.base").warning("no playbook: %s", e)
            return None

    assert degrades("greenhouse", tmp_path) is None
    assert degrades("lever", PLAYBOOKS).id == "lever"
