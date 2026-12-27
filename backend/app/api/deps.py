from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.identity import CurrentUser  # noqa: F401  re-exported for controllers
from app.repositories.agent_run_repository import AgentRunRepository
from app.repositories.analysis_repository import AnalysisRepository
from app.repositories.chat_repository import ChatRepository
from app.repositories.job_answer_repository import AnswerBankRepository
from app.repositories.job_description_repository import JobDescriptionRepository
from app.repositories.job_match_repository import JobMatchRepository
from app.repositories.job_posting_repository import JobPostingRepository
from app.repositories.job_profile_repository import JobSearchProfileRepository
from app.repositories.job_run_repository import JobRunRepository
from app.repositories.resume_repository import ResumeRepository
from app.repositories.suggestion_repository import SuggestionRepository
from app.repositories.tailoring_repository import TailoringRepository
from app.repositories.template_repository import TemplateRepository
from app.repositories.user_repository import UserRepository
from app.repositories.vector_repository import VectorRepository
from app.repositories.version_repository import VersionRepository
from app.services.agent_run_service import AgentRunService
from app.services.analysis_service import AnalysisService
from app.services.answer_service import AnswerService
from app.services.chat_service import ChatService
from app.services.export_service import ExportService
from app.services.job_description_service import JobDescriptionService
from app.services.job_profile_service import JobProfileService
from app.services.job_search_service import JobSearchService
from app.services.parsing import ParsingService
from app.services.resume_service import ResumeService
from app.services.suggestion_service import SuggestionService
from app.services.tailoring_service import TailoringService
from app.services.template_service import TemplateService
from app.services.user_service import UserService
from app.services.version_service import VersionService

DbSession = Annotated[Session, Depends(get_db)]


# ---------- repositories (one Session per request, shared by all) ----------
def user_repo(db: DbSession) -> UserRepository:
    return UserRepository(db)


def template_repo(db: DbSession) -> TemplateRepository:
    return TemplateRepository(db)


def resume_repo(db: DbSession) -> ResumeRepository:
    return ResumeRepository(db)


def version_repo(db: DbSession) -> VersionRepository:
    return VersionRepository(db)


def analysis_repo(db: DbSession) -> AnalysisRepository:
    return AnalysisRepository(db)


def jd_repo(db: DbSession) -> JobDescriptionRepository:
    return JobDescriptionRepository(db)


def tailoring_repo(db: DbSession) -> TailoringRepository:
    return TailoringRepository(db)


def suggestion_repo(db: DbSession) -> SuggestionRepository:
    return SuggestionRepository(db)


def chat_repo(db: DbSession) -> ChatRepository:
    return ChatRepository(db)


def vector_repo(db: DbSession) -> VectorRepository:
    return VectorRepository(db)


def agent_run_repo(db: DbSession) -> AgentRunRepository:
    return AgentRunRepository(db)


# ---------- services ----------
def version_service(
    versions: Annotated[VersionRepository, Depends(version_repo)],
    resumes: Annotated[ResumeRepository, Depends(resume_repo)],
) -> VersionService:
    return VersionService(versions, resumes)


def user_service(
    users: Annotated[UserRepository, Depends(user_repo)],
) -> UserService:
    return UserService(users)


def template_service(
    templates: Annotated[TemplateRepository, Depends(template_repo)],
) -> TemplateService:
    return TemplateService(templates)


def resume_service(
    resumes: Annotated[ResumeRepository, Depends(resume_repo)],
    templates: Annotated[TemplateRepository, Depends(template_repo)],
    vectors: Annotated[VectorRepository, Depends(vector_repo)],
    versions: Annotated[VersionService, Depends(version_service)],
    suggestions: Annotated[SuggestionRepository, Depends(suggestion_repo)],
) -> ResumeService:
    return ResumeService(resumes, templates, vectors, versions, suggestions)


def parsing_service(
    resumes: Annotated[ResumeRepository, Depends(resume_repo)],
    vectors: Annotated[VectorRepository, Depends(vector_repo)],
    versions: Annotated[VersionService, Depends(version_service)],
) -> ParsingService:
    # vectors is required so UPLOADED resumes get indexed for grounding
    # retrieval; previously only the seeder ever called index_resume.
    # versions lets reparse() record a restore point before it overwrites
    # whatever the user had edited.
    return ParsingService(resumes, vectors, versions)


