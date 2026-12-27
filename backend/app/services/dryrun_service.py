"""Dry-run service (PART-05) — admin-only, developer-facing.

Assembles the ApplicationPacket for a user (latest resume's contact block +
answer bank), hands the URL + packet to the generic engine, and returns the
FillReport with the screenshot path. NO submission exists here — Part 5's
card forbids the word in the fill API, so the URL can only be one that maps
to a shipped playbook (greenhouse.yaml, lever.yaml); anything else is a
plain explanation, not a traceback.
"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.jobs import engine as eng
from app.jobs.packet import build_packet
from app.jobs.playbooks.base import (
    PlaybookError,
    PlaybookMissingError,
    load_playbook,
)
from app.models import AnswerBankEntry, Resume
from app.services import storage


class DryRunError(RuntimeError):
    pass


SITES = {"greenhouse", "lever"}


def _guess_site(url: str) -> str | None:
    low = url.lower()
    if "greenhouse" in low:
        return "greenhouse"
    if "lever.co" in low:
        return "lever"
    return None


def _pick_resume(db: Session, user_id) -> Resume | None:
    from sqlalchemy import select

    return db.scalars(
        select(Resume)
        .where(Resume.user_id == user_id, Resume.parse_status == "ready")
        .order_by(Resume.created_at.desc() if hasattr(Resume, "created_at") else Resume.id)
    ).first()


def _materialize_resume_file(resume: Resume, tmpdir: Path) -> Path:
    """The engine needs a real file path for set_input_files; stream the
    stored bytes to tmp. Filename mirrors the upload so the form display
    reads sensibly."""
    from app.config import settings

    raw = storage.get_object(settings.s3_bucket_uploads, resume.storage_key)
    name = resume.storage_key.rsplit("/", 1)[-1] or "resume.pdf"
    dest = tmpdir / name
    dest.write_bytes(raw)
    return dest


def _answers_from_bank(db: Session, user_id) -> dict[str, str]:
    from sqlalchemy import select

    out: dict[str, str] = {}
    for row in db.scalars(select(AnswerBankEntry).where(AnswerBankEntry.user_id == user_id)):
        for pat in row.question_patterns or []:
            out[str(pat)] = row.value
    return out


def run_dry_run(db: Session, user_id, url: str, out_dir: Path) -> dict[str, Any]:
    """One bounded call: classify the URL, build the packet, fill dry.
    Returns a JSON-friendly dict (report + site + screenshot filename)."""
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        raise DryRunError("url must be http(s) — a real employer board URL")

    site = _guess_site(url)
    if not site:
        raise DryRunError(
            "playbooks exist for greenhouse/lever only (Part 5); this URL maps to none — "
            "discovery-time classification stays 'unknown' with no crash, by design"
        )
    try:
        pb = load_playbook(site)
    except PlaybookMissingError as e:
        raise DryRunError(f"playbook missing (degraded like discovery does): {e}") from e
    except PlaybookError as e:
        raise DryRunError(f"playbook failed validation: {e}") from e

    resume = _pick_resume(db, user_id)
    if not resume:
        raise DryRunError("no parsed resume for this user — upload one first")

    tmpdir = Path(tempfile.mkdtemp(prefix="dryrun-"))
    try:
        resume_file = _materialize_resume_file(resume, tmpdir)
        packet = build_packet(
            dict(resume.structured_data.get("contact") or {}),
            resume_path=str(resume_file),
            profile_location=str(
                (resume.structured_data.get("contact") or {}).get("location") or ""
            ),
            answers=_answers_from_bank(db, user_id),
        )
        try:
            report = eng.fill(pb, packet, url, out_dir=out_dir)
        except eng.EngineUnavailable as e:
            raise DryRunError(str(e)) from e
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    d = asdict(report)
    d["site"] = site
    # Screenshot path → filename only; the admin route serves it.
    d["screenshot_name"] = Path(report.screenshot_path).name if report.screenshot_path else ""
    return d
