"""Search-profile routes (PART-02). Zero network calls to any job board —
the feed and search land in Part 3 on top of exactly this profile."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import job_profile_service
from app.identity import CurrentUser
from app.models import JobSearchProfile
from app.schemas import JobProfileOut, JobProfilePatchIn
from app.services.job_profile_service import (
    JobProfileService,
    feature_enabled,
    seniority_for_years,
)

router = APIRouter(tags=["job-profiles"])

Svc = Annotated[JobProfileService, Depends(job_profile_service)]


def _out(profile: JobSearchProfile) -> JobProfileOut:
    out = JobProfileOut.model_validate(profile)
    out.seniority = seniority_for_years(profile.experience_years)
    return out


@router.post(
    "/resumes/{resume_id}/job-profile/derive",
    response_model=JobProfileOut,
    status_code=201,
)
def derive(resume_id: uuid.UUID, user_id: CurrentUser, svc: Svc):
    """Idempotent: an existing profile is RETURNED (201 stands for
    "the profile resource is ready"), never re-derived — user edits must
    survive a second click. Use /regenerate for a rebuild."""
    feature_enabled()
    return _out(svc.derive(resume_id, user_id))


@router.get("/resumes/{resume_id}/job-profile", response_model=JobProfileOut)
def get_for_resume(resume_id: uuid.UUID, user_id: CurrentUser, svc: Svc):
    feature_enabled()
    return _out(svc.get_for_resume(resume_id, user_id))


@router.get("/job-profiles/{profile_id}", response_model=JobProfileOut)
def get_by_id(profile_id: uuid.UUID, user_id: CurrentUser, svc: Svc):
    """Part 3's feed needs the profile by id (for seniority + its own
    empty-state); Part 2 only exposed the resume-keyed read."""
    feature_enabled()
    return _out(svc.get(profile_id, user_id))


@router.patch("/job-profiles/{profile_id}", response_model=JobProfileOut)
def patch(profile_id: uuid.UUID, body: JobProfilePatchIn, user_id: CurrentUser, svc: Svc):
    feature_enabled()
    return _out(svc.patch(profile_id, user_id, body.model_dump(exclude_unset=True)))


@router.post("/job-profiles/{profile_id}/regenerate", response_model=JobProfileOut)
def regenerate(
    profile_id: uuid.UUID,
    user_id: CurrentUser,
    svc: Svc,
    force: bool = Query(default=False),
):
    """409 without ?force=true over a hand-edited profile — the user typed
    those chips, and re-derivation must not silently eat them."""
    feature_enabled()
    return _out(svc.regenerate(profile_id, user_id, force=force))
