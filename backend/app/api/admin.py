from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import agent_run_service, jd_service
from app.db import SessionLocal
from app.identity import CurrentUser
from app.models import JobRun
from app.schemas import AgentRunOut, JobDescriptionOut, JobRunOut
from app.services.agent_run_service import AgentRunService
from app.services.job_description_service import JobDescriptionService

router = APIRouter(tags=["admin"])


@router.get("/sample-jd", response_model=JobDescriptionOut)
def sample_jd(svc: Annotated[JobDescriptionService, Depends(jd_service)]):
    return svc.sample()


@router.get("/admin/agent-runs", response_model=list[AgentRunOut])
def agent_runs(
    user_id: CurrentUser,
    svc: Annotated[AgentRunService, Depends(agent_run_service)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    return svc.list_runs(user_id, limit)


@router.get("/admin/job-runs", response_model=list[JobRunOut])
def job_runs(user_id: CurrentUser, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    """Run log surface (PART-04): the queue's recent rows with counts and
    errors — ownership-filtered like everything else: a run is a private
    audit trail, not an analytics stream."""
    with SessionLocal() as db:
        from sqlalchemy import select

        rows = list(
            db.scalars(
                select(JobRun)
                .where(JobRun.user_id == user_id)
                .order_by(JobRun.created_at.desc())
                .limit(limit)
            )
        )
        return [
            JobRunOut(
                run_id=str(r.id),
                kind=r.kind,
                status=r.status,
                counts_per_source=r.counts_per_source or {},
                errors=[dict(e) for e in (r.errors or [])],
                attempt_count=r.attempt_count,
                created_at=r.created_at.isoformat(),
                updated_at=r.updated_at.isoformat(),
                heartbeat_at=r.heartbeat_at.isoformat() if r.heartbeat_at else None,
            )
            for r in rows
        ]


# ---- PART-05: playbook dry-run (developer-facing, not in user nav) --------
#
# ONE way in: an employer board URL we already have a playbook for. The
# report comes back with what would have been filled and the full-page
# screenshot — NOTHING is submitted; there is no submit path in the engine.

DRYRUN_DIR = __import__("pathlib").Path("data/dryrun")


@router.get("/admin/jobs/dry-run")
def jobs_dry_run(user_id: CurrentUser, url: Annotated[str, Query(min_length=8)]):
    """Fill a real Greenhouse/Lever form dry and report. Playwright runs
    synchronously inside a threadpool (this is a sync def route); a slow
    employer page costs NAV_TIMEOUT_MS, never hangs the loop."""
    from fastapi import HTTPException

    from app.services.dryrun_service import DryRunError, run_dry_run

    DRYRUN_DIR.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        try:
            return run_dry_run(db, user_id, url, DRYRUN_DIR)
        except DryRunError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e


@router.get("/admin/jobs/dry-run-shots/{name}")
def jobs_dry_run_shot(user_id: CurrentUser, name: str):
    """Serve a dry-run screenshot by FILENAME ONLY — path segments are
    rejected so …/ traversal dies at the route surface."""
    from fastapi import HTTPException
    from fastapi.responses import FileResponse

    if "/" in name or "\\" in name or ".." in name:
        raise HTTPException(status_code=400, detail="bad name")
    f = DRYRUN_DIR / name
    if not f.exists():
        raise HTTPException(status_code=404, detail="no such screenshot")
    return FileResponse(str(f), media_type="image/png")
