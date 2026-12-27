"""PART-05 circuit-breaker tests.

The card's done-when is strong: on a CAPTCHA-marked page the engine aborts
and the test asserts ZERO FURTHER FORM INTERACTIONS — not just the blocked
status. `interactions` is the audit trail: after an `abort:` event there
must be no fill:/upload:/click:/submit.

Plus offline marker-unit tests so the detector itself is testable without
a browser.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.jobs.circuit import detect_abort
from app.jobs.packet import ApplicationPacket
from app.jobs.playbooks.base import PLAYBOOK_DIR, load_playbook

FIXTURES = Path(__file__).parent / "fixtures" / "part5"


# ---------- detector unit tests (offline, no browser) -------------------

def test_captcha_markers_hit():
    """Blocking = a challenge that's PRESENTED: widget divs with a live
    sitekey (g-recaptcha/cf-turnstile), manifested puzzle iframes (…/frame),
    an h-captcha container whose puzzle iframe materialized, challenge pages."""
    for html in ('<div class="g-recaptcha" data-sitekey="x"></div>',
                 '<iframe src="https://www.google.com/recaptcha/api2/frame"></iframe>',
                 '<iframe src="https://js.hcaptcha.com/frame"></iframe>',
                 '<div class="h-captcha" data-sitekey="1">'
                 '<iframe src="https://hcaptcha.com/frame"></iframe></div>',
                 '<div class="cf-turnstile" data-sitekey="x"></div>',
                 '<h1>Just a moment...</h1>'):
        abort, _ = detect_abort(html, "https://boards.greenhouse.io/x", ["captcha"])
        assert abort is not None and abort.marker == "captcha", html[:80]


def test_configured_but_not_presented_is_advisory_not_abort():
    """Lever's standard state: empty h-captcha container. Filling proceeds;
    the report names the submit-time reality instead of pretending there is
    none."""
    html = '<div id="h-captcha" class="h-captcha" data-sitekey="e33f87f8"></div>'
    url = "https://jobs.lever.co/x/apply"
    abort, advisories = detect_abort(html, url, ["captcha"])
    assert abort is None
    assert advisories and "hCaptcha" in advisories[0]


def test_captcha_script_and_config_json_do_NOT_abort():
    """Live-Tier-A regression (2026-11-09): Greenhouse ships the INVISIBLE
    enterprise key as config JSON, Lever lazy-loads hcaptcha's api loader and
    embeds 'g-recaptcha' as CSS classnames. Script/text-naive matching aborted
    every fill on both boards — a CAPTCHA *challenge*, not a loader tag, is
    the abort condition."""
    playwright_style_config = (
        '<script>{"GOOGLE_RECAPTCHA_ENDPOINT":"https://www.recaptcha.net'
        '/recaptcha/enterprise.js","GOOGLE_RECAPTCHA_INVISIBLE_KEY":"x"}</script>'
    )
    cfg_hit = detect_abort(playwright_style_config, "https://boards.greenhouse.io/x", ["captcha"])
    assert cfg_hit == (None, [])
    lever_style = (
        '<style>.page-centered,.g-recaptcha div,.h-captcha-spacing {}</style>'
        '<script src="https://js.hcaptcha.com/1/secure-api.js?host=jobs.lever.co"></script>'
        '<form><input></form>'
    )
    shieldless = detect_abort(lever_style, "https://jobs.lever.co/x/apply", ["captcha"])
    assert shieldless[0] is None  # advisory-only, NEVER an abort


def test_login_wall_phrase_and_url():
    assert detect_abort("Sign in to apply", "https://x.example/job/1", ["login_wall"])[0]
    assert detect_abort("<html>plain</html>", "https://jobs.lever.co/x/login", ["login_wall"])[0]
    # a stylesheet mentioning /login/ in an href is NOT a wall
    assert detect_abort(
        '<link href="/login.css">', "https://jobs.lever.co/x", ["login_wall"]
    ) == (None, [])


def test_payment_field_hits():
    assert detect_abort(
        '<input name="cardNumber">', "https://x.example", ["unexpected_payment_field"]
    )[0]
    # a payment SDK loader alone is NOT a payment field (script-stripped now)
    assert detect_abort('<script src="https://js.stripe.com"></script>', "https://x.example",
                        ["unexpected_payment_field"]) == (None, [])


def test_undeclared_marker_is_not_enforced():
    """A site that never names captcha in abort_on gets no gate from us —
    the playbook is the contract, this module only enforces it."""
    html = '<div class="g-recaptcha"></div>'
    assert detect_abort(html, "https://x.example", []) == (None, [])
    assert detect_abort(html, "https://x.example", ["login_wall"]) == (None, [])


# ---------- the engine-level done-when (browser) -------------------------

def _pw_or_skip():
    pytest.importorskip("playwright.sync_api", reason="playwright not installed")
    from playwright.sync_api import sync_playwright

    try:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            b.close()
    except Exception:
        pytest.skip("chromium browser binaries not installed")


def test_captcha_page_aborts_with_zero_further_interactions(tmp_path):
    _pw_or_skip()
    from app.jobs.engine import fill

    resume = tmp_path / "cv.pdf"
    resume.write_bytes(b"%PDF-1.4 fake")
    packet = ApplicationPacket(
        given_name="T", family_name="X", email="t@x.io", resume_path=str(resume)
    )

    pb = load_playbook("greenhouse", base_dir=PLAYBOOK_DIR)
    rep = fill(pb, packet, (FIXTURES / "captcha.html").as_uri(), out_dir=tmp_path / "shots")

    assert rep.status == "aborted"
    assert rep.abort and rep.abort.marker == "captcha"
    assert rep.abort.evidence  # audit snippet recorded

    # The hard done-when: after the abort event, NOTHING form-touching.
    abort_i = next(i for i, e in enumerate(rep.interactions) if e.startswith("abort:"))
    post_abort = rep.interactions[abort_i + 1 :]
    assert not any(
        e.startswith(("fill:", "upload:", "click:", "submit"))
        for e in post_abort
    ), f"post-abort interactions: {post_abort}"
    # screenshot (evidence gathering) is allowed and expected:
    assert "screenshot" in post_abort
