from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import (
    admin,
    analysis,
    answers,
    chat,
    exports,
    health,
    job_profiles,
    jobs,
    resumes,
    suggestions,
    tailoring,
    templates,
    users,
    versions,
)
from app.db import init_db
from app.services.exceptions import (
    ConflictError,
    DomainError,
    NotFoundError,
    QuotaExceeded,
    ValidationError,
    WriterUnavailable,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="ResumeAI", version="1.0.0", lifespan=lifespan)

# Vite proxies /api in dev, so CORS is a safety net rather than the mechanism.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Domain exceptions are translated once, here — services never import HTTP types.
@app.exception_handler(NotFoundError)
async def _not_found(request: Request, exc: NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc) or "Not found"})


@app.exception_handler(QuotaExceeded)
async def _quota(request: Request, exc: QuotaExceeded):
    return JSONResponse(status_code=429, content={"detail": str(exc)})


@app.exception_handler(WriterUnavailable)
async def _writer_unavailable(_request, exc: WriterUnavailable):
    # 503 + Retry-After: unlike the 422 this replaced, it tells the client the
    # failure is upstream, transient, and worth trying again.
    retry = getattr(exc, "retry_after_seconds", None)
    headers = {"Retry-After": str(int(retry))} if retry else {}
    return JSONResponse(status_code=503, content={"detail": str(exc)}, headers=headers)


@app.exception_handler(ValidationError)
async def _validation(request: Request, exc: ValidationError):
    # `reason` lets the client branch on WHY, instead of pattern-matching the
    # prose or -- as it did -- offering "Try again" for a permanent decline.
    body: dict[str, object] = {"detail": str(exc)}
    reason = getattr(exc, "reason", None)
    if reason:
        body["reason"] = reason
    return JSONResponse(status_code=422, content=body)


@app.exception_handler(ConflictError)
async def _conflict(_request, exc: ConflictError):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(DomainError)
async def _domain(request: Request, exc: DomainError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


for module in (
    health,
    users,
    templates,
    resumes,
    analysis,
    tailoring,
    suggestions,
    chat,
    versions,
    exports,
    admin,
    job_profiles,
    jobs,
    answers,
):
    app.include_router(module.router, prefix="/api")