def analysis_service(
    analyses: Annotated[AnalysisRepository, Depends(analysis_repo)],
    resumes: Annotated[ResumeRepository, Depends(resume_repo)],
    vectors: Annotated[VectorRepository, Depends(vector_repo)],
    runs: Annotated[AgentRunRepository, Depends(agent_run_repo)],
) -> AnalysisService:
    return AnalysisService(analyses, resumes, vectors, runs)


def tailoring_service(
    sessions: Annotated[TailoringRepository, Depends(tailoring_repo)],
    suggestions: Annotated[SuggestionRepository, Depends(suggestion_repo)],
    resumes: Annotated[ResumeRepository, Depends(resume_repo)],
    jds: Annotated[JobDescriptionRepository, Depends(jd_repo)],
    vectors: Annotated[VectorRepository, Depends(vector_repo)],
    runs: Annotated[AgentRunRepository, Depends(agent_run_repo)],
) -> TailoringService:
    return TailoringService(sessions, suggestions, resumes, jds, vectors, runs)


def suggestion_service(
    suggestions: Annotated[SuggestionRepository, Depends(suggestion_repo)],
    resumes: Annotated[ResumeRepository, Depends(resume_repo)],
    sessions: Annotated[TailoringRepository, Depends(tailoring_repo)],
    versions: Annotated[VersionService, Depends(version_service)],
    # Mirrors edits into the chat transcript. Injected rather than imported
    # so a test can construct the service without one.
    chats: Annotated[ChatRepository, Depends(chat_repo)],
) -> SuggestionService:
    return SuggestionService(suggestions, resumes, sessions, versions, chats)


def chat_service(
    chats: Annotated[ChatRepository, Depends(chat_repo)],
    resumes: Annotated[ResumeRepository, Depends(resume_repo)],
    suggestions: Annotated[SuggestionRepository, Depends(suggestion_repo)],
    users: Annotated[UserRepository, Depends(user_repo)],
    vectors: Annotated[VectorRepository, Depends(vector_repo)],
    runs: Annotated[AgentRunRepository, Depends(agent_run_repo)],
    # Gap keywords for the skills advice.
    sessions: Annotated[TailoringRepository, Depends(tailoring_repo)],
) -> ChatService:
    return ChatService(chats, resumes, suggestions, users, vectors, runs, sessions)


def export_service(
    resumes: Annotated[ResumeRepository, Depends(resume_repo)],
    templates: Annotated[TemplateRepository, Depends(template_repo)],
) -> ExportService:
    # templates is required for the PDF to honour design_tokens; without it
    # every template would export identically.
    return ExportService(resumes, templates)


def jd_service(
    jds: Annotated[JobDescriptionRepository, Depends(jd_repo)],
) -> JobDescriptionService:
    return JobDescriptionService(jds)


def answer_service(db: DbSession) -> AnswerService:
    return AnswerService(AnswerBankRepository(db))


def job_profile_repo(db: DbSession) -> JobSearchProfileRepository:
    return JobSearchProfileRepository(db)


def job_posting_repo(db: DbSession) -> JobPostingRepository:
    return JobPostingRepository(db)


def job_match_repo(db: DbSession) -> JobMatchRepository:
    return JobMatchRepository(db)


def job_profile_service(
    profiles: Annotated[JobSearchProfileRepository, Depends(job_profile_repo)],
    resumes: Annotated[ResumeRepository, Depends(resume_repo)],
) -> JobProfileService:
    return JobProfileService(profiles, resumes)


def job_run_repo(db: DbSession) -> JobRunRepository:
    return JobRunRepository(db)


def job_search_service(
    profiles: Annotated[JobSearchProfileRepository, Depends(job_profile_repo)],
    postings: Annotated[JobPostingRepository, Depends(job_posting_repo)],
    matches: Annotated[JobMatchRepository, Depends(job_match_repo)],
    runs: Annotated[JobRunRepository, Depends(job_run_repo)],
) -> JobSearchService:
    return JobSearchService(profiles, postings, matches, runs=runs)


def agent_run_service(
    runs: Annotated[AgentRunRepository, Depends(agent_run_repo)],
) -> AgentRunService:
    return AgentRunService(runs)
