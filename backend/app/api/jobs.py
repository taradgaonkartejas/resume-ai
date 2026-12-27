"""Job search + feed routes (PART-04).

Queue contract per DESIGN-JOBS §10: POST /job-profiles/{id}/search now
returns **202 + run_id**; the job runs on the worker; the frontend polls
GET /api/job-runs/{id} (counts per source + errors + status) — the same
shape Resume.parse_status already uses, no second polling convention.

The run log surface stays in the admin router (`/admin/job-runs`) — see
api/admin.py.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.api.deps import job_profile_service, job_search_service
from app.config import settings
from app.identity import CurrentUser
from app.schemas import (
    JobAlertItemOut,
    JobAlertsOut,
    JobMatchOut,
    JobMatchPatchIn,
    JobRunOut,
    JobSearchAllQueued,
    JobSearchQueued,
    JobWatchIn,
    JobWatchOut,
)
from app.services.exceptions import QuotaExceeded
from app.services.job_profile_service import (
    JobProfileService,
    feature_enabled,
    seniority_for_years,
)
from app.services.job_search_service import JobSearchService
from app.services.queue_service import QueueService

router = APIRouter(tags=["jobs"])

SearchSvc = Annotated[JobSearchService, Depends(job_search_service)]
ProfileSvc = Annotated[JobProfileService, Depends(job_profile_service)]


@router.post("/job-profiles/{profile_id}/search", status_code=202, response_model=JobSearchQueued)
def search(profile_id: uuid.UUID, user_id: CurrentUser, svc: SearchSvc):
    """Enqueue only — returns run_id in under a request tick. The service
    still enforces the one-per-minute-per-profile throttle so an impatient
    click-farm can't flood the queue; QuotaExceeded → 429 (existing map)."""
    feature_enabled()
    profile = svc.get_profile_checked(profile_id, user_id)
    db = svc.profiles.db
    queue = QueueService(db)
    # A search already queued/running for this profile IS the answer: hand
    # back its run_id so the pane tracks it. The per-minute limit only reads
    # finished runs, so without this a second click stacked a duplicate run
    # behind the first (seen live 2026-12-27).
    run = queue.in_flight_search(profile.id)
    if run is None:
        svc._enforce_rate_limit(profile)
        run = queue.enqueue(user_id, "search", {"profile_id": str(profile.id)})
    return JSONResponse(status_code=202, content=JobSearchQueued(run_id=str(run.id)).model_dump())


# ----------------------------------------------------- the Jobs screen ---
def _ensure_profiles(user_id: uuid.UUID, profiles: JobProfileService) -> None:
    """Every parsed BASE resume gets its search profile (derive is
    idempotent). Tailored copies never search — they exist for one job."""
    for resume in profiles.resumes.list_for_user(user_id):
        if resume.kind == "base" and resume.parse_status == "ready":
            profiles.derive(resume.id, user_id)


@router.get("/job-matches", response_model=list[JobMatchOut])
def all_matches(user_id: CurrentUser, svc: SearchSvc, status: str | None = None):
    """One feed across all the user's resumes: each job once, through the
    resume that matches it best (resume_id / resume_title say which)."""
    feature_enabled()
    statuses = [s for s in (status or "").split(",") if s] or None
    out = []
    for match, profile, title in svc.feed_for_user(user_id, statuses=statuses):
        row = JobMatchOut.from_models(match, seniority_for_years(profile.experience_years))
        row.resume_id = profile.resume_id
        row.resume_title = title
        out.append(row)
    return out


@router.get("/job-watch", response_model=JobWatchOut)
def get_watch(user_id: CurrentUser, svc: SearchSvc):
    feature_enabled()
    return JobWatchOut(**svc.watch_state(user_id))


@router.put("/job-watch", response_model=JobWatchOut)
def put_watch(body: JobWatchIn, user_id: CurrentUser, svc: SearchSvc, profiles: ProfileSvc):
    """Watch on = every base resume is searched on the scheduler's cadence
    (profiles are derived first if missing). Per-resume control stays in
    each resume's search profile editor."""
    feature_enabled()
    if body.enabled:
        _ensure_profiles(user_id, profiles)
    svc.set_watch(user_id, body.enabled)
    return JobWatchOut(**svc.watch_state(user_id))


