"""FastAPI HTTP REST server for Crivo SLR (Standalone Web & Docker multi-user deployment)."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from crivo import __version__
from crivo.auth import (
    AuthenticationError,
    AuthService,
    CrivoError,
    PermissionDeniedError,
    RateLimiter,
    RateLimitError,
)
from crivo.config import CrivoSettings
from crivo.db import Database, new_id
from crivo.export_center import ExportCenterRequest, ExportScopePreview
from crivo.models import (
    AddMemberRequest,
    AiAnalyzerRequest,
    AiAnalyzerResult,
    AiAutoExtractionResult,
    AiAutoExtractRequest,
    AiCorpusAnswerResult,
    AiCorpusQuestionRequest,
    AiExtractionSuggestionRecord,
    AiHelpRequest,
    AiHelpResponse,
    AiProviderConfig,
    AiReviewerBatchResult,
    AiReviewerQueueRequest,
    AiRunRecord,
    AiSuggestionDecisionRequest,
    AiTaskType,
    ArticleAnnotationInput,
    ArticleAnnotationRecord,
    ArticleAttachmentInfo,
    ArticleExtractionsView,
    ArticleFullTextResponse,
    ArticleInput,
    ArticleLifecycleRequest,
    ArticleLifecycleResult,
    ArticlePdfInfo,
    ArticleRecord,
    ArticleScreeningView,
    ArticleStageMembership,
    AttachmentType,
    AuditLogEntry,
    AuthTokenResponse,
    BackgroundJobCreateRequest,
    BackgroundJobRecord,
    BatchDeletionImpact,
    BatchLifecycleResult,
    BatchStageMembershipResult,
    BulkLibraryAttachReport,
    BulkPdfConfirmRequest,
    BulkPdfPreviewReport,
    BulkPdfUploadReport,
    CalibrationSampleReport,
    ChangePasswordRequest,
    ComputeRatingsReport,
    ConflictItem,
    ConfirmPdfReferenceRequest,
    ConfirmPdfReferenceResult,
    CopyArticlesRequest,
    CopyArticlesResult,
    DeduplicationReport,
    DuplicatePairItem,
    EvidenceLocationMatch,
    ExtractionEnrollRequest,
    ExtractionEnrollmentItem,
    ExtractionEnrollResult,
    ExtractionFieldDef,
    ExtractionProgressReport,
    ExtractionRecord,
    ExtractionSchemaRecord,
    ExtractionTemplateId,
    PaginatedExtractionQueue,
    HighlightConfig,
    ImportBatchResult,
    InterRaterStatsResponse,
    InviteMemberResult,
    LibraryAttachRequest,
    LibraryBulkAttachRequest,
    LibraryDeletePreview,
    LibraryFileRecord,
    LibraryItemCreateRequest,
    LibraryItemRecord,
    LibraryQuotaInfo,
    LibraryRenameRequest,
    LibraryUploadResult,
    OcrRunResult,
    OpenAccessFetchReport,
    PaginatedWorkbench,
    PdfReferenceSuggestion,
    PdfStatus,
    PrismaFlowReport,
    PrismaSAppendix,
    PrismaSChecklistItem,
    PrismaSChecklistUpdateRequest,
    ProtocolUpdateRequest,
    ReviewBackupSummary,
    ReviewCreateRequest,
    ReviewDetail,
    ReviewInvitationInfo,
    ReviewMemberInfo,
    ReviewProgressReport,
    ReviewMetadataUpdateRequest,
    ReviewProtocol,
    ReviewReadinessChecklist,
    ReviewSummary,
    RobAssessmentRecord,
    RobInstrumentKey,
    RobInstrumentSpec,
    RobSubmitRequest,
    RobSummaryItem,
    ArticleRobView,
    ScreeningDecisionInput,
    ScreeningDecisionRecord,
    ScreeningHistoryEntry,
    ScreeningQueueResponse,
    ScreeningStage,
    SearchBatchInfo,
    SearchBatchMetadataInput,
    SnowballDirection,
    SnowballReport,
    StageMembershipRequest,
    UndoActionRequest,
    UndoActionResult,
    UpdateMemberRoleRequest,
    UserLoginRequest,
    UserProfileUpdateRequest,
    UserPublic,
    UserRegisterRequest,
    WorkbenchFacets,
    WorkbenchFilterParams,
)
from crivo.service import CrivoService


# -----------------------------------------------------------------------------
# Request DTOs for HTTP endpoints
# -----------------------------------------------------------------------------


class BlindModePayload(BaseModel):
    blind_mode: bool


class QuorumPayload(BaseModel):
    required_reviewers: int = Field(ge=1, le=20)


class AcceptInvitationPayload(BaseModel):
    token: str = Field(min_length=1)


class ForgotPasswordPayload(BaseModel):
    email: str = Field(min_length=3)
    locale: Literal["pt-BR", "en"] = "pt-BR"


class ResetPasswordPayload(BaseModel):
    token: str = Field(min_length=1)
    new_password: str = Field(min_length=8)


class PilotSamplePayload(BaseModel):
    sample_size: int = Field(default=20, ge=1, le=500)
    seed: int = 42
    reset: bool = False


class StringValuePayload(BaseModel):
    value: str = Field(min_length=1, max_length=300)


class KeywordPayload(BaseModel):
    polarity: Literal["include", "exclude"]
    keyword: str = Field(min_length=1, max_length=200)


class DirectArticlesImportPayload(BaseModel):
    source_name: str = Field(min_length=1, max_length=200)
    search_query: str = ""
    articles: list[ArticleInput | dict[str, Any]]
    run_dedup: bool = True
    auto_resolve_duplicates: bool = False


class SnowballPayload(BaseModel):
    seed_article_ids: list[str] | None = None
    direction: SnowballDirection = SnowballDirection.BOTH
    max_per_direction: int = Field(default=50, ge=1, le=200)
    auto_resolve_duplicates: bool = True


class DedupRunPayload(BaseModel):
    flag_threshold: float = Field(default=0.85, ge=0.5, le=1.0)
    auto_resolve: bool = False
    auto_resolve_threshold: float = Field(default=0.98, ge=0.5, le=1.0)


class DedupResolvePayload(BaseModel):
    duplicate_article_id: str = Field(min_length=1)
    action: Literal["confirm_duplicate", "not_duplicate"]
    keep_article_id: str | None = None


class DedupRestorePayload(BaseModel):
    discarded_article_id: str = Field(min_length=1)
    restore_as: Literal["independent", "not_duplicate"] = "independent"


class RetentionPayload(BaseModel):
    retention_days: int = Field(ge=1, le=3650)


class ScreeningDecisionsSubmitPayload(BaseModel):
    stage: ScreeningStage = ScreeningStage.TIAB
    decisions: list[ScreeningDecisionInput | dict[str, Any]]


class ConflictResolvePayload(BaseModel):
    article_id: str = Field(min_length=1)
    stage: ScreeningStage = ScreeningStage.TIAB
    decision: Literal["include", "exclude", "maybe"]
    exclusion_reason: str | None = None


class ConflictTieBreakPayload(BaseModel):
    article_id: str = Field(min_length=1)
    stage: ScreeningStage = ScreeningStage.TIAB
    exclusion_reason: str | None = None


class OpenAccessFetchPayload(BaseModel):
    article_ids: list[str] | None = None
    unpaywall_email: str = "crivo@open-slr.org"


class LocateEvidencePayload(BaseModel):
    quote: str = Field(min_length=1, max_length=5000)


class PdfStatusUpdatePayload(BaseModel):
    pdf_status: PdfStatus


class ExtractionSchemaSavePayload(BaseModel):
    fields: list[ExtractionFieldDef | dict[str, Any]]
    allow_breaking_removal: bool = True


class ApplyExtractionTemplatesPayload(BaseModel):
    templates: list[ExtractionTemplateId | str]
    append_to_existing: bool = False


class ExtractionSubmitPayload(BaseModel):
    values: dict[str, Any]
    mark_completed: bool = False


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise AuthenticationError("Missing Authorization header.")
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise AuthenticationError("Authorization header must use Bearer <token>.")
    return parts[1].strip()


def create_app(
    settings: CrivoSettings | None = None,
    *,
    static_dist_dir: Path | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application with SQLite WAL + JWT Auth + all SLR routes."""
    cfg = settings or CrivoSettings.from_env()
    db = Database(cfg.db_path)
    db.init_schema()
    auth = AuthService(db, cfg)
    auth.bootstrap_defaults()
    service = CrivoService(db, cfg, auth)

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        service.jobs.recover_interrupted_jobs()
        try:
            yield
        finally:
            service.jobs.stop_background_worker()

    app = FastAPI(
        title="Crivo SLR API",
        version=__version__,
        description="Open-source Systematic Literature Review & Scoping Review REST API",
        lifespan=lifespan,
    )

    cors_origins = list(cfg.cors_origins)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def _security_headers(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        return response

    auth_limiter = RateLimiter(max_requests=20, window_seconds=60)
    sensitive_limiter = RateLimiter(max_requests=5, window_seconds=60)

    def _enforce_rate_limit(limiter: RateLimiter, bucket_key: str) -> None:
        allowed, retry_after = limiter.check(bucket_key)
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )

    app.state.settings = cfg
    app.state.db = db
    app.state.auth = auth
    app.state.service = service
    app.state.auth_limiter = auth_limiter
    app.state.sensitive_limiter = sensitive_limiter

    @app.exception_handler(CrivoError)
    async def _handle_crivo_error(_request: Any, exc: CrivoError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "code": exc.code},
        )

    def get_current_user(
        authorization: str | None = Header(default=None),
    ) -> UserPublic:
        token = _extract_bearer_token(authorization)
        return auth.get_current_user(token)

    # -------------------------------------------------------------------------
    # Health & Auth
    # -------------------------------------------------------------------------

    @app.get("/api/health")
    def health_check() -> dict[str, Any]:
        pragmas = db.get_pragmas()
        return {
            "status": "ok",
            "version": __version__,
            "journal_mode": pragmas["journal_mode"],
            "foreign_keys": pragmas["foreign_keys"],
        }

    @app.post("/api/auth/register", response_model=AuthTokenResponse, status_code=201)
    def register(
        request: Request,
        req: UserRegisterRequest,
        invite_token: str | None = Query(default=None),
        locale: Literal["pt-BR", "en"] = Query(default="pt-BR"),
    ) -> AuthTokenResponse:
        client_ip = request.client.host if request.client else "unknown"
        _enforce_rate_limit(auth_limiter, f"register:{client_ip}")
        user = auth.register_user(req, invite_token=invite_token, locale=locale)
        token, expires_in = auth.create_access_token(user)
        return AuthTokenResponse(
            access_token=token,
            token_type="bearer",
            expires_in=expires_in,
            user=user,
        )

    @app.post("/api/auth/login", response_model=AuthTokenResponse)
    def login(request: Request, req: UserLoginRequest) -> AuthTokenResponse:
        client_ip = request.client.host if request.client else "unknown"
        _enforce_rate_limit(auth_limiter, f"login:{client_ip}")
        return auth.authenticate_user(req.identifier, req.password)

    @app.post("/api/auth/forgot-password")
    def forgot_password(
        request: Request,
        payload: ForgotPasswordPayload,
    ) -> dict[str, Any]:
        client_ip = request.client.host if request.client else "unknown"
        _enforce_rate_limit(sensitive_limiter, f"forgot:{client_ip}")
        return auth.request_password_reset(payload.email, locale=payload.locale)

    @app.post("/api/auth/reset-password")
    def reset_password(
        request: Request,
        payload: ResetPasswordPayload,
    ) -> dict[str, bool]:
        client_ip = request.client.host if request.client else "unknown"
        _enforce_rate_limit(sensitive_limiter, f"reset:{client_ip}")
        auth.confirm_password_reset(payload.token, payload.new_password)
        return {"reset": True}

    @app.get("/api/auth/me", response_model=UserPublic)
    def get_me(user: UserPublic = Depends(get_current_user)) -> UserPublic:
        return user

    @app.patch("/api/auth/me", response_model=UserPublic)
    def update_me(
        req: UserProfileUpdateRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> UserPublic:
        return auth.update_user_profile(user.id, req)

    @app.post("/api/auth/change-password")
    def change_password(
        req: ChangePasswordRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> dict[str, bool]:
        auth.change_user_password(user.id, req)
        return {"changed": True}

    @app.post("/api/auth/resend-verification")
    def resend_verification(
        request: Request,
        locale: Literal["pt-BR", "en"] = Query(default="pt-BR"),
        user: UserPublic = Depends(get_current_user),
    ) -> dict[str, bool]:
        client_ip = request.client.host if request.client else "unknown"
        _enforce_rate_limit(sensitive_limiter, f"resend:{user.id}:{client_ip}")
        sent = auth.send_verification_email(user.id, locale=locale)
        return {"sent": sent}

    @app.get("/api/auth/verify-email", response_model=UserPublic)
    def verify_email(token: str = Query(..., min_length=1)) -> UserPublic:
        return auth.verify_email_token(token)

    # -------------------------------------------------------------------------
    # Reviews, Team RBAC, Blind Mode, Quorum & Pilot Sample
    # -------------------------------------------------------------------------

    @app.get("/api/reviews", response_model=list[ReviewSummary])
    def list_reviews(
        status: Literal["active", "archived", "deleted", "all"] = Query("active"),
        user: UserPublic = Depends(get_current_user),
    ) -> list[ReviewSummary]:
        return service.list_reviews(user.id, status_filter=status)

    @app.post("/api/reviews", response_model=ReviewDetail, status_code=201)
    def create_review(
        req: ReviewCreateRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewDetail:
        return service.create_review(user.id, req)

    @app.get("/api/reviews/{review_id}", response_model=ReviewDetail)
    def get_review(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewDetail:
        return service.get_review(review_id, user.id)

    @app.patch("/api/reviews/{review_id}", response_model=ReviewDetail)
    def update_review_metadata(
        review_id: str,
        req: ReviewMetadataUpdateRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewDetail:
        return service.update_review_metadata(review_id, user.id, req)

    @app.post("/api/reviews/{review_id}/archive", response_model=ReviewDetail)
    def archive_review(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewDetail:
        return service.archive_review(review_id, user.id)

    @app.post("/api/reviews/{review_id}/unarchive", response_model=ReviewDetail)
    def unarchive_review(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewDetail:
        return service.unarchive_review(review_id, user.id)

    @app.post("/api/reviews/{review_id}/soft-delete", response_model=ReviewDetail)
    def soft_delete_review(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewDetail:
        return service.soft_delete_review(review_id, user.id)

    @app.post("/api/reviews/{review_id}/restore", response_model=ReviewDetail)
    def restore_review(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewDetail:
        return service.restore_review(review_id, user.id)

    @app.patch("/api/reviews/{review_id}/retention", response_model=ReviewDetail)
    def update_review_retention(
        review_id: str,
        payload: RetentionPayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewDetail:
        return service.update_review_retention(review_id, user.id, payload.retention_days)

    @app.delete("/api/reviews/{review_id}", status_code=204)
    def delete_review(
        review_id: str,
        confirm_title: str | None = Query(None),
        user: UserPublic = Depends(get_current_user),
    ) -> Response:
        service.delete_review(review_id, user.id, confirm_title=confirm_title)
        return Response(status_code=204)

    @app.post("/api/reviews/{review_id}/blind", response_model=ReviewDetail)
    def toggle_blind_mode(
        review_id: str,
        payload: BlindModePayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewDetail:
        return service.set_blind_mode(review_id, user.id, payload.blind_mode)

    @app.post("/api/reviews/{review_id}/quorum", response_model=ReviewDetail)
    def update_quorum(
        review_id: str,
        payload: QuorumPayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewDetail:
        return service.update_required_reviewers(
            review_id, user.id, payload.required_reviewers
        )

    @app.post("/api/reviews/{review_id}/pilot", response_model=CalibrationSampleReport)
    def draw_pilot_sample(
        review_id: str,
        payload: PilotSamplePayload,
        user: UserPublic = Depends(get_current_user),
    ) -> CalibrationSampleReport:
        return service.draw_calibration_sample(
            review_id,
            user.id,
            sample_size=payload.sample_size,
            seed=payload.seed,
            reset=payload.reset,
        )

    @app.get("/api/reviews/{review_id}/members", response_model=list[ReviewMemberInfo])
    def list_members(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> list[ReviewMemberInfo]:
        return auth.list_review_members(review_id, user.id)

    @app.post(
        "/api/reviews/{review_id}/members",
        response_model=ReviewMemberInfo,
        status_code=201,
    )
    def add_member(
        review_id: str,
        req: AddMemberRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewMemberInfo:
        return auth.add_review_member(review_id, user.id, req.identifier, req.role)

    @app.get(
        "/api/reviews/{review_id}/invitations",
        response_model=list[ReviewInvitationInfo],
    )
    def list_invitations(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> list[ReviewInvitationInfo]:
        return auth.list_review_invitations(review_id, user.id)

    @app.post(
        "/api/reviews/{review_id}/invitations",
        response_model=InviteMemberResult,
        status_code=201,
    )
    def invite_member(
        review_id: str,
        req: AddMemberRequest,
        locale: Literal["pt-BR", "en"] = Query(default="pt-BR"),
        user: UserPublic = Depends(get_current_user),
    ) -> InviteMemberResult:
        return auth.invite_to_review(
            review_id, user.id, req.identifier, req.role, locale=locale
        )

    @app.delete("/api/reviews/{review_id}/invitations/{invitation_id}", status_code=204)
    def revoke_invitation(
        review_id: str,
        invitation_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> Response:
        auth.revoke_review_invitation(review_id, user.id, invitation_id)
        return Response(status_code=204)

    @app.post("/api/invitations/accept", response_model=ReviewMemberInfo)
    def accept_invitation(
        payload: AcceptInvitationPayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewMemberInfo:
        return auth.accept_review_invitation(payload.token, user.id)

    @app.patch(
        "/api/reviews/{review_id}/members/{target_user_id}",
        response_model=ReviewMemberInfo,
    )
    def update_member_role(
        review_id: str,
        target_user_id: str,
        req: UpdateMemberRoleRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewMemberInfo:
        return auth.update_review_member_role(review_id, user.id, target_user_id, req.role)

    @app.delete("/api/reviews/{review_id}/members/{target_user_id}", status_code=204)
    def remove_member(
        review_id: str,
        target_user_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> Response:
        auth.remove_review_member(review_id, user.id, target_user_id)
        return Response(status_code=204)

    # -------------------------------------------------------------------------
    # Protocol & Highlight Catalogs
    # -------------------------------------------------------------------------

    @app.get("/api/reviews/{review_id}/protocol", response_model=ReviewProtocol)
    def get_protocol(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewProtocol:
        return service.get_review_protocol(review_id, user.id)

    @app.patch("/api/reviews/{review_id}/protocol", response_model=ReviewDetail)
    def update_protocol(
        review_id: str,
        req: ProtocolUpdateRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewDetail:
        return service.update_protocol(review_id, user.id, req)

    @app.get("/api/reviews/{review_id}/highlights", response_model=HighlightConfig)
    def get_highlights(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> HighlightConfig:
        return service.get_highlight_config(review_id, user.id)

    @app.post("/api/reviews/{review_id}/exclusion-reasons", response_model=list[str])
    def add_exclusion_reason(
        review_id: str,
        payload: StringValuePayload,
        user: UserPublic = Depends(get_current_user),
    ) -> list[str]:
        return service.add_exclusion_reason(review_id, user.id, payload.value)

    @app.delete("/api/reviews/{review_id}/exclusion-reasons", response_model=list[str])
    def remove_exclusion_reason(
        review_id: str,
        value: str = Query(..., min_length=1),
        user: UserPublic = Depends(get_current_user),
    ) -> list[str]:
        return service.remove_exclusion_reason(review_id, user.id, value)

    @app.post("/api/reviews/{review_id}/labels", response_model=list[str])
    def add_label(
        review_id: str,
        payload: StringValuePayload,
        user: UserPublic = Depends(get_current_user),
    ) -> list[str]:
        return service.add_label_to_catalog(review_id, user.id, payload.value)

    @app.delete("/api/reviews/{review_id}/labels", response_model=list[str])
    def remove_label(
        review_id: str,
        value: str = Query(..., min_length=1),
        user: UserPublic = Depends(get_current_user),
    ) -> list[str]:
        return service.remove_label_from_catalog(review_id, user.id, value)

    @app.post("/api/reviews/{review_id}/keywords", response_model=list[str])
    def add_keyword(
        review_id: str,
        payload: KeywordPayload,
        user: UserPublic = Depends(get_current_user),
    ) -> list[str]:
        return service.add_highlight_keyword(
            review_id, user.id, polarity=payload.polarity, keyword=payload.keyword
        )

    @app.delete("/api/reviews/{review_id}/keywords", response_model=list[str])
    def remove_keyword(
        review_id: str,
        polarity: Literal["include", "exclude"] = Query(...),
        keyword: str = Query(..., min_length=1),
        user: UserPublic = Depends(get_current_user),
    ) -> list[str]:
        return service.remove_highlight_keyword(
            review_id, user.id, polarity=polarity, keyword=keyword
        )

    # -------------------------------------------------------------------------
    # Import (File + Direct + Snowballing) & Deduplication
    # -------------------------------------------------------------------------

    @app.get("/api/reviews/{review_id}/batches", response_model=list[SearchBatchInfo])
    def list_batches(
        review_id: str,
        include_deleted: bool = Query(False),
        user: UserPublic = Depends(get_current_user),
    ) -> list[SearchBatchInfo]:
        return service.list_search_batches(
            review_id, user.id, include_deleted=include_deleted
        )

    @app.get(
        "/api/reviews/{review_id}/batches/{batch_id}/delete-preview",
        response_model=BatchDeletionImpact,
    )
    def preview_batch_deletion(
        review_id: str,
        batch_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> BatchDeletionImpact:
        return service.preview_batch_deletion(review_id, user.id, batch_id)

    @app.delete(
        "/api/reviews/{review_id}/batches/{batch_id}",
        response_model=BatchLifecycleResult,
    )
    def delete_batch(
        review_id: str,
        batch_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> BatchLifecycleResult:
        return service.delete_search_batch(review_id, user.id, batch_id)

    @app.post(
        "/api/reviews/{review_id}/batches/{batch_id}/restore",
        response_model=BatchLifecycleResult,
    )
    def restore_batch(
        review_id: str,
        batch_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> BatchLifecycleResult:
        return service.restore_search_batch(review_id, user.id, batch_id)

    @app.post(
        "/api/reviews/{review_id}/import/file",
        response_model=ImportBatchResult,
        status_code=201,
    )
    async def import_file(
        review_id: str,
        file: UploadFile = File(...),
        source_name: str = Form("Uploaded File"),
        search_query: str = Form(""),
        run_dedup: bool = Form(True),
        auto_resolve_duplicates: bool = Form(False),
        user: UserPublic = Depends(get_current_user),
    ) -> ImportBatchResult:
        raw_bytes = await file.read()
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw_bytes.decode("cp1252", errors="replace")
        return service.import_reference_content(
            review_id,
            user.id,
            content=text,
            source_name=source_name,
            filename=file.filename or "upload.ris",
            search_query=search_query,
            run_dedup=run_dedup,
            auto_resolve_duplicates=auto_resolve_duplicates,
        )

    @app.post(
        "/api/reviews/{review_id}/import/articles",
        response_model=ImportBatchResult,
        status_code=201,
    )
    def import_articles_direct(
        review_id: str,
        payload: DirectArticlesImportPayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ImportBatchResult:
        return service.import_articles_direct(
            review_id,
            user.id,
            source_name=payload.source_name,
            articles=payload.articles,
            search_query=payload.search_query,
            run_dedup=payload.run_dedup,
            auto_resolve_duplicates=payload.auto_resolve_duplicates,
        )

    @app.post("/api/reviews/{review_id}/snowball", response_model=SnowballReport)
    def run_snowball(
        review_id: str,
        payload: SnowballPayload,
        user: UserPublic = Depends(get_current_user),
    ) -> SnowballReport:
        return service.run_snowballing(
            review_id,
            user.id,
            seed_article_ids=payload.seed_article_ids,
            direction=payload.direction,
            max_per_direction=payload.max_per_direction,
            auto_resolve_duplicates=payload.auto_resolve_duplicates,
        )

    @app.post("/api/reviews/{review_id}/dedup/run", response_model=DeduplicationReport)
    def run_dedup(
        review_id: str,
        payload: DedupRunPayload,
        user: UserPublic = Depends(get_current_user),
    ) -> DeduplicationReport:
        return service.run_deduplication(
            review_id,
            user.id,
            flag_threshold=payload.flag_threshold,
            auto_resolve=payload.auto_resolve,
            auto_resolve_threshold=payload.auto_resolve_threshold,
        )

    @app.get(
        "/api/reviews/{review_id}/dedup/candidates",
        response_model=list[DuplicatePairItem],
    )
    def list_dedup_candidates(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> list[DuplicatePairItem]:
        return service.list_duplicate_candidates(review_id, user.id)

    @app.post("/api/reviews/{review_id}/dedup/resolve", response_model=ArticleRecord)
    def resolve_dedup_pair(
        review_id: str,
        payload: DedupResolvePayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleRecord:
        return service.resolve_duplicate_pair(
            review_id,
            user.id,
            duplicate_article_id=payload.duplicate_article_id,
            action=payload.action,
            keep_article_id=payload.keep_article_id,
        )

    @app.get("/api/reviews/{review_id}/dedup/history")
    def list_dedup_history(
        review_id: str,
        limit: int = Query(100, ge=1, le=500),
        user: UserPublic = Depends(get_current_user),
    ) -> list[dict[str, Any]]:
        return service.list_duplicate_resolution_history(
            review_id, user.id, limit=limit
        )

    @app.post("/api/reviews/{review_id}/dedup/restore", response_model=ArticleRecord)
    def restore_dedup_article(
        review_id: str,
        payload: DedupRestorePayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleRecord:
        return service.restore_duplicate(
            review_id,
            user.id,
            discarded_article_id=payload.discarded_article_id,
            restore_as=payload.restore_as,
        )

    @app.post(
        "/api/reviews/{review_id}/articles/soft-delete",
        response_model=ArticleLifecycleResult,
    )
    def soft_delete_articles(
        review_id: str,
        payload: ArticleLifecycleRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleLifecycleResult:
        return service.soft_delete_articles(review_id, user.id, payload)

    @app.post(
        "/api/reviews/{review_id}/articles/restore",
        response_model=ArticleLifecycleResult,
    )
    def restore_articles(
        review_id: str,
        payload: ArticleLifecycleRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleLifecycleResult:
        return service.restore_articles(review_id, user.id, payload)

    @app.post(
        "/api/reviews/{review_id}/articles/purge",
        response_model=ArticleLifecycleResult,
    )
    def purge_articles(
        review_id: str,
        payload: ArticleLifecycleRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleLifecycleResult:
        return service.purge_deleted_articles(review_id, user.id, payload)

    @app.post(
        "/api/reviews/{review_id}/articles/copy",
        response_model=CopyArticlesResult,
    )
    def copy_articles(
        review_id: str,
        payload: CopyArticlesRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> CopyArticlesResult:
        return service.copy_articles_between_reviews(review_id, user.id, payload)

    # -------------------------------------------------------------------------
    # Workbench, Screening (Blind Mode) & Compute Ratings
    # -------------------------------------------------------------------------

    @app.get("/api/reviews/{review_id}/facets", response_model=WorkbenchFacets)
    def get_facets(
        review_id: str,
        screening_stage: ScreeningStage = Query(ScreeningStage.TIAB),
        user: UserPublic = Depends(get_current_user),
    ) -> WorkbenchFacets:
        return service.get_workbench_facets(
            review_id, user.id, screening_stage=screening_stage
        )

    @app.post(
        "/api/reviews/{review_id}/workbench/query",
        response_model=list[ArticleScreeningView],
    )
    def query_workbench(
        review_id: str,
        filters: WorkbenchFilterParams,
        user: UserPublic = Depends(get_current_user),
    ) -> list[ArticleScreeningView]:
        return service.query_workbench_articles(review_id, user.id, filters)

    @app.post(
        "/api/reviews/{review_id}/workbench/paginated",
        response_model=PaginatedWorkbench,
    )
    def query_workbench_paginated_route(
        review_id: str,
        filters: WorkbenchFilterParams,
        user: UserPublic = Depends(get_current_user),
    ) -> PaginatedWorkbench:
        return service.query_workbench_paginated(review_id, user.id, filters)

    @app.get(
        "/api/reviews/{review_id}/stages/{stage}/members",
        response_model=list[ArticleStageMembership],
    )
    def list_stage_members_route(
        review_id: str,
        stage: ScreeningStage,
        user: UserPublic = Depends(get_current_user),
    ) -> list[ArticleStageMembership]:
        return service.get_active_stage_memberships(review_id, user.id, stage=stage)

    @app.post(
        "/api/reviews/{review_id}/stages/{stage}/enroll",
        response_model=BatchStageMembershipResult,
    )
    def enroll_stage_route(
        review_id: str,
        stage: ScreeningStage,
        payload: StageMembershipRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> BatchStageMembershipResult:
        return service.enroll_articles_in_stage(
            review_id,
            user.id,
            article_ids=payload.article_ids,
            stage=stage,
            source_stage=payload.source_stage,
            source_rule=payload.source_rule,
        )

    @app.delete(
        "/api/reviews/{review_id}/stages/{stage}/members/{article_id}",
        response_model=ArticleStageMembership,
    )
    def remove_stage_member_route(
        review_id: str,
        stage: ScreeningStage,
        article_id: str,
        reason: str = Query(default="manual_removal"),
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleStageMembership:
        return service.remove_article_from_stage(
            review_id, user.id, article_id=article_id, stage=stage, reason=reason
        )

    @app.get(
        "/api/reviews/{review_id}/screening/queue",
        response_model=ScreeningQueueResponse,
    )
    def get_screening_queue(
        review_id: str,
        stage: ScreeningStage = Query(ScreeningStage.TIAB),
        limit: int = Query(20, ge=1, le=200),
        offset: int = Query(0, ge=0),
        user: UserPublic = Depends(get_current_user),
    ) -> ScreeningQueueResponse:
        return service.get_screening_queue(
            review_id, user.id, stage=stage, limit=limit, offset=offset
        )

    @app.post(
        "/api/reviews/{review_id}/screening/decisions",
        response_model=list[ScreeningDecisionRecord],
    )
    def submit_decisions(
        review_id: str,
        payload: ScreeningDecisionsSubmitPayload,
        user: UserPublic = Depends(get_current_user),
    ) -> list[ScreeningDecisionRecord]:
        return service.submit_screening_decisions(
            review_id, user.id, stage=payload.stage, decisions=payload.decisions
        )

    @app.get("/api/articles/{article_id}", response_model=ArticleScreeningView)
    def get_article_view(
        article_id: str,
        stage: ScreeningStage | None = Query(None),
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleScreeningView:
        return service.get_article_screening_view(article_id, user.id, stage=stage)

    @app.put(
        "/api/reviews/{review_id}/articles/{article_id}/annotation",
        response_model=ArticleAnnotationRecord,
    )
    def save_article_annotation(
        review_id: str,
        article_id: str,
        payload: ArticleAnnotationInput,
        stage: ScreeningStage = Query(ScreeningStage.TIAB),
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleAnnotationRecord:
        return service.save_article_annotation(
            review_id,
            user.id,
            article_id,
            stage=stage,
            annotation=payload,
            source="web",
        )

    @app.get(
        "/api/reviews/{review_id}/history",
        response_model=None,
    )
    def get_screening_history(
        review_id: str,
        article_id: str | None = Query(None),
        user_id: str | None = Query(None),
        stage: ScreeningStage | None = Query(None),
        limit: int = Query(100, ge=1, le=500),
        export_format: Literal["json", "csv"] = Query("json"),
        user: UserPublic = Depends(get_current_user),
    ) -> Any:
        if export_format == "csv":
            csv_text = service.export_screening_history_csv(
                review_id,
                user.id,
                article_id=article_id,
                target_user_id=user_id,
                stage=stage,
                limit=limit,
            )
            return PlainTextResponse(
                content=csv_text,
                media_type="text/csv; charset=utf-8",
                headers={
                    "Content-Disposition": f'attachment; filename="crivo-{review_id}-history.csv"'
                },
            )
        return service.get_screening_history(
            review_id,
            user.id,
            article_id=article_id,
            target_user_id=user_id,
            stage=stage,
            limit=limit,
        )

    @app.post("/api/reviews/{review_id}/undo", response_model=UndoActionResult)
    def undo_last_action(
        review_id: str,
        payload: UndoActionRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> UndoActionResult:
        return service.undo_last_action(
            review_id,
            user.id,
            payload.article_id,
            stage=payload.stage,
            expected_version=payload.expected_version,
            source="web",
        )

    @app.post(
        "/api/reviews/{review_id}/ratings/compute",
        response_model=ComputeRatingsReport,
    )
    def compute_ratings(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ComputeRatingsReport:
        return service.compute_ai_ratings(review_id, user.id)

    # -------------------------------------------------------------------------
    # Conflicts, Inter-Rater Kappa & Tie-Breaker
    # -------------------------------------------------------------------------

    @app.get("/api/reviews/{review_id}/conflicts", response_model=list[ConflictItem])
    def get_conflicts(
        review_id: str,
        stage: ScreeningStage = Query(ScreeningStage.TIAB),
        only_unresolved: bool = Query(True),
        user: UserPublic = Depends(get_current_user),
    ) -> list[ConflictItem]:
        return service.get_conflicts(
            review_id, user.id, stage=stage, only_unresolved=only_unresolved
        )

    @app.get(
        "/api/reviews/{review_id}/stats/inter-rater",
        response_model=InterRaterStatsResponse,
    )
    def get_inter_rater_stats(
        review_id: str,
        stage: ScreeningStage = Query(ScreeningStage.TIAB),
        pilot_only: bool = Query(False),
        user: UserPublic = Depends(get_current_user),
    ) -> InterRaterStatsResponse:
        return service.get_inter_rater_stats(
            review_id, user.id, stage=stage, pilot_only=pilot_only
        )

    @app.post("/api/reviews/{review_id}/conflicts/resolve", response_model=ArticleRecord)
    def resolve_conflict(
        review_id: str,
        payload: ConflictResolvePayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleRecord:
        return service.resolve_conflict(
            review_id,
            user.id,
            article_id=payload.article_id,
            stage=payload.stage,
            decision=payload.decision,
            exclusion_reason=payload.exclusion_reason,
        )

    @app.post(
        "/api/reviews/{review_id}/conflicts/tie-break",
        response_model=ArticleRecord,
    )
    def tie_break_conflict(
        review_id: str,
        payload: ConflictTieBreakPayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleRecord:
        return service.resolve_conflict_by_tie_breaker(
            review_id,
            user.id,
            article_id=payload.article_id,
            stage=payload.stage,
            exclusion_reason=payload.exclusion_reason,
        )

    # -------------------------------------------------------------------------
    # PDFs (Individual, Bulk Auto-Match, Open Access, Streaming, Click-to-Evidence)
    # -------------------------------------------------------------------------

    @app.post(
        "/api/reviews/{review_id}/articles/{article_id}/pdf",
        response_model=ArticlePdfInfo,
    )
    async def upload_pdf(
        review_id: str,
        article_id: str,
        file: UploadFile = File(...),
        user: UserPublic = Depends(get_current_user),
    ) -> ArticlePdfInfo:
        pdf_bytes = await file.read()
        return service.upload_article_pdf(
            review_id,
            user.id,
            article_id=article_id,
            filename=file.filename or f"{article_id}.pdf",
            pdf_bytes=pdf_bytes,
        )

    @app.post("/api/reviews/{review_id}/pdfs/bulk", response_model=BulkPdfUploadReport)
    async def bulk_upload_pdfs(
        review_id: str,
        files: list[UploadFile] = File(...),
        user: UserPublic = Depends(get_current_user),
    ) -> BulkPdfUploadReport:
        payloads: list[tuple[str, bytes]] = []
        for f in files:
            payloads.append((f.filename or "document.pdf", await f.read()))
        return service.bulk_upload_pdfs(review_id, user.id, files=payloads)

    @app.post(
        "/api/reviews/{review_id}/pdfs/fetch-open-access",
        response_model=OpenAccessFetchReport,
    )
    def fetch_oa_pdfs(
        review_id: str,
        payload: OpenAccessFetchPayload,
        user: UserPublic = Depends(get_current_user),
    ) -> OpenAccessFetchReport:
        return service.fetch_open_access_pdfs(
            review_id,
            user.id,
            article_ids=payload.article_ids,
            unpaywall_email=payload.unpaywall_email,
        )

    @app.get("/api/articles/{article_id}/pdf")
    def download_article_pdf(
        article_id: str,
        attachment_id: str | None = Query(default=None),
        user: UserPublic = Depends(get_current_user),
    ) -> FileResponse:
        path, orig_name, _, _ = service.get_article_pdf_file(
            article_id, user.id, attachment_id=attachment_id
        )
        return FileResponse(
            path=str(path),
            media_type="application/pdf",
            filename=orig_name,
            headers={"Content-Disposition": f'inline; filename="{orig_name}"'},
        )

    @app.get(
        "/api/articles/{article_id}/fulltext",
        response_model=ArticleFullTextResponse,
    )
    def get_fulltext(
        article_id: str,
        pages: str | None = Query(default=None),
        attachment_id: str | None = Query(default=None),
        prefer_ocr: bool = Query(default=True),
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleFullTextResponse:
        page_nums: list[int] | None = None
        if pages:
            page_nums = [int(p.strip()) for p in pages.split(",") if p.strip().isdigit()]
        return service.get_article_fulltext(
            article_id,
            user.id,
            attachment_id=attachment_id,
            prefer_ocr=prefer_ocr,
            pages=page_nums,
        )

    @app.post(
        "/api/reviews/{review_id}/pdfs/inspect-reference",
        response_model=PdfReferenceSuggestion,
    )
    async def inspect_pdf_reference(
        review_id: str,
        file: UploadFile = File(...),
        user: UserPublic = Depends(get_current_user),
    ) -> PdfReferenceSuggestion:
        pdf_bytes = await file.read()
        return service.inspect_pdf_as_reference(
            review_id,
            user.id,
            filename=file.filename or "document.pdf",
            pdf_bytes=pdf_bytes,
        )

    @app.post(
        "/api/reviews/{review_id}/pdfs/confirm-reference",
        response_model=ConfirmPdfReferenceResult,
    )
    def confirm_pdf_reference(
        review_id: str,
        payload: ConfirmPdfReferenceRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> ConfirmPdfReferenceResult:
        return service.confirm_pdf_as_reference(
            review_id,
            user.id,
            staging_id=payload.staging_id,
            article=payload.article,
            confirm=payload.confirm,
            attachment_type=payload.attachment_type,
            source_name=payload.source_name,
        )

    @app.post(
        "/api/reviews/{review_id}/pdfs/bulk/preview",
        response_model=BulkPdfPreviewReport,
    )
    async def preview_bulk_pdfs(
        review_id: str,
        files: list[UploadFile] = File(...),
        user: UserPublic = Depends(get_current_user),
    ) -> BulkPdfPreviewReport:
        payloads: list[tuple[str, bytes]] = []
        for f in files:
            payloads.append((f.filename or "document.pdf", await f.read()))
        return service.preview_bulk_pdf_matches(review_id, user.id, files=payloads)

    @app.post(
        "/api/reviews/{review_id}/pdfs/bulk/confirm",
        response_model=list[ArticleAttachmentInfo],
    )
    def confirm_bulk_pdfs(
        review_id: str,
        payload: BulkPdfConfirmRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> list[ArticleAttachmentInfo]:
        return service.confirm_bulk_pdf_matches(
            review_id, user.id, assignments=payload.assignments
        )

    @app.get(
        "/api/reviews/{review_id}/articles/{article_id}/attachments",
        response_model=list[ArticleAttachmentInfo],
    )
    def list_attachments(
        review_id: str,
        article_id: str,
        include_inactive: bool = Query(default=False),
        user: UserPublic = Depends(get_current_user),
    ) -> list[ArticleAttachmentInfo]:
        return service.list_article_attachments(
            review_id, user.id, article_id, include_inactive=include_inactive
        )

    @app.post(
        "/api/reviews/{review_id}/articles/{article_id}/attachments",
        response_model=ArticleAttachmentInfo,
    )
    async def add_attachment(
        review_id: str,
        article_id: str,
        file: UploadFile = File(...),
        attachment_type: AttachmentType = Form(default=AttachmentType.PUBLISHED),
        is_primary: bool | None = Form(default=None),
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleAttachmentInfo:
        pdf_bytes = await file.read()
        return service.add_article_attachment(
            review_id,
            user.id,
            article_id=article_id,
            filename=file.filename or f"{article_id}.pdf",
            pdf_bytes=pdf_bytes,
            attachment_type=attachment_type,
            is_primary=is_primary,
        )

    @app.patch(
        "/api/reviews/{review_id}/articles/{article_id}/attachments/{attachment_id}/primary",
        response_model=ArticleAttachmentInfo,
    )
    def set_primary_attachment_route(
        review_id: str,
        article_id: str,
        attachment_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleAttachmentInfo:
        return service.set_primary_attachment(
            review_id, user.id, article_id=article_id, attachment_id=attachment_id
        )

    @app.post(
        "/api/reviews/{review_id}/articles/{article_id}/attachments/{attachment_id}/replace",
        response_model=ArticleAttachmentInfo,
    )
    async def replace_attachment_route(
        review_id: str,
        article_id: str,
        attachment_id: str,
        file: UploadFile = File(...),
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleAttachmentInfo:
        pdf_bytes = await file.read()
        return service.replace_article_attachment(
            review_id,
            user.id,
            article_id=article_id,
            attachment_id=attachment_id,
            filename=file.filename or f"{article_id}.pdf",
            pdf_bytes=pdf_bytes,
        )

    @app.delete(
        "/api/reviews/{review_id}/articles/{article_id}/attachments/{attachment_id}",
        response_model=ArticleAttachmentInfo,
    )
    def remove_attachment_route(
        review_id: str,
        article_id: str,
        attachment_id: str,
        reason: str = Query(default=""),
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleAttachmentInfo:
        return service.remove_article_attachment(
            review_id,
            user.id,
            article_id=article_id,
            attachment_id=attachment_id,
            reason=reason,
        )

    @app.post(
        "/api/reviews/{review_id}/articles/{article_id}/attachments/{attachment_id}/ocr",
        response_model=OcrRunResult,
    )
    def run_attachment_ocr_route(
        review_id: str,
        article_id: str,
        attachment_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> OcrRunResult:
        return service.run_ocr_on_attachment(
            review_id, user.id, article_id=article_id, attachment_id=attachment_id
        )

    @app.post(
        "/api/articles/{article_id}/locate-evidence",
        response_model=EvidenceLocationMatch,
    )
    def locate_evidence(
        article_id: str,
        payload: LocateEvidencePayload,
        user: UserPublic = Depends(get_current_user),
    ) -> EvidenceLocationMatch:
        return service.locate_evidence_quote(article_id, user.id, quote=payload.quote)

    @app.patch(
        "/api/reviews/{review_id}/articles/{article_id}/pdf-status",
        response_model=ArticleRecord,
    )
    def update_pdf_status(
        review_id: str,
        article_id: str,
        payload: PdfStatusUpdatePayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleRecord:
        return service.mark_pdf_retrieval_status(
            review_id, user.id, article_id=article_id, pdf_status=payload.pdf_status
        )

    # -------------------------------------------------------------------------
    # Data Extraction & Quality Assessment
    # -------------------------------------------------------------------------

    @app.get(
        "/api/reviews/{review_id}/extraction/schema",
        response_model=ExtractionSchemaRecord | None,
    )
    def get_extraction_schema(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ExtractionSchemaRecord | None:
        return service.get_extraction_schema(review_id, user.id)

    @app.put(
        "/api/reviews/{review_id}/extraction/schema",
        response_model=ExtractionSchemaRecord,
    )
    def save_extraction_schema(
        review_id: str,
        payload: ExtractionSchemaSavePayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ExtractionSchemaRecord:
        return service.save_extraction_schema(
            review_id,
            user.id,
            fields=payload.fields,
            allow_breaking_removal=payload.allow_breaking_removal,
        )

    @app.get(
        "/api/reviews/{review_id}/extraction/schemas",
        response_model=list[ExtractionSchemaRecord],
    )
    def list_extraction_schemas_history(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> list[ExtractionSchemaRecord]:
        return service.list_extraction_schema_history(review_id, user.id)

    @app.post(
        "/api/reviews/{review_id}/extraction/enroll",
        response_model=ExtractionEnrollResult,
    )
    def enroll_extraction_articles_route(
        review_id: str,
        payload: ExtractionEnrollRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> ExtractionEnrollResult:
        return service.enroll_extraction_articles(review_id, user.id, payload)

    @app.delete(
        "/api/reviews/{review_id}/extraction/enroll/{article_id}",
        response_model=ExtractionEnrollmentItem,
    )
    def remove_extraction_enrollment_route(
        review_id: str,
        article_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ExtractionEnrollmentItem:
        return service.remove_extraction_enrollment(
            review_id, user.id, article_id=article_id
        )

    @app.get(
        "/api/reviews/{review_id}/extraction/queue",
        response_model=PaginatedExtractionQueue,
    )
    def list_extraction_queue_route(
        review_id: str,
        status: Literal["all", "not_started", "in_progress", "completed"] = Query("all"),
        search: str = Query(""),
        limit: int = Query(50, ge=1, le=500),
        offset: int = Query(0, ge=0),
        user: UserPublic = Depends(get_current_user),
    ) -> PaginatedExtractionQueue:
        return service.list_extraction_queue(
            review_id,
            user.id,
            status_filter=status,
            search=search,
            limit=limit,
            offset=offset,
        )

    @app.get(
        "/api/reviews/{review_id}/extraction/progress",
        response_model=ExtractionProgressReport,
    )
    def get_extraction_progress_route(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ExtractionProgressReport:
        return service.get_extraction_progress(review_id, user.id)

    @app.post(
        "/api/reviews/{review_id}/extraction/templates",
        response_model=ExtractionSchemaRecord,
    )
    def apply_extraction_templates(
        review_id: str,
        payload: ApplyExtractionTemplatesPayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ExtractionSchemaRecord:
        return service.apply_extraction_templates(
            review_id,
            user.id,
            templates=payload.templates,
            append_to_existing=payload.append_to_existing,
        )

    @app.get(
        "/api/reviews/{review_id}/articles/{article_id}/extractions",
        response_model=ArticleExtractionsView,
    )
    def get_article_extractions(
        review_id: str,
        article_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleExtractionsView:
        return service.get_article_extractions(review_id, user.id, article_id=article_id)

    @app.post(
        "/api/reviews/{review_id}/articles/{article_id}/extractions",
        response_model=ExtractionRecord,
    )
    def submit_extraction(
        review_id: str,
        article_id: str,
        payload: ExtractionSubmitPayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ExtractionRecord:
        return service.submit_extraction(
            review_id,
            user.id,
            article_id=article_id,
            values=payload.values,
            mark_completed=payload.mark_completed,
        )

    @app.post(
        "/api/reviews/{review_id}/articles/{article_id}/extractions/consensus",
        response_model=ExtractionRecord,
    )
    def save_consensus_extraction(
        review_id: str,
        article_id: str,
        payload: ExtractionSubmitPayload,
        user: UserPublic = Depends(get_current_user),
    ) -> ExtractionRecord:
        return service.save_consensus_extraction(
            review_id,
            user.id,
            article_id=article_id,
            values=payload.values,
            mark_completed=payload.mark_completed,
        )

    @app.get("/api/reviews/{review_id}/extraction/export")
    def export_extraction_matrix(
        review_id: str,
        export_format: Literal["csv", "json"] = Query("csv"),
        consensus_only: bool = Query(False),
        user: UserPublic = Depends(get_current_user),
    ) -> Response:
        content = service.export_extraction_matrix(
            review_id,
            user.id,
            export_format=export_format,
            consensus_only=consensus_only,
        )
        media = "application/json" if export_format == "json" else "text/csv; charset=utf-8"
        ext = "json" if export_format == "json" else "csv"
        return Response(
            content=content,
            media_type=media,
            headers={
                "Content-Disposition": f'attachment; filename="crivo_extraction_{review_id}.{ext}"'
            },
        )

    # -------------------------------------------------------------------------
    # PRISMA 2020, PRISMA-S, Exports, Audit Log & Backup/Restore
    # -------------------------------------------------------------------------

    @app.get("/api/reviews/{review_id}/prisma", response_model=PrismaFlowReport)
    def get_prisma(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> PrismaFlowReport:
        return service.get_prisma_report(review_id, user.id)

    @app.get("/api/reviews/{review_id}/overview", response_model=ReviewProgressReport)
    def get_review_overview(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewProgressReport:
        return service.get_review_progress(review_id, user.id)

    @app.get("/api/reviews/{review_id}/prisma-s", response_model=PrismaSAppendix)
    def get_prisma_s(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> PrismaSAppendix:
        return service.get_prisma_s_appendix(review_id, user.id)

    @app.patch(
        "/api/reviews/{review_id}/batches/{batch_id}/metadata",
        response_model=SearchBatchInfo,
    )
    def update_batch_metadata(
        review_id: str,
        batch_id: str,
        payload: SearchBatchMetadataInput,
        user: UserPublic = Depends(get_current_user),
    ) -> SearchBatchInfo:
        return service.update_batch_metadata(review_id, user.id, batch_id, payload)

    @app.get(
        "/api/reviews/{review_id}/prisma-s/checklist",
        response_model=list[PrismaSChecklistItem],
    )
    def get_prisma_s_checklist(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> list[PrismaSChecklistItem]:
        return service.get_prisma_s_checklist(review_id, user.id)

    @app.put(
        "/api/reviews/{review_id}/prisma-s/checklist",
        response_model=list[PrismaSChecklistItem],
    )
    def update_prisma_s_checklist(
        review_id: str,
        payload: PrismaSChecklistUpdateRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> list[PrismaSChecklistItem]:
        return service.update_prisma_s_checklist(review_id, user.id, payload)

    @app.get("/api/reviews/{review_id}/export/{export_format}")
    def export_articles(
        review_id: str,
        export_format: Literal["ris", "bib", "enw", "csv"],
        include_resolved_duplicates: bool = Query(False),
        record_status: Literal["active", "deleted", "all"] = Query("active"),
        user: UserPublic = Depends(get_current_user),
    ) -> PlainTextResponse:
        text = service.export_review_articles(
            review_id,
            user.id,
            export_format=export_format,
            include_resolved_duplicates=include_resolved_duplicates,
            record_status=record_status,
        )
        media_map = {
            "ris": "application/x-research-info-systems",
            "bib": "application/x-bibtex",
            "enw": "application/x-endnote-refer",
            "csv": "text/csv; charset=utf-8",
        }
        return PlainTextResponse(
            content=text,
            media_type=media_map[export_format],
            headers={
                "Content-Disposition": f'attachment; filename="crivo_{review_id}.{export_format}"'
            },
        )

    @app.get("/api/reviews/{review_id}/audit-log", response_model=list[AuditLogEntry])
    def get_audit_log(
        review_id: str,
        limit: int = Query(100, ge=1, le=500),
        user: UserPublic = Depends(get_current_user),
    ) -> list[AuditLogEntry]:
        return service.list_review_audit_logs(review_id, user.id, limit=limit)

    @app.get("/api/reviews/{review_id}/backup")
    def export_backup(
        review_id: str,
        archive_format: Literal["zip", "json"] = Query("zip"),
        user: UserPublic = Depends(get_current_user),
    ) -> Response:
        data = service.export_review_backup(
            review_id, user.id, archive_format=archive_format
        )
        if isinstance(data, bytes):
            return Response(
                content=data,
                media_type="application/zip",
                headers={
                    "Content-Disposition": f'attachment; filename="crivo_backup_{review_id}.zip"'
                },
            )
        return Response(
            content=data,
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="crivo_backup_{review_id}.crivo.json"'
            },
        )

    @app.post("/api/reviews/restore", response_model=ReviewBackupSummary, status_code=201)
    async def restore_backup(
        file: UploadFile = File(...),
        title_override: str | None = Form(None),
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewBackupSummary:
        raw_bytes = await file.read()
        return service.restore_review_backup(
            user.id, raw_bytes=raw_bytes, title_override=title_override
        )

    # -------------------------------------------------------------------------
    # Personal My Library (Subtask 21)
    # -------------------------------------------------------------------------

    @app.get("/api/library/quota", response_model=LibraryQuotaInfo)
    def get_library_quota(user: UserPublic = Depends(get_current_user)) -> LibraryQuotaInfo:
        return service.get_library_quota(user.id)

    @app.get("/api/library/files", response_model=list[LibraryFileRecord])
    def list_library_files(
        search: str = Query(""),
        limit: int = Query(200, ge=1, le=500),
        offset: int = Query(0, ge=0),
        user: UserPublic = Depends(get_current_user),
    ) -> list[LibraryFileRecord]:
        return service.list_library_files(
            user.id, search=search, limit=limit, offset=offset
        )

    @app.post(
        "/api/library/files/upload",
        response_model=LibraryUploadResult,
        status_code=201,
    )
    async def upload_library_file(
        file: UploadFile = File(...),
        display_name: str | None = Form(None),
        allow_duplicate: bool = Form(False),
        user: UserPublic = Depends(get_current_user),
    ) -> LibraryUploadResult:
        pdf_bytes = await file.read()
        return service.upload_library_file(
            user.id,
            filename=file.filename or "document.pdf",
            pdf_bytes=pdf_bytes,
            display_name=display_name,
            allow_duplicate=allow_duplicate,
        )

    @app.get("/api/library/files/{file_id}/download")
    def download_library_file(
        file_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> FileResponse:
        path, filename = service.get_library_file_path(user.id, file_id)
        return FileResponse(
            path=str(path),
            media_type="application/pdf",
            filename=filename,
            headers={"Cache-Control": "private, no-store"},
        )

    @app.patch("/api/library/files/{file_id}", response_model=LibraryFileRecord)
    def rename_library_file(
        file_id: str,
        payload: LibraryRenameRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> LibraryFileRecord:
        return service.rename_library_file(user.id, file_id, payload.display_name)

    @app.get(
        "/api/library/files/{file_id}/delete-preview",
        response_model=LibraryDeletePreview,
    )
    def preview_library_file_deletion(
        file_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> LibraryDeletePreview:
        return service.preview_library_file_deletion(user.id, file_id)

    @app.delete("/api/library/files/{file_id}")
    def delete_library_file(
        file_id: str,
        force: bool = Query(False),
        user: UserPublic = Depends(get_current_user),
    ) -> dict[str, Any]:
        return service.delete_library_file(user.id, file_id, force=force)

    @app.post("/api/library/files/{file_id}/attach", response_model=ArticlePdfInfo)
    def attach_library_file(
        file_id: str,
        payload: LibraryAttachRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> ArticlePdfInfo:
        return service.attach_library_file_to_article(
            user.id,
            file_id=file_id,
            review_id=payload.review_id,
            article_id=payload.article_id,
        )

    @app.post(
        "/api/reviews/{review_id}/library/bulk-attach",
        response_model=BulkLibraryAttachReport,
    )
    def bulk_attach_library_files(
        review_id: str,
        payload: LibraryBulkAttachRequest | None = None,
        user: UserPublic = Depends(get_current_user),
    ) -> BulkLibraryAttachReport:
        return service.bulk_attach_library_files_to_review(
            review_id,
            user.id,
            file_ids=payload.file_ids if payload else None,
        )

    @app.delete("/api/reviews/{review_id}/articles/{article_id}/pdf")
    def detach_article_pdf(
        review_id: str,
        article_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> dict[str, Any]:
        return service.detach_article_pdf(review_id, user.id, article_id)

    @app.get("/api/library/items", response_model=list[LibraryItemRecord])
    def list_library_items(
        search: str = Query(""),
        limit: int = Query(200, ge=1, le=500),
        offset: int = Query(0, ge=0),
        user: UserPublic = Depends(get_current_user),
    ) -> list[LibraryItemRecord]:
        return service.list_library_items(
            user.id, search=search, limit=limit, offset=offset
        )

    @app.post("/api/library/items", response_model=LibraryItemRecord, status_code=201)
    def create_library_item(
        payload: LibraryItemCreateRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> LibraryItemRecord:
        return service.create_library_item(user.id, payload)

    @app.delete("/api/library/items/{item_id}")
    def delete_library_item(
        item_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> dict[str, Any]:
        return service.delete_library_item(user.id, item_id)

    # -------------------------------------------------------------------------
    # Independent Risk of Bias (Subtask 24 / Issue #26)
    # -------------------------------------------------------------------------

    @app.get("/api/rob/instruments", response_model=list[RobInstrumentSpec])
    def list_rob_instruments(
        user: UserPublic = Depends(get_current_user),
    ) -> list[RobInstrumentSpec]:
        _ = user
        return service.list_rob_instruments()

    @app.get("/api/reviews/{review_id}/rob/summary", response_model=list[RobSummaryItem])
    def list_review_rob_summary(
        review_id: str,
        instrument_key: RobInstrumentKey | None = Query(None),
        user: UserPublic = Depends(get_current_user),
    ) -> list[RobSummaryItem]:
        return service.list_review_rob_summary(
            review_id, user.id, instrument_key=instrument_key
        )

    @app.get(
        "/api/reviews/{review_id}/articles/{article_id}/rob",
        response_model=ArticleRobView,
    )
    def get_article_rob(
        review_id: str,
        article_id: str,
        instrument_key: RobInstrumentKey = Query("rob2"),
        outcome_label: str = Query(""),
        user: UserPublic = Depends(get_current_user),
    ) -> ArticleRobView:
        return service.get_article_rob(
            review_id,
            user.id,
            article_id=article_id,
            instrument_key=instrument_key,
            outcome_label=outcome_label,
        )

    @app.put(
        "/api/reviews/{review_id}/articles/{article_id}/rob",
        response_model=RobAssessmentRecord,
    )
    def submit_rob_assessment(
        review_id: str,
        article_id: str,
        payload: RobSubmitRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> RobAssessmentRecord:
        return service.submit_rob_assessment(
            review_id, user.id, article_id=article_id, payload=payload
        )

    @app.put(
        "/api/reviews/{review_id}/articles/{article_id}/rob/consensus",
        response_model=RobAssessmentRecord,
    )
    def save_rob_consolidation(
        review_id: str,
        article_id: str,
        payload: RobSubmitRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> RobAssessmentRecord:
        return service.save_rob_consolidation(
            review_id, user.id, article_id=article_id, payload=payload
        )

    @app.get("/api/reviews/{review_id}/rob/export")
    def export_rob_assessments(
        review_id: str,
        export_format: Literal["csv", "json"] = Query("csv"),
        instrument_key: RobInstrumentKey | None = Query(None),
        consensus_only: bool = Query(False),
        user: UserPublic = Depends(get_current_user),
    ) -> PlainTextResponse:
        res = service.export_rob_assessments(
            review_id,
            user.id,
            fmt=export_format,
            instrument_key=instrument_key,
            consensus_only=consensus_only,
        )
        media = "application/json; charset=utf-8" if res.format == "json" else "text/csv; charset=utf-8"
        return PlainTextResponse(
            content=res.content,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{res.filename}"'},
        )

    # -------------------------------------------------------------------------
    # Scientific Export Center, Screening Report & Audit ZIP (Subtask 25)
    # -------------------------------------------------------------------------

    export_jobs: dict[str, dict[str, Any]] = {}

    @app.post(
        "/api/reviews/{review_id}/export-center/preview",
        response_model=ExportScopePreview,
    )
    def preview_export_center(
        review_id: str,
        payload: ExportCenterRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> ExportScopePreview:
        return service.preview_export_scope(review_id, user.id, payload)

    @app.post("/api/reviews/{review_id}/export-center/references/{export_format}")
    def export_center_references(
        review_id: str,
        export_format: Literal["ris", "bib", "enw", "csv"],
        payload: ExportCenterRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> PlainTextResponse:
        text = service.export_scoped_references(
            review_id, user.id, fmt=export_format, req=payload
        )
        media_map = {
            "ris": "application/x-research-info-systems",
            "bib": "application/x-bibtex",
            "enw": "application/x-endnote-refer",
            "csv": "text/csv; charset=utf-8",
        }
        return PlainTextResponse(
            content=text,
            media_type=media_map[export_format],
            headers={
                "Content-Disposition": f'attachment; filename="crivo_{review_id}_{payload.scope}.{export_format}"'
            },
        )

    @app.post("/api/reviews/{review_id}/export-center/screening-report")
    def export_center_screening_report(
        review_id: str,
        payload: ExportCenterRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> PlainTextResponse:
        csv_text = service.export_screening_report(review_id, user.id, payload)
        return PlainTextResponse(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="crivo_screening_report_{review_id}.csv"'
            },
        )

    @app.get("/api/reviews/{review_id}/export-center/deleted-duplicates")
    def export_center_deleted_duplicates(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> PlainTextResponse:
        csv_text = service.export_deleted_duplicates(review_id, user.id)
        return PlainTextResponse(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="crivo_deleted_duplicates_{review_id}.csv"'
            },
        )

    @app.get("/api/reviews/{review_id}/export-center/audit-log")
    def export_center_audit_log(
        review_id: str,
        export_format: Literal["json", "csv"] = Query("json"),
        user: UserPublic = Depends(get_current_user),
    ) -> PlainTextResponse:
        text = service.export_full_audit_log(review_id, user.id, fmt=export_format)
        media = "application/json; charset=utf-8" if export_format == "json" else "text/csv; charset=utf-8"
        return PlainTextResponse(
            content=text,
            media_type=media,
            headers={
                "Content-Disposition": f'attachment; filename="crivo_audit_log_{review_id}.{export_format}"'
            },
        )

    @app.post("/api/reviews/{review_id}/export-center/package.zip")
    def export_center_zip(
        review_id: str,
        payload: ExportCenterRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> Response:
        zip_bytes = service.export_scientific_zip(review_id, user.id, payload)
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="crivo_scientific_package_{review_id}.zip"'
            },
        )

    def _run_export_job(
        job_id: str,
        review_id: str,
        user_id: str,
        payload: ExportCenterRequest,
    ) -> None:
        try:
            data = service.export_scientific_zip(review_id, user_id, payload)
            out_dir = settings.data_dir / "exports"
            out_dir.mkdir(parents=True, exist_ok=True)
            out_path = out_dir / f"{job_id}.zip"
            out_path.write_bytes(data)
            export_jobs[job_id]["status"] = "completed"
            export_jobs[job_id]["file_path"] = str(out_path)
            export_jobs[job_id]["size_bytes"] = len(data)
        except Exception as exc:
            export_jobs[job_id]["status"] = "failed"
            export_jobs[job_id]["error"] = str(exc)

    @app.post("/api/reviews/{review_id}/export-center/jobs", status_code=202)
    def create_export_job(
        review_id: str,
        payload: ExportCenterRequest,
        background_tasks: BackgroundTasks,
        user: UserPublic = Depends(get_current_user),
    ) -> dict[str, Any]:
        service.get_review(review_id, user.id)
        job_id = new_id()
        export_jobs[job_id] = {
            "job_id": job_id,
            "review_id": review_id,
            "user_id": user.id,
            "status": "pending",
            "size_bytes": 0,
            "error": None,
        }
        background_tasks.add_task(_run_export_job, job_id, review_id, user.id, payload)
        return export_jobs[job_id]

    @app.get("/api/reviews/{review_id}/export-center/jobs/{job_id}")
    def get_export_job(
        review_id: str,
        job_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> dict[str, Any]:
        service.get_review(review_id, user.id)
        job = export_jobs.get(job_id)
        if not job or job["review_id"] != review_id or job["user_id"] != user.id:
            raise HTTPException(status_code=404, detail="Export job not found.")
        return {k: v for k, v in job.items() if k != "file_path"}

    @app.get("/api/reviews/{review_id}/export-center/jobs/{job_id}/download")
    def download_export_job(
        review_id: str,
        job_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> FileResponse:
        service.get_review(review_id, user.id)
        job = export_jobs.get(job_id)
        if not job or job["review_id"] != review_id or job["user_id"] != user.id:
            raise HTTPException(status_code=404, detail="Export job not found.")
        if job["status"] != "completed" or not job.get("file_path"):
            raise HTTPException(status_code=409, detail="Export job not completed yet.")
        return FileResponse(
            path=job["file_path"],
            media_type="application/zip",
            filename=f"crivo_scientific_package_{review_id}.zip",
        )

    # -------------------------------------------------------------------------
    # ResearchPilot Integrated AI Suite (Subtask 29 / Issue #31)
    # -------------------------------------------------------------------------

    @app.get("/api/reviews/{review_id}/ai/config", response_model=AiProviderConfig)
    def get_ai_config_route(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> AiProviderConfig:
        return service.get_ai_config(review_id, user.id)

    @app.put("/api/reviews/{review_id}/ai/config", response_model=AiProviderConfig)
    def update_ai_config_route(
        review_id: str,
        payload: AiProviderConfig,
        user: UserPublic = Depends(get_current_user),
    ) -> AiProviderConfig:
        return service.update_ai_config(review_id, user.id, payload)

    @app.get("/api/reviews/{review_id}/ai/runs", response_model=list[AiRunRecord])
    def list_ai_runs_route(
        review_id: str,
        task_type: AiTaskType | None = None,
        article_id: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
        user: UserPublic = Depends(get_current_user),
    ) -> list[AiRunRecord]:
        return service.list_ai_runs(
            review_id, user.id, task_type=task_type, article_id=article_id, limit=limit
        )

    @app.post("/api/reviews/{review_id}/ai/analyze", response_model=AiAnalyzerResult)
    def run_ai_analyzer_route(
        review_id: str,
        payload: AiAnalyzerRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> AiAnalyzerResult:
        return service.run_ai_analyzer(
            review_id, user.id, payload.article_id, stage=payload.stage
        )

    @app.post("/api/reviews/{review_id}/ai/review-queue", response_model=AiReviewerBatchResult)
    def run_ai_reviewer_route(
        review_id: str,
        payload: AiReviewerQueueRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> AiReviewerBatchResult:
        return service.run_ai_reviewer(
            review_id, user.id, stage=payload.stage, limit=payload.limit
        )

    @app.post("/api/reviews/{review_id}/ai/review-articles", response_model=AiCorpusAnswerResult)
    def run_ai_review_articles_route(
        review_id: str,
        payload: AiCorpusQuestionRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> AiCorpusAnswerResult:
        return service.run_ai_review_articles(
            review_id,
            user.id,
            question=payload.question,
            article_ids=payload.article_ids,
        )

    @app.post("/api/reviews/{review_id}/ai/auto-extract", response_model=AiAutoExtractionResult)
    def run_ai_auto_extract_route(
        review_id: str,
        payload: AiAutoExtractRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> AiAutoExtractionResult:
        return service.run_ai_auto_extraction(review_id, user.id, payload.article_id)

    @app.get(
        "/api/reviews/{review_id}/ai/extraction-suggestions",
        response_model=list[AiExtractionSuggestionRecord],
    )
    def list_ai_extraction_suggestions_route(
        review_id: str,
        article_id: str = Query(..., min_length=1),
        user: UserPublic = Depends(get_current_user),
    ) -> list[AiExtractionSuggestionRecord]:
        return service.list_ai_extraction_suggestions(review_id, user.id, article_id)

    @app.post(
        "/api/reviews/{review_id}/ai/extraction-suggestions/{suggestion_id}/decide",
        response_model=AiExtractionSuggestionRecord,
    )
    def decide_ai_extraction_suggestion_route(
        review_id: str,
        suggestion_id: str,
        payload: AiSuggestionDecisionRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> AiExtractionSuggestionRecord:
        return service.review_ai_extraction_suggestion(
            review_id,
            user.id,
            suggestion_id,
            action=payload.action,
            edited_value=payload.edited_value,
        )

    @app.post("/api/reviews/{review_id}/ai/help", response_model=AiHelpResponse)
    def run_ai_help_route(
        review_id: str,
        payload: AiHelpRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> AiHelpResponse:
        return service.run_ai_help_center(review_id, user.id, question=payload.question)

    @app.get("/api/auth/me/preferences")
    def get_my_preferences_route(
        user: UserPublic = Depends(get_current_user),
    ) -> dict[str, Any]:
        return auth.get_user_preferences(user.id)

    @app.put("/api/auth/me/preferences")
    def update_my_preferences_route(
        payload: dict[str, Any],
        user: UserPublic = Depends(get_current_user),
    ) -> dict[str, Any]:
        return auth.update_user_preferences(user.id, payload)

    @app.get(
        "/api/reviews/{review_id}/readiness",
        response_model=ReviewReadinessChecklist,
    )
    def get_review_readiness_route(
        review_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> ReviewReadinessChecklist:
        return service.get_review_readiness(review_id, user.id)

    @app.post(
        "/api/reviews/{review_id}/jobs",
        response_model=BackgroundJobRecord,
        status_code=202,
    )
    def enqueue_job_route(
        review_id: str,
        payload: BackgroundJobCreateRequest,
        user: UserPublic = Depends(get_current_user),
    ) -> BackgroundJobRecord:
        return service.enqueue_background_job(review_id, user.id, payload)

    @app.get(
        "/api/reviews/{review_id}/jobs",
        response_model=list[BackgroundJobRecord],
    )
    def list_jobs_route(
        review_id: str,
        limit: int = Query(default=50, ge=1, le=200),
        user: UserPublic = Depends(get_current_user),
    ) -> list[BackgroundJobRecord]:
        return service.list_background_jobs(review_id, user.id, limit=limit)

    @app.get(
        "/api/reviews/{review_id}/jobs/{job_id}",
        response_model=BackgroundJobRecord,
    )
    def get_job_route(
        review_id: str,
        job_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> BackgroundJobRecord:
        return service.get_background_job(review_id, user.id, job_id)

    @app.post(
        "/api/reviews/{review_id}/jobs/{job_id}/cancel",
        response_model=BackgroundJobRecord,
    )
    def cancel_job_route(
        review_id: str,
        job_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> BackgroundJobRecord:
        return service.cancel_background_job(review_id, user.id, job_id)

    @app.post(
        "/api/reviews/{review_id}/jobs/{job_id}/retry",
        response_model=BackgroundJobRecord,
    )
    def retry_job_route(
        review_id: str,
        job_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> BackgroundJobRecord:
        return service.retry_background_job(review_id, user.id, job_id)

    @app.get("/api/reviews/{review_id}/jobs/{job_id}/download")
    def download_job_export_route(
        review_id: str,
        job_id: str,
        user: UserPublic = Depends(get_current_user),
    ) -> Response:
        job = service.get_background_job(review_id, user.id, job_id)
        if job.status != "completed" or job.job_type != "export_zip":
            raise CrivoError("Export artifact is not ready.", code="not_ready")
        export_path = (cfg.data_dir / "exports" / f"{job.id}.zip").resolve()
        if not export_path.is_file():
            raise CrivoError("Export archive file not found.", code="not_found")
        return Response(
            content=export_path.read_bytes(),
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="crivo_scientific_package_{review_id}.zip"'
            },
        )

    # Optional static Web App serving (used in Docker & local Web mode)
    dist_dir = static_dist_dir or (
        Path(__file__).resolve().parents[2] / "frontend" / "dist"
    )
    if dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


def main() -> None:
    import uvicorn

    parser = argparse.ArgumentParser(description="Run Crivo SLR FastAPI Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data-dir", default=None)
    args = parser.parse_args()

    settings = CrivoSettings.from_env(data_dir=args.data_dir)
    app = create_app(settings=settings)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
