"""PART-05 engine dry-run tests — saved HTML fixtures, no network.

The fixtures mirror the DOMs the ship YAMLs were written against
(accessible-label-first, GH's #application_form, Lever's .posting-apply).
They run the REAL engine end-to-end through Playwright/Chromium so the
fill path is lived-in, and they skip cleanly when the browser runtime
isn't installed (playwright is optional until the owner runs Part 5).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.jobs import engine as eng
from app.jobs.packet import ApplicationPacket
from app.jobs.playbooks.base import PLAYBOOK_DIR, load_playbook

FIXTURES = Path(__file__).parent / "fixtures" / "part5"


def _pw_or_skip():
    pytest.importorskip("playwright.sync_api", reason="playwright not installed")
    # Browser binaries are separate from the package — probe cheaply.
    from playwright.sync_api import sync_playwright

    try:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            b.close()
    except Exception:
        pytest.skip("chromium browser binaries not installed")


def _packet(tmp_path: Path) -> ApplicationPacket:
    resume = tmp_path / "cv.pdf"
    resume.write_bytes(b"%PDF-1.4 fake")  # packet validates existence only
    return ApplicationPacket(
        given_name="Tejas",
        family_name="Taradgaonkar",
        email="tejas@example.com",
        phone="+91 99999 00000",
        location="Pune, India",
        linkedin_url="https://linkedin.com/in/tejas",
        resume_path=str(resume),
        answers={"Are you authorized to work in India?": "Yes", "Notice period?": "30 days"},
    )


def test_greenhouse_fixture_fills_required_and_reported(tmp_path):
    _pw_or_skip()
    from app.jobs.engine import fill

    pb = load_playbook("greenhouse", base_dir=PLAYBOOK_DIR)
    rep = fill(pb, _packet(tmp_path), (FIXTURES / "greenhouse.html").as_uri(), out_dir=tmp_path /
        "shots")
    assert rep.status == "filled", rep.unresolved
    expected = {"first_name", "last_name", "email", "phone", "resume", "linkedin_url"}
    assert expected <= set(rep.resolved)
    # answered question filled; unanswerable one reported NOT guessed
    filled_q = [q for q in rep.questions if q.filled]
    assert any("authorized" in q.text.lower() for q in filled_q)
    assert any("mars" in q.text.lower() and not q.filled for q in rep.questions)
    assert "submit" not in rep.interactions          # dry-run: the button is never clicked
    assert rep.screenshot_path and Path(rep.screenshot_path).exists()


def test_lever_fixture_fills_and_submit_button_present_but_untouched(tmp_path):
    _pw_or_skip()
    from app.jobs.engine import fill

    pb = load_playbook("lever", base_dir=PLAYBOOK_DIR)
    rep = fill(
        pb, _packet(tmp_path), (FIXTURES / "lever.html").as_uri(),
        out_dir=tmp_path / "shots",
    )
    assert rep.status == "filled", rep.unresolved
    assert {"full_name", "email", "resume"} <= set(rep.resolved)
    assert not any(e.startswith("click:") or e == "submit" for e in rep.interactions)
    assert rep.screenshot_path and Path(rep.screenshot_path).exists()


def test_engine_unavailable_message_without_playwright(tmp_path, monkeypatch):
    """No playwright → EngineUnavailable, so the admin route renders it as
    an instruction, not a traceback."""
    import builtins

    real_import = builtins.__import__

    def no_pw(name, *a, **kw):
        if name.startswith("playwright"):
            raise ImportError("no module named playwright")
        return real_import(name, *a, **kw)

    monkeypatch.setattr(builtins, "__import__", no_pw)
    from app.jobs.engine import fill
    from app.jobs.playbooks.base import load_playbook as lp

    pb = lp("greenhouse", base_dir=PLAYBOOK_DIR)
    with pytest.raises(eng.EngineUnavailable):
        fill(pb, _packet(tmp_path), "file:///dev/null", out_dir=tmp_path / "shots")
