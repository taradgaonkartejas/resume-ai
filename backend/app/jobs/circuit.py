"""Circuit breakers (PART-05) — abort_on detection.

DESIGN-JOBS §6/§7: `abort_on` is a hard stop. A presented CAPTCHA sets
`blocked` and surfaces for a human; the system never attempts to solve one,
never routes around a login wall, and never fills a field it did not expect
to exist.

Live-2026-11-09 refinement — "configured ≠ presented". Real Tier-A boards
carry SUBMIT-time invisible anti-bot: Greenhouse ships the reCAPTCHA
enterprise key in config JSON, Lever mounts an *empty* `div.h-captcha`
container that only becomes a puzzle when its JS materializes a challenge
iframe. Aborting on those artifacts kills every fill on both boards without
protecting anything (nothing is submitted in a dry run; there is nothing to
defeat). So detection has TWO lanes:

- **Blocking** (abort): a *presented* challenge — rendered widget div with
  data-sitekey (g-recaptcha/cf-turnstile), a manifested puzzle iframe
  (…/frame endpoints), or a full-page challenge screen. Nothing proceeds
  past one, not even one more fill.
- **Advisory** (warning only): only-configured markers — the empty
  h-captcha container, the reCAPTCHA badge/presentation iframe, script
  loaders. The dry-run fills on, the FillReport names the submit-time
  reality so Part 6's submitter inherits a ready stop-line.

Detection is pure HTML/URL analysis (no browser dependency), so tests run
offline; the engine checks once per navigation AND once more right before
each fill batch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_NOISE = re.compile(r"<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>", re.I | re.S)

# CAPTCHA widget div that is RENDERED (visible challenge surface): vendor
# containers with a live data-sitekey. h-captcha's own container is *not*
# blocking by itself (it's on-demand — see module docstring) unless an
# iframe manifested inside/near it.
_VISIBLE_WIDGET_DIV = re.compile(
    r'<div[^>]*class="[^"]*(g-recaptcha|cf-turnstile)[^"]*"[^>]*data-sitekey=',
    re.I,
)
# Manifested puzzle: any captcha-vendor challenge FRAME.
_PUZZLE_FRAME = re.compile(
    r"<iframe[^>]*src=\"[^\"]*"
    r"(recaptcha/(?:api2|enterprise)/frame|hcaptcha\.com/frame|challenges\.cloudflare\.com)",
    re.I,
)
# Full challenge pages.
_CHALLENGE_PAGE = re.compile(
    r"just a moment\.\.\.|verify you are human|attention required!|"
    r"/cdn-cgi/challenge-platform/",
    re.I,
)
# h-captcha's PRELOADED widget-host iframe (newassets.hcaptcha.com) renders
# at page load on Lever — host machinery, not a puzzle (live-2026-11-09: it
# made every Lever apply page "abort"). Only the challenge frame blocks.
_HC_MANIFEST = re.compile(r"<iframe[^>]*src=\"[^\"]*hcaptcha\.com/frame", re.I)

# Advisory (warn-only): containers/badges that imply submit-time anti-bot.
_ADV_HC_EMPTY = re.compile(r'<div[^>]*class="[^"]*h-captcha[^"]*"', re.I)
_ADV_RECAPTCHA_BADGE = re.compile(
    r"<iframe[^>]*title=\"reCAPTCHA\"|recaptcha/(?:api2|enterprise)/anchor", re.I,
)
_ADV_GC_NOKEY = re.compile(r'<div[^>]*class="[^"]*g-recaptcha[^"]*"', re.I)

_PATTERNS: dict[str, tuple[list[re.Pattern[str]], list[re.Pattern[str]]]] = {
    "captcha": (
        [_VISIBLE_WIDGET_DIV, _PUZZLE_FRAME, _CHALLENGE_PAGE, _HC_MANIFEST],
        [re.compile(r"challenges\.cloudflare\.com", re.I)],
    ),
    "login_wall": (
        [re.compile(r"sign\s*in\s*to\s*(apply|continue)", re.I)],
        [re.compile(r"/auth/|/(login|signin)([/?#]|$)", re.I)],
    ),
    "unexpected_payment_field": (
        [
            re.compile(r'name="(card(number)?|cc[-_]?number|cvv|cvc)"', re.I),
            re.compile(r"placeholder=\"[^\"]*(?:card number|cvv)", re.I),
            re.compile(r"data-elements-stable-field-name", re.I),  # Stripe Elements mount
        ],
        [],
    ),
}

_ADVISORIES: dict[str, list[tuple[re.Pattern[str], str]]] = {
    "captcha": [
        (_ADV_HC_EMPTY, "hCaptcha container present (empty) — challenge is materialized at submit"),
        (_ADV_RECAPTCHA_BADGE, "reCAPTCHA badge present — invisible score check runs at submit"),
        (_ADV_GC_NOKEY, "g-recaptcha container class present"),
    ],
}


@dataclass(frozen=True)
class Abort:
    marker: str
    evidence: str  # the snippet the detector matched — audit, not guesswork


def detect_abort(html: str, url: str, abort_on: list[str]) -> tuple[Abort | None, list[str]]:
    """Blocking hit first, advisories second — per evidence lane (HTML
    patterns test the SCRIPT/STYLE-STRIPPED body; URL patterns test the
    page's own address), restricted to the abort values the PLAYBOOK names.

    Returns (abort, advisories): abort None means the run may proceed;
    advisories ride the report regardless so submit-time anti-bot is on the
    record even when fill succeeds.
    """
    body = _NOISE.sub(" ", html)
    advisories: list[str] = []
    for marker in abort_on:
        html_pats, url_pats = _PATTERNS.get(marker, ([], []))
        for pat in html_pats:
            if m := pat.search(body):
                return Abort(marker=marker, evidence=m.group(0)[:120]), advisories
        for pat in url_pats:
            if m := pat.search(url):
                return Abort(marker=marker, evidence=f"url:{m.group(0)}"), advisories
        for pat, text in _ADVISORIES.get(marker, []):
            if pat.search(body) and text not in advisories:
                advisories.append(text)
    return None, advisories
