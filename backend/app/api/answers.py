"""Answer bank routes (task A1): the user's saved screening answers.

Everything here is the user's own words. `resolve` exists so the apply
drawer can show, per form question, the saved answer or the reason it
must ask — it never produces a value the user didn't enter.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api.deps import answer_service
from app.identity import CurrentUser
from app.schemas import AnswerOut, AnswerResolutionOut, AnswerResolveIn, AnswerSaveIn
from app.services.answer_service import AnswerService
from app.services.job_profile_service import feature_enabled

router = APIRouter(tags=["answers"])

Svc = Annotated[AnswerService, Depends(answer_service)]


@router.get("/answers", response_model=list[AnswerOut])
def list_answers(user_id: CurrentUser, svc: Svc):
    feature_enabled()
    return svc.list(user_id)


@router.put("/answers/{key}", response_model=AnswerOut)
def save_answer(key: str, body: AnswerSaveIn, user_id: CurrentUser, svc: Svc):
    """Catalog slot by key, or — with `question` set — a custom question
    (its key is derived from the text; the path key is then ignored)."""
    feature_enabled()
    if body.question:
        return svc.save(user_id, body.value, question=body.question)
    return svc.save(user_id, body.value, key=key)


@router.delete("/answers/{key}", status_code=204)
def delete_answer(key: str, user_id: CurrentUser, svc: Svc):
    feature_enabled()
    svc.delete(user_id, key)
    return Response(status_code=204)


@router.post("/answers/resolve", response_model=list[AnswerResolutionOut])
def resolve_answers(body: AnswerResolveIn, user_id: CurrentUser, svc: Svc):
    feature_enabled()
    return [
        AnswerResolutionOut(
            question=r.question,
            status=r.status,
            key=r.key,
            label=r.label,
            value=r.value,
            sensitive=r.sensitive,
            source=r.source,
            candidates=list(r.candidates),
        )
        for r in svc.resolve(user_id, body.questions)
    ]
