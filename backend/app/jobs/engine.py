"""Generic playbook filler (PART-05) — DRY-RUN ONLY.

`engine.fill(playbook, packet, url)` opens the page, resolves every field
via the playbook's strategies (label → role → placeholder → css, in the
card's order), fills from the ApplicationPacket, enumerates screening
questions, and returns a FillReport with a full-page screenshot.

**There is no submit here.** Not as a parameter, not as dead code — the
PART-05 contract. Part 6 adds submission as a diff owners can read.

The engine never improvises: a field the playbook doesn't name stays
untouched, a question the packet doesn't answer is *reported*, and any
abort_on marker immediately freezes the page and ends the run.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.jobs.circuit import Abort, detect_abort
from app.jobs.packet import ApplicationPacket
from app.jobs.playbooks.base import FieldSpec, Playbook

log = logging.getLogger(__name__)

NAV_TIMEOUT_MS = 20_000
MARKER_TIMEOUT_MS = 8_000

class EngineUnavailable(RuntimeError):
    """Playwright (or its browser) is not installed — say it plainly."""


@dataclass
class FoundQuestion:
    text: str
    input_type: str
    filled: bool


@dataclass
class FillReport:
    playbook_id: str
    url: str
    status: str  # "filled" | "partial" | "aborted"
    resolved: list[str] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    questions: list[FoundQuestion] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    screenshot_path: str = ""
    interactions: list[str] = field(default_factory=list)
    abort: Abort | None = None

    @property
    def filled_anything(self) -> bool:
        return any(e.startswith("fill:") or e.startswith("upload:") for e in self.interactions)


def _screenshot_name(url: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", url.lower())[-80:].strip("-")
    return f"{slug}-{int(time.time())}.png"


class _Engine:
    """One fill run: one browser context, one page, one report.
    A plain class (not functions) because the interaction trail and the
    browser handle are per-run state, and run-scoping both prevents leaks."""

    def __init__(self, playbook: Playbook, packet: ApplicationPacket, url: str,
                 out_dir: Path) -> None:
        self.pb = playbook
        self.packet = packet
        self.url = url
        self.out_dir = out_dir
        self.report = FillReport(playbook_id=playbook.id, url=url, status="partial")
        self._aborted = False

    # ---- tracing: the report is the audit trail ----------------------

    def _mark(self, event: str) -> None:
        self.report.interactions.append(event)

    # ---- abort --------------------------------------------------------

    def _check_abort(self, page: Any) -> None:
        """Freeze-and-exit if any abort_on marker is present. Post-abort the
        run records one screenshot (evidence) and NOTHING ELSE — the card's
        test asserts zero further *interactions* (fill/upload/click), which
        is the honest reading of "never works around": a screenshot is
        observation, not interaction with the form."""
        if self._aborted:
            return
        html = page.content()
        hit, advisories = detect_abort(html, page.url, self.pb.abort_on)
        # Advisory captcha signals name "submit-time anti-bot, fill proceeds"
        # — the dry-run contract is a filled-form SCREENSHOT, and a challenge
        # that only materializes at submit is reportable, not blocking (the
        # blocking lane covers puzzles that are actually presented).
        for a in advisories:
            if a not in self.report.warnings:
                self.report.warnings.append(a)
        if hit:
            self._aborted = True
            self.report.status = "aborted"
            self.report.abort = hit
            self._mark(f"abort:{hit.marker}")

    # ---- locator resolution ------------------------------------------

    def _locate(self, page: Any, spec: FieldSpec) -> Any | None:
        """Accessible-first resolution, exactly the card's order."""
        try:
            if spec.strategy == "label":
                loc = page.get_by_label(spec.match)
            elif spec.strategy == "role":
                # "button[Attach]" → role button, accessible name Attach
                m = re.match(r"(\w+)\[(.+)\]", spec.match)
                if not m:
                    return None
                loc = page.get_by_role(m.group(1), name=re.compile(m.group(2), re.I))
            elif spec.strategy == "placeholder":
                loc = page.get_by_placeholder(spec.match)
            else:  # css
                loc = page.locator(spec.match)
            count = loc.count()
            if count == 0:
                return None
            if count > 1:
                self.report.warnings.append(f"{spec.match!r} resolved {count}×; using first")
                loc = loc.first
            return loc
        except Exception as e:  # locator APIs raise on closed page etc.
            self.report.warnings.append(f"{spec.match!r}: {type(e).__name__}")
            return None

    # ---- filling one field -------------------------------------------

    def _fill_field(self, page: Any, name: str, spec: FieldSpec) -> None:
        if self._aborted:
            return
        value = self.packet._field_value(name)
        kind_value = (
            self.packet.cover_letter_text if name == "cover_letter" else self.packet.resume_path
            if name == "resume" else value
        )
        if not kind_value:
            if spec.required:
                self.report.unresolved.append(name)
                self._mark(f"unresolved-required:{name}")
            return
        loc = self._locate(page, spec)
        if loc is None:
            if spec.required:
                self.report.unresolved.append(name)
                self._mark(f"unresolved-required:{name}")
            return
        try:
            if spec.kind == "file" or (spec.kind == "file_or_text" and name == "resume"):
                # Modern GH boards: get_by_label resolves to the role=group
                # CONTAINER (aria-labelledby the upload label) — the input is
                # hidden inside. Resolve to the actual input before upload,
                # never click a mystery node.
                tag = loc.evaluate("el => el.tagName.toLowerCase()")
                if tag != "input":
                    inner = loc.locator("input[type=file]")
                    if inner.count():
                        loc = inner.first
                loc.set_input_files(str(kind_value))
                self._mark(f"upload:{name}")
                self.report.resolved.append(name)
            elif spec.kind == "file_or_text":
                # cover_letter: prefer the file if configured — packet only
                # carries text today, so honest path is textarea fill
                loc.fill(str(kind_value))
                self._mark(f"fill:{name}")
                self.report.resolved.append(name)
            else:
                loc.fill(str(kind_value))
                self._mark(f"fill:{name}")
                self.report.resolved.append(name)
        except Exception as e:
            self.report.unresolved.append(name)
            self.report.warnings.append(f"{name}: {type(e).__name__}: {e}")
            self._mark(f"unresolved-error:{name}")
        # CAPTCHAs that appear on focus (Turnstile) are caught before the
        # next field — every fill cycle pays one abort check.
        self._check_abort(page)

    # ---- screening questions ------------------------------------------

    def _fill_questions(self, page: Any) -> None:
        q = self.pb.questions
        if self._aborted or q.get("strategy") != "enumerate":
            return
        containers = page.locator(q.get("container") or "form")
        want_types = set(q.get("input_types") or [])
        for i in range(containers.count()):
            if self._aborted:
                return
            box = containers.nth(i)
            label_loc = box.locator(q.get("prompt_from") or "label")
            if label_loc.count() == 0:
                continue
            text = label_loc.first.inner_text().strip()
            if not text:
                continue
            answer = self.packet.answer_for(text)
            ctrl_kind = "text"
            if box.locator("select").count():
                ctrl_kind = "select"
            elif box.locator("input[type=checkbox]").count():
                ctrl_kind = "checkbox"
            elif box.locator("input[type=radio]").count():
                ctrl_kind = "radio"
            self.report.questions.append(FoundQuestion(text=text, input_type=ctrl_kind,
                filled=False))
            if not answer or ctrl_kind not in want_types:
                self._mark(f"question-skip:{text[:60]}")
                continue
            try:
                self._answer_control(box, ctrl_kind, str(answer))
                self.report.questions[-1].filled = True
                self._mark(f"fill:question:{text[:60]}")
            except Exception:
                self._mark(f"question-error:{text[:60]}")
            self._check_abort(page)

    def _answer_control(self, box: Any, ctrl_kind: str, answer: str) -> None:
        if ctrl_kind == "text":
            loc = box.locator("input[type=text],input:not([type]),textarea")
            if loc.count():
                loc.first.fill(answer)
        elif ctrl_kind == "select" and box.locator("select").count():
            box.locator("select").first.select_option(label=answer)
        else:  # radio | checkbox — accessible-name first, then bank-value
            sel = "input[type=radio]" if ctrl_kind == "radio" else "input[type=checkbox]"
            labelled = box.get_by_label(answer)
            if labelled.count():
                labelled.first.check()
                return
            target = box.locator(sel)
            for j in range(target.count()):
                if (target.nth(j).get_attribute("value") or "").lower() == answer.lower():
                    target.nth(j).check()
                    return
            # yes/no bank answer on a boolean question: check the only box
            if target.count() == 1 and answer.lower() in ("yes", "true"):
                target.first.check()

    # ---- the run ------------------------------------------------------

    def run(self) -> FillReport:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as e:
            raise EngineUnavailable(
                "playwright not installed — pip install playwright && playwright install chromium"
            ) from e

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                ctx = browser.new_context()
                page = ctx.new_page()
                self._mark("goto")
                page.goto(self.url, timeout=NAV_TIMEOUT_MS, wait_until="domcontentloaded")
                self._check_abort(page)

                # Wait for ONE detect marker — proof the form is there at all
                if self.pb.detect_dom_markers and not self._aborted:
                    found = False
                    for marker in self.pb.detect_dom_markers:
                        try:
                            page.wait_for_selector(marker, timeout=MARKER_TIMEOUT_MS)
                            found = True
                            self._mark(f"wait:{marker}")
                            break
                        except Exception:
                            continue
                    if not found:
                        self.report.warnings.append("no detect marker — form may not have loaded")

                if not self._aborted:
                    for name, spec in self.pb.fields.items():
                        self._fill_field(page, name, spec)
                    self._fill_questions(page)

                self.out_dir.mkdir(parents=True, exist_ok=True)
                shot = self.out_dir / _screenshot_name(self.url)
                page.screenshot(path=str(shot), full_page=True)
                self._mark("screenshot")
                self.report.screenshot_path = str(shot)

                if not self._aborted and not self.report.unresolved:
                    self.report.status = "filled"
                elif not self._aborted:
                    self.report.status = "partial"
            finally:
                browser.close()
        return self.report


def fill(playbook: Playbook, packet: ApplicationPacket, url: str, *,
         out_dir: Path | str = "data/dryrun") -> FillReport:
    """The PART-05 public API. Deliberately no `submit` parameter — the
    card says it does not exist yet: not as a flag, not as dead code."""
    return _Engine(playbook, packet, url, Path(out_dir)).run()
