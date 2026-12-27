"""Playbook schema + loader + validation (PART-05).

DESIGN-JOBS §6: per-site knowledge is YAML *data* — adding a site is a file,
never a code change. The loader is STRICT: an unknown key anywhere fails at
load time (the PART-05 card's "fails loudly" done-when), because a silently
ignored YAML line is a silently ignored selector change.

Also per §6: raw-CSS strategy on a *required* field logs a load-time warning
(accessible names outlive class names by years; CSS is the last resort).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

log = logging.getLogger(__name__)

PLAYBOOK_DIR = Path(__file__).parent

PLAYBOOK_DIR_ENV = "PLAYBOOK_DIR"  # tests point this at fixtures


class PlaybookError(Exception):
    """Base for every playbook load/validation failure."""


class PlaybookMissingError(PlaybookError):
    """The YAML for a known site does not exist. Callers degrade, never crash."""


class PlaybookUnknownKeyError(PlaybookError):
    """A key no code path reads — reject at load, not at 2 a.m."""


_FIELD_STRATEGIES = {"label", "role", "placeholder", "css"}
_FIELD_KINDS = {"text", "file", "file_or_text", "select", "radio", "checkbox"}
_TOP_KEYS = {"id", "tier", "requires_session", "rate_limit", "detect", "fields", "questions",
    "submit", "abort_on"}
_DETECT_KEYS = {"url_patterns", "dom_markers"}
_FIELD_KEYS = {"strategy", "match", "kind", "required"}
_RATE_KEYS = {"per_minute", "per_day", "jitter_ms"}
_QUESTION_KEYS = {"strategy", "container", "prompt_from", "input_types"}
_SUBMIT_KEYS = {"selector", "confirm_markers"}
_ABORT_VALUES = {"captcha", "login_wall", "unexpected_payment_field"}


@dataclass(frozen=True)
class FieldSpec:
    strategy: str
    match: str
    kind: str = "text"
    required: bool = False


@dataclass(frozen=True)
class Playbook:
    id: str
    tier: str
    requires_session: bool
    rate_limit: dict[str, Any]
    detect_url_patterns: list[str]
    detect_dom_markers: list[str]
    fields: dict[str, FieldSpec]
    questions: dict[str, Any]
    submit: dict[str, Any]
    abort_on: list[str]


def _check_keys(where: str, obj: dict, allowed: set[str]) -> None:
    unknown = set(obj) - allowed
    if unknown:
        raise PlaybookUnknownKeyError(f"{where}: unknown keys {sorted(unknown)}")


def parse_playbook(raw: dict[str, Any], *, source: str) -> Playbook:
    """Validate one parsed YAML dict. Raises PlaybookError on anything off."""
    _check_keys(source, raw, _TOP_KEYS)

    for k in ("id", "tier", "fields"):
        if k not in raw:
            raise PlaybookError(f"{source}: missing required key '{k}'")

    detect = raw.get("detect") or {}
    _check_keys(f"{source}.detect", detect, _DETECT_KEYS)
    rate = raw.get("rate_limit") or {}
    _check_keys(f"{source}.rate_limit", rate, _RATE_KEYS)

    fields: dict[str, FieldSpec] = {}
    for name, spec in (raw["fields"] or {}).items():
        _check_keys(f"{source}.fields.{name}", spec, _FIELD_KEYS)
        strategy = spec.get("strategy")
        if strategy not in _FIELD_STRATEGIES:
            raise PlaybookError(f"{source}.fields.{name}: bad strategy {strategy!r}")
        kind = spec.get("kind", "text")
        if kind not in _FIELD_KINDS:
            raise PlaybookError(f"{source}.fields.{name}: bad kind {kind!r}")
        if not spec.get("match"):
            raise PlaybookError(f"{source}.fields.{name}: empty match")
        fs = FieldSpec(
            strategy=strategy,
            match=str(spec["match"]),
            kind=kind,
            required=bool(spec.get("required", False)),
        )
        # §6: CSS on a required field is permitted but warned — it is the
        # first thing a page redesign breaks, and the warning must exist at
        # load time, not in a dead log nobody tail-reads.
        if fs.strategy == "css" and fs.required:
            log.warning(
                "playbook %s: required field %r uses strategy=css — accessible "
                "names outlive class names; prefer label/role",
                source,
                name,
            )
        fields[name] = fs

    questions = raw.get("questions") or {}
    _check_keys(f"{source}.questions", questions, _QUESTION_KEYS)
    submit = raw.get("submit") or {}
    _check_keys(f"{source}.submit", submit, _SUBMIT_KEYS)

    abort_on = list(raw.get("abort_on") or [])
    bad = [a for a in abort_on if a not in _ABORT_VALUES]
    if bad:
        raise PlaybookError(f"{source}.abort_on: unknown markers {bad}")

    return Playbook(
        id=str(raw["id"]),
        tier=str(raw["tier"]),
        requires_session=bool(raw.get("requires_session", False)),
        rate_limit=rate,
        detect_url_patterns=[str(p) for p in (detect.get("url_patterns") or [])],
        detect_dom_markers=[str(p) for p in (detect.get("dom_markers") or [])],
        fields=fields,
        questions=questions,
        submit=submit,
        abort_on=abort_on,
    )


def load_playbook(site_id: str, *, base_dir: Path | None = None) -> Playbook:
    """Load one site playbook. Missing file → PlaybookMissingError (the
    caller degrades; discovery never crashes — PART-05 done-when)."""
    import os

    root = base_dir or Path(os.environ.get(PLAYBOOK_DIR_ENV, PLAYBOOK_DIR))
    path = root / f"{site_id}.yaml"
    if not path.exists():
        raise PlaybookMissingError(f"no playbook at {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:  # bad YAML is a loud error, not a shrug
        raise PlaybookError(f"{path}: YAML parse failed: {e}") from e
    if not isinstance(raw, dict):
        raise PlaybookError(f"{path}: top level must be a mapping")
    return parse_playbook(raw, source=path.name)