@router.post("/job-search", status_code=202, response_model=JobSearchAllQueued)
def search_all(user_id: CurrentUser, svc: SearchSvc, profiles: ProfileSvc):
    """ "Refresh now" on the Jobs screen: one run per base resume. Runs
    already in flight are reused; resumes searched under a minute ago are
    skipped (counted in `throttled`). Only when nothing could start at all
    is it a 429 — then the caller has nothing to wait for."""
    feature_enabled()
    _ensure_profiles(user_id, profiles)
    queue = QueueService(svc.profiles.db)
    run_ids: list[str] = []
    throttled = 0
    for profile in svc.profiles.list_for_user(user_id):
        if profile.resume_id is None:
            continue
        run = queue.in_flight_search(profile.id)
        if run is None:
            try:
                svc._enforce_rate_limit(profile)
            except QuotaExceeded:
                throttled += 1
                continue
            run = queue.enqueue(user_id, "search", {"profile_id": str(profile.id)})
        run_ids.append(str(run.id))
    if not run_ids and throttled:
        raise QuotaExceeded("Every resume was searched under a minute ago — try again shortly.")
    return JSONResponse(
        status_code=202,
        content=JobSearchAllQueued(run_ids=run_ids, throttled=throttled).model_dump(),
    )


@router.get("/job-runs/{run_id}", response_model=JobRunOut)
def job_run(run_id: uuid.UUID, user_id: CurrentUser, svc: SearchSvc):
    """Polled by the JobsPane while queued/running; per-source counts and any
    non-fatal errors ride along — the user sees "Adzuna failed" not silence."""
    db = svc.profiles.db
    queue = QueueService(db)
    run = queue.get_checked(run_id, user_id)
    if run is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Run not found")
    return JobRunOut(
        run_id=str(run.id),
        kind=run.kind,
        status=run.status,
        counts_per_source=run.counts_per_source or {},
        errors=[dict(e) for e in (run.errors or [])],
        attempt_count=run.attempt_count,
        created_at=run.created_at.isoformat(),
        updated_at=run.updated_at.isoformat(),
        heartbeat_at=run.heartbeat_at.isoformat() if run.heartbeat_at else None,
    )


@router.get("/job-alerts", response_model=JobAlertsOut)
def job_alerts(
    user_id: CurrentUser,
    svc: SearchSvc,
    since: datetime | None = None,
    limit: int = Query(default=10, ge=1, le=50),
):
    """New relevant matches the watcher found since `since` (default: the
    last 24 h). "Seen" is the caller's `since` cursor — the header bell keeps
    it per user, so marking alerts read costs no write here."""
    feature_enabled()
    now = datetime.now(UTC)
    if since is None:
        since = now - timedelta(hours=24)
    elif since.tzinfo is None:
        since = since.replace(tzinfo=UTC)
    min_score = settings.job_alert_min_score
    total, rows = svc.new_relevant_matches(user_id, since, min_score, limit)
    return JobAlertsOut(
        count=total,
        min_score=min_score,
        checked_at=now.isoformat(),
        items=[
            JobAlertItemOut(
                match_id=str(m.id),
                profile_id=str(p.id),
                posting_id=str(m.posting_id),
                resume_id=str(p.resume_id) if p.resume_id else None,
                title=m.posting.title,
                company=m.posting.company_name_raw,
                location=m.posting.location,
                score=m.score,
                matched_keywords=list(m.matched_keywords or [])[:3],
                url=m.posting.url,
                found_at=m.created_at.replace(tzinfo=m.created_at.tzinfo or UTC).isoformat(),
            )
            for m, p in rows
        ],
    )


@router.get("/job-profiles/{profile_id}/matches", response_model=list[JobMatchOut])
def list_matches(
    profile_id: uuid.UUID,
    user_id: CurrentUser,
    svc: SearchSvc,
    status: str | None = None,
    min_score: int = 0,
):
    feature_enabled()
    profile = svc.get_profile_checked(profile_id, user_id)
    statuses = [s for s in (status or "").split(",") if s] or None
    return [
        JobMatchOut.from_models(m, seniority_for_years(profile.experience_years))
        for m in svc.matches_for(profile.id, statuses=statuses, min_score=min_score)
    ]


@router.patch("/job-matches/{match_id}", response_model=JobMatchOut)
def patch_match(
    match_id: uuid.UUID,
    body: JobMatchPatchIn,
    user_id: CurrentUser,
    svc: SearchSvc,
):
    """Status changes only (shortlist/dismiss/undo). Dismiss with a reason
    folds back into the profile's exclude_* — dismissing is vocabulary."""
    feature_enabled()
    match, profile = svc.patch_match(match_id, user_id, body)
    return JobMatchOut.from_models(match, seniority_for_years(profile.experience_years))
