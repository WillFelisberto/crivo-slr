"""Unified domain service for Crivo SLR (Reviews, Multidisciplinary Protocol, Blind Mode, Catalogs)."""

from __future__ import annotations

import csv
import io
from pathlib import Path
import random
import shutil
import sqlite3
import time
from typing import Any, Literal

from pydantic import ValidationError as PydanticValidationError

from crivo.ai import (
    AiProvider,
    AiProviderError,
    ProviderRuntimeConfig,
    build_ai_provider,
    validate_ai_provider_settings,
    verify_quote_in_sources,
)
from crivo.analytics import (
    build_inter_rater_stats,
    build_prisma_2020_report,
    build_prisma_s_appendix,
    build_review_progress_report,
    compute_workbench_facets,
    find_stage_conflicts,
    get_prisma_s_checklist,
    row_to_annotation_record,
    row_to_decision_record,
    row_to_history_entry,
    update_prisma_s_checklist,
)
from crivo.auth import (
    AuthService,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from crivo.backup import (
    export_review_backup_json,
    export_review_backup_zip,
    restore_review_backup_bytes,
)
from crivo.config import CrivoSettings
from crivo.db import Database, json_dumps, json_loads, new_id, utc_now_iso
from crivo.dedup import (
    execute_deduplication,
    fetch_duplicate_pairs,
    merge_article_provenance_into_survivor,
    merge_missing_metadata_into_survivor,
    _record_duplicate_history,
    normalize_arxiv_id,
    normalize_doi,
    normalize_pmid,
    normalize_title,
    row_to_article_dict,
    row_to_article_record,
)
from crivo.models import (
    DEFAULT_EXCLUSION_REASONS,
    AiAnalyzerResult,
    AiAutoExtractionResult,
    AiCorpusAnswerResult,
    AiCorpusCitation,
    AiCriterionEvaluation,
    AiEvidenceQuote,
    AiExtractionSuggestionRecord,
    AiHelpResponse,
    AiProviderConfig,
    AiReviewerBatchResult,
    AiReviewerQueueItemResult,
    AiRunRecord,
    AiRunStatus,
    AiSuggestionStatus,
    AiTaskType,
    ReviewReadinessChecklist,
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
    ArticleStage,
    AttachmentType,
    AuditLogEntry,
    BatchDeletionImpact,
    BatchLifecycleResult,
    BatchSourceType,
    BulkPdfConfirmAssignment,
    BulkPdfPreviewReport,
    BulkPdfUploadReport,
    CalibrationSampleReport,
    ComputeRatingsReport,
    ConflictItem,
    ConfirmPdfReferenceResult,
    ConsensusValue,
    CopyArticlesRequest,
    CopyArticlesResult,
    CriterionItem,
    DecisionValue,
    DeduplicationReport,
    DedupStatus,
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
    FrameworkDimension,
    HighlightConfig,
    HighlightDimensionGroup,
    ImportBatchResult,
    InterRaterStatsResponse,
    OpenAccessFetchReport,
    OcrRunResult,
    PdfReferenceSuggestion,
    PdfSource,
    PdfStatus,
    Permission,
    PrismaFlowReport,
    PrismaSAppendix,
    PrismaSChecklistItem,
    PrismaSChecklistUpdateRequest,
    ProtocolFramework,
    ProtocolUpdateRequest,
    ReferenceFormat,
    ResearchQuestion,
    ReviewBackupSummary,
    ReviewCreateRequest,
    ReviewDetail,
    ReviewMetadataUpdateRequest,
    ReviewProgressReport,
    ReviewProtocol,
    ReviewRole,
    ReviewSummary,
    RobAssessmentRecord,
    RobExportResult,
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
    UndoActionResult,
    WorkbenchFacets,
    WorkbenchFilterParams,
    ConflictResolutionMethod,
    ArticleStageMembership,
    StageMembershipRequest,
    BatchStageMembershipResult,
    BackgroundJobCreateRequest,
    BackgroundJobRecord,
    PaginatedWorkbench,
    BulkLibraryAttachReport,
    LibraryDeletePreview,
    LibraryFileRecord,
    LibraryItemCreateRequest,
    LibraryItemRecord,
    LibraryQuotaInfo,
    LibraryUploadResult,
    deduplicate_clean_strings,
    normalize_criteria,
    normalize_framework_data,
    normalize_research_questions,
)
from crivo import library as library_mod
from crivo import export_center as export_mod
from crivo.jobs import JobQueueManager
from crivo.extraction import (
    apply_templates_to_review,
    build_article_extractions_view,
    enroll_articles_for_extraction,
    get_extraction_progress,
    get_review_extraction_schema,
    list_extraction_queue,
    list_extraction_schema_snapshots,
    remove_extraction_enrollment,
    render_extraction_matrix_export,
    save_review_extraction_schema,
    upsert_extraction_record,
)
from crivo.parsers import export_bibtex, export_csv, export_enw, export_ris, parse_references
from crivo.pdf_manager import (
    add_article_attachment,
    attach_pdf_to_article,
    bulk_match_and_attach_pdfs,
    confirm_bulk_pdf_matches,
    confirm_pdf_as_reference,
    fetch_open_access_pdfs_for_review,
    get_article_pdf_file_info,
    inspect_pdf_as_reference,
    list_article_attachments,
    locate_quote_for_article,
    preview_bulk_pdf_matches,
    read_article_fulltext,
    remove_article_attachment,
    replace_article_attachment,
    run_ocr_on_attachment,
    set_primary_attachment,
)
from crivo.ratings import compute_review_ratings
from crivo import risk_of_bias as rob_mod
from crivo.snowball import collect_snowball_candidates


def _serialize_protocol_fields(protocol: ReviewProtocol) -> dict[str, str]:
    return {
        "framework": protocol.framework.value,
        "framework_data": json_dumps(
            {key: dim.model_dump() for key, dim in protocol.framework_data.items()}
        ),
        "research_questions": json_dumps(
            [rq.model_dump() for rq in protocol.research_questions]
        ),
        "inclusion_criteria": json_dumps(
            [crit.model_dump() for crit in protocol.inclusion_criteria]
        ),
        "exclusion_criteria": json_dumps(
            [crit.model_dump() for crit in protocol.exclusion_criteria]
        ),
        "exclusion_reasons": json_dumps(protocol.exclusion_reasons),
        "labels_catalog": json_dumps(protocol.labels_catalog),
        "keywords_include": json_dumps(protocol.keywords_include),
        "keywords_exclude": json_dumps(protocol.keywords_exclude),
    }


def _row_to_protocol(row: sqlite3.Row) -> ReviewProtocol:
    framework = ProtocolFramework(row["framework"])
    raw_fw_data = json_loads(row["framework_data"], default={})
    raw_rqs = json_loads(row["research_questions"], default=[])
    raw_inc = json_loads(row["inclusion_criteria"], default=[])
    raw_exc = json_loads(row["exclusion_criteria"], default=[])
    raw_reasons = json_loads(row["exclusion_reasons"], default=[])
    raw_labels = json_loads(row["labels_catalog"], default=[])
    raw_kw_inc = json_loads(row["keywords_include"], default=[])
    raw_kw_exc = json_loads(row["keywords_exclude"], default=[])

    return ReviewProtocol(
        framework=framework,
        framework_data=normalize_framework_data(framework, raw_fw_data),
        research_questions=[ResearchQuestion.model_validate(item) for item in raw_rqs],
        inclusion_criteria=[CriterionItem.model_validate(item) for item in raw_inc],
        exclusion_criteria=[CriterionItem.model_validate(item) for item in raw_exc],
        exclusion_reasons=deduplicate_clean_strings(raw_reasons),
        labels_catalog=deduplicate_clean_strings(raw_labels),
        keywords_include=deduplicate_clean_strings(raw_kw_inc),
        keywords_exclude=deduplicate_clean_strings(raw_kw_exc),
    )


def _build_validated_protocol(
    *,
    framework: ProtocolFramework,
    framework_data: dict | None,
    research_questions: list,
    inclusion_criteria: list,
    exclusion_criteria: list,
    exclusion_reasons: list[str],
    labels_catalog: list[str],
    keywords_include: list[str],
    keywords_exclude: list[str],
) -> ReviewProtocol:
    try:
        return ReviewProtocol(
            framework=framework,
            framework_data=normalize_framework_data(framework, framework_data),
            research_questions=normalize_research_questions(research_questions),
            inclusion_criteria=normalize_criteria(inclusion_criteria, prefix="CI"),
            exclusion_criteria=normalize_criteria(exclusion_criteria, prefix="CE"),
            exclusion_reasons=deduplicate_clean_strings(exclusion_reasons),
            labels_catalog=deduplicate_clean_strings(labels_catalog),
            keywords_include=deduplicate_clean_strings(keywords_include),
            keywords_exclude=deduplicate_clean_strings(keywords_exclude),
        )
    except (ValueError, PydanticValidationError) as exc:
        raise ValidationError(str(exc)) from exc


def _apply_consensus_decision(
    conn: sqlite3.Connection,
    article_id: str,
    stage_val: str,
    agreed: str,
    all_votes: list[sqlite3.Row],
    consensus_col: str,
) -> None:
    """Aplica a decisão consolidada a um artigo."""
    if stage_val == "tiab":
        if agreed == "include":
            conn.execute(
                """
                UPDATE articles
                SET consensus_tiab = 'include',
                    stage = CASE WHEN stage = 'screening' THEN 'fulltext' ELSE stage END
                WHERE id = ?
                """,
                (article_id,),
            )
        elif agreed == "exclude":
            reason = next(
                (v["exclusion_reason"] for v in all_votes if v["exclusion_reason"]),
                None,
            )
            conn.execute(
                """
                UPDATE articles
                SET consensus_tiab = 'exclude',
                    stage = 'excluded',
                    consensus_exclusion_reason = COALESCE(?, consensus_exclusion_reason)
                WHERE id = ?
                """,
                (reason, article_id),
            )
    else:
        if agreed == "include":
            conn.execute(
                """
                UPDATE articles
                SET consensus_fulltext = 'include',
                    stage = 'included'
                WHERE id = ?
                """,
                (article_id,),
            )
        elif agreed == "exclude":
            reason = next(
                (v["exclusion_reason"] for v in all_votes if v["exclusion_reason"]),
                "Excluded at full-text",
            )
            conn.execute(
                """
                UPDATE articles
                SET consensus_fulltext = 'exclude',
                    stage = 'excluded',
                    consensus_exclusion_reason = ?
                WHERE id = ?
                """,
                (reason, article_id),
            )


class CrivoService:
    """Core application service orchestrating reviews, protocols, RBAC, and SLR workflows."""

    def __init__(
        self,
        db: Database,
        settings: CrivoSettings,
        auth: AuthService | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.auth = auth or AuthService(db, settings)
        self.jobs = JobQueueManager(self.db, self)

    # -------------------------------------------------------------------------
    # Review CRUD & Blind Mode Governance
    # -------------------------------------------------------------------------

    def create_review(
        self, creator_user_id: str, req: ReviewCreateRequest
    ) -> ReviewDetail:
        """Create a new review with protocol defaults, assign Owner, and optionally attach Antigravity."""
        creator = self.auth.get_user_by_id(creator_user_id)
        if creator.is_system_agent:
            raise ValidationError(
                "System AI agents cannot be the primary creator/owner of a review."
            )

        reasons = (
            list(DEFAULT_EXCLUSION_REASONS)
            if req.exclusion_reasons is None
            else req.exclusion_reasons
        )
        protocol = _build_validated_protocol(
            framework=req.framework,
            framework_data=req.framework_data,
            research_questions=req.research_questions,
            inclusion_criteria=req.inclusion_criteria,
            exclusion_criteria=req.exclusion_criteria,
            exclusion_reasons=reasons,
            labels_catalog=req.labels_catalog,
            keywords_include=req.keywords_include,
            keywords_exclude=req.keywords_exclude,
        )
        serialized = _serialize_protocol_fields(protocol)

        review_id = new_id()
        now = utc_now_iso()
        agent = self.auth.get_system_agent() if req.attach_agent else None

        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO reviews (
                    id, title, description, framework, framework_data,
                    research_questions, inclusion_criteria, exclusion_criteria,
                    exclusion_reasons, labels_catalog, keywords_include, keywords_exclude,
                    blind_mode, required_reviewers, conflict_resolution_method,
                    created_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    review_id,
                    req.title,
                    req.description,
                    serialized["framework"],
                    serialized["framework_data"],
                    serialized["research_questions"],
                    serialized["inclusion_criteria"],
                    serialized["exclusion_criteria"],
                    serialized["exclusion_reasons"],
                    serialized["labels_catalog"],
                    serialized["keywords_include"],
                    serialized["keywords_exclude"],
                    1 if req.blind_mode else 0,
                    req.required_reviewers,
                    req.conflict_resolution_method.value,
                    creator.id,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO review_members (review_id, user_id, role, added_at)
                VALUES (?, ?, ?, ?)
                """,
                (review_id, creator.id, ReviewRole.OWNER.value, now),
            )
            if agent is not None:
                conn.execute(
                    """
                    INSERT INTO review_members (review_id, user_id, role, added_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (review_id, agent.id, ReviewRole.REVIEWER.value, now),
                )

            self.db.record_audit(
                conn,
                action="review.created",
                target_type="review",
                target_id=review_id,
                user_id=creator.id,
                review_id=review_id,
                details={
                    "title": req.title,
                    "framework": req.framework.value,
                    "blind_mode": req.blind_mode,
                    "attach_agent": req.attach_agent,
                },
            )

        return self.get_review(review_id, creator.id)

    @staticmethod
    def _review_lifecycle_status(row: sqlite3.Row) -> Literal["active", "archived", "deleted"]:
        keys = row.keys()
        if "deleted_at" in keys and row["deleted_at"]:
            return "deleted"
        if "archived_at" in keys and row["archived_at"]:
            return "archived"
        return "active"

    def list_reviews(
        self,
        caller_user_id: str,
        *,
        status_filter: Literal["active", "archived", "deleted", "all"] = "active",
    ) -> list[ReviewSummary]:
        """Return reviews accessible to `caller_user_id`, filtered by lifecycle status."""
        self.auth.get_user_by_id(caller_user_id)
        lifecycle_clause = ""
        if status_filter == "active":
            lifecycle_clause = "AND r.archived_at IS NULL AND r.deleted_at IS NULL"
        elif status_filter == "archived":
            lifecycle_clause = "AND r.archived_at IS NOT NULL AND r.deleted_at IS NULL"
        elif status_filter == "deleted":
            lifecycle_clause = "AND r.deleted_at IS NOT NULL"

        with self.db.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    r.id,
                    r.title,
                    r.description,
                    r.framework,
                    r.blind_mode,
                    r.required_reviewers,
                    r.conflict_resolution_method,
                    r.archived_at,
                    r.archived_by,
                    r.deleted_at,
                    r.deleted_by,
                    r.retention_days,
                    r.created_by,
                    r.created_at,
                    r.updated_at,
                    rm.role AS my_role,
                    (SELECT COUNT(*) FROM review_members m WHERE m.review_id = r.id) AS member_count,
                    (
                        SELECT COUNT(*) FROM articles a
                        WHERE a.review_id = r.id
                          AND a.dedup_status != 'resolved_duplicate'
                          AND COALESCE(a.record_status, 'active') = 'active'
                    ) AS total_articles
                FROM reviews r
                JOIN review_members rm
                    ON rm.review_id = r.id AND rm.user_id = ?
                WHERE 1=1 {lifecycle_clause}
                ORDER BY r.updated_at DESC, r.created_at DESC
                """,
                (caller_user_id,),
            ).fetchall()

        return [
            ReviewSummary(
                id=row["id"],
                title=row["title"],
                description=row["description"],
                framework=ProtocolFramework(row["framework"]),
                blind_mode=bool(row["blind_mode"]),
                required_reviewers=int(row["required_reviewers"]),
                conflict_resolution_method=ConflictResolutionMethod(row["conflict_resolution_method"]),
                my_role=ReviewRole(row["my_role"]),
                member_count=int(row["member_count"]),
                total_articles=int(row["total_articles"]),
                lifecycle_status=self._review_lifecycle_status(row),
                archived_at=row["archived_at"],
                archived_by=row["archived_by"],
                deleted_at=row["deleted_at"],
                deleted_by=row["deleted_by"],
                retention_days=int(row["retention_days"] or 30),
                created_by=row["created_by"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    def get_review(self, review_id: str, caller_user_id: str) -> ReviewDetail:
        """Fetch full review detail, protocol, and team roster (requires `VIEW_REVIEW`)."""
        my_role = self.auth.require_permission(
            review_id, caller_user_id, Permission.VIEW_REVIEW
        )
        members = self.auth.list_review_members(review_id, caller_user_id)
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT
                    r.*,
                    (
                        SELECT COUNT(*) FROM articles a
                        WHERE a.review_id = r.id
                          AND a.dedup_status != 'resolved_duplicate'
                          AND COALESCE(a.record_status, 'active') = 'active'
                    ) AS total_articles
                FROM reviews r
                WHERE r.id = ?
                """,
                (review_id,),
            ).fetchone()
            assert row is not None

        protocol = _row_to_protocol(row)
        keys = row.keys()
        return ReviewDetail(
            id=row["id"],
            title=row["title"],
            description=row["description"],
            blind_mode=bool(row["blind_mode"]),
            required_reviewers=int(row["required_reviewers"]),
            conflict_resolution_method=ConflictResolutionMethod(row["conflict_resolution_method"]),
            my_role=my_role,
            protocol=protocol,
            members=members,
            total_articles=int(row["total_articles"]),
            lifecycle_status=self._review_lifecycle_status(row),
            archived_at=row["archived_at"] if "archived_at" in keys else None,
            archived_by=row["archived_by"] if "archived_by" in keys else None,
            deleted_at=row["deleted_at"] if "deleted_at" in keys else None,
            deleted_by=row["deleted_by"] if "deleted_by" in keys else None,
            retention_days=int(row["retention_days"]) if "retention_days" in keys and row["retention_days"] else 30,
            created_by=row["created_by"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def get_review_protocol(
        self, review_id: str, caller_user_id: str
    ) -> ReviewProtocol:
        """Return only the structured protocol of a review (used by screening queues & MCP tools)."""
        return self.get_review(review_id, caller_user_id).protocol

    def update_review_metadata(
        self,
        review_id: str,
        caller_user_id: str,
        req: ReviewMetadataUpdateRequest,
    ) -> ReviewDetail:
        """Update review title and/or description (requires `EDIT_PROTOCOL`)."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.EDIT_PROTOCOL
        )
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT title, description, conflict_resolution_method, blind_mode FROM reviews WHERE id = ?",
                (review_id,),
            ).fetchone()
            assert row is not None
            new_title = req.title if req.title is not None else row["title"]
            new_desc = req.description if req.description is not None else row["description"]
            new_method = (
                req.conflict_resolution_method.value
                if req.conflict_resolution_method is not None
                else row["conflict_resolution_method"]
            )
            previous_method = row["conflict_resolution_method"]
            now = utc_now_iso()
            conn.execute(
                "UPDATE reviews SET title = ?, description = ?, conflict_resolution_method = ?, updated_at = ? WHERE id = ?",
                (new_title, new_desc, new_method, now, review_id),
            )
            self.db.record_audit(
                conn,
                action="review.metadata_updated",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={"title": new_title, "previous_conflict_resolution_method": previous_method, "new_conflict_resolution_method": new_method},
            )
            if not bool(row["blind_mode"]):
                self._recalculate_consensus_in_tx(conn, review_id)
        return self.get_review(review_id, caller_user_id)

    def set_blind_mode(
        self, review_id: str, caller_user_id: str, blind_mode: bool
    ) -> ReviewDetail:
        """Toggle True Blind Mode ON/OFF (restricted strictly to `owner` role)."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.TOGGLE_BLIND_AND_RESOLVE
        )
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT blind_mode FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert row is not None
            previous = bool(row["blind_mode"])
            now = utc_now_iso()
            conn.execute(
                "UPDATE reviews SET blind_mode = ?, updated_at = ? WHERE id = ?",
                (1 if blind_mode else 0, now, review_id),
            )
            if not blind_mode:
                self._recalculate_consensus_in_tx(conn, review_id)
            self.db.record_audit(
                conn,
                action="review.blind_mode_toggled",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={"previous": previous, "blind_mode": blind_mode},
            )
        return self.get_review(review_id, caller_user_id)

    def archive_review(self, review_id: str, caller_user_id: str) -> ReviewDetail:
        """Archive a review without deleting data (Owner or Review Admin)."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.MANAGE_REVIEW_LIFECYCLE
        )
        now = utc_now_iso()
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT deleted_at FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert row is not None
            if row["deleted_at"] is not None:
                raise ConflictError("Restore the deleted review before archiving it.")
            conn.execute(
                "UPDATE reviews SET archived_at = ?, archived_by = ?, updated_at = ? WHERE id = ?",
                (now, caller_user_id, now, review_id),
            )
            self.db.record_audit(
                conn,
                action="review.archived",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
            )
        return self.get_review(review_id, caller_user_id)

    def unarchive_review(self, review_id: str, caller_user_id: str) -> ReviewDetail:
        """Restore an archived review back to active status (Owner or Review Admin)."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.MANAGE_REVIEW_LIFECYCLE
        )
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE reviews SET archived_at = NULL, archived_by = NULL, updated_at = ? WHERE id = ?",
                (now, review_id),
            )
            self.db.record_audit(
                conn,
                action="review.unarchived",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
            )
        return self.get_review(review_id, caller_user_id)

    def soft_delete_review(self, review_id: str, caller_user_id: str) -> ReviewDetail:
        """Move a review to recoverable Trash (`deleted_at`) without erasing data (Owner or Review Admin)."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.MANAGE_REVIEW_LIFECYCLE
        )
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE reviews SET deleted_at = ?, deleted_by = ?, updated_at = ? WHERE id = ?",
                (now, caller_user_id, now, review_id),
            )
            self.db.record_audit(
                conn,
                action="review.soft_deleted",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
            )
        return self.get_review(review_id, caller_user_id)

    def restore_review(self, review_id: str, caller_user_id: str) -> ReviewDetail:
        """Restore a soft-deleted or archived review back to active status (Owner or Review Admin)."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.MANAGE_REVIEW_LIFECYCLE
        )
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE reviews
                SET deleted_at = NULL, deleted_by = NULL,
                    archived_at = NULL, archived_by = NULL,
                    updated_at = ?
                WHERE id = ?
                """,
                (now, review_id),
            )
            self.db.record_audit(
                conn,
                action="review.restored",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
            )
        return self.get_review(review_id, caller_user_id)

    def update_review_retention(
        self, review_id: str, caller_user_id: str, retention_days: int
    ) -> ReviewDetail:
        """Configure Trash retention policy in days for a review (Owner or Review Admin)."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.MANAGE_REVIEW_LIFECYCLE
        )
        if retention_days < 1 or retention_days > 3650:
            raise ValidationError("retention_days must be between 1 and 3650.")
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE reviews SET retention_days = ?, updated_at = ? WHERE id = ?",
                (retention_days, now, review_id),
            )
            self.db.record_audit(
                conn,
                action="review.retention_updated",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={"retention_days": retention_days},
            )
        return self.get_review(review_id, caller_user_id)

    def delete_review(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        confirm_title: str | None = None,
    ) -> None:
        """Permanently delete a review and all child records (restricted strictly to `owner`)."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.DELETE_REVIEW
        )
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT title FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert row is not None
            title = str(row["title"])
            if confirm_title is not None and confirm_title.strip() != title.strip():
                raise ValidationError(
                    "Confirmation title does not match review title for permanent deletion."
                )
            conn.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
            # Record tombstone with review_id=None so CASCADE delete preserves audit trail
            self.db.record_audit(
                conn,
                action="review.deleted",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=None,
                details={"deleted_review_id": review_id, "title": title},
            )

    # -------------------------------------------------------------------------
    # Multidisciplinary Protocol, Criteria, Labels & Highlight Keywords
    # -------------------------------------------------------------------------

    def update_protocol(
        self,
        review_id: str,
        caller_user_id: str,
        req: ProtocolUpdateRequest,
    ) -> ReviewDetail:
        """Patch or replace protocol framework, dimensions, RQs, CI/CE, reasons, labels, and keywords."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.EDIT_PROTOCOL
        )
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
            assert row is not None
            current = _row_to_protocol(row)

            target_framework = (
                req.framework if req.framework is not None else current.framework
            )
            if req.framework_data is not None:
                raw_fw_data = req.framework_data
            elif req.framework is not None and req.framework != current.framework:
                # Carry over matching dimension descriptions/terms (e.g. PICO <-> PICOC <-> PECO)
                raw_fw_data = {
                    key: dim.model_dump()
                    for key, dim in current.framework_data.items()
                }
            else:
                raw_fw_data = {
                    key: dim.model_dump()
                    for key, dim in current.framework_data.items()
                }

            updated_protocol = _build_validated_protocol(
                framework=target_framework,
                framework_data=raw_fw_data,
                research_questions=(
                    req.research_questions
                    if req.research_questions is not None
                    else current.research_questions
                ),
                inclusion_criteria=(
                    req.inclusion_criteria
                    if req.inclusion_criteria is not None
                    else current.inclusion_criteria
                ),
                exclusion_criteria=(
                    req.exclusion_criteria
                    if req.exclusion_criteria is not None
                    else current.exclusion_criteria
                ),
                exclusion_reasons=(
                    req.exclusion_reasons
                    if req.exclusion_reasons is not None
                    else current.exclusion_reasons
                ),
                labels_catalog=(
                    req.labels_catalog
                    if req.labels_catalog is not None
                    else current.labels_catalog
                ),
                keywords_include=(
                    req.keywords_include
                    if req.keywords_include is not None
                    else current.keywords_include
                ),
                keywords_exclude=(
                    req.keywords_exclude
                    if req.keywords_exclude is not None
                    else current.keywords_exclude
                ),
            )
            serialized = _serialize_protocol_fields(updated_protocol)
            now = utc_now_iso()
            previous_method = str(row["conflict_resolution_method"])
            new_method = (
                req.conflict_resolution_method.value
                if req.conflict_resolution_method is not None
                else previous_method
            )
            conn.execute(
                """
                UPDATE reviews
                SET
                    framework = ?,
                    framework_data = ?,
                    research_questions = ?,
                    inclusion_criteria = ?,
                    exclusion_criteria = ?,
                    exclusion_reasons = ?,
                    labels_catalog = ?,
                    keywords_include = ?,
                    keywords_exclude = ?,
                    conflict_resolution_method = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    serialized["framework"],
                    serialized["framework_data"],
                    serialized["research_questions"],
                    serialized["inclusion_criteria"],
                    serialized["exclusion_criteria"],
                    serialized["exclusion_reasons"],
                    serialized["labels_catalog"],
                    serialized["keywords_include"],
                    serialized["keywords_exclude"],
                    new_method,
                    now,
                    review_id,
                ),
            )
            self.db.record_audit(
                conn,
                action="review.protocol_updated",
                target_type="review_protocol",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "framework": updated_protocol.framework.value,
                    "rq_count": len(updated_protocol.research_questions),
                    "ci_count": len(updated_protocol.inclusion_criteria),
                    "ce_count": len(updated_protocol.exclusion_criteria),
                    "previous_conflict_resolution_method": previous_method,
                    "new_conflict_resolution_method": new_method,
                },
            )
            if not bool(row["blind_mode"]):
                self._recalculate_consensus_in_tx(conn, review_id)

        return self.get_review(review_id, caller_user_id)

    def _mutate_string_catalog(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        column: Literal[
            "exclusion_reasons", "labels_catalog", "keywords_include", "keywords_exclude"
        ],
        operation: Literal["add", "remove"],
        value: str,
    ) -> list[str]:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.EDIT_PROTOCOL
        )
        cleaned = value.strip()
        if not cleaned:
            raise ValidationError("Item cannot be empty.")

        with self.db.connect() as conn:
            row = conn.execute(
                f"SELECT {column} FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert row is not None
            current_items: list[str] = deduplicate_clean_strings(
                json_loads(row[column], default=[])
            )
            if operation == "add":
                updated_items = deduplicate_clean_strings([*current_items, cleaned])
            else:
                target_fold = cleaned.casefold()
                updated_items = [
                    item for item in current_items if item.casefold() != target_fold
                ]

            now = utc_now_iso()
            conn.execute(
                f"UPDATE reviews SET {column} = ?, updated_at = ? WHERE id = ?",
                (json_dumps(updated_items), now, review_id),
            )
            self.db.record_audit(
                conn,
                action=f"protocol.{column}.{operation}",
                target_type="review_protocol",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={"value": cleaned, "count": len(updated_items)},
            )
        return updated_items

    def add_exclusion_reason(
        self, review_id: str, caller_user_id: str, reason: str
    ) -> list[str]:
        return self._mutate_string_catalog(
            review_id,
            caller_user_id,
            column="exclusion_reasons",
            operation="add",
            value=reason,
        )

    def remove_exclusion_reason(
        self, review_id: str, caller_user_id: str, reason: str
    ) -> list[str]:
        return self._mutate_string_catalog(
            review_id,
            caller_user_id,
            column="exclusion_reasons",
            operation="remove",
            value=reason,
        )

    def add_label_to_catalog(
        self, review_id: str, caller_user_id: str, label: str
    ) -> list[str]:
        return self._mutate_string_catalog(
            review_id,
            caller_user_id,
            column="labels_catalog",
            operation="add",
            value=label,
        )

    def remove_label_from_catalog(
        self, review_id: str, caller_user_id: str, label: str
    ) -> list[str]:
        return self._mutate_string_catalog(
            review_id,
            caller_user_id,
            column="labels_catalog",
            operation="remove",
            value=label,
        )

    def add_highlight_keyword(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        polarity: Literal["include", "exclude"],
        keyword: str,
    ) -> list[str]:
        column: Literal["keywords_include", "keywords_exclude"] = (
            "keywords_include" if polarity == "include" else "keywords_exclude"
        )
        return self._mutate_string_catalog(
            review_id,
            caller_user_id,
            column=column,
            operation="add",
            value=keyword,
        )

    def remove_highlight_keyword(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        polarity: Literal["include", "exclude"],
        keyword: str,
    ) -> list[str]:
        column: Literal["keywords_include", "keywords_exclude"] = (
            "keywords_include" if polarity == "include" else "keywords_exclude"
        )
        return self._mutate_string_catalog(
            review_id,
            caller_user_id,
            column=column,
            operation="remove",
            value=keyword,
        )

    def get_highlight_config(
        self, review_id: str, caller_user_id: str
    ) -> HighlightConfig:
        """Build ready-to-render highlight configuration (Green/Red + PICO/PICOC colored entities)."""
        protocol = self.get_review_protocol(review_id, caller_user_id)
        dimensions = [
            HighlightDimensionGroup(
                key=key,
                label=dim.label or key.replace("_", " ").title(),
                color=dim.color,
                terms=dim.terms,
            )
            for key, dim in protocol.framework_data.items()
            if dim.terms
        ]
        return HighlightConfig(
            framework=protocol.framework,
            include_keywords=protocol.keywords_include,
            exclude_keywords=protocol.keywords_exclude,
            dimensions=dimensions,
        )

    # -------------------------------------------------------------------------
    # Search Batches, Multi-Format Import & Smart Deduplication (Subtask 3)
    # -------------------------------------------------------------------------

    def _require_curation_or_agent_member(
        self, review_id: str, caller_user_id: str
    ) -> ReviewRole:
        """Allow human Owners/Collaborators or `agent:antigravity` (when attached to the review)."""
        caller = self.auth.get_user_by_id(caller_user_id)
        role = self.auth.get_member_role(review_id, caller_user_id)
        if role is None:
            raise PermissionDeniedError(
                f"User '{caller.username}' is not a member of review '{review_id}'."
            )
        if caller.is_system_agent and role in (
            ReviewRole.OWNER,
            ReviewRole.COLLABORATOR,
            ReviewRole.REVIEWER,
        ):
            return role
        if not self.auth.role_has_permission(role, Permission.IMPORT_AND_CURATE):
            raise PermissionDeniedError(
                f"Role '{role.value}' does not have permission '{Permission.IMPORT_AND_CURATE.value}'."
            )
        return role

    def _persist_batch_and_articles(
        self,
        *,
        review_id: str,
        caller_user_id: str,
        source_name: str,
        source_type: BatchSourceType = BatchSourceType.DATABASE,
        search_query: str,
        filename: str,
        file_format: ReferenceFormat,
        items: list[ArticleInput],
        skipped_empty_count: int,
        run_dedup: bool,
        auto_resolve_duplicates: bool,
        auto_resolve_threshold: float,
        metadata: SearchBatchMetadataInput | dict[str, Any] | None = None,
        snowball_direction: str | None = None,
        snowball_seed_count: int | None = None,
        snowball_provider: str | None = None,
    ) -> ImportBatchResult:
        meta = (
            metadata
            if isinstance(metadata, SearchBatchMetadataInput)
            else (
                SearchBatchMetadataInput.model_validate(metadata)
                if metadata
                else SearchBatchMetadataInput()
            )
        )
        cleaned_source = (meta.source_name or source_name).strip() or "Unspecified Source"
        eff_source_type = meta.source_type or source_type
        eff_query = meta.search_query if meta.search_query is not None else search_query
        batch_id = new_id()
        now = utc_now_iso()

        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO search_batches (
                    id, review_id, source_name, source_type, search_query, filename,
                    file_format, records_imported, records_skipped, database_total_reported,
                    searched_at, imported_at, search_timezone, platform_interface,
                    collection_index, date_coverage_start, date_coverage_end,
                    language_filters, limits_filters, peer_reviewed_by, peer_review_notes,
                    is_update_search, prior_work_reuse, notes,
                    snowball_direction, snowball_seed_count, snowball_provider,
                    created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    review_id,
                    cleaned_source,
                    eff_source_type.value,
                    eff_query,
                    filename.strip(),
                    file_format.value,
                    len(items),
                    skipped_empty_count,
                    meta.database_total_reported,
                    meta.searched_at,
                    now,
                    meta.search_timezone or "",
                    meta.platform_interface or "",
                    meta.collection_index or "",
                    meta.date_coverage_start or "",
                    meta.date_coverage_end or "",
                    meta.language_filters or "",
                    meta.limits_filters or "",
                    meta.peer_reviewed_by or "",
                    meta.peer_review_notes or "",
                    1 if meta.is_update_search else 0,
                    meta.prior_work_reuse or "",
                    meta.notes or "",
                    snowball_direction,
                    snowball_seed_count,
                    snowball_provider,
                    caller_user_id,
                    now,
                ),
            )

            for item in items:
                art_id = new_id()
                norm_title = normalize_title(item.title)
                norm_doi = normalize_doi(item.doi)
                norm_pmid = normalize_pmid(item.pmid)
                norm_arxiv = normalize_arxiv_id(item.arxiv_id)
                conn.execute(
                    """
                    INSERT INTO articles (
                        id, review_id, batch_id, title, normalized_title, abstract,
                        authors, year, journal, volume, issue, pages,
                        doi, pmid, arxiv_id, url, language, publication_type,
                        keywords, raw_payload, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        art_id,
                        review_id,
                        batch_id,
                        item.title,
                        norm_title,
                        item.abstract,
                        json_dumps(item.authors),
                        item.year,
                        item.journal,
                        item.volume,
                        item.issue,
                        item.pages,
                        norm_doi,
                        norm_pmid,
                        norm_arxiv,
                        item.url,
                        item.language,
                        item.publication_type,
                        json_dumps(item.keywords),
                        json_dumps(item.raw_payload),
                        now,
                    ),
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO article_source_records (
                        id, review_id, article_id, batch_id, original_article_id,
                        source_status, raw_payload, created_at
                    ) VALUES (?, ?, ?, ?, ?, 'active', ?, ?)
                    """,
                    (
                        new_id(),
                        review_id,
                        art_id,
                        batch_id,
                        art_id,
                        json_dumps(item.raw_payload),
                        now,
                    ),
                )

            conn.execute(
                "UPDATE reviews SET updated_at = ? WHERE id = ?", (now, review_id)
            )
            self.db.record_audit(
                conn,
                action="batch.imported",
                target_type="search_batch",
                target_id=batch_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "source_name": cleaned_source,
                    "file_format": file_format.value,
                    "filename": filename.strip(),
                    "records_imported": len(items),
                    "skipped_empty_count": skipped_empty_count,
                },
            )

        batch_info = SearchBatchInfo(
            id=batch_id,
            review_id=review_id,
            source_name=cleaned_source,
            source_type=eff_source_type,
            search_query=eff_query,
            filename=filename.strip(),
            file_format=file_format,
            records_imported=len(items),
            records_skipped=skipped_empty_count,
            database_total_reported=meta.database_total_reported,
            searched_at=meta.searched_at,
            imported_at=now,
            search_timezone=meta.search_timezone or "",
            platform_interface=meta.platform_interface or "",
            collection_index=meta.collection_index or "",
            date_coverage_start=meta.date_coverage_start or "",
            date_coverage_end=meta.date_coverage_end or "",
            language_filters=meta.language_filters or "",
            limits_filters=meta.limits_filters or "",
            peer_reviewed_by=meta.peer_reviewed_by or "",
            peer_review_notes=meta.peer_review_notes or "",
            is_update_search=bool(meta.is_update_search),
            prior_work_reuse=meta.prior_work_reuse or "",
            notes=meta.notes or "",
            snowball_direction=snowball_direction,
            snowball_seed_count=snowball_seed_count,
            snowball_provider=snowball_provider,
            created_by=caller_user_id,
            created_at=now,
        )

        dedup_report: DeduplicationReport | None = None
        if run_dedup and items:
            dedup_report = execute_deduplication(
                self.db,
                review_id,
                auto_resolve=auto_resolve_duplicates,
                auto_resolve_threshold=auto_resolve_threshold,
                actor_user_id=caller_user_id,
            )

        return ImportBatchResult(
            batch=batch_info,
            imported_count=len(items),
            skipped_empty_count=skipped_empty_count,
            deduplication=dedup_report,
        )

    def import_reference_content(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        content: str,
        source_name: str,
        filename: str = "",
        search_query: str = "",
        explicit_format: str | ReferenceFormat | None = None,
        run_dedup: bool = True,
        auto_resolve_duplicates: bool = False,
        auto_resolve_threshold: float = 0.98,
        metadata: SearchBatchMetadataInput | dict[str, Any] | None = None,
    ) -> ImportBatchResult:
        """Parse `.ris`/`.bib`/`.enw`/`.nbib`/`.csv` content, store Search Batch, and flag duplicates."""
        self._require_curation_or_agent_member(review_id, caller_user_id)
        fmt, items, skipped = parse_references(
            content, filename=filename, explicit_format=explicit_format
        )
        return self._persist_batch_and_articles(
            review_id=review_id,
            caller_user_id=caller_user_id,
            source_name=source_name,
            search_query=search_query,
            filename=filename,
            file_format=fmt,
            items=items,
            skipped_empty_count=skipped,
            run_dedup=run_dedup,
            auto_resolve_duplicates=auto_resolve_duplicates,
            auto_resolve_threshold=auto_resolve_threshold,
            metadata=metadata,
        )

    def import_reference_file(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        file_path: Path | str,
        source_name: str,
        search_query: str = "",
        run_dedup: bool = True,
        auto_resolve_duplicates: bool = False,
    ) -> ImportBatchResult:
        """Read a local bibliographic file (UTF-8 / CP1252 resilient) and import as a Search Batch."""
        resolved = Path(file_path).resolve()
        if not resolved.is_file():
            raise NotFoundError(f"Reference file '{resolved}' does not exist.")

        raw_bytes = resolved.read_bytes()
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw_bytes.decode("cp1252", errors="replace")

        return self.import_reference_content(
            review_id,
            caller_user_id,
            content=text,
            source_name=source_name,
            filename=resolved.name,
            search_query=search_query,
            run_dedup=run_dedup,
            auto_resolve_duplicates=auto_resolve_duplicates,
        )

    def import_articles_direct(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        source_name: str,
        articles: list[ArticleInput | dict[str, Any]],
        search_query: str = "",
        run_dedup: bool = True,
        auto_resolve_duplicates: bool = False,
    ) -> ImportBatchResult:
        """Directly inject structured articles (e.g., via MCP `import_articles` from PubMed/OpenAlex/arXiv)."""
        self._require_curation_or_agent_member(review_id, caller_user_id)
        parsed_items: list[ArticleInput] = []
        skipped = 0
        for raw in articles:
            try:
                item = (
                    raw
                    if isinstance(raw, ArticleInput)
                    else ArticleInput.model_validate(raw)
                )
                parsed_items.append(item)
            except PydanticValidationError:
                skipped += 1

        return self._persist_batch_and_articles(
            review_id=review_id,
            caller_user_id=caller_user_id,
            source_name=source_name,
            search_query=search_query,
            filename="mcp_direct_import",
            file_format=ReferenceFormat.MCP,
            items=parsed_items,
            skipped_empty_count=skipped,
            run_dedup=run_dedup,
            auto_resolve_duplicates=auto_resolve_duplicates,
            auto_resolve_threshold=0.98,
        )

    def list_search_batches(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        include_deleted: bool = False,
    ) -> list[SearchBatchInfo]:
        """List Search Batches imported into a review with provenance-backed active article counts."""
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        status_clause = "" if include_deleted else "AND COALESCE(sb.status, 'active') = 'active'"
        with self.db.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT sb.*,
                       (
                           SELECT COUNT(DISTINCT a.id)
                           FROM articles a
                           LEFT JOIN article_source_records asr
                             ON asr.article_id = a.id AND asr.review_id = a.review_id AND COALESCE(asr.source_status, 'active') = 'active'
                           WHERE a.review_id = sb.review_id
                             AND a.dedup_status != 'resolved_duplicate'
                             AND COALESCE(a.record_status, 'active') = 'active'
                             AND (a.batch_id = sb.id OR asr.batch_id = sb.id)
                       ) AS active_articles_count
                FROM search_batches sb
                WHERE sb.review_id = ? {status_clause}
                ORDER BY sb.created_at DESC, sb.rowid DESC
                """,
                (review_id,),
            ).fetchall()
        results: list[SearchBatchInfo] = []
        for row in rows:
            keys = row.keys()
            results.append(
                SearchBatchInfo(
                    id=row["id"],
                    review_id=row["review_id"],
                    source_name=row["source_name"],
                    source_type=BatchSourceType(row["source_type"]),
                    search_query=row["search_query"],
                    filename=row["filename"],
                    file_format=ReferenceFormat(row["file_format"]),
                    records_imported=int(row["records_imported"]),
                    records_skipped=int(row["records_skipped"] or 0) if "records_skipped" in keys else 0,
                    database_total_reported=row["database_total_reported"] if "database_total_reported" in keys else None,
                    searched_at=row["searched_at"] if "searched_at" in keys else None,
                    imported_at=(row["imported_at"] if "imported_at" in keys and row["imported_at"] else None) or row["created_at"],
                    search_timezone=str(row["search_timezone"] or "") if "search_timezone" in keys else "",
                    platform_interface=str(row["platform_interface"] or "") if "platform_interface" in keys else "",
                    collection_index=str(row["collection_index"] or "") if "collection_index" in keys else "",
                    date_coverage_start=str(row["date_coverage_start"] or "") if "date_coverage_start" in keys else "",
                    date_coverage_end=str(row["date_coverage_end"] or "") if "date_coverage_end" in keys else "",
                    language_filters=str(row["language_filters"] or "") if "language_filters" in keys else "",
                    limits_filters=str(row["limits_filters"] or "") if "limits_filters" in keys else "",
                    peer_reviewed_by=str(row["peer_reviewed_by"] or "") if "peer_reviewed_by" in keys else "",
                    peer_review_notes=str(row["peer_review_notes"] or "") if "peer_review_notes" in keys else "",
                    is_update_search=bool(row["is_update_search"]) if "is_update_search" in keys else False,
                    prior_work_reuse=str(row["prior_work_reuse"] or "") if "prior_work_reuse" in keys else "",
                    notes=str(row["notes"] or "") if "notes" in keys else "",
                    snowball_direction=row["snowball_direction"] if "snowball_direction" in keys else None,
                    snowball_seed_count=row["snowball_seed_count"] if "snowball_seed_count" in keys else None,
                    snowball_provider=row["snowball_provider"] if "snowball_provider" in keys else None,
                    status=row["status"] if "status" in keys and row["status"] else "active",
                    deleted_at=row["deleted_at"] if "deleted_at" in keys else None,
                    deleted_by=row["deleted_by"] if "deleted_by" in keys else None,
                    active_articles_count=int(row["active_articles_count"] or 0),
                    created_by=row["created_by"],
                    created_at=row["created_at"],
                )
            )
        return results

    def _compute_batch_impact_in_tx(
        self, conn: sqlite3.Connection, review_id: str, batch_id: str
    ) -> tuple[sqlite3.Row, list[str], list[str], int]:
        batch_row = conn.execute(
            "SELECT * FROM search_batches WHERE id = ? AND review_id = ?",
            (batch_id, review_id),
        ).fetchone()
        if batch_row is None:
            raise NotFoundError(f"Search batch '{batch_id}' not found in review '{review_id}'.")

        linked_rows = conn.execute(
            """
            SELECT DISTINCT a.id
            FROM articles a
            LEFT JOIN article_source_records asr
              ON asr.article_id = a.id AND asr.review_id = a.review_id
            WHERE a.review_id = ?
              AND a.dedup_status != 'resolved_duplicate'
              AND COALESCE(a.record_status, 'active') = 'active'
              AND (a.batch_id = ? OR (asr.batch_id = ? AND COALESCE(asr.source_status, 'active') = 'active'))
            ORDER BY a.created_at ASC, a.id ASC
            """,
            (review_id, batch_id, batch_id),
        ).fetchall()
        linked_ids = [str(r["id"]) for r in linked_rows]

        exclusive_ids: list[str] = []
        shared_ids: list[str] = []
        for aid in linked_ids:
            other_src = conn.execute(
                """
                SELECT 1
                FROM article_source_records asr
                JOIN search_batches sb ON sb.id = asr.batch_id
                WHERE asr.review_id = ?
                  AND asr.article_id = ?
                  AND asr.batch_id != ?
                  AND COALESCE(asr.source_status, 'active') = 'active'
                  AND COALESCE(sb.status, 'active') = 'active'
                LIMIT 1
                """,
                (review_id, aid, batch_id),
            ).fetchone()
            if other_src is None:
                other_dup = conn.execute(
                    """
                    SELECT 1
                    FROM articles d
                    JOIN search_batches sb ON sb.id = d.batch_id
                    WHERE d.review_id = ?
                      AND d.duplicate_of_id = ?
                      AND d.dedup_status = 'resolved_duplicate'
                      AND d.batch_id IS NOT NULL
                      AND d.batch_id != ?
                      AND COALESCE(sb.status, 'active') = 'active'
                    LIMIT 1
                    """,
                    (review_id, aid, batch_id),
                ).fetchone()
                has_other = other_dup is not None
            else:
                has_other = True

            if has_other:
                shared_ids.append(aid)
            else:
                exclusive_ids.append(aid)

        exclusive_with_dec = 0
        if exclusive_ids:
            placeholders = ",".join("?" for _ in exclusive_ids)
            exclusive_with_dec = int(
                conn.execute(
                    f"SELECT COUNT(DISTINCT article_id) FROM screening_decisions WHERE review_id = ? AND article_id IN ({placeholders})",
                    [review_id, *exclusive_ids],
                ).fetchone()[0]
            )
        return batch_row, exclusive_ids, shared_ids, exclusive_with_dec

    def preview_batch_deletion(
        self, review_id: str, caller_user_id: str, batch_id: str
    ) -> BatchDeletionImpact:
        """Preview exclusive vs shared-preserved impact before logically deleting a Search Batch."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.IMPORT_AND_CURATE
        )
        with self.db.connect() as conn:
            batch_row, exclusive_ids, shared_ids, exclusive_with_dec = (
                self._compute_batch_impact_in_tx(conn, review_id, batch_id)
            )
        return BatchDeletionImpact(
            batch_id=batch_id,
            source_name=str(batch_row["source_name"]),
            total_linked_articles=len(exclusive_ids) + len(shared_ids),
            exclusive_articles_count=len(exclusive_ids),
            shared_preserved_count=len(shared_ids),
            exclusive_with_decisions_count=exclusive_with_dec,
            exclusive_article_ids=exclusive_ids,
            shared_article_ids=shared_ids,
        )

    def delete_search_batch(
        self, review_id: str, caller_user_id: str, batch_id: str
    ) -> BatchLifecycleResult:
        """Logically delete a Search Batch while preserving canonical articles shared with other active batches."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.IMPORT_AND_CURATE
        )
        now = utc_now_iso()
        with self.db.connect() as conn:
            batch_row, exclusive_ids, shared_ids, _ = (
                self._compute_batch_impact_in_tx(conn, review_id, batch_id)
            )
            if "status" in batch_row.keys() and batch_row["status"] == "deleted":
                raise ConflictError(f"Search batch '{batch_id}' is already deleted.")

            conn.execute(
                """
                UPDATE search_batches
                SET status = 'deleted', deleted_at = ?, deleted_by = ?
                WHERE id = ? AND review_id = ?
                """,
                (now, caller_user_id, batch_id, review_id),
            )
            conn.execute(
                """
                UPDATE article_source_records
                SET source_status = 'deleted'
                WHERE review_id = ? AND batch_id = ?
                """,
                (review_id, batch_id),
            )

            # Reassign canonical articles' primary batch_id if shared with another active batch
            for aid in shared_ids:
                other_row = conn.execute(
                    """
                    SELECT asr.batch_id
                    FROM article_source_records asr
                    JOIN search_batches sb ON sb.id = asr.batch_id
                    WHERE asr.review_id = ?
                      AND asr.article_id = ?
                      AND asr.batch_id != ?
                      AND COALESCE(asr.source_status, 'active') = 'active'
                      AND COALESCE(sb.status, 'active') = 'active'
                    ORDER BY asr.created_at ASC
                    LIMIT 1
                    """,
                    (review_id, aid, batch_id),
                ).fetchone()
                if other_row is not None:
                    conn.execute(
                        "UPDATE articles SET batch_id = ? WHERE id = ? AND batch_id = ?",
                        (other_row["batch_id"], aid, batch_id),
                    )

            # Soft-delete exclusive articles (do NOT overwrite dedup_status)
            if exclusive_ids:
                placeholders = ",".join("?" for _ in exclusive_ids)
                conn.execute(
                    f"""
                    UPDATE articles
                    SET record_status = 'deleted', deleted_at = ?, deleted_by = ?
                    WHERE review_id = ? AND id IN ({placeholders})
                    """,
                    [now, caller_user_id, review_id, *exclusive_ids],
                )
            # Also soft-delete resolved duplicates owned solely by the deleted batch
            conn.execute(
                """
                UPDATE articles
                SET record_status = 'deleted', deleted_at = ?, deleted_by = ?
                WHERE review_id = ? AND batch_id = ? AND dedup_status = 'resolved_duplicate'
                """,
                (now, caller_user_id, review_id, batch_id),
            )

            self.db.record_audit(
                conn,
                action="batch.deleted",
                target_type="search_batch",
                target_id=batch_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "source_name": str(batch_row["source_name"]),
                    "exclusive_soft_deleted": len(exclusive_ids),
                    "shared_preserved": len(shared_ids),
                },
            )
            conn.execute(
                "UPDATE reviews SET updated_at = ? WHERE id = ?", (now, review_id)
            )

        updated_batches = self.list_search_batches(
            review_id, caller_user_id, include_deleted=True
        )
        updated_batch = next(b for b in updated_batches if b.id == batch_id)
        return BatchLifecycleResult(
            batch=updated_batch,
            affected_articles_count=len(exclusive_ids),
            shared_preserved_count=len(shared_ids),
        )

    def restore_search_batch(
        self, review_id: str, caller_user_id: str, batch_id: str
    ) -> BatchLifecycleResult:
        """Restore a logically deleted Search Batch and its exclusive articles/provenance."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.IMPORT_AND_CURATE
        )
        now = utc_now_iso()
        with self.db.connect() as conn:
            batch_row = conn.execute(
                "SELECT * FROM search_batches WHERE id = ? AND review_id = ?",
                (batch_id, review_id),
            ).fetchone()
            if batch_row is None:
                raise NotFoundError(f"Search batch '{batch_id}' not found in review '{review_id}'.")

            conn.execute(
                """
                UPDATE search_batches
                SET status = 'active', deleted_at = NULL, deleted_by = NULL
                WHERE id = ? AND review_id = ?
                """,
                (batch_id, review_id),
            )
            conn.execute(
                """
                UPDATE article_source_records
                SET source_status = 'active'
                WHERE review_id = ? AND batch_id = ?
                """,
                (review_id, batch_id),
            )
            restored_cur = conn.execute(
                """
                UPDATE articles
                SET record_status = 'active', deleted_at = NULL, deleted_by = NULL
                WHERE review_id = ?
                  AND COALESCE(record_status, 'active') = 'deleted'
                  AND (
                      batch_id = ?
                      OR id IN (
                          SELECT article_id FROM article_source_records
                          WHERE review_id = ? AND batch_id = ?
                      )
                  )
                """,
                (review_id, batch_id, review_id, batch_id),
            )
            restored_count = int(restored_cur.rowcount or 0)
            self.db.record_audit(
                conn,
                action="batch.restored",
                target_type="search_batch",
                target_id=batch_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "source_name": str(batch_row["source_name"]),
                    "restored_articles_count": restored_count,
                },
            )
            conn.execute(
                "UPDATE reviews SET updated_at = ? WHERE id = ?", (now, review_id)
            )

        updated_batches = self.list_search_batches(
            review_id, caller_user_id, include_deleted=True
        )
        updated_batch = next(b for b in updated_batches if b.id == batch_id)
        return BatchLifecycleResult(
            batch=updated_batch,
            affected_articles_count=restored_count,
            shared_preserved_count=0,
        )

    def get_article(self, article_id: str, caller_user_id: str) -> ArticleRecord:
        """Fetch Blind-safe metadata for a single article (requires `VIEW_REVIEW`)."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM articles WHERE id = ?", (article_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Article '{article_id}' not found.")
            rev_row = conn.execute(
                "SELECT blind_mode FROM reviews WHERE id = ?", (row["review_id"],)
            ).fetchone()
            assert rev_row is not None
        self.auth.require_permission(
            row["review_id"], caller_user_id, Permission.VIEW_REVIEW
        )
        record = row_to_article_record(row)
        return self._redact_article_for_blind_mode(record, bool(rev_row["blind_mode"]))

    def list_articles(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        include_resolved_duplicates: bool = False,
        dedup_status: DedupStatus | None = None,
        batch_id: str | None = None,
        record_status: Literal["active", "deleted", "all"] = "active",
        search: str = "",
        limit: int = 200,
        offset: int = 0,
    ) -> list[ArticleRecord]:
        """Query article records in a review with optional batch, dedup status, lifecycle, and text filters."""
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        clauses = ["review_id = ?"]
        params: list[Any] = [review_id]

        if record_status == "active":
            clauses.append("COALESCE(record_status, 'active') = 'active'")
        elif record_status == "deleted":
            clauses.append("record_status = 'deleted'")

        if dedup_status is not None:
            clauses.append("dedup_status = ?")
            params.append(dedup_status.value)
        elif not include_resolved_duplicates:
            clauses.append("dedup_status != 'resolved_duplicate'")

        if batch_id is not None:
            clauses.append(
                "(batch_id = ? OR EXISTS (SELECT 1 FROM article_source_records asr WHERE asr.review_id = articles.review_id AND asr.article_id = articles.id AND asr.batch_id = ? AND COALESCE(asr.source_status, 'active') = 'active'))"
            )
            params.extend([batch_id, batch_id])

        if search.strip():
            q = f"%{search.strip()}%"
            clauses.append(
                "(title LIKE ? OR abstract LIKE ? OR authors LIKE ? OR doi LIKE ? OR journal LIKE ?)"
            )
            params.extend([q, q, q, q, q])

        where_sql = " AND ".join(clauses)
        params.extend([max(1, limit), max(0, offset)])

        with self.db.connect() as conn:
            rev_row = conn.execute(
                "SELECT blind_mode FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert rev_row is not None
            is_blind = bool(rev_row["blind_mode"])
            rows = conn.execute(
                f"""
                SELECT * FROM articles
                WHERE {where_sql}
                ORDER BY created_at ASC, id ASC
                LIMIT ? OFFSET ?
                """,
                params,
            ).fetchall()
        return [
            self._redact_article_for_blind_mode(row_to_article_record(row), is_blind)
            for row in rows
        ]

    def run_deduplication(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        flag_threshold: float = 0.85,
        auto_resolve: bool = False,
        auto_resolve_threshold: float = 0.98,
    ) -> DeduplicationReport:
        """Scan review corpus for exact and fuzzy duplicates (`rapidfuzz`), optionally auto-resolving."""
        self._require_curation_or_agent_member(review_id, caller_user_id)
        if not (0.50 <= flag_threshold <= 1.0) or not (
            0.50 <= auto_resolve_threshold <= 1.0
        ):
            raise ValidationError("Thresholds must be between 0.50 and 1.00.")
        return execute_deduplication(
            self.db,
            review_id,
            flag_threshold=flag_threshold,
            auto_resolve=auto_resolve,
            auto_resolve_threshold=auto_resolve_threshold,
            actor_user_id=caller_user_id,
        )

    def auto_resolve_duplicates(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        threshold: float = 0.98,
    ) -> DeduplicationReport:
        """Rayyan-style 1-click Auto-Resolver (`DOI`/`PMID` exact match or similarity >= threshold)."""
        return self.run_deduplication(
            review_id,
            caller_user_id,
            auto_resolve=True,
            auto_resolve_threshold=threshold,
        )

    def list_duplicate_candidates(
        self, review_id: str, caller_user_id: str
    ) -> list[DuplicatePairItem]:
        """Return side-by-side comparison queue of `pending_duplicate` pairs."""
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        return fetch_duplicate_pairs(self.db, review_id)

    def resolve_duplicate_pair(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        duplicate_article_id: str,
        action: Literal["confirm_duplicate", "not_duplicate"],
        keep_article_id: str | None = None,
    ) -> ArticleRecord:
        """
        Resolve a pending duplicate pair from the side-by-side comparator:
        - `confirm_duplicate`: merges missing metadata into the kept survivor and marks the copy `resolved_duplicate`.
        - `not_duplicate`: marks the flagged article `not_duplicate` so future runs preserve it.
        """
        self.auth.require_permission(
            review_id, caller_user_id, Permission.IMPORT_AND_CURATE
        )
        with self.db.connect() as conn:
            dup_row = conn.execute(
                "SELECT * FROM articles WHERE id = ? AND review_id = ?",
                (duplicate_article_id, review_id),
            ).fetchone()
            if dup_row is None:
                raise NotFoundError(
                    f"Article '{duplicate_article_id}' not found in review '{review_id}'."
                )

            if action == "not_duplicate":
                conn.execute(
                    """
                    UPDATE articles
                    SET dedup_status = 'not_duplicate',
                        duplicate_of_id = NULL,
                        duplicate_similarity = NULL
                    WHERE id = ?
                    """,
                    (duplicate_article_id,),
                )
                self.db.record_audit(
                    conn,
                    action="dedup.marked_not_duplicate",
                    target_type="article",
                    target_id=duplicate_article_id,
                    user_id=caller_user_id,
                    review_id=review_id,
                )
                updated = conn.execute(
                    "SELECT * FROM articles WHERE id = ?", (duplicate_article_id,)
                ).fetchone()
                assert updated is not None
                return row_to_article_record(updated)

            # action == "confirm_duplicate"
            linked_survivor_id = dup_row["duplicate_of_id"]
            if not linked_survivor_id and not keep_article_id:
                raise ValidationError(
                    "Cannot confirm duplicate without a target survivor article."
                )

            if keep_article_id is None or keep_article_id == linked_survivor_id:
                survivor_id = str(keep_article_id or linked_survivor_id)
                discarded_id = duplicate_article_id
            elif keep_article_id == duplicate_article_id:
                if not linked_survivor_id:
                    raise ValidationError(
                        "keep_article_id matches duplicate_article_id, but no counterpart survivor is linked."
                    )
                survivor_id = duplicate_article_id
                discarded_id = str(linked_survivor_id)
            else:
                survivor_id = keep_article_id
                discarded_id = duplicate_article_id

            surv_row = conn.execute(
                "SELECT * FROM articles WHERE id = ? AND review_id = ?",
                (survivor_id, review_id),
            ).fetchone()
            disc_row = conn.execute(
                "SELECT * FROM articles WHERE id = ? AND review_id = ?",
                (discarded_id, review_id),
            ).fetchone()
            if surv_row is None or disc_row is None:
                raise NotFoundError("Target survivor or duplicate article not found.")

            surv_dict = row_to_article_dict(surv_row)
            disc_dict = row_to_article_dict(disc_row)
            merge_missing_metadata_into_survivor(conn, surv_dict, disc_dict)
            merge_article_provenance_into_survivor(conn, review_id, survivor_id, discarded_id)

            sim_val = dup_row["duplicate_similarity"] or 1.0
            conn.execute(
                """
                UPDATE articles
                SET dedup_status = 'unique',
                    duplicate_of_id = NULL,
                    duplicate_similarity = NULL
                WHERE id = ? AND dedup_status = 'pending_duplicate'
                """,
                (survivor_id,),
            )
            conn.execute(
                """
                UPDATE articles
                SET dedup_status = 'resolved_duplicate',
                    duplicate_of_id = ?,
                    duplicate_similarity = ?
                WHERE id = ?
                """,
                (survivor_id, sim_val, discarded_id),
            )
            # Re-point any transitive duplicates that referenced the discarded record
            conn.execute(
                "UPDATE articles SET duplicate_of_id = ? WHERE review_id = ? AND duplicate_of_id = ?",
                (survivor_id, review_id, discarded_id),
            )

            self.db.record_audit(
                conn,
                action="dedup.confirmed_duplicate",
                target_type="article",
                target_id=discarded_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={"survivor_id": survivor_id, "discarded_id": discarded_id},
            )
            _record_duplicate_history(
                conn,
                review_id=review_id,
                survivor_id=survivor_id,
                discarded_id=discarded_id,
                involved_ids=[survivor_id, discarded_id],
                similarity=float(sim_val),
                match_reason="manual",
                user_id=caller_user_id,
                action="merge",
                snapshot=disc_dict,
            )
            final_surv = conn.execute(
                "SELECT * FROM articles WHERE id = ?", (survivor_id,)
            ).fetchone()
            assert final_surv is not None
            return row_to_article_record(final_surv)

    def keep_both_articles(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        duplicate_article_id: str,
    ) -> ArticleRecord:
        """
        Keep Both Articles: mark pair as not_duplicate and persist decision for future dedup runs.
        """
        self.auth.require_permission(
            review_id, caller_user_id, Permission.IMPORT_AND_CURATE
        )
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM articles WHERE id = ? AND review_id = ?",
                (duplicate_article_id, review_id),
            ).fetchone()
            if row is None:
                raise NotFoundError(
                    f"Article '{duplicate_article_id}' not found in review '{review_id}'."
                )
            survivor_id = row["duplicate_of_id"]
            conn.execute(
                """
                UPDATE articles
                SET dedup_status = 'not_duplicate', duplicate_of_id = NULL, duplicate_similarity = NULL
                WHERE id = ?
                """,
                (duplicate_article_id,),
            )
            if survivor_id:
                conn.execute(
                    """
                    UPDATE articles
                    SET dedup_status = 'unique'
                    WHERE id = ? AND dedup_status = 'pending_duplicate'
                    """,
                    (survivor_id,),
                )
            self.db.record_audit(
                conn,
                action="dedup.keep_both",
                target_type="article",
                target_id=duplicate_article_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={"survivor_id": survivor_id},
            )
            updated = conn.execute(
                "SELECT * FROM articles WHERE id = ?", (duplicate_article_id,)
            ).fetchone()
            assert updated is not None
            return row_to_article_record(updated)

    def restore_duplicate(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        discarded_article_id: str,
        restore_as: Literal["independent", "not_duplicate"] = "independent",
    ) -> ArticleRecord:
        """
        Restore a resolved-duplicate article auditedly without deleting prior audit trail.
        - independent: reopen as independent (unique), clear duplicate_of_id
        - not_duplicate: mark not_duplicate, clear duplicate_of_id
        Requires IMPORT_AND_CURATE.
        """
        self.auth.require_permission(
            review_id, caller_user_id, Permission.IMPORT_AND_CURATE
        )
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM articles WHERE id = ? AND review_id = ?",
                (discarded_article_id, review_id),
            ).fetchone()
            if row is None:
                raise NotFoundError(
                    f"Article '{discarded_article_id}' not found in review '{review_id}'."
                )
            previous_status = str(row["dedup_status"])
            survivor_id_prev = row["duplicate_of_id"]
            new_status = "unique" if restore_as == "independent" else "not_duplicate"
            conn.execute(
                """
                UPDATE articles
                SET dedup_status = ?, duplicate_of_id = NULL, duplicate_similarity = NULL
                WHERE id = ?
                """,
                (new_status, discarded_article_id),
            )
            # Restore discarded record's own provenance link and remove synthetic merged link from previous survivor
            if row["batch_id"]:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO article_source_records (
                        id, review_id, article_id, batch_id, original_article_id,
                        source_status, raw_payload, created_at
                    ) VALUES (?, ?, ?, ?, ?, 'active', ?, ?)
                    """,
                    (
                        new_id(),
                        review_id,
                        discarded_article_id,
                        row["batch_id"],
                        discarded_article_id,
                        row["raw_payload"] or "{}",
                        row["created_at"],
                    ),
                )
            if survivor_id_prev:
                conn.execute(
                    """
                    DELETE FROM article_source_records
                    WHERE review_id = ? AND article_id = ? AND original_article_id = ? AND article_id != original_article_id
                    """,
                    (review_id, survivor_id_prev, discarded_article_id),
                )
            self.db.record_audit(
                conn,
                action="dedup.restored",
                target_type="article",
                target_id=discarded_article_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "previous_status": previous_status,
                    "restored_as": new_status,
                },
            )
            _record_duplicate_history(
                conn,
                review_id=review_id,
                survivor_id=str(row["duplicate_of_id"] or ""),
                discarded_id=discarded_article_id,
                involved_ids=[discarded_article_id],
                similarity=row["duplicate_similarity"],
                match_reason="restore",
                user_id=caller_user_id,
                action="restore",
                snapshot=row_to_article_dict(row),
            )
            updated = conn.execute(
                "SELECT * FROM articles WHERE id = ?", (discarded_article_id,)
            ).fetchone()
            assert updated is not None
            return row_to_article_record(updated)

    def list_duplicate_resolution_history(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        limit: int = 100,
    ) -> list[dict]:
        """Return append-only duplicate resolution history."""
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM duplicate_resolution_history
                WHERE review_id = ?
                ORDER BY timestamp DESC, rowid DESC
                LIMIT ?
                """,
                (review_id, max(1, limit)),
            ).fetchall()
        return [dict(r) for r in rows]

    def export_review_articles(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        export_format: Literal["ris", "bib", "enw", "csv"],
        include_resolved_duplicates: bool = False,
        record_status: Literal["active", "deleted", "all"] = "active",
    ) -> str:
        """Export non-duplicate (or all/trashed) articles in `.ris`, `.bib`, `.enw`, or `.csv` format."""
        articles = self.list_articles(
            review_id,
            caller_user_id,
            include_resolved_duplicates=include_resolved_duplicates,
            record_status=record_status,
            limit=100_000,
        )
        if export_format == "ris":
            return export_ris(articles)
        if export_format == "bib":
            return export_bibtex(articles)
        if export_format == "enw":
            return export_enw(articles)
        if export_format == "csv":
            return export_csv(articles)
        raise ValidationError(f"Unsupported export format '{export_format}'.")

    def soft_delete_articles(
        self,
        review_id: str,
        caller_user_id: str,
        req: ArticleLifecycleRequest | dict[str, Any],
    ) -> ArticleLifecycleResult:
        """Move selected references to Trash (`record_status='deleted'`) without modifying `dedup_status`."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.IMPORT_AND_CURATE
        )
        parsed = (
            req
            if isinstance(req, ArticleLifecycleRequest)
            else ArticleLifecycleRequest.model_validate(req)
        )
        unique_ids = deduplicate_clean_strings(parsed.article_ids)
        if not unique_ids:
            raise ValidationError("At least one article_id must be provided.")
        now = utc_now_iso()
        placeholders = ",".join("?" for _ in unique_ids)
        with self.db.connect() as conn:
            existing = conn.execute(
                f"""
                SELECT id FROM articles
                WHERE review_id = ? AND id IN ({placeholders})
                  AND COALESCE(record_status, 'active') = 'active'
                """,
                [review_id, *unique_ids],
            ).fetchall()
            target_ids = [str(r["id"]) for r in existing]
            if target_ids:
                t_placeholders = ",".join("?" for _ in target_ids)
                conn.execute(
                    f"""
                    UPDATE articles
                    SET record_status = 'deleted', deleted_at = ?, deleted_by = ?
                    WHERE review_id = ? AND id IN ({t_placeholders})
                    """,
                    [now, caller_user_id, review_id, *target_ids],
                )
                self.db.record_audit(
                    conn,
                    action="articles.soft_deleted",
                    target_type="review",
                    target_id=review_id,
                    user_id=caller_user_id,
                    review_id=review_id,
                    details={
                        "count": len(target_ids),
                        "article_ids": target_ids,
                        "reason": parsed.reason.strip(),
                    },
                )
                conn.execute(
                    "UPDATE reviews SET updated_at = ? WHERE id = ?", (now, review_id)
                )
        return ArticleLifecycleResult(
            review_id=review_id,
            action="soft_delete",
            affected_count=len(target_ids),
            article_ids=target_ids,
        )

    def restore_articles(
        self,
        review_id: str,
        caller_user_id: str,
        req: ArticleLifecycleRequest | dict[str, Any],
    ) -> ArticleLifecycleResult:
        """Restore trashed references (`record_status='deleted'`) back to active state."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.IMPORT_AND_CURATE
        )
        parsed = (
            req
            if isinstance(req, ArticleLifecycleRequest)
            else ArticleLifecycleRequest.model_validate(req)
        )
        unique_ids = deduplicate_clean_strings(parsed.article_ids)
        if not unique_ids:
            raise ValidationError("At least one article_id must be provided.")
        now = utc_now_iso()
        placeholders = ",".join("?" for _ in unique_ids)
        with self.db.connect() as conn:
            existing = conn.execute(
                f"""
                SELECT id FROM articles
                WHERE review_id = ? AND id IN ({placeholders})
                  AND record_status = 'deleted'
                """,
                [review_id, *unique_ids],
            ).fetchall()
            target_ids = [str(r["id"]) for r in existing]
            if target_ids:
                t_placeholders = ",".join("?" for _ in target_ids)
                conn.execute(
                    f"""
                    UPDATE articles
                    SET record_status = 'active', deleted_at = NULL, deleted_by = NULL
                    WHERE review_id = ? AND id IN ({t_placeholders})
                    """,
                    [review_id, *target_ids],
                )
                self.db.record_audit(
                    conn,
                    action="articles.restored",
                    target_type="review",
                    target_id=review_id,
                    user_id=caller_user_id,
                    review_id=review_id,
                    details={
                        "count": len(target_ids),
                        "article_ids": target_ids,
                    },
                )
                conn.execute(
                    "UPDATE reviews SET updated_at = ? WHERE id = ?", (now, review_id)
                )
        return ArticleLifecycleResult(
            review_id=review_id,
            action="restore",
            affected_count=len(target_ids),
            article_ids=target_ids,
        )

    def purge_deleted_articles(
        self,
        review_id: str,
        caller_user_id: str,
        req: ArticleLifecycleRequest | dict[str, Any],
    ) -> ArticleLifecycleResult:
        """Permanently purge already-trashed (`record_status='deleted'`) articles (Owner-only + confirm=True)."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.MANAGE_TEAM_AND_REVIEW
        )
        parsed = (
            req
            if isinstance(req, ArticleLifecycleRequest)
            else ArticleLifecycleRequest.model_validate(req)
        )
        if not parsed.confirm:
            raise ValidationError(
                "Permanent article purge requires explicit confirmation (`confirm=true`)."
            )
        unique_ids = deduplicate_clean_strings(parsed.article_ids)
        if not unique_ids:
            raise ValidationError("At least one article_id must be provided.")
        now = utc_now_iso()
        placeholders = ",".join("?" for _ in unique_ids)
        pdf_paths_to_unlink: list[Path] = []
        with self.db.connect() as conn:
            target_rows = conn.execute(
                f"""
                SELECT id, title FROM articles
                WHERE review_id = ? AND id IN ({placeholders})
                  AND record_status = 'deleted'
                """,
                [review_id, *unique_ids],
            ).fetchall()
            target_ids = [str(r["id"]) for r in target_rows]
            if target_ids:
                t_placeholders = ",".join("?" for _ in target_ids)
                pdf_rows = conn.execute(
                    f"SELECT file_path, library_file_id FROM article_pdfs WHERE article_id IN ({t_placeholders})",
                    target_ids,
                ).fetchall()
                att_rows = conn.execute(
                    f"SELECT file_path, library_file_id FROM article_attachments WHERE article_id IN ({t_placeholders})",
                    target_ids,
                ).fetchall()
                seen_paths: set[str] = set()
                for pr in [*pdf_rows, *att_rows]:
                    if pr["file_path"] and not pr["library_file_id"]:
                        p_str = str(pr["file_path"])
                        if p_str not in seen_paths:
                            seen_paths.add(p_str)
                            pdf_paths_to_unlink.append(Path(p_str))
                conn.execute(
                    f"DELETE FROM articles WHERE review_id = ? AND id IN ({t_placeholders})",
                    [review_id, *target_ids],
                )
                self.db.record_audit(
                    conn,
                    action="articles.purged",
                    target_type="review",
                    target_id=review_id,
                    user_id=caller_user_id,
                    review_id=review_id,
                    details={
                        "count": len(target_ids),
                        "article_ids": target_ids,
                    },
                )
                conn.execute(
                    "UPDATE reviews SET updated_at = ? WHERE id = ?", (now, review_id)
                )

        review_pdf_root = (self.settings.pdfs_dir / review_id).resolve()
        for p in pdf_paths_to_unlink:
            try:
                resolved = p.resolve()
                if resolved.is_relative_to(review_pdf_root):
                    resolved.unlink(missing_ok=True)
            except OSError:
                pass

        return ArticleLifecycleResult(
            review_id=review_id,
            action="purge",
            affected_count=len(target_ids),
            article_ids=target_ids,
        )

    def copy_articles_between_reviews(
        self,
        source_review_id: str,
        caller_user_id: str,
        req: CopyArticlesRequest | dict[str, Any],
    ) -> CopyArticlesResult:
        """Copy selected references from `source_review_id` to `target_review_id` with field & Blind safeguards."""
        parsed = (
            req
            if isinstance(req, CopyArticlesRequest)
            else CopyArticlesRequest.model_validate(req)
        )
        target_review_id = parsed.target_review_id
        if target_review_id == source_review_id:
            raise ValidationError("Target review must be different from source review.")

        self.auth.require_permission(
            source_review_id, caller_user_id, Permission.VIEW_REVIEW
        )
        self.auth.require_permission(
            target_review_id, caller_user_id, Permission.IMPORT_AND_CURATE
        )

        requested_ids = deduplicate_clean_strings(parsed.article_ids)
        if not requested_ids:
            raise ValidationError("At least one article_id must be provided to copy.")

        copyable_fields = {
            "abstract",
            "authors",
            "year",
            "journal",
            "volume",
            "issue",
            "pages",
            "doi",
            "pmid",
            "arxiv_id",
            "url",
            "language",
            "publication_type",
            "keywords",
        }
        selected_fields = (
            copyable_fields
            if parsed.fields is None
            else (set(parsed.fields) & copyable_fields)
        )

        now = utc_now_iso()
        target_batch_id = new_id()
        copied_article_ids: list[str] = []
        skipped_article_ids: list[str] = []
        pdf_copy_pairs: list[tuple[Path, Path]] = []

        with self.db.connect() as conn:
            src_rev = conn.execute(
                "SELECT id, title, blind_mode FROM reviews WHERE id = ?",
                (source_review_id,),
            ).fetchone()
            tgt_rev = conn.execute(
                "SELECT id, title, blind_mode FROM reviews WHERE id = ?",
                (target_review_id,),
            ).fetchone()
            if src_rev is None:
                raise NotFoundError(f"Source review '{source_review_id}' not found.")
            if tgt_rev is None:
                raise NotFoundError(f"Target review '{target_review_id}' not found.")

            src_blind = bool(src_rev["blind_mode"])
            if parsed.copy_decisions and src_blind:
                raise PermissionDeniedError(
                    "Cannot copy peer screening decisions while Blind Mode is ON in source review.",
                    code="blind_mode_active",
                )

            placeholders = ",".join("?" for _ in requested_ids)
            src_rows = conn.execute(
                f"""
                SELECT * FROM articles
                WHERE review_id = ? AND id IN ({placeholders})
                  AND COALESCE(record_status, 'active') = 'active'
                ORDER BY created_at ASC, id ASC
                """,
                [source_review_id, *requested_ids],
            ).fetchall()
            if not src_rows:
                raise NotFoundError("No matching active articles found in source review.")

            # Preload existing active identifiers in target for duplicate prevention
            tgt_existing = conn.execute(
                """
                SELECT doi, pmid, arxiv_id, normalized_title
                FROM articles
                WHERE review_id = ?
                  AND dedup_status != 'resolved_duplicate'
                  AND COALESCE(record_status, 'active') = 'active'
                """,
                (target_review_id,),
            ).fetchall()
            seen_doi = {str(r["doi"]).lower() for r in tgt_existing if r["doi"]}
            seen_pmid = {str(r["pmid"]) for r in tgt_existing if r["pmid"]}
            seen_arxiv = {str(r["arxiv_id"]).lower() for r in tgt_existing if r["arxiv_id"]}
            seen_titles = {str(r["normalized_title"]) for r in tgt_existing if r["normalized_title"]}

            # Ensure batch exists before inserting copied articles
            batch_source_name = f"Copied from: {src_rev['title']}"
            conn.execute(
                """
                INSERT INTO search_batches (
                    id, review_id, source_name, source_type, search_query, filename,
                    file_format, records_imported, status, created_by, created_at
                ) VALUES (?, ?, ?, 'other', ?, '', 'mcp', 0, 'active', ?, ?)
                """,
                (
                    target_batch_id,
                    target_review_id,
                    batch_source_name,
                    f"source_review:{source_review_id}",
                    caller_user_id,
                    now,
                ),
            )

            target_pdf_dir = (self.settings.pdfs_dir / target_review_id).resolve()

            for sr in src_rows:
                src_id = str(sr["id"])
                doi_val = normalize_doi(sr["doi"]) if "doi" in selected_fields else None
                pmid_val = normalize_pmid(sr["pmid"]) if "pmid" in selected_fields else None
                arxiv_val = normalize_arxiv_id(sr["arxiv_id"]) if "arxiv_id" in selected_fields else None
                norm_title = str(sr["normalized_title"] or normalize_title(sr["title"]))

                if parsed.skip_duplicates:
                    is_dup = (
                        (doi_val and doi_val in seen_doi)
                        or (pmid_val and pmid_val in seen_pmid)
                        or (arxiv_val and arxiv_val in seen_arxiv)
                        or (norm_title and norm_title in seen_titles)
                    )
                    if is_dup:
                        skipped_article_ids.append(src_id)
                        continue

                if doi_val:
                    seen_doi.add(doi_val)
                if pmid_val:
                    seen_pmid.add(pmid_val)
                if arxiv_val:
                    seen_arxiv.add(arxiv_val)
                if norm_title:
                    seen_titles.add(norm_title)

                new_art_id = new_id()
                labels_to_copy: list[str] = []
                if parsed.copy_labels:
                    labels_set: set[str] = set(json_loads(sr["labels"], default=[]))
                    if not src_blind:
                        for row_l in conn.execute(
                            "SELECT labels FROM screening_decisions WHERE article_id = ? AND review_id = ?",
                            (src_id, source_review_id),
                        ).fetchall():
                            labels_set.update(str(x) for x in json_loads(row_l["labels"], default=[]))
                        for row_l in conn.execute(
                            "SELECT labels FROM article_user_annotations WHERE article_id = ? AND review_id = ?",
                            (src_id, source_review_id),
                        ).fetchall():
                            labels_set.update(str(x) for x in json_loads(row_l["labels"], default=[]))
                    else:
                        for row_l in conn.execute(
                            "SELECT labels FROM screening_decisions WHERE article_id = ? AND review_id = ? AND user_id = ?",
                            (src_id, source_review_id, caller_user_id),
                        ).fetchall():
                            labels_set.update(str(x) for x in json_loads(row_l["labels"], default=[]))
                        for row_l in conn.execute(
                            "SELECT labels FROM article_user_annotations WHERE article_id = ? AND review_id = ? AND user_id = ?",
                            (src_id, source_review_id, caller_user_id),
                        ).fetchall():
                            labels_set.update(str(x) for x in json_loads(row_l["labels"], default=[]))
                    labels_to_copy = sorted(labels_set)

                pdf_row = (
                    conn.execute(
                        "SELECT * FROM article_pdfs WHERE article_id = ?", (src_id,)
                    ).fetchone()
                    if parsed.copy_pdfs
                    else None
                )
                has_copyable_pdf = (
                    pdf_row is not None and pdf_row["file_path"] and Path(str(pdf_row["file_path"])).exists()
                )
                tgt_pdf_status = "uploaded" if has_copyable_pdf else "none"

                conn.execute(
                    """
                    INSERT INTO articles (
                        id, review_id, batch_id, title, normalized_title, abstract,
                        authors, year, journal, volume, issue, pages,
                        doi, pmid, arxiv_id, url, language, publication_type,
                        keywords, raw_payload, labels, pdf_status,
                        copied_from_review_id, copied_from_article_id,
                        record_status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
                    """,
                    (
                        new_art_id,
                        target_review_id,
                        target_batch_id,
                        sr["title"],
                        norm_title,
                        sr["abstract"] if "abstract" in selected_fields else "",
                        sr["authors"] if "authors" in selected_fields else "[]",
                        sr["year"] if "year" in selected_fields else None,
                        sr["journal"] if "journal" in selected_fields else "",
                        sr["volume"] if "volume" in selected_fields else "",
                        sr["issue"] if "issue" in selected_fields else "",
                        sr["pages"] if "pages" in selected_fields else "",
                        doi_val,
                        pmid_val,
                        arxiv_val,
                        sr["url"] if "url" in selected_fields else "",
                        sr["language"] if "language" in selected_fields else "",
                        sr["publication_type"] if "publication_type" in selected_fields else "",
                        sr["keywords"] if "keywords" in selected_fields else "[]",
                        sr["raw_payload"] or "{}",
                        json_dumps(labels_to_copy),
                        tgt_pdf_status,
                        source_review_id,
                        src_id,
                        now,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO article_source_records (
                        id, review_id, article_id, batch_id, original_article_id,
                        source_status, raw_payload, created_at
                    ) VALUES (?, ?, ?, ?, ?, 'active', ?, ?)
                    """,
                    (
                        new_id(),
                        target_review_id,
                        new_art_id,
                        target_batch_id,
                        src_id,
                        sr["raw_payload"] or "{}",
                        now,
                    ),
                )

                if has_copyable_pdf and pdf_row is not None:
                    dest_pdf_path = target_pdf_dir / f"{new_art_id}.pdf"
                    pdf_copy_pairs.append((Path(str(pdf_row["file_path"])), dest_pdf_path))
                    conn.execute(
                        """
                        INSERT INTO article_pdfs (
                            id, article_id, file_path, original_filename,
                            source, page_count, extracted_pages_json, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            new_id(),
                            new_art_id,
                            str(dest_pdf_path),
                            pdf_row["original_filename"],
                            pdf_row["source"],
                            int(pdf_row["page_count"] or 0),
                            pdf_row["extracted_pages_json"] or "[]",
                            now,
                        ),
                    )

                if parsed.copy_decisions:
                    dec_rows = conn.execute(
                        """
                        SELECT d.*
                        FROM screening_decisions d
                        JOIN review_members rm ON rm.review_id = ? AND rm.user_id = d.user_id
                        WHERE d.article_id = ? AND d.review_id = ?
                        """,
                        (target_review_id, src_id, source_review_id),
                    ).fetchall()
                    for dr in dec_rows:
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO screening_decisions (
                                id, article_id, review_id, user_id, stage, decision,
                                exclusion_reason, criteria_checks, labels, notes,
                                evidence_quote, evidence_page, version, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                            """,
                            (
                                new_id(),
                                new_art_id,
                                target_review_id,
                                dr["user_id"],
                                dr["stage"],
                                dr["decision"],
                                dr["exclusion_reason"],
                                dr["criteria_checks"],
                                dr["labels"],
                                dr["notes"],
                                dr["evidence_quote"],
                                dr["evidence_page"],
                                now,
                            ),
                        )

                copied_article_ids.append(new_art_id)

            if parsed.copy_decisions and copied_article_ids:
                self._recalculate_consensus_in_tx(conn, target_review_id)

            conn.execute(
                "UPDATE search_batches SET records_imported = ? WHERE id = ?",
                (len(copied_article_ids), target_batch_id),
            )
            if copied_article_ids:
                conn.execute(
                    "UPDATE reviews SET updated_at = ? WHERE id = ?",
                    (now, target_review_id),
                )
            self.db.record_audit(
                conn,
                action="articles.copied_out",
                target_type="review",
                target_id=source_review_id,
                user_id=caller_user_id,
                review_id=source_review_id,
                details={
                    "target_review_id": target_review_id,
                    "copied_count": len(copied_article_ids),
                    "skipped_duplicate_count": len(skipped_article_ids),
                },
            )
            self.db.record_audit(
                conn,
                action="articles.copied_in",
                target_type="review",
                target_id=target_review_id,
                user_id=caller_user_id,
                review_id=target_review_id,
                details={
                    "source_review_id": source_review_id,
                    "batch_id": target_batch_id,
                    "copied_count": len(copied_article_ids),
                    "pdfs_copied_count": len(pdf_copy_pairs),
                    "copied_decisions": parsed.copy_decisions,
                },
            )

        if pdf_copy_pairs:
            target_pdf_dir.mkdir(parents=True, exist_ok=True)
            for src_p, dst_p in pdf_copy_pairs:
                shutil.copy2(src_p, dst_p)

        return CopyArticlesResult(
            source_review_id=source_review_id,
            target_review_id=target_review_id,
            target_batch_id=target_batch_id,
            copied_count=len(copied_article_ids),
            skipped_duplicate_count=len(skipped_article_ids),
            pdfs_copied_count=len(pdf_copy_pairs),
            copied_article_ids=copied_article_ids,
            skipped_article_ids=skipped_article_ids,
        )

    # -------------------------------------------------------------------------
    # Screening Engine (`Blind Mode`), `Compute Ratings`, Conflicts & Analytics (Subtask 4)
    # -------------------------------------------------------------------------

    @staticmethod
    def _redact_article_for_blind_mode(
        article: ArticleRecord, blind_mode: bool
    ) -> ArticleRecord:
        """Strip any consensus/outcome fields that could leak peer decisions while `blind_mode == True`."""
        if not blind_mode:
            return article
        if article.stage == ArticleStage.FULLTEXT:
            return article.model_copy(
                update={
                    "consensus_fulltext": ConsensusValue.UNDECIDED,
                    "consensus_exclusion_reason": None,
                }
            )
        return article.model_copy(
            update={
                "stage": ArticleStage.SCREENING,
                "consensus_tiab": ConsensusValue.UNDECIDED,
                "consensus_fulltext": ConsensusValue.UNDECIDED,
                "consensus_exclusion_reason": None,
            }
        )

    @staticmethod
    def _recalculate_consensus_in_tx(
        conn: sqlite3.Connection, review_id: str
    ) -> None:
        """
        Recalcular consenso/maioria para artigos com `consensus_* = 'undecided'`.

        Regras por método configurado na review:
        - consensus: somente conclui quando TODOS os revisores elegíveis
          (owner/collaborator/reviewer, excluindo Viewer; agent apenas se membro)
          registraram decisão final (include/exclude) e todos concordam.
          Maybe não conta como voto final e nunca conclui o artigo.
        - majority: conclui quando há maioria clara entre votos finais
          include/exclude e pelo menos `required_reviewers` votos finais
          foram registrados. Empate mantém conflito. Maybe é ignorado.

        O quórum `required_reviewers` é um mínimo fixo — nunca cai conforme
        a primeira pessoa começa a votar.
        """
        rev_row = conn.execute(
            """
            SELECT required_reviewers, conflict_resolution_method
            FROM reviews WHERE id = ?
            """,
            (review_id,),
        ).fetchone()
        if rev_row is None:
            return
        configured_quorum = int(rev_row["required_reviewers"])
        method = str(rev_row["conflict_resolution_method"])

        # Revisores elegíveis a votar (owner, collaborator, reviewer; excluindo viewer)
        eligible_rows = conn.execute(
            """
            SELECT rm.user_id FROM review_members rm
            JOIN users u ON u.id = rm.user_id
            WHERE rm.review_id = ?
              AND rm.role IN ('owner', 'collaborator', 'reviewer')
              AND u.is_system_agent = 0
            """,
            (review_id,),
        ).fetchall()
        eligible_user_ids = {str(r["user_id"]) for r in eligible_rows}
        total_eligible = len(eligible_user_ids)
        if total_eligible == 0:
            return

        for stage_val in ("tiab", "fulltext"):
            consensus_col = (
                "consensus_tiab" if stage_val == "tiab" else "consensus_fulltext"
            )
            art_rows = conn.execute(
                f"""
                SELECT id FROM articles
                WHERE review_id = ?
                  AND dedup_status != 'resolved_duplicate'
                  AND {consensus_col} = 'undecided'
                """,
                (review_id,),
            ).fetchall()

            for ar in art_rows:
                aid = str(ar["id"])
                votes = conn.execute(
                    """
                    SELECT user_id, decision, exclusion_reason
                    FROM screening_decisions
                    WHERE article_id = ? AND stage = ?
                    ORDER BY updated_at ASC
                    """,
                    (aid, stage_val),
                ).fetchall()

                # Separa votos finais (include/exclude) de Maybe (indeciso)
                final_votes = [
                    v for v in votes if str(v["decision"]) in ("include", "exclude")
                ]
                maybe_votes = [
                    v for v in votes if str(v["decision"]) == "maybe"
                ]

                # Distinct decisions finais (ignorando maybe)
                distinct_final = {str(v["decision"]) for v in final_votes}
                distinct_users = {str(v["user_id"]) for v in final_votes}

                if method == "consensus":
                    # Consensus: todos elegíveis devem ter votado final e concordar
                    if len(distinct_users) < total_eligible:
                        continue
                    if len(distinct_final) != 1:
                        continue
                    agreed = next(iter(distinct_final))
                    _apply_consensus_decision(
                        conn, aid, stage_val, agreed, votes, consensus_col
                    )
                else:
                    # majority: maioria clara entre votos finais, mínimo de required_reviewers
                    if len(final_votes) < configured_quorum:
                        continue
                    if len(distinct_final) != 1:
                        continue
                    winner = next(iter(distinct_final))
                    winner_count = sum(
                        1 for v in final_votes if str(v["decision"]) == winner
                    )
                    loser_count = len(final_votes) - winner_count
                    if winner_count <= loser_count:
                        continue  # empate ou sem maioria clara
                    _apply_consensus_decision(
                        conn, aid, stage_val, winner, votes, consensus_col
                    )

    def submit_screening_decisions(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        stage: ScreeningStage = ScreeningStage.TIAB,
        decisions: list[ScreeningDecisionInput | dict[str, Any]],
        source: Literal["web", "mcp", "ai"] = "web",
        correlation_id: str = "",
    ) -> list[ScreeningDecisionRecord]:
        """
        Record or update one or more screening decisions (`tiab` or `fulltext`) for `caller_user_id`.
        Enforces strict Blind Mode isolation: peer fields and consensus are untouched while `blind_mode == True`.
        """
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        if not decisions:
            raise ValidationError("At least one decision must be provided.")

        parsed_inputs: list[ScreeningDecisionInput] = []
        for raw in decisions:
            item = (
                raw
                if isinstance(raw, ScreeningDecisionInput)
                else ScreeningDecisionInput.model_validate(raw)
            )
            if (
                stage == ScreeningStage.FULLTEXT
                and item.decision == DecisionValue.EXCLUDE
                and not item.exclusion_reason
            ):
                raise ValidationError(
                    f"Full-text exclusion for article '{item.article_id}' requires an exclusion_reason (PRISMA 2020)."
                )
            if (
                stage == ScreeningStage.FULLTEXT
                and item.decision == DecisionValue.MAYBE
            ):
                raise ValidationError(
                    "Full-text eligibility decisions must be 'include' or 'exclude' (not 'maybe')."
                )
            # Click-to-Evidence: auto-resolve PDF page when a quote is given without a page
            if item.evidence_quote and item.evidence_page is None:
                loc = locate_quote_for_article(self.db, item.article_id, item.evidence_quote)
                if loc.found and loc.page is not None:
                    item = item.model_copy(update={"evidence_page": loc.page})
            parsed_inputs.append(item)

        saved_ids: list[str] = []
        now = utc_now_iso()

        # Validate stage eligibility: Full Text requires active membership
        stage_article_ids = {item.article_id for item in parsed_inputs}
        if stage == ScreeningStage.FULLTEXT:
            for aid in stage_article_ids:
                if not self.is_article_eligible_for_stage_vote(review_id, aid, stage):
                    raise ValidationError(
                        f"Article '{aid}' is not enrolled in Full Text stage. "
                        f"Enrol it via stage membership before voting."
                    )

        with self.db.connect() as conn:
            rev_row = conn.execute(
                "SELECT blind_mode, labels_catalog, conflict_resolution_method, required_reviewers FROM reviews WHERE id = ?",
                (review_id,),
            ).fetchone()
            assert rev_row is not None
            is_blind = bool(rev_row["blind_mode"])
            catalog_labels: list[str] = json_loads(rev_row["labels_catalog"], default=[])
            new_catalog_labels = list(catalog_labels)

            for item in parsed_inputs:
                art_row = conn.execute(
                    "SELECT id, dedup_status, COALESCE(record_status, 'active') AS record_status FROM articles WHERE id = ? AND review_id = ?",
                    (item.article_id, review_id),
                ).fetchone()
                if art_row is None:
                    raise NotFoundError(
                        f"Article '{item.article_id}' not found in review '{review_id}'."
                    )
                if art_row["record_status"] == "deleted":
                    raise ValidationError(
                        f"Article '{item.article_id}' is in Trash and cannot be screened until restored."
                    )
                if art_row["dedup_status"] == DedupStatus.RESOLVED_DUPLICATE.value:
                    raise ValidationError(
                        f"Cannot vote on resolved duplicate article '{item.article_id}'."
                    )

                existing = conn.execute(
                    """
                    SELECT id, decision, exclusion_reason, criteria_checks, labels, notes,
                           evidence_quote, evidence_page, COALESCE(version, 1) AS version
                    FROM screening_decisions
                    WHERE article_id = ? AND user_id = ? AND stage = ?
                    """,
                    (item.article_id, caller_user_id, stage.value),
                ).fetchone()
                existing_ann = conn.execute(
                    """
                    SELECT id, notes, labels, criteria_checks, evidence_quote,
                           evidence_page, COALESCE(version, 1) AS version
                    FROM article_user_annotations
                    WHERE article_id = ? AND user_id = ? AND stage = ?
                    """,
                    (item.article_id, caller_user_id, stage.value),
                ).fetchone()

                dec_id = str(existing["id"]) if existing else new_id()
                saved_ids.append(dec_id)

                prev_decision = str(existing["decision"]) if existing else None
                prev_reason = existing["exclusion_reason"] if existing else None
                prev_labels = json_loads(
                    existing_ann["labels"] if existing_ann else (existing["labels"] if existing else "[]"),
                    default=[],
                )
                prev_notes = (
                    str(existing_ann["notes"])
                    if existing_ann
                    else (str(existing["notes"]) if existing else "")
                )
                prev_quote = (
                    str(existing_ann["evidence_quote"])
                    if existing_ann
                    else (str(existing["evidence_quote"]) if existing else "")
                )
                prev_page = (
                    existing_ann["evidence_page"]
                    if existing_ann
                    else (existing["evidence_page"] if existing else None)
                )
                prev_checks = json_loads(
                    existing_ann["criteria_checks"]
                    if existing_ann
                    else (existing["criteria_checks"] if existing else "{}"),
                    default={},
                )

                # Preserve existing annotations/evidence when changing decision without explicitly overriding
                eff_checks = (
                    item.criteria_checks
                    if ("criteria_checks" in item.model_fields_set and item.criteria_checks) or not prev_checks
                    else prev_checks
                )
                eff_labels = (
                    item.labels
                    if "labels" in item.model_fields_set
                    else prev_labels
                )
                eff_notes = (
                    item.notes
                    if ("notes" in item.model_fields_set and item.notes != "") or not prev_notes
                    else prev_notes
                )
                eff_quote = (
                    item.evidence_quote
                    if ("evidence_quote" in item.model_fields_set and item.evidence_quote != "") or not prev_quote
                    else prev_quote
                )
                eff_page = (
                    item.evidence_page
                    if "evidence_page" in item.model_fields_set and item.evidence_page is not None
                    else prev_page
                )
                eff_reason = (
                    item.exclusion_reason
                    if item.decision == DecisionValue.EXCLUDE
                    else None
                )

                prev_ver = max(
                    int(existing["version"]) if existing else 0,
                    int(existing_ann["version"]) if existing_ann else 0,
                )
                next_ver = prev_ver + 1

                conn.execute(
                    """
                    INSERT INTO screening_decisions (
                        id, article_id, review_id, user_id, stage, decision,
                        exclusion_reason, criteria_checks, labels, notes,
                        evidence_quote, evidence_page, version, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(article_id, user_id, stage) DO UPDATE SET
                        decision = excluded.decision,
                        exclusion_reason = excluded.exclusion_reason,
                        criteria_checks = excluded.criteria_checks,
                        labels = excluded.labels,
                        notes = excluded.notes,
                        evidence_quote = excluded.evidence_quote,
                        evidence_page = excluded.evidence_page,
                        version = excluded.version,
                        updated_at = excluded.updated_at
                    """,
                    (
                        dec_id,
                        item.article_id,
                        review_id,
                        caller_user_id,
                        stage.value,
                        item.decision.value,
                        eff_reason,
                        json_dumps(eff_checks),
                        json_dumps(eff_labels),
                        eff_notes,
                        eff_quote,
                        eff_page,
                        next_ver,
                        now,
                    ),
                )

                has_ann_payload = bool(
                    eff_notes
                    or eff_labels
                    or eff_quote
                    or eff_page is not None
                    or eff_checks
                )
                if existing_ann is not None or has_ann_payload:
                    ann_id = str(existing_ann["id"]) if existing_ann else new_id()
                    conn.execute(
                        """
                        INSERT INTO article_user_annotations (
                            id, review_id, article_id, user_id, stage,
                            notes, labels, criteria_checks, evidence_quote,
                            evidence_page, version, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(article_id, user_id, stage) DO UPDATE SET
                            notes = excluded.notes,
                            labels = excluded.labels,
                            criteria_checks = excluded.criteria_checks,
                            evidence_quote = excluded.evidence_quote,
                            evidence_page = excluded.evidence_page,
                            version = excluded.version,
                            updated_at = excluded.updated_at
                        """,
                        (
                            ann_id,
                            review_id,
                            item.article_id,
                            caller_user_id,
                            stage.value,
                            eff_notes,
                            json_dumps(eff_labels),
                            json_dumps(eff_checks),
                            eff_quote,
                            eff_page,
                            next_ver,
                            now,
                            now,
                        ),
                    )

                conn.execute(
                    """
                    INSERT INTO screening_decision_history (
                        id, review_id, article_id, user_id, stage, action_type,
                        prev_decision, new_decision, prev_reason, new_reason,
                        prev_labels, new_labels, prev_notes, new_notes,
                        prev_evidence_quote, new_evidence_quote,
                        prev_evidence_page, new_evidence_page,
                        actor_id, source, correlation_id, target_version, created_at
                    ) VALUES (?, ?, ?, ?, ?, 'decision', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_id(),
                        review_id,
                        item.article_id,
                        caller_user_id,
                        stage.value,
                        prev_decision,
                        item.decision.value,
                        prev_reason,
                        eff_reason,
                        json_dumps(prev_labels),
                        json_dumps(eff_labels),
                        prev_notes,
                        eff_notes,
                        prev_quote,
                        eff_quote,
                        prev_page,
                        eff_page,
                        caller_user_id,
                        source,
                        correlation_id,
                        next_ver,
                        now,
                    ),
                )

                if eff_labels:
                    new_catalog_labels = deduplicate_clean_strings(
                        [*new_catalog_labels, *eff_labels]
                    )

            if new_catalog_labels != catalog_labels:
                conn.execute(
                    "UPDATE reviews SET labels_catalog = ?, updated_at = ? WHERE id = ?",
                    (json_dumps(new_catalog_labels), now, review_id),
                )
            else:
                conn.execute(
                    "UPDATE reviews SET updated_at = ? WHERE id = ?",
                    (now, review_id),
                )

            if not is_blind:
                # Reset consensus to undecided first for touched articles if a new conflicting vote arrived
                consensus_col = (
                    "consensus_tiab"
                    if stage == ScreeningStage.TIAB
                    else "consensus_fulltext"
                )
                for item in parsed_inputs:
                    distinct_votes = conn.execute(
                        "SELECT DISTINCT decision FROM screening_decisions WHERE article_id = ? AND stage = ?",
                        (item.article_id, stage.value),
                    ).fetchall()
                    if len(distinct_votes) > 1:
                        conn.execute(
                            f"UPDATE articles SET {consensus_col} = 'undecided' WHERE id = ?",
                            (item.article_id,),
                        )
                self._recalculate_consensus_in_tx(conn, review_id)

            self.db.record_audit(
                conn,
                action="screening.decisions_submitted",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "stage": stage.value,
                    "count": len(parsed_inputs),
                },
            )

            placeholders = ",".join("?" for _ in saved_ids)
            out_rows = conn.execute(
                f"""
                SELECT sd.*, u.username, u.display_name, u.is_system_agent
                FROM screening_decisions sd
                JOIN users u ON u.id = sd.user_id
                WHERE sd.id IN ({placeholders})
                """,
                saved_ids,
            ).fetchall()

        by_id = {str(r["id"]): row_to_decision_record(r) for r in out_rows}
        return [by_id[sid] for sid in saved_ids]

    def save_article_annotation(
        self,
        review_id: str,
        caller_user_id: str,
        article_id: str,
        *,
        stage: ScreeningStage = ScreeningStage.TIAB,
        annotation: ArticleAnnotationInput | dict[str, Any],
        source: Literal["web", "mcp", "ai"] = "web",
        correlation_id: str = "",
    ) -> ArticleAnnotationRecord:
        """Persist independent per-user notes, labels, criteria checks, or evidence quotes without requiring a vote."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        req = (
            annotation
            if isinstance(annotation, ArticleAnnotationInput)
            else ArticleAnnotationInput.model_validate(annotation)
        )
        if req.evidence_quote and req.evidence_page is None:
            loc = locate_quote_for_article(self.db, article_id, req.evidence_quote)
            if loc.found and loc.page is not None:
                req = req.model_copy(update={"evidence_page": loc.page})

        now = utc_now_iso()
        with self.db.connect() as conn:
            art_row = conn.execute(
                "SELECT id, dedup_status FROM articles WHERE id = ? AND review_id = ?",
                (article_id, review_id),
            ).fetchone()
            if art_row is None:
                raise NotFoundError(
                    f"Article '{article_id}' not found in review '{review_id}'."
                )

            rev_row = conn.execute(
                "SELECT labels_catalog FROM reviews WHERE id = ?",
                (review_id,),
            ).fetchone()
            assert rev_row is not None
            catalog_labels: list[str] = json_loads(rev_row["labels_catalog"], default=[])

            existing_ann = conn.execute(
                """
                SELECT * FROM article_user_annotations
                WHERE article_id = ? AND user_id = ? AND stage = ?
                """,
                (article_id, caller_user_id, stage.value),
            ).fetchone()
            existing_dec = conn.execute(
                """
                SELECT id, decision, exclusion_reason, notes, labels, criteria_checks,
                       evidence_quote, evidence_page, COALESCE(version, 1) AS version
                FROM screening_decisions
                WHERE article_id = ? AND user_id = ? AND stage = ?
                """,
                (article_id, caller_user_id, stage.value),
            ).fetchone()

            current_version = max(
                int(existing_ann["version"]) if existing_ann else 0,
                int(existing_dec["version"]) if existing_dec else 0,
            )
            if req.expected_version is not None and current_version != req.expected_version:
                raise ConflictError(
                    f"Concurrent modification detected on annotation (expected version {req.expected_version}, found {current_version})."
                )

            prev_notes = (
                str(existing_ann["notes"])
                if existing_ann
                else (str(existing_dec["notes"]) if existing_dec else "")
            )
            prev_labels: list[str] = json_loads(
                existing_ann["labels"]
                if existing_ann
                else (existing_dec["labels"] if existing_dec else "[]"),
                default=[],
            )
            prev_checks: dict[str, Any] = json_loads(
                existing_ann["criteria_checks"]
                if existing_ann
                else (existing_dec["criteria_checks"] if existing_dec else "{}"),
                default={},
            )
            prev_quote = (
                str(existing_ann["evidence_quote"])
                if existing_ann
                else (str(existing_dec["evidence_quote"]) if existing_dec else "")
            )
            prev_page = (
                existing_ann["evidence_page"]
                if existing_ann
                else (existing_dec["evidence_page"] if existing_dec else None)
            )

            new_notes = req.notes if req.notes is not None else prev_notes
            new_labels = req.labels if req.labels is not None else prev_labels
            new_checks = req.criteria_checks if req.criteria_checks is not None else prev_checks
            new_quote = req.evidence_quote if req.evidence_quote is not None else prev_quote
            new_page = req.evidence_page if "evidence_page" in req.model_fields_set else prev_page

            next_ver = current_version + 1
            ann_id = str(existing_ann["id"]) if existing_ann else new_id()
            created_at = str(existing_ann["created_at"]) if existing_ann else now

            conn.execute(
                """
                INSERT INTO article_user_annotations (
                    id, review_id, article_id, user_id, stage,
                    notes, labels, criteria_checks, evidence_quote,
                    evidence_page, version, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(article_id, user_id, stage) DO UPDATE SET
                    notes = excluded.notes,
                    labels = excluded.labels,
                    criteria_checks = excluded.criteria_checks,
                    evidence_quote = excluded.evidence_quote,
                    evidence_page = excluded.evidence_page,
                    version = excluded.version,
                    updated_at = excluded.updated_at
                """,
                (
                    ann_id,
                    review_id,
                    article_id,
                    caller_user_id,
                    stage.value,
                    new_notes,
                    json_dumps(new_labels),
                    json_dumps(new_checks),
                    new_quote,
                    new_page,
                    next_ver,
                    created_at,
                    now,
                ),
            )

            if existing_dec is not None:
                conn.execute(
                    """
                    UPDATE screening_decisions
                    SET notes = ?, labels = ?, criteria_checks = ?,
                        evidence_quote = ?, evidence_page = ?, version = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        new_notes,
                        json_dumps(new_labels),
                        json_dumps({k: str(v) for k, v in new_checks.items()}),
                        new_quote,
                        new_page,
                        next_ver,
                        now,
                        existing_dec["id"],
                    ),
                )

            if new_labels:
                merged_catalog = deduplicate_clean_strings([*catalog_labels, *new_labels])
                if merged_catalog != catalog_labels:
                    conn.execute(
                        "UPDATE reviews SET labels_catalog = ?, updated_at = ? WHERE id = ?",
                        (json_dumps(merged_catalog), now, review_id),
                    )

            dec_val = str(existing_dec["decision"]) if existing_dec else None
            reason_val = existing_dec["exclusion_reason"] if existing_dec else None
            conn.execute(
                """
                INSERT INTO screening_decision_history (
                    id, review_id, article_id, user_id, stage, action_type,
                    prev_decision, new_decision, prev_reason, new_reason,
                    prev_labels, new_labels, prev_notes, new_notes,
                    prev_evidence_quote, new_evidence_quote,
                    prev_evidence_page, new_evidence_page,
                    actor_id, source, correlation_id, target_version, created_at
                ) VALUES (?, ?, ?, ?, ?, 'annotation', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    review_id,
                    article_id,
                    caller_user_id,
                    stage.value,
                    dec_val,
                    dec_val,
                    reason_val,
                    reason_val,
                    json_dumps(prev_labels),
                    json_dumps(new_labels),
                    prev_notes,
                    new_notes,
                    prev_quote,
                    new_quote,
                    prev_page,
                    new_page,
                    caller_user_id,
                    source,
                    correlation_id,
                    next_ver,
                    now,
                ),
            )

            self.db.record_audit(
                conn,
                action="annotation.saved",
                target_type="article",
                target_id=article_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "stage": stage.value,
                    "labels_count": len(new_labels),
                    "has_notes": bool(new_notes),
                    "version": next_ver,
                },
            )

            out_row = conn.execute(
                """
                SELECT aua.*, u.username, u.display_name
                FROM article_user_annotations aua
                JOIN users u ON u.id = aua.user_id
                WHERE aua.id = ?
                """,
                (ann_id,),
            ).fetchone()
            assert out_row is not None
            return row_to_annotation_record(out_row)

    def get_screening_history(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str | None = None,
        target_user_id: str | None = None,
        stage: ScreeningStage | None = None,
        limit: int = 100,
    ) -> list[ScreeningHistoryEntry]:
        """Return append-only decision & annotation history respecting True Blind Mode."""
        review = self.get_review(review_id, caller_user_id)
        if review.blind_mode and target_user_id and target_user_id != caller_user_id:
            raise PermissionDeniedError(
                "Cannot inspect another reviewer's history while Blind Mode is ON.",
                code="blind_mode_active",
            )

        clauses = ["h.review_id = ?"]
        params: list[Any] = [review_id]
        if article_id:
            clauses.append("h.article_id = ?")
            params.append(article_id)
        if review.blind_mode:
            clauses.append("h.user_id = ?")
            params.append(caller_user_id)
        elif target_user_id:
            clauses.append("h.user_id = ?")
            params.append(target_user_id)
        if stage is not None:
            clauses.append("h.stage = ?")
            params.append(stage.value)

        safe_limit = max(1, min(limit, 500))
        params.append(safe_limit)
        where_sql = " AND ".join(clauses)
        with self.db.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT h.*, u.username, u.display_name
                FROM screening_decision_history h
                JOIN users u ON u.id = h.user_id
                WHERE {where_sql}
                ORDER BY h.created_at DESC, h.rowid DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [row_to_history_entry(r) for r in rows]

    def export_screening_history_csv(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str | None = None,
        target_user_id: str | None = None,
        stage: ScreeningStage | None = None,
        limit: int = 500,
    ) -> str:
        """Export screening decision/annotation history to CSV while respecting True Blind Mode."""
        entries = self.get_screening_history(
            review_id,
            caller_user_id,
            article_id=article_id,
            target_user_id=target_user_id,
            stage=stage,
            limit=limit,
        )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "id",
                "created_at",
                "article_id",
                "username",
                "stage",
                "action_type",
                "prev_decision",
                "new_decision",
                "prev_reason",
                "new_reason",
                "prev_labels",
                "new_labels",
                "prev_notes",
                "new_notes",
                "source",
                "target_version",
                "undoes_history_id",
            ]
        )
        for e in entries:
            writer.writerow(
                [
                    e.id,
                    e.created_at,
                    e.article_id,
                    e.username,
                    e.stage.value,
                    e.action_type,
                    e.prev_decision.value if e.prev_decision else "",
                    e.new_decision.value if e.new_decision else "",
                    e.prev_reason or "",
                    e.new_reason or "",
                    "|".join(e.prev_labels),
                    "|".join(e.new_labels),
                    e.prev_notes,
                    e.new_notes,
                    e.source,
                    e.target_version,
                    e.undoes_history_id or "",
                ]
            )
        return buf.getvalue()

    def undo_last_action(
        self,
        review_id: str,
        caller_user_id: str,
        article_id: str,
        *,
        stage: ScreeningStage = ScreeningStage.TIAB,
        expected_version: int | None = None,
        source: Literal["web", "mcp", "ai"] = "web",
        correlation_id: str = "",
    ) -> UndoActionResult:
        """Auditably revert the caller's latest un-undone decision or annotation on an article/stage."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        now = utc_now_iso()
        with self.db.connect() as conn:
            art_row = conn.execute(
                "SELECT id, stage FROM articles WHERE id = ? AND review_id = ?",
                (article_id, review_id),
            ).fetchone()
            if art_row is None:
                raise NotFoundError(
                    f"Article '{article_id}' not found in review '{review_id}'."
                )

            rev_row = conn.execute(
                "SELECT blind_mode FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert rev_row is not None
            is_blind = bool(rev_row["blind_mode"])

            target_row = conn.execute(
                """
                SELECT h.*, h.rowid AS hist_rowid, u.username, u.display_name
                FROM screening_decision_history h
                JOIN users u ON u.id = h.user_id
                WHERE h.review_id = ?
                  AND h.article_id = ?
                  AND h.user_id = ?
                  AND h.stage = ?
                  AND h.action_type IN ('decision', 'annotation')
                  AND NOT EXISTS (
                      SELECT 1 FROM screening_decision_history u_ev
                      WHERE u_ev.undoes_history_id = h.id
                  )
                ORDER BY h.rowid DESC
                LIMIT 1
                """,
                (review_id, article_id, caller_user_id, stage.value),
            ).fetchone()
            if target_row is None:
                raise NotFoundError(
                    f"No revertible action found for article '{article_id}' in stage '{stage.value}'."
                )

            dec_row = conn.execute(
                """
                SELECT id, COALESCE(version, 1) AS version
                FROM screening_decisions
                WHERE article_id = ? AND user_id = ? AND stage = ?
                """,
                (article_id, caller_user_id, stage.value),
            ).fetchone()
            ann_row = conn.execute(
                """
                SELECT id, criteria_checks, created_at, COALESCE(version, 1) AS version
                FROM article_user_annotations
                WHERE article_id = ? AND user_id = ? AND stage = ?
                """,
                (article_id, caller_user_id, stage.value),
            ).fetchone()

            current_version = max(
                int(dec_row["version"]) if dec_row else 0,
                int(ann_row["version"]) if ann_row else 0,
                int(target_row["target_version"]),
            )
            if expected_version is not None and expected_version != current_version:
                raise ConflictError(
                    f"Concurrent modification detected before undo (expected version {expected_version}, found {current_version})."
                )

            next_ver = current_version + 1
            prev_decision = target_row["prev_decision"]
            prev_reason = target_row["prev_reason"]
            prev_labels = json_loads(target_row["prev_labels"], default=[])
            prev_notes = target_row["prev_notes"] or ""
            prev_quote = target_row["prev_evidence_quote"] or ""
            prev_page = target_row["prev_evidence_page"]

            if target_row["action_type"] == "decision":
                if prev_decision is None:
                    conn.execute(
                        "DELETE FROM screening_decisions WHERE article_id = ? AND user_id = ? AND stage = ?",
                        (article_id, caller_user_id, stage.value),
                    )
                else:
                    dec_id = str(dec_row["id"]) if dec_row else new_id()
                    checks_json = (
                        ann_row["criteria_checks"] if ann_row else "{}"
                    )
                    conn.execute(
                        """
                        INSERT INTO screening_decisions (
                            id, article_id, review_id, user_id, stage, decision,
                            exclusion_reason, criteria_checks, labels, notes,
                            evidence_quote, evidence_page, version, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(article_id, user_id, stage) DO UPDATE SET
                            decision = excluded.decision,
                            exclusion_reason = excluded.exclusion_reason,
                            labels = excluded.labels,
                            notes = excluded.notes,
                            evidence_quote = excluded.evidence_quote,
                            evidence_page = excluded.evidence_page,
                            version = excluded.version,
                            updated_at = excluded.updated_at
                        """,
                        (
                            dec_id,
                            article_id,
                            review_id,
                            caller_user_id,
                            stage.value,
                            prev_decision,
                            prev_reason,
                            checks_json,
                            json_dumps(prev_labels),
                            prev_notes,
                            prev_quote,
                            prev_page,
                            next_ver,
                            now,
                        ),
                    )

                if stage == ScreeningStage.TIAB:
                    conn.execute(
                        """
                        UPDATE articles
                        SET consensus_tiab = 'undecided',
                            consensus_exclusion_reason = NULL,
                            stage = CASE WHEN stage = 'excluded' THEN 'screening' ELSE stage END
                        WHERE id = ?
                        """,
                        (article_id,),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE articles
                        SET consensus_fulltext = 'undecided',
                            consensus_exclusion_reason = NULL,
                            stage = CASE WHEN stage IN ('included', 'excluded') THEN 'fulltext' ELSE stage END
                        WHERE id = ?
                        """,
                        (article_id,),
                    )
                if not is_blind:
                    self._recalculate_consensus_in_tx(conn, review_id)

            # Restore annotation state symmetrically
            has_prev_ann = bool(
                prev_notes or prev_labels or prev_quote or prev_page is not None
            )
            restored_ann_id: str | None = None
            if ann_row is not None or has_prev_ann:
                restored_ann_id = str(ann_row["id"]) if ann_row else new_id()
                ann_created_at = str(ann_row["created_at"]) if ann_row else now
                conn.execute(
                    """
                    INSERT INTO article_user_annotations (
                        id, review_id, article_id, user_id, stage,
                        notes, labels, criteria_checks, evidence_quote,
                        evidence_page, version, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(article_id, user_id, stage) DO UPDATE SET
                        notes = excluded.notes,
                        labels = excluded.labels,
                        evidence_quote = excluded.evidence_quote,
                        evidence_page = excluded.evidence_page,
                        version = excluded.version,
                        updated_at = excluded.updated_at
                    """,
                    (
                        restored_ann_id,
                        review_id,
                        article_id,
                        caller_user_id,
                        stage.value,
                        prev_notes,
                        json_dumps(prev_labels),
                        ann_row["criteria_checks"] if ann_row else "{}",
                        prev_quote,
                        prev_page,
                        next_ver,
                        ann_created_at,
                        now,
                    ),
                )
                if target_row["action_type"] == "annotation" and dec_row is not None:
                    conn.execute(
                        """
                        UPDATE screening_decisions
                        SET notes = ?, labels = ?, evidence_quote = ?,
                            evidence_page = ?, version = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            prev_notes,
                            json_dumps(prev_labels),
                            prev_quote,
                            prev_page,
                            next_ver,
                            now,
                            dec_row["id"],
                        ),
                    )

            undo_hist_id = new_id()
            conn.execute(
                """
                INSERT INTO screening_decision_history (
                    id, review_id, article_id, user_id, stage, action_type,
                    prev_decision, new_decision, prev_reason, new_reason,
                    prev_labels, new_labels, prev_notes, new_notes,
                    prev_evidence_quote, new_evidence_quote,
                    prev_evidence_page, new_evidence_page,
                    actor_id, source, correlation_id, target_version, undoes_history_id, created_at
                ) VALUES (?, ?, ?, ?, ?, 'undo', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    undo_hist_id,
                    review_id,
                    article_id,
                    caller_user_id,
                    stage.value,
                    target_row["new_decision"],
                    prev_decision,
                    target_row["new_reason"],
                    prev_reason,
                    target_row["new_labels"],
                    json_dumps(prev_labels),
                    target_row["new_notes"],
                    prev_notes,
                    target_row["new_evidence_quote"],
                    prev_quote,
                    target_row["new_evidence_page"],
                    prev_page,
                    caller_user_id,
                    source,
                    correlation_id,
                    next_ver,
                    target_row["id"],
                    now,
                ),
            )

            self.db.record_audit(
                conn,
                action="decision.undone",
                target_type="article",
                target_id=article_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "stage": stage.value,
                    "undone_history_id": str(target_row["id"]),
                    "undone_action_type": str(target_row["action_type"]),
                    "new_history_id": undo_hist_id,
                    "version": next_ver,
                },
            )

            restored_ann: ArticleAnnotationRecord | None = None
            if restored_ann_id is not None:
                ann_out = conn.execute(
                    """
                    SELECT aua.*, u.username, u.display_name
                    FROM article_user_annotations aua
                    JOIN users u ON u.id = aua.user_id
                    WHERE aua.id = ?
                    """,
                    (restored_ann_id,),
                ).fetchone()
                if ann_out is not None:
                    restored_ann = row_to_annotation_record(ann_out)

            return UndoActionResult(
                undone_history_id=str(target_row["id"]),
                new_history_id=undo_hist_id,
                article_id=article_id,
                stage=stage,
                restored_decision=DecisionValue(prev_decision) if prev_decision else None,
                restored_annotation=restored_ann,
                current_version=next_ver,
            )

    def enroll_articles_in_stage(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        stage: ScreeningStage,
        article_ids: list[str],
        source_rule: str = "manual",
    ) -> BatchStageMembershipResult:
        """
        Enrol articles into a screening stage (e.g., move TIAB-included articles
        to Full Text). Idempotent: already-active memberships are reported but
        not duplicated. Requires `SCREEN_AND_EXTRACT` permission.
        """
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        if not article_ids:
            raise ValidationError("At least one article_id must be provided.")
        if stage not in (ScreeningStage.TIAB, ScreeningStage.FULLTEXT):
            raise ValidationError("Stage must be 'tiab' or 'fulltext'.")
        if source_rule not in ("manual", "auto_consensus", "label_based"):
            raise ValidationError("source_rule must be 'manual', 'auto_consensus' or 'label_based'.")

        caller = self.auth.get_user_by_id(caller_user_id)
        now = utc_now_iso()
        enrolled: list[str] = []
        already_enrolled: list[str] = []
        skipped: list[str] = []

        with self.db.connect() as conn:
            # Verify all articles exist and belong to this review
            placeholders = ",".join("?" for _ in article_ids)
            art_rows = conn.execute(
                f"""
                SELECT id FROM articles
                WHERE id IN ({placeholders}) AND review_id = ?
                  AND dedup_status != 'resolved_duplicate'
                """,
                (*article_ids, review_id),
            ).fetchall()
            existing_article_ids = {str(r["id"]) for r in art_rows}
            for aid in article_ids:
                if aid not in existing_article_ids:
                    skipped.append(aid)

            # Check current active memberships
            mem_rows = conn.execute(
                f"""
                SELECT article_id, status FROM article_stage_memberships
                WHERE review_id = ? AND stage = ?
                  AND article_id IN ({placeholders})
                """,
                (review_id, stage.value, *article_ids),
            ).fetchall()
            active_members = {
                str(r["article_id"]): str(r["status"]) for r in mem_rows
            }

            for aid in article_ids:
                if aid in skipped:
                    continue
                status = active_members.get(aid)
                if status == "active":
                    already_enrolled.append(aid)
                    continue
                if status == "removed":
                    # Reactivate previous membership
                    conn.execute(
                        """
                        UPDATE article_stage_memberships
                        SET status = 'active', added_at = ?, added_by = ?,
                            source_rule = ?, removed_at = NULL, removed_by = NULL,
                            removal_reason = NULL
                        WHERE review_id = ? AND article_id = ? AND stage = ?
                        """,
                        (now, caller_user_id, source_rule, review_id, aid, stage.value),
                    )
                else:
                    # Insert new membership
                    conn.execute(
                        """
                        INSERT INTO article_stage_memberships (
                            id, review_id, article_id, stage, added_at, added_by,
                            source_stage, source_rule, status
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active')
                        """,
                        (
                            new_id(), review_id, aid, stage.value, now,
                            caller_user_id, stage.value, source_rule,
                        ),
                    )
                enrolled.append(aid)

            self.db.record_audit(
                conn,
                action="screening.stage_enrolled",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "stage": stage.value,
                    "source_rule": source_rule,
                    "enrolled_count": len(enrolled),
                    "already_enrolled_count": len(already_enrolled),
                    "skipped_count": len(skipped),
                    "article_ids": enrolled,
                },
            )

        return BatchStageMembershipResult(
            enrolled=enrolled,
            already_enrolled=already_enrolled,
            skipped=skipped,
            count=len(enrolled),
        )

    def remove_article_from_stage(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        stage: ScreeningStage,
        reason: str | None = None,
    ) -> ArticleStageMembership:
        """
        Remove an article from a screening stage without deleting it from the
        review. Preserves PDF, metadata, votes and audit trail. Requires
        `SCREEN_AND_EXTRACT` permission.
        """
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        if stage not in (ScreeningStage.TIAB, ScreeningStage.FULLTEXT):
            raise ValidationError("Stage must be 'tiab' or 'fulltext'.")

        caller = self.auth.get_user_by_id(caller_user_id)
        now = utc_now_iso()

        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT id, status FROM article_stage_memberships
                WHERE review_id = ? AND article_id = ? AND stage = ?
                """,
                (review_id, article_id, stage.value),
            ).fetchone()
            if row is None:
                raise NotFoundError(
                    f"Article '{article_id}' is not enrolled in stage '{stage.value}'."
                )
            if str(row["status"]) == "removed":
                raise ValidationError(
                    f"Article '{article_id}' is already removed from stage '{stage.value}'."
                )

            conn.execute(
                """
                UPDATE article_stage_memberships
                SET status = 'removed', removed_at = ?, removed_by = ?,
                    removal_reason = ?
                WHERE id = ?
                """,
                (now, caller_user_id, reason, str(row["id"])),
            )

            # Also clear consensus for this stage so the article can be re-enrolled
            consensus_col = (
                "consensus_tiab" if stage == ScreeningStage.TIAB else "consensus_fulltext"
            )
            conn.execute(
                f"UPDATE articles SET {consensus_col} = 'undecided' WHERE id = ?",
                (article_id,),
            )

            self.db.record_audit(
                conn,
                action="screening.stage_removed",
                target_type="article",
                target_id=article_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "stage": stage.value,
                    "removal_reason": reason,
                },
            )

            member_row = conn.execute(
                """
                SELECT * FROM article_stage_memberships
                WHERE review_id = ? AND article_id = ? AND stage = ?
                """,
                (review_id, article_id, stage.value),
            ).fetchone()
            assert member_row is not None
            user_row = conn.execute(
                "SELECT username, display_name FROM users WHERE id = ?",
                (str(member_row["added_by"]),),
            ).fetchone()
            return ArticleStageMembership(
                id=str(member_row["id"]),
                review_id=str(member_row["review_id"]),
                article_id=str(member_row["article_id"]),
                stage=ScreeningStage(str(member_row["stage"])),
                added_at=str(member_row["added_at"]),
                added_by=str(member_row["added_by"]),
                added_by_username=str(user_row["username"]) if user_row else "",
                source_stage=str(member_row["source_stage"]),
                source_rule=str(member_row["source_rule"]),
                removed_at=str(member_row["removed_at"]) if member_row["removed_at"] else None,
                removed_by=str(member_row["removed_by"]) if member_row["removed_by"] else None,
                removal_reason=str(member_row["removal_reason"]) if member_row["removal_reason"] else None,
                status=str(member_row["status"]),
            )

    def get_active_stage_memberships(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        stage: ScreeningStage,
    ) -> list[ArticleStageMembership]:
        """
        Return active memberships for a stage. Requires `VIEW_REVIEW`.
        """
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM article_stage_memberships
                WHERE review_id = ? AND stage = ? AND status = 'active'
                ORDER BY added_at ASC, id ASC
                """,
                (review_id, stage.value),
            ).fetchall()
            user_ids = {str(r["added_by"]) for r in rows}
            user_map: dict[str, str] = {}
            if user_ids:
                placeholders = ",".join("?" for _ in user_ids)
                ures = conn.execute(
                    f"SELECT id, username FROM users WHERE id IN ({placeholders})",
                    tuple(user_ids),
                ).fetchall()
                user_map = {str(r["id"]): str(r["username"]) for r in ures}

        return [
            ArticleStageMembership(
                id=str(r["id"]),
                review_id=str(r["review_id"]),
                article_id=str(r["article_id"]),
                stage=ScreeningStage(str(r["stage"])),
                added_at=str(r["added_at"]),
                added_by=str(r["added_by"]),
                added_by_username=user_map.get(str(r["added_by"]), ""),
                source_stage=str(r["source_stage"]),
                source_rule=str(r["source_rule"]),
                removed_at=str(r["removed_at"]) if r["removed_at"] else None,
                removed_by=str(r["removed_by"]) if r["removed_by"] else None,
                removal_reason=str(r["removal_reason"]) if r["removal_reason"] else None,
                status=str(r["status"]),
            )
            for r in rows
        ]

    def is_article_eligible_for_stage_vote(
        self,
        review_id: str,
        article_id: str,
        stage: ScreeningStage,
    ) -> bool:
        """
        Return True if the article is actively enrolled in the given stage
        and therefore eligible to receive a vote for that stage.
        """
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT status FROM article_stage_memberships
                WHERE review_id = ? AND article_id = ? AND stage = ?
                """,
                (review_id, article_id, stage.value),
            ).fetchone()
        return row is not None and str(row["status"]) == "active"

    def get_screening_queue(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        stage: ScreeningStage = ScreeningStage.TIAB,
        limit: int = 20,
        offset: int = 0,
    ) -> ScreeningQueueResponse:
        """
        Return undecided articles for `caller_user_id` (human or `agent:antigravity`)
        with the review protocol and ZERO leakage of peer votes while `blind_mode == True`.
        """
        self.auth.require_permission(
            review_id, caller_user_id, Permission.VIEW_REVIEW
        )
        review = self.get_review(review_id, caller_user_id)

        stage_filter_sql = ""
        stage_params: list[Any] = []
        if stage == ScreeningStage.FULLTEXT:
            stage_filter_sql = """
            AND a.stage IN ('fulltext', 'included')
            AND EXISTS (
                SELECT 1 FROM article_stage_memberships asm
                WHERE asm.review_id = a.review_id
                  AND asm.article_id = a.id
                  AND asm.stage = 'fulltext'
                  AND asm.status = 'active'
            )
            """

        with self.db.connect() as conn:
            total_undecided = int(
                conn.execute(
                    f"""
                    SELECT COUNT(*)
                    FROM articles a
                    LEFT JOIN screening_decisions sd
                        ON sd.article_id = a.id AND sd.user_id = ? AND sd.stage = ?
                    WHERE a.review_id = ?
                      AND a.dedup_status != 'resolved_duplicate'
                      AND COALESCE(a.record_status, 'active') = 'active'
                      {stage_filter_sql}
                      AND sd.id IS NULL
                    """,
                    [caller_user_id, stage.value, review_id, *stage_params],
                ).fetchone()[0]
            )

            rows = conn.execute(
                f"""
                SELECT a.*
                FROM articles a
                LEFT JOIN screening_decisions sd
                    ON sd.article_id = a.id AND sd.user_id = ? AND sd.stage = ?
                WHERE a.review_id = ?
                  AND a.dedup_status != 'resolved_duplicate'
                  AND COALESCE(a.record_status, 'active') = 'active'
                  {stage_filter_sql}
                  AND sd.id IS NULL
                ORDER BY a.ai_rating DESC NULLS LAST, a.created_at ASC, a.id ASC
                LIMIT ? OFFSET ?
                """,
                [
                    caller_user_id,
                    stage.value,
                    review_id,
                    *stage_params,
                    max(1, limit),
                    max(0, offset),
                ],
            ).fetchall()

        items = [
            self._redact_article_for_blind_mode(
                row_to_article_record(r), review.blind_mode
            )
            for r in rows
        ]
        return ScreeningQueueResponse(
            review_id=review_id,
            stage=stage,
            blind_mode=review.blind_mode,
            total_undecided=total_undecided,
            protocol=review.protocol,
            items=items,
        )

    def get_article_screening_view(
        self,
        article_id: str,
        caller_user_id: str,
        *,
        stage: ScreeningStage | None = None,
    ) -> ArticleScreeningView:
        """
        Return full Workbench reader view for a single article.
        Strictly enforces `blind_mode`: hides all peer decisions, peer labels, and conflict status when `True`.
        """
        with self.db.connect() as conn:
            art_row = conn.execute(
                "SELECT * FROM articles WHERE id = ?", (article_id,)
            ).fetchone()
            if art_row is None:
                raise NotFoundError(f"Article '{article_id}' not found.")

            review_id = str(art_row["review_id"])
            self.auth.require_permission(
                review_id, caller_user_id, Permission.VIEW_REVIEW
            )

            rev_row = conn.execute(
                "SELECT blind_mode FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert rev_row is not None
            is_blind = bool(rev_row["blind_mode"])

            if is_blind:
                dec_rows = conn.execute(
                    """
                    SELECT sd.*, u.username, u.display_name, u.is_system_agent
                    FROM screening_decisions sd
                    JOIN users u ON u.id = sd.user_id
                    WHERE sd.article_id = ? AND sd.user_id = ?
                    ORDER BY sd.updated_at ASC
                    """,
                    (article_id, caller_user_id),
                ).fetchall()
                ann_rows = conn.execute(
                    """
                    SELECT aua.*, u.username, u.display_name
                    FROM article_user_annotations aua
                    JOIN users u ON u.id = aua.user_id
                    WHERE aua.article_id = ? AND aua.user_id = ?
                    ORDER BY aua.updated_at ASC
                    """,
                    (article_id, caller_user_id),
                ).fetchall()
            else:
                dec_rows = conn.execute(
                    """
                    SELECT sd.*, u.username, u.display_name, u.is_system_agent
                    FROM screening_decisions sd
                    JOIN users u ON u.id = sd.user_id
                    WHERE sd.article_id = ?
                    ORDER BY sd.updated_at ASC
                    """,
                    (article_id,),
                ).fetchall()
                ann_rows = conn.execute(
                    """
                    SELECT aua.*, u.username, u.display_name
                    FROM article_user_annotations aua
                    JOIN users u ON u.id = aua.user_id
                    WHERE aua.article_id = ?
                    ORDER BY aua.updated_at ASC
                    """,
                    (article_id,),
                ).fetchall()

        all_decisions = [row_to_decision_record(r) for r in dec_rows]
        all_annotations = [row_to_annotation_record(r) for r in ann_rows]
        target_stage = stage or (
            ScreeningStage.FULLTEXT
            if str(art_row["stage"]) == ArticleStage.FULLTEXT.value
            else ScreeningStage.TIAB
        )
        my_annotation = next(
            (
                a
                for a in all_annotations
                if a.user_id == caller_user_id and a.stage == target_stage
            ),
            None,
        )
        if my_annotation is None and stage is None:
            my_annotation = next(
                (a for a in all_annotations if a.user_id == caller_user_id),
                None,
            )
        peer_annotations = (
            []
            if is_blind
            else [
                a
                for a in all_annotations
                if a.user_id != caller_user_id and a.stage == target_stage
            ]
        )
        my_tiab = next(
            (
                d
                for d in all_decisions
                if d.user_id == caller_user_id and d.stage == ScreeningStage.TIAB
            ),
            None,
        )
        my_ft = next(
            (
                d
                for d in all_decisions
                if d.user_id == caller_user_id and d.stage == ScreeningStage.FULLTEXT
            ),
            None,
        )
        peers = (
            []
            if is_blind
            else [d for d in all_decisions if d.user_id != caller_user_id]
        )

        raw_article = row_to_article_record(art_row)
        safe_article = self._redact_article_for_blind_mode(raw_article, is_blind)

        visible_labels = list(safe_article.labels)
        for d in all_decisions:
            visible_labels.extend(d.labels)
        for a in all_annotations:
            if a.stage == target_stage:
                visible_labels.extend(a.labels)
        visible_labels = deduplicate_clean_strings(visible_labels)

        has_conflict: bool | None = None
        if not is_blind:
            tiab_votes = {
                d.decision for d in all_decisions if d.stage == ScreeningStage.TIAB
            }
            ft_votes = {
                d.decision for d in all_decisions if d.stage == ScreeningStage.FULLTEXT
            }
            tiab_conflict = (
                len(tiab_votes) > 1
                and safe_article.consensus_tiab == ConsensusValue.UNDECIDED
            )
            ft_conflict = (
                len(ft_votes) > 1
                and safe_article.consensus_fulltext == ConsensusValue.UNDECIDED
            )
            has_conflict = tiab_conflict or ft_conflict

        return ArticleScreeningView(
            article=safe_article,
            blind_mode=is_blind,
            my_tiab_decision=my_tiab,
            my_fulltext_decision=my_ft,
            my_annotation=my_annotation,
            visible_labels=visible_labels,
            peer_decisions=peers,
            peer_annotations=peer_annotations,
            has_conflict=has_conflict,
        )

    def query_workbench_articles(
        self,
        review_id: str,
        caller_user_id: str,
        filters: WorkbenchFilterParams | None = None,
    ) -> list[ArticleScreeningView]:
        """Execute multi-facet Rayyan Workbench search while respecting `blind_mode`."""
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        f = filters or WorkbenchFilterParams()

        with self.db.connect() as conn:
            rev_row = conn.execute(
                "SELECT blind_mode FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert rev_row is not None
            is_blind = bool(rev_row["blind_mode"])

            if is_blind and f.consensus_filter is not None:
                raise PermissionDeniedError(
                    "Consensus and conflict filters are unavailable while Blind Mode is ON.",
                    code="blind_mode_active",
                )
            if is_blind and f.reviewer_id and f.reviewer_id != caller_user_id:
                raise PermissionDeniedError(
                    "Cannot filter by another reviewer's votes while Blind Mode is ON.",
                    code="blind_mode_active",
                )

            clauses, params = self._build_workbench_clauses(
                f, review_id, caller_user_id, is_blind
            )

            order_map = {
                "rating_desc": "a.ai_rating DESC NULLS LAST, a.created_at ASC",
                "rating_asc": "a.ai_rating ASC NULLS LAST, a.created_at ASC",
                "year_desc": "a.year DESC NULLS LAST, a.title ASC",
                "year_asc": "a.year ASC NULLS LAST, a.title ASC",
                "title_asc": "a.normalized_title ASC, a.id ASC",
                "created_asc": "a.created_at ASC, a.id ASC",
                "created_desc": "a.created_at DESC, a.id DESC",
            }
            order_sql = order_map[f.sort_by]
            where_sql = " AND ".join(clauses)
            params.extend([f.limit, f.offset])

            art_rows = conn.execute(
                f"""
                SELECT a.id FROM articles a
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                params,
            ).fetchall()

        return [
            self.get_article_screening_view(
                str(r["id"]), caller_user_id, stage=f.screening_stage
            )
            for r in art_rows
        ]

    def query_workbench_paginated(
        self,
        review_id: str,
        caller_user_id: str,
        filters: WorkbenchFilterParams | None = None,
    ) -> PaginatedWorkbench:
        """
        Paginated Workbench query. Returns items, total_count, limit, next_offset,
        next_cursor, has_more, applied_filters, sort. Same filters as query_workbench_articles.
        Uses one base query + batched aggregations instead of a query per article.
        """
        f = filters or WorkbenchFilterParams()
        limit = max(1, min(f.limit, 1000))
        offset = max(0, f.offset)
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)

        with self.db.connect() as conn:
            rev_row = conn.execute(
                "SELECT blind_mode FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert rev_row is not None
            is_blind = bool(rev_row["blind_mode"])
            if is_blind and f.consensus_filter is not None:
                raise PermissionDeniedError(
                    "Consensus and conflict filters are unavailable while Blind Mode is ON.",
                    code="blind_mode_active",
                )
            if is_blind and f.reviewer_id and f.reviewer_id != caller_user_id:
                raise PermissionDeniedError(
                    "Cannot filter by another reviewer's votes while Blind Mode is ON.",
                    code="blind_mode_active",
                )

            clauses, params = self._build_workbench_clauses(
                f, review_id, caller_user_id, is_blind
            )
            where_sql = " AND ".join(clauses)

            order_map = {
                "rating_desc": "a.ai_rating DESC NULLS LAST, a.created_at ASC, a.id ASC",
                "rating_asc": "a.ai_rating ASC NULLS LAST, a.created_at ASC, a.id ASC",
                "year_desc": "a.year DESC NULLS LAST, a.title ASC, a.id ASC",
                "year_asc": "a.year ASC NULLS LAST, a.title ASC, a.id ASC",
                "title_asc": "a.normalized_title ASC, a.id ASC",
                "created_asc": "a.created_at ASC, a.id ASC",
                "created_desc": "a.created_at DESC, a.id DESC",
            }
            order_sql = order_map[f.sort_by]

            total_count = int(conn.execute(
                f"SELECT COUNT(*) FROM articles a WHERE {where_sql}", params
            ).fetchone()[0])

            page_rows = conn.execute(
                f"""
                SELECT a.id FROM articles a
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
            page_ids = [str(r["id"]) for r in page_rows]

            # Build views. Use get_article_screening_view which is Blind-safe.
        items = [
            self.get_article_screening_view(
                aid, caller_user_id, stage=f.screening_stage
            )
            for aid in page_ids
        ]
        has_more = (offset + limit) < total_count
        next_offset = (offset + limit) if has_more else None
        # cursor = last id of page for keyset
        next_cursor = page_ids[-1] if (page_ids and has_more) else None

        applied_filters = {
            k: v
            for k, v in f.model_dump(exclude={"limit", "offset"}).items()
            if v not in (None, "", [], False, {})
        }
        return PaginatedWorkbench(
            items=items,
            total_count=total_count,
            limit=limit,
            offset=offset,
            next_offset=next_offset,
            next_cursor=next_cursor,
            has_more=has_more,
            applied_filters=applied_filters,
            sort=f.sort_by,
        )

    def _build_workbench_clauses(
        self,
        f: WorkbenchFilterParams,
        review_id: str,
        caller_user_id: str,
        is_blind: bool,
    ) -> tuple[list[str], list[Any]]:
        """Build WHERE clauses shared by query_workbench_articles and query_workbench_paginated."""
        clauses = ["a.review_id = ?"]
        params: list[Any] = [review_id]

        if f.record_status == "active":
            clauses.append("COALESCE(a.record_status, 'active') = 'active'")
        elif f.record_status == "deleted":
            clauses.append("a.record_status = 'deleted'")

        if f.dedup_status is not None:
            clauses.append("a.dedup_status = ?")
            params.append(f.dedup_status.value)
        else:
            clauses.append("a.dedup_status != 'resolved_duplicate'")

        if f.stage is not None:
            if is_blind and f.stage in (ArticleStage.INCLUDED, ArticleStage.EXCLUDED):
                raise PermissionDeniedError(
                    "Final consensus stage filters are unavailable while Blind Mode is ON.",
                    code="blind_mode_active",
                )
            clauses.append("a.stage = ?")
            params.append(f.stage.value)
            if f.stage == ArticleStage.FULLTEXT:
                clauses.append(
                    "AND EXISTS (SELECT 1 FROM article_stage_memberships asm WHERE asm.review_id = a.review_id AND asm.article_id = a.id AND asm.stage = 'fulltext' AND asm.status = 'active')"
                )

        if f.unrated_only:
            clauses.append("a.ai_rating IS NULL")
        elif f.min_rating is not None:
            clauses.append("a.ai_rating >= ?")
            params.append(f.min_rating)
        if f.pdf_status is not None:
            clauses.append("a.pdf_status = ?")
            params.append(f.pdf_status.value)
        if f.batch_id is not None:
            clauses.append(
                "(a.batch_id = ? OR EXISTS (SELECT 1 FROM article_source_records asr WHERE asr.review_id = a.review_id AND asr.article_id = a.id AND asr.batch_id = ? AND COALESCE(asr.source_status, 'active') = 'active'))"
            )
            params.extend([f.batch_id, f.batch_id])
        if f.pilot_only is not None:
            clauses.append("a.is_pilot = ?")
            params.append(1 if f.pilot_only else 0)
        if f.year is not None:
            clauses.append("a.year = ?"); params.append(f.year)
        if f.year_min is not None:
            clauses.append("a.year >= ?"); params.append(f.year_min)
        if f.year_max is not None:
            clauses.append("a.year <= ?"); params.append(f.year_max)
        if f.journal:
            clauses.append("a.journal = ?"); params.append(f.journal)
        if f.language:
            clauses.append("a.language = ?"); params.append(f.language)
        if f.publication_type:
            clauses.append("a.publication_type = ?"); params.append(f.publication_type)
        if f.author:
            clauses.append("a.authors LIKE ?"); params.append(f"%{f.author}%")
        if f.highlight_term:
            tq = f"%{f.highlight_term}%"; clauses.append("(a.title LIKE ? OR a.abstract LIKE ?)"); params.extend([tq, tq])
        if f.search.strip():
            sq = f"%{f.search.strip()}%"
            clauses.append("(a.title LIKE ? OR a.abstract LIKE ? OR a.authors LIKE ? OR a.doi LIKE ? OR a.journal LIKE ?)")
            params.extend([sq, sq, sq, sq, sq])
        if f.my_decision is not None:
            if f.my_decision == "undecided":
                clauses.append("NOT EXISTS (SELECT 1 FROM screening_decisions msd WHERE msd.article_id = a.id AND msd.user_id = ? AND msd.stage = ?)")
                params.extend([caller_user_id, f.screening_stage.value])
            else:
                clauses.append("EXISTS (SELECT 1 FROM screening_decisions msd WHERE msd.article_id = a.id AND msd.user_id = ? AND msd.stage = ? AND msd.decision = ?)")
                params.extend([caller_user_id, f.screening_stage.value, f.my_decision])
        if f.reviewer_id is not None:
            if f.reviewer_decision is not None:
                clauses.append("EXISTS (SELECT 1 FROM screening_decisions rsd WHERE rsd.article_id = a.id AND rsd.user_id = ? AND rsd.stage = ? AND rsd.decision = ?)")
                params.extend([f.reviewer_id, f.screening_stage.value, f.reviewer_decision.value])
            else:
                clauses.append("EXISTS (SELECT 1 FROM screening_decisions rsd WHERE rsd.article_id = a.id AND rsd.user_id = ? AND rsd.stage = ?)")
                params.extend([f.reviewer_id, f.screening_stage.value])
        if f.consensus_filter is not None and not is_blind:
            cons_col = "a.consensus_tiab" if f.screening_stage == ScreeningStage.TIAB else "a.consensus_fulltext"
            if f.consensus_filter == "conflict":
                clauses.append(f"{cons_col} = 'undecided' AND (SELECT COUNT(DISTINCT csd.decision) FROM screening_decisions csd WHERE csd.article_id = a.id AND csd.stage = ?) > 1")
                params.append(f.screening_stage.value)
            else:
                clauses.append(f"{cons_col} = ?"); params.append(f.consensus_filter)
        if f.exclusion_reason:
            if is_blind:
                clauses.append("EXISTS (SELECT 1 FROM screening_decisions esd WHERE esd.article_id = a.id AND esd.user_id = ? AND esd.exclusion_reason = ?)")
                params.extend([caller_user_id, f.exclusion_reason])
            else:
                clauses.append("(a.consensus_exclusion_reason = ? OR EXISTS (SELECT 1 FROM screening_decisions esd WHERE esd.article_id = a.id AND esd.exclusion_reason = ?))")
                params.extend([f.exclusion_reason, f.exclusion_reason])
        if f.label:
            label_q = f'%"{f.label}"%'
            if is_blind:
                clauses.append("(a.labels LIKE ? OR EXISTS (SELECT 1 FROM screening_decisions lsd WHERE lsd.article_id = a.id AND lsd.user_id = ? AND lsd.labels LIKE ?) OR EXISTS (SELECT 1 FROM article_user_annotations aua WHERE aua.article_id = a.id AND aua.user_id = ? AND aua.labels LIKE ?))")
                params.extend([label_q, caller_user_id, label_q, caller_user_id, label_q])
            else:
                clauses.append("(a.labels LIKE ? OR EXISTS (SELECT 1 FROM screening_decisions lsd WHERE lsd.article_id = a.id AND lsd.labels LIKE ?) OR EXISTS (SELECT 1 FROM article_user_annotations aua WHERE aua.article_id = a.id AND aua.labels LIKE ?))")
                params.extend([label_q, label_q, label_q])
        return clauses, params

    def compute_ai_ratings(
        self, review_id: str, caller_user_id: str
    ) -> ComputeRatingsReport:
        """
        Train local TF-IDF + LogisticRegression classifier (`0.5`..`5.0` stars).
        Respects True Blind Mode by training only on `caller_user_id`'s votes while `blind_mode == True`.
        """
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        with self.db.connect() as conn:
            rev_row = conn.execute(
                "SELECT blind_mode FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert rev_row is not None
            is_blind = bool(rev_row["blind_mode"])

        return compute_review_ratings(
            self.db,
            review_id,
            caller_user_id=caller_user_id,
            blind_mode=is_blind,
        )

    def get_workbench_facets(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        screening_stage: ScreeningStage = ScreeningStage.TIAB,
    ) -> WorkbenchFacets:
        """Return all 15+ live Workbench sidebar facets with strict `blind_mode` protection."""
        review = self.get_review(review_id, caller_user_id)
        return compute_workbench_facets(
            self.db,
            review_id,
            caller_user_id=caller_user_id,
            blind_mode=review.blind_mode,
            protocol=review.protocol,
            screening_stage=screening_stage,
        )

    def get_conflicts(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        stage: ScreeningStage = ScreeningStage.TIAB,
        only_unresolved: bool = True,
    ) -> list[ConflictItem]:
        """Return reviewer disagreements (strictly blocked while `blind_mode == True`)."""
        review = self.get_review(review_id, caller_user_id)
        if review.blind_mode:
            raise PermissionDeniedError(
                "Conflicts cannot be viewed while Blind Mode is ON. An Owner must turn Blind Mode OFF first.",
                code="blind_mode_active",
            )
        return find_stage_conflicts(
            self.db, review_id, stage, only_unresolved=only_unresolved
        )

    def get_inter_rater_stats(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        stage: ScreeningStage = ScreeningStage.TIAB,
        pilot_only: bool = False,
    ) -> InterRaterStatsResponse:
        """Compute pairwise % agreement and Cohen's Kappa (strictly blocked while `blind_mode == True`)."""
        review = self.get_review(review_id, caller_user_id)
        if review.blind_mode:
            raise PermissionDeniedError(
                "Inter-rater statistics (Cohen's Kappa) are hidden while Blind Mode is ON.",
                code="blind_mode_active",
            )
        return build_inter_rater_stats(self.db, review_id, stage, pilot_only=pilot_only)

    def resolve_conflict(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        stage: ScreeningStage,
        decision: Literal["include", "exclude", "maybe"],
        exclusion_reason: str | None = None,
    ) -> ArticleRecord:
        """
        Record final consensus decision on a conflicted (or pending) article.
        Requires `owner` role (`TOGGLE_BLIND_AND_RESOLVE`) and `blind_mode == False`.
        """
        self.auth.require_permission(
            review_id, caller_user_id, Permission.TOGGLE_BLIND_AND_RESOLVE
        )
        cleaned_reason = exclusion_reason.strip() if exclusion_reason else None
        if stage == ScreeningStage.FULLTEXT and decision == "maybe":
            raise ValidationError("Full-text consensus must be 'include' or 'exclude'.")
        if (
            stage == ScreeningStage.FULLTEXT
            and decision == "exclude"
            and not cleaned_reason
        ):
            raise ValidationError(
                "Full-text consensus exclusion requires an exclusion_reason for PRISMA 2020."
            )

        with self.db.connect() as conn:
            rev_row = conn.execute(
                "SELECT blind_mode FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert rev_row is not None
            if bool(rev_row["blind_mode"]):
                raise PermissionDeniedError(
                    "Turn Blind Mode OFF before resolving consensus conflicts.",
                    code="blind_mode_active",
                )

            art_row = conn.execute(
                "SELECT * FROM articles WHERE id = ? AND review_id = ?",
                (article_id, review_id),
            ).fetchone()
            if art_row is None:
                raise NotFoundError(
                    f"Article '{article_id}' not found in review '{review_id}'."
                )

            if stage == ScreeningStage.TIAB:
                new_stage = (
                    ArticleStage.FULLTEXT.value
                    if decision == "include"
                    else (
                        ArticleStage.EXCLUDED.value
                        if decision == "exclude"
                        else ArticleStage.SCREENING.value
                    )
                )
                conn.execute(
                    """
                    UPDATE articles
                    SET consensus_tiab = ?,
                        stage = ?,
                        consensus_exclusion_reason = ?
                    WHERE id = ?
                    """,
                    (
                        decision,
                        new_stage,
                        cleaned_reason if decision == "exclude" else None,
                        article_id,
                    ),
                )
            else:
                new_stage = (
                    ArticleStage.INCLUDED.value
                    if decision == "include"
                    else ArticleStage.EXCLUDED.value
                )
                conn.execute(
                    """
                    UPDATE articles
                    SET consensus_fulltext = ?,
                        stage = ?,
                        consensus_exclusion_reason = ?
                    WHERE id = ?
                    """,
                    (
                        decision,
                        new_stage,
                        cleaned_reason if decision == "exclude" else None,
                        article_id,
                    ),
                )

            self.db.record_audit(
                conn,
                action="conflict.resolved",
                target_type="article",
                target_id=article_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "stage": stage.value,
                    "consensus_decision": decision,
                    "exclusion_reason": cleaned_reason,
                },
            )
            updated = conn.execute(
                "SELECT * FROM articles WHERE id = ?", (article_id,)
            ).fetchone()
            assert updated is not None
            return row_to_article_record(updated)

    def mark_pdf_retrieval_status(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        pdf_status: PdfStatus,
    ) -> ArticleRecord:
        """Update `pdf_status` (e.g., marking a sought report `not_retrieved` for PRISMA 2020)."""
        self._require_curation_or_agent_member(review_id, caller_user_id)
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT id FROM articles WHERE id = ? AND review_id = ?",
                (article_id, review_id),
            ).fetchone()
            if row is None:
                raise NotFoundError(
                    f"Article '{article_id}' not found in review '{review_id}'."
                )
            conn.execute(
                "UPDATE articles SET pdf_status = ? WHERE id = ?",
                (pdf_status.value, article_id),
            )
            # Sync explicit fulltext_status for PRISMA 2020
            if pdf_status == PdfStatus.NOT_RETRIEVED:
                conn.execute(
                    "UPDATE articles SET fulltext_status = 'not_retrieved' WHERE id = ?",
                    (article_id,),
                )
            elif pdf_status == PdfStatus.UPLOADED:
                conn.execute(
                    "UPDATE articles SET fulltext_status = 'retrieved' WHERE id = ? AND fulltext_status NOT IN ('assessed', 'excluded', 'included')",
                    (article_id,),
                )
            self.db.record_audit(
                conn,
                action="article.pdf_status_updated",
                target_type="article",
                target_id=article_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={"pdf_status": pdf_status.value},
            )
            updated = conn.execute(
                "SELECT * FROM articles WHERE id = ?", (article_id,)
            ).fetchone()
            assert updated is not None
            rev_row = conn.execute(
                "SELECT blind_mode FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert rev_row is not None
            return self._redact_article_for_blind_mode(
                row_to_article_record(updated), bool(rev_row["blind_mode"])
            )

    def get_prisma_report(
        self, review_id: str, caller_user_id: str
    ) -> PrismaFlowReport:
        """Generate live PRISMA 2020 flow counts + Markdown summary."""
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        return build_prisma_2020_report(self.db, review_id)

    # -------------------------------------------------------------------------
    # Full-Text PDF, Bulk Match, Open Access, Extraction & Quality (Subtask 5)
    # -------------------------------------------------------------------------

    def upload_article_pdf(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        filename: str,
        pdf_bytes: bytes,
        source: PdfSource = PdfSource.UPLOAD,
    ) -> ArticlePdfInfo:
        """Attach a PDF to a specific article and extract paginated text via PyMuPDF."""
        self._require_curation_or_agent_member(review_id, caller_user_id)
        return attach_pdf_to_article(
            self.db,
            self.settings,
            review_id=review_id,
            article_id=article_id,
            filename=filename,
            pdf_bytes=pdf_bytes,
            source=source,
            actor_user_id=caller_user_id,
        )

    def bulk_upload_pdfs(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        files: list[tuple[str, bytes]],
    ) -> BulkPdfUploadReport:
        """Auto-match multiple uploaded PDFs by DOI/PMID/arXiv or fuzzy title and attach them."""
        self._require_curation_or_agent_member(review_id, caller_user_id)
        return bulk_match_and_attach_pdfs(
            self.db,
            self.settings,
            review_id=review_id,
            files=files,
            actor_user_id=caller_user_id,
        )

    def get_article_fulltext(
        self,
        article_id: str,
        caller_user_id: str,
        *,
        attachment_id: str | None = None,
        prefer_ocr: bool = True,
        pages: list[int] | None = None,
    ) -> ArticleFullTextResponse:
        """Return paginated plain text of an attached PDF (requires `VIEW_REVIEW`)."""
        art = self.get_article(article_id, caller_user_id)
        self.auth.require_permission(
            art.review_id, caller_user_id, Permission.VIEW_REVIEW
        )
        return read_article_fulltext(
            self.db,
            article_id,
            attachment_id=attachment_id,
            prefer_ocr=prefer_ocr,
            pages=pages,
        )

    def get_article_pdf_file(
        self,
        article_id: str,
        caller_user_id: str,
        *,
        attachment_id: str | None = None,
    ) -> tuple[Path, str, PdfSource, int]:
        """Return `(path, original_filename, source, page_count)` for PDF streaming."""
        art = self.get_article(article_id, caller_user_id)
        self.auth.require_permission(
            art.review_id, caller_user_id, Permission.VIEW_REVIEW
        )
        return get_article_pdf_file_info(
            self.db, article_id, attachment_id=attachment_id
        )

    # -------------------------------------------------------------------------
    # Advanced PDFs (Subtask 22): PDF-as-Reference, Multi-Attachments, OCR & Preview
    # -------------------------------------------------------------------------

    def inspect_pdf_as_reference(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        filename: str,
        pdf_bytes: bytes,
        http_client: Any = None,
    ) -> PdfReferenceSuggestion:
        """Inspect an uploaded PDF and stage a bibliographic reference suggestion for confirmation."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.IMPORT_AND_CURATE
        )
        return inspect_pdf_as_reference(
            self.db,
            self.settings,
            review_id=review_id,
            user_id=caller_user_id,
            filename=filename,
            pdf_bytes=pdf_bytes,
            http_client=http_client,
        )

    def confirm_pdf_as_reference(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        staging_id: str,
        article: ArticleInput | dict[str, Any],
        confirm: bool = True,
        attachment_type: AttachmentType = AttachmentType.PUBLISHED,
        source_name: str = "PDF Import",
    ) -> ConfirmPdfReferenceResult:
        """Confirm staged PDF suggestion and insert article + attachment into review."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.IMPORT_AND_CURATE
        )
        parsed_article = (
            article
            if isinstance(article, ArticleInput)
            else ArticleInput.model_validate(article)
        )
        return confirm_pdf_as_reference(
            self.db,
            self.settings,
            review_id=review_id,
            user_id=caller_user_id,
            staging_id=staging_id,
            article=parsed_article,
            confirm=confirm,
            attachment_type=attachment_type,
            source_name=source_name,
        )

    def preview_bulk_pdf_matches(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        files: list[tuple[str, bytes]],
    ) -> BulkPdfPreviewReport:
        """Validate, stage, and score bulk uploaded PDFs for manual review/confirmation."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        return preview_bulk_pdf_matches(
            self.db,
            self.settings,
            review_id=review_id,
            user_id=caller_user_id,
            files=files,
        )

    def confirm_bulk_pdf_matches(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        assignments: list[BulkPdfConfirmAssignment | dict[str, Any]],
    ) -> list[ArticleAttachmentInfo]:
        """Confirm reviewed bulk PDF assignments from staging."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        parsed = [
            a
            if isinstance(a, BulkPdfConfirmAssignment)
            else BulkPdfConfirmAssignment.model_validate(a)
            for a in assignments
        ]
        return confirm_bulk_pdf_matches(
            self.db,
            self.settings,
            review_id=review_id,
            user_id=caller_user_id,
            assignments=parsed,
        )

    def list_article_attachments(
        self,
        review_id: str,
        caller_user_id: str,
        article_id: str,
        *,
        include_inactive: bool = False,
    ) -> list[ArticleAttachmentInfo]:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.VIEW_REVIEW
        )
        return list_article_attachments(
            self.db, review_id, article_id, include_inactive=include_inactive
        )

    def add_article_attachment(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        filename: str,
        pdf_bytes: bytes,
        attachment_type: AttachmentType = AttachmentType.PUBLISHED,
        is_primary: bool | None = None,
        source: PdfSource = PdfSource.UPLOAD,
    ) -> ArticleAttachmentInfo:
        self._require_curation_or_agent_member(review_id, caller_user_id)
        return add_article_attachment(
            self.db,
            self.settings,
            review_id=review_id,
            article_id=article_id,
            filename=filename,
            pdf_bytes=pdf_bytes,
            attachment_type=attachment_type,
            source=source,
            is_primary=is_primary,
            actor_user_id=caller_user_id,
        )

    def set_primary_attachment(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        attachment_id: str,
    ) -> ArticleAttachmentInfo:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        return set_primary_attachment(
            self.db,
            review_id=review_id,
            article_id=article_id,
            attachment_id=attachment_id,
            actor_user_id=caller_user_id,
        )

    def replace_article_attachment(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        attachment_id: str,
        filename: str,
        pdf_bytes: bytes,
        source: PdfSource = PdfSource.UPLOAD,
    ) -> ArticleAttachmentInfo:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        return replace_article_attachment(
            self.db,
            self.settings,
            review_id=review_id,
            article_id=article_id,
            attachment_id=attachment_id,
            filename=filename,
            pdf_bytes=pdf_bytes,
            source=source,
            actor_user_id=caller_user_id,
        )

    def remove_article_attachment(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        attachment_id: str,
        reason: str = "",
    ) -> ArticleAttachmentInfo:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        return remove_article_attachment(
            self.db,
            review_id=review_id,
            article_id=article_id,
            attachment_id=attachment_id,
            reason=reason,
            actor_user_id=caller_user_id,
        )

    def run_ocr_on_attachment(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        attachment_id: str,
        ocr_fn: Any = None,
        provider_name: str | None = None,
    ) -> OcrRunResult:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        return run_ocr_on_attachment(
            self.db,
            review_id=review_id,
            article_id=article_id,
            attachment_id=attachment_id,
            actor_user_id=caller_user_id,
            ocr_fn=ocr_fn,
            provider_name=provider_name,
        )

    def locate_evidence_quote(
        self, article_id: str, caller_user_id: str, *, quote: str
    ) -> EvidenceLocationMatch:
        """Locate the 1-based PDF page containing `quote` (*Click-to-Evidence* support)."""
        art = self.get_article(article_id, caller_user_id)
        self.auth.require_permission(
            art.review_id, caller_user_id, Permission.VIEW_REVIEW
        )
        return locate_quote_for_article(self.db, article_id, quote)

    def fetch_open_access_pdfs(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_ids: list[str] | None = None,
        unpaywall_email: str = "crivo@open-slr.org",
        http_client: Any = None,
    ) -> OpenAccessFetchReport:
        """Automatically retrieve free Open Access PDFs across arXiv, Unpaywall, OpenAlex, and Europe PMC."""
        self._require_curation_or_agent_member(review_id, caller_user_id)
        return fetch_open_access_pdfs_for_review(
            self.db,
            self.settings,
            review_id=review_id,
            article_ids=article_ids,
            unpaywall_email=unpaywall_email,
            http_client=http_client,
            actor_user_id=caller_user_id,
        )

    def get_extraction_schema(
        self, review_id: str, caller_user_id: str
    ) -> ExtractionSchemaRecord | None:
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        return get_review_extraction_schema(self.db, review_id)

    def save_extraction_schema(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        fields: list[ExtractionFieldDef | dict[str, Any]],
        allow_breaking_removal: bool = True,
    ) -> ExtractionSchemaRecord:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.EDIT_PROTOCOL
        )
        return save_review_extraction_schema(
            self.db,
            review_id,
            fields=fields,
            actor_user_id=caller_user_id,
            allow_breaking_removal=allow_breaking_removal,
        )

    def list_extraction_schema_history(
        self, review_id: str, caller_user_id: str
    ) -> list[ExtractionSchemaRecord]:
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        return list_extraction_schema_snapshots(self.db, review_id)

    def enroll_extraction_articles(
        self,
        review_id: str,
        caller_user_id: str,
        req: ExtractionEnrollRequest | dict[str, Any],
    ) -> ExtractionEnrollResult:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        parsed = (
            req
            if isinstance(req, ExtractionEnrollRequest)
            else ExtractionEnrollRequest.model_validate(req)
        )
        review = self.get_review(review_id, caller_user_id)
        return enroll_articles_for_extraction(
            self.db,
            review_id=review_id,
            caller_user_id=caller_user_id,
            req=parsed,
            blind_mode=review.blind_mode,
        )

    def remove_extraction_enrollment(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
    ) -> ExtractionEnrollmentItem:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        return remove_extraction_enrollment(
            self.db,
            review_id=review_id,
            article_id=article_id,
            caller_user_id=caller_user_id,
        )

    def list_extraction_queue(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        status_filter: Literal["all", "not_started", "in_progress", "completed"] = "all",
        search: str = "",
        limit: int = 50,
        offset: int = 0,
    ) -> PaginatedExtractionQueue:
        review = self.get_review(review_id, caller_user_id)
        return list_extraction_queue(
            self.db,
            review_id=review_id,
            caller_user_id=caller_user_id,
            blind_mode=review.blind_mode,
            status_filter=status_filter,
            search=search,
            limit=limit,
            offset=offset,
        )

    def get_extraction_progress(
        self, review_id: str, caller_user_id: str
    ) -> ExtractionProgressReport:
        review = self.get_review(review_id, caller_user_id)
        return get_extraction_progress(
            self.db,
            review_id=review_id,
            caller_user_id=caller_user_id,
            blind_mode=review.blind_mode,
        )

    def apply_extraction_templates(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        templates: list[ExtractionTemplateId | str],
        append_to_existing: bool = False,
    ) -> ExtractionSchemaRecord:
        """Apply 1-click extraction/quality templates (`slr_matrix`, `kitchenham_qa`, `cochrane_rob2`, `newcastle_ottawa`)."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.EDIT_PROTOCOL
        )
        return apply_templates_to_review(
            self.db,
            review_id,
            templates=templates,
            append_to_existing=append_to_existing,
            actor_user_id=caller_user_id,
        )

    def submit_extraction(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        values: dict[str, Any],
        mark_completed: bool = False,
    ) -> ExtractionRecord:
        """Submit blind-isolated structured data extraction + quality scores for `caller_user_id`."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        return upsert_extraction_record(
            self.db,
            review_id=review_id,
            article_id=article_id,
            user_id=caller_user_id,
            values=values,
            is_consensus=False,
            mark_completed=mark_completed,
        )

    def save_consensus_extraction(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        values: dict[str, Any],
        mark_completed: bool = False,
    ) -> ExtractionRecord:
        """Save final consolidated consensus extraction (requires `owner` role and `blind_mode == False`)."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.TOGGLE_BLIND_AND_RESOLVE
        )
        review = self.get_review(review_id, caller_user_id)
        if review.blind_mode:
            raise PermissionDeniedError(
                "Turn Blind Mode OFF before consolidating consensus extractions.",
                code="blind_mode_active",
            )
        return upsert_extraction_record(
            self.db,
            review_id=review_id,
            article_id=article_id,
            user_id=caller_user_id,
            values=values,
            is_consensus=True,
            mark_completed=mark_completed,
        )

    def get_article_extractions(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
    ) -> ArticleExtractionsView:
        """Return blind-aware extractions for an article (hiding peer & consensus rows while `blind_mode == True`)."""
        review = self.get_review(review_id, caller_user_id)
        return build_article_extractions_view(
            self.db,
            review_id=review_id,
            article_id=article_id,
            caller_user_id=caller_user_id,
            blind_mode=review.blind_mode,
        )

    def export_extraction_matrix(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        export_format: Literal["csv", "json"] = "csv",
        consensus_only: bool = False,
    ) -> str:
        """Export structured Data Extraction + Quality matrix in `.csv` or `.json` (strictly Blind-safe)."""
        review = self.get_review(review_id, caller_user_id)
        if review.blind_mode and consensus_only:
            raise PermissionDeniedError(
                "Consensus matrix export is unavailable while Blind Mode is ON.",
                code="blind_mode_active",
            )
        return render_extraction_matrix_export(
            self.db,
            review_id=review_id,
            caller_user_id=caller_user_id,
            blind_mode=review.blind_mode,
            export_format=export_format,
            consensus_only=consensus_only,
        )

    # -------------------------------------------------------------------------
    # Snowballing (OpenAlex), Quorum/Tie-Breaker, Pilot Sample, PRISMA-S & Backup (Subtask 5B)
    # -------------------------------------------------------------------------

    def update_required_reviewers(
        self,
        review_id: str,
        caller_user_id: str,
        required_reviewers: int,
    ) -> ReviewDetail:
        """Update review consensus quorum (`required_reviewers >= 1`), restricted to Owner and Review Admin."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.MANAGE_REVIEW_LIFECYCLE
        )
        if required_reviewers < 1 or required_reviewers > 20:
            raise ValidationError("required_reviewers must be between 1 and 20.")

        with self.db.connect() as conn:
            rev_row = conn.execute(
                "SELECT blind_mode, required_reviewers FROM reviews WHERE id = ?",
                (review_id,),
            ).fetchone()
            assert rev_row is not None
            previous = int(rev_row["required_reviewers"])
            now = utc_now_iso()
            conn.execute(
                "UPDATE reviews SET required_reviewers = ?, updated_at = ? WHERE id = ?",
                (required_reviewers, now, review_id),
            )
            if not bool(rev_row["blind_mode"]):
                self._recalculate_consensus_in_tx(conn, review_id)
            self.db.record_audit(
                conn,
                action="review.quorum_updated",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "previous": previous,
                    "required_reviewers": required_reviewers,
                },
            )
        return self.get_review(review_id, caller_user_id)

    def resolve_conflict_by_tie_breaker(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        stage: ScreeningStage,
        exclusion_reason: str | None = None,
    ) -> ArticleRecord:
        """
        Resolve an open conflict by majority vote across reviewers (e.g., 3rd Reviewer Tie-Breaker).
        Requires `owner` role and `blind_mode == False`.
        Maybe votes are ignored — only include/exclude count toward the majority.
        """
        self.auth.require_permission(
            review_id, caller_user_id, Permission.TOGGLE_BLIND_AND_RESOLVE
        )
        review = self.get_review(review_id, caller_user_id)
        if review.blind_mode:
            raise PermissionDeniedError(
                "Turn Blind Mode OFF before resolving conflicts by majority tie-breaker.",
                code="blind_mode_active",
            )

        with self.db.connect() as conn:
            votes = conn.execute(
                """
                SELECT decision, exclusion_reason
                FROM screening_decisions
                WHERE article_id = ? AND review_id = ? AND stage = ?
                """,
                (article_id, review_id, stage.value),
            ).fetchall()
            if not votes:
                raise NotFoundError(
                    f"No votes found for article '{article_id}' in stage '{stage.value}'."
                )

            # Maybe é ignorado — apenas include/exclude contam para a maioria
            final_votes = [
                v for v in votes if str(v["decision"]) in ("include", "exclude")
            ]
            if not final_votes:
                raise ValidationError(
                    "No final (include/exclude) votes to resolve by tie-breaker."
                )

            counts: dict[str, int] = {}
            reasons: list[str] = []
            for v in final_votes:
                dec = str(v["decision"])
                counts[dec] = counts.get(dec, 0) + 1
                if v["exclusion_reason"]:
                    reasons.append(str(v["exclusion_reason"]))

            ordered = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
            if len(ordered) > 1 and ordered[0][1] == ordered[1][1]:
                raise ValidationError(
                    f"Votes are still tied ({counts}). A 3rd reviewer or manual owner resolution is required."
                )

            winner = ordered[0][0]
            if stage == ScreeningStage.FULLTEXT and winner == "maybe":
                raise ValidationError("Full-text tie-breaker cannot resolve to 'maybe'.")

            effective_reason = exclusion_reason or (reasons[0] if reasons else None)
            if winner == "exclude" and stage == ScreeningStage.FULLTEXT and not effective_reason:
                effective_reason = "Excluded by majority tie-breaker"

        return self.resolve_conflict(
            review_id,
            caller_user_id,
            article_id=article_id,
            stage=stage,
            decision=winner,  # type: ignore[arg-type]
            exclusion_reason=effective_reason,
        )

    def draw_calibration_sample(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        sample_size: int = 20,
        seed: int = 42,
        reset: bool = False,
    ) -> CalibrationSampleReport:
        """
        Reproducibly draw a Pilot Calibration Sample (`is_pilot = 1`) from active non-duplicate articles
        so teams can measure pilot Cohen's Kappa before screening the entire corpus.
        """
        self.auth.require_permission(
            review_id, caller_user_id, Permission.EDIT_PROTOCOL
        )
        if sample_size < 1 or sample_size > 500:
            raise ValidationError("sample_size must be between 1 and 500.")

        with self.db.connect() as conn:
            if reset:
                conn.execute(
                    "UPDATE articles SET is_pilot = 0 WHERE review_id = ?",
                    (review_id,),
                )

            existing_pilots = conn.execute(
                """
                SELECT id FROM articles
                WHERE review_id = ? AND dedup_status != 'resolved_duplicate' AND COALESCE(record_status, 'active') = 'active' AND is_pilot = 1
                ORDER BY created_at ASC, id ASC
                """,
                (review_id,),
            ).fetchall()

            if existing_pilots and not reset:
                pilot_ids = [str(r["id"]) for r in existing_pilots]
            else:
                pool_rows = conn.execute(
                    """
                    SELECT id FROM articles
                    WHERE review_id = ? AND dedup_status != 'resolved_duplicate' AND COALESCE(record_status, 'active') = 'active'
                    ORDER BY id ASC
                    """,
                    (review_id,),
                ).fetchall()
                pool_ids = [str(r["id"]) for r in pool_rows]
                if not pool_ids:
                    raise ValidationError("Cannot draw a pilot sample on an empty review.")
                k = min(sample_size, len(pool_ids))
                rng = random.Random(seed)
                pilot_ids = rng.sample(pool_ids, k)
                placeholders = ",".join("?" for _ in pilot_ids)
                conn.execute(
                    f"UPDATE articles SET is_pilot = 1 WHERE id IN ({placeholders})",
                    pilot_ids,
                )
                self.db.record_audit(
                    conn,
                    action="review.calibration_sample_drawn",
                    target_type="review",
                    target_id=review_id,
                    user_id=caller_user_id,
                    review_id=review_id,
                    details={"seed": seed, "sample_size": len(pilot_ids), "reset": reset},
                )

        return CalibrationSampleReport(
            review_id=review_id,
            seed=seed,
            sample_size_requested=sample_size,
            pilot_articles_count=len(pilot_ids),
            pilot_article_ids=pilot_ids,
        )

    def run_snowballing(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        seed_article_ids: list[str] | None = None,
        direction: SnowballDirection = SnowballDirection.BOTH,
        max_per_direction: int = 50,
        auto_resolve_duplicates: bool = True,
        http_client: Any = None,
    ) -> SnowballReport:
        """
        Execute backward/forward Snowballing via OpenAlex from included (or explicitly selected)
        seed articles, importing candidates as a `citation_searching` Search Batch and deduplicating.
        """
        self._require_curation_or_agent_member(review_id, caller_user_id)
        with self.db.connect() as conn:
            if seed_article_ids:
                placeholders = ",".join("?" for _ in seed_article_ids)
                seed_rows = conn.execute(
                    f"""
                    SELECT id, title, doi, pmid
                    FROM articles
                    WHERE review_id = ? AND dedup_status != 'resolved_duplicate' AND COALESCE(record_status, 'active') = 'active' AND id IN ({placeholders})
                    """,
                    [review_id, *seed_article_ids],
                ).fetchall()
            else:
                seed_rows = conn.execute(
                    """
                    SELECT id, title, doi, pmid
                    FROM articles
                    WHERE review_id = ? AND dedup_status != 'resolved_duplicate' AND COALESCE(record_status, 'active') = 'active' AND stage = 'included'
                    ORDER BY created_at ASC
                    """,
                    (review_id,),
                ).fetchall()

        if not seed_rows:
            raise ValidationError(
                "No seed or included articles available for Snowballing."
            )

        seeds = [dict(r) for r in seed_rows]
        resolved_seeds, candidates = collect_snowball_candidates(
            seeds,
            direction=direction,
            max_per_direction=max_per_direction,
            http_client=http_client,
        )
        if not candidates:
            return SnowballReport(
                review_id=review_id,
                direction=direction,
                seed_articles_count=len(seeds),
                seeds_resolved_in_openalex=resolved_seeds,
                candidates_fetched=0,
                batch_id=None,
                imported_count=0,
                duplicates_flagged_or_resolved=0,
            )

        batch_res = self._persist_batch_and_articles(
            review_id=review_id,
            caller_user_id=caller_user_id,
            source_name=f"OpenAlex Snowballing ({direction.value})",
            source_type=BatchSourceType.CITATION_SEARCHING,
            search_query=f"snowball:{direction.value} seeds={len(seeds)}",
            filename="openalex_snowball.json",
            file_format=ReferenceFormat.MCP,
            items=candidates,
            skipped_empty_count=0,
            run_dedup=True,
            auto_resolve_duplicates=auto_resolve_duplicates,
            auto_resolve_threshold=0.98,
            metadata=SearchBatchMetadataInput(
                searched_at=utc_now_iso(),
                platform_interface="OpenAlex REST API",
            ),
            snowball_direction=direction.value,
            snowball_seed_count=len(seeds),
            snowball_provider="OpenAlex",
        )
        dups_found = 0
        if batch_res.deduplication:
            dups_found = (
                batch_res.deduplication.auto_resolved_count
                + batch_res.deduplication.pending_duplicates_count
            )

        return SnowballReport(
            review_id=review_id,
            direction=direction,
            seed_articles_count=len(seeds),
            seeds_resolved_in_openalex=resolved_seeds,
            candidates_fetched=len(candidates),
            batch_id=batch_res.batch.id,
            imported_count=batch_res.imported_count,
            duplicates_flagged_or_resolved=dups_found,
        )

    def get_prisma_s_appendix(
        self, review_id: str, caller_user_id: str
    ) -> PrismaSAppendix:
        """Generate PRISMA-S Search Strategy Appendix (JSON, Markdown table, and CSV)."""
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        return build_prisma_s_appendix(self.db, review_id)

    def get_review_progress(
        self, review_id: str, caller_user_id: str
    ) -> ReviewProgressReport:
        role = self.auth.require_permission(
            review_id, caller_user_id, Permission.VIEW_REVIEW
        )
        return build_review_progress_report(
            self.db,
            review_id,
            caller_user_id=caller_user_id,
            caller_role=role,
        )

    def update_batch_metadata(
        self,
        review_id: str,
        caller_user_id: str,
        batch_id: str,
        payload: SearchBatchMetadataInput | dict[str, Any],
    ) -> SearchBatchInfo:
        """Edit PRISMA-S reproducibility metadata on an existing Search Batch without touching imported_at."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.IMPORT_AND_CURATE
        )
        meta = (
            payload
            if isinstance(payload, SearchBatchMetadataInput)
            else SearchBatchMetadataInput.model_validate(payload)
        )
        updates: dict[str, Any] = {}
        if meta.source_name is not None:
            updates["source_name"] = meta.source_name.strip() or "Unspecified Source"
        if meta.source_type is not None:
            updates["source_type"] = meta.source_type.value
        if meta.search_query is not None:
            updates["search_query"] = meta.search_query
        for attr in (
            "searched_at",
            "search_timezone",
            "platform_interface",
            "collection_index",
            "date_coverage_start",
            "date_coverage_end",
            "language_filters",
            "limits_filters",
            "database_total_reported",
            "peer_reviewed_by",
            "peer_review_notes",
            "prior_work_reuse",
            "notes",
        ):
            val = getattr(meta, attr)
            if val is not None:
                updates[attr] = val
        if meta.is_update_search is not None:
            updates["is_update_search"] = 1 if meta.is_update_search else 0

        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM search_batches WHERE id = ? AND review_id = ?",
                (batch_id, review_id),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Search batch '{batch_id}' not found in review.")
            if updates:
                set_clause = ", ".join(f"{col} = ?" for col in updates)
                conn.execute(
                    f"UPDATE search_batches SET {set_clause} WHERE id = ? AND review_id = ?",
                    (*updates.values(), batch_id, review_id),
                )
                self.db.record_audit(
                    conn,
                    review_id=review_id,
                    user_id=caller_user_id,
                    action="search_batch.metadata.updated",
                    target_type="search_batch",
                    target_id=batch_id,
                    details={"updated_fields": sorted(updates.keys())},
                )
        batches = self.list_search_batches(review_id, caller_user_id, include_deleted=True)
        for b in batches:
            if b.id == batch_id:
                return b
        raise NotFoundError(f"Search batch '{batch_id}' not found.")

    def get_prisma_s_checklist(
        self, review_id: str, caller_user_id: str
    ) -> list[PrismaSChecklistItem]:
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        return get_prisma_s_checklist(self.db, review_id)

    def update_prisma_s_checklist(
        self,
        review_id: str,
        caller_user_id: str,
        req: PrismaSChecklistUpdateRequest | dict[str, Any],
    ) -> list[PrismaSChecklistItem]:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.EDIT_PROTOCOL
        )
        parsed = (
            req
            if isinstance(req, PrismaSChecklistUpdateRequest)
            else PrismaSChecklistUpdateRequest.model_validate(req)
        )
        try:
            items = update_prisma_s_checklist(
                self.db, review_id, caller_user_id, parsed.items
            )
        except ValueError as exc:
            raise ValidationError(str(exc), code="prisma_s_checklist_error") from exc
        with self.db.connect() as conn:
            self.db.record_audit(
                conn,
                review_id=review_id,
                user_id=caller_user_id,
                action="prisma_s.checklist.updated",
                target_type="review",
                target_id=review_id,
                details={"updated_items": [u.item_number for u in parsed.items]},
            )
        return items

    def export_review_backup(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        archive_format: Literal["json", "zip"] = "zip",
    ) -> str | bytes:
        """Export full portable review backup as `.crivo.json` (str) or `.zip` (bytes with PDFs)."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.MANAGE_REVIEW_LIFECYCLE
        )
        review = self.get_review(review_id, caller_user_id)
        if review.blind_mode:
            raise PermissionDeniedError(
                "Full review backup export is blocked while True Blind Mode is active to prevent peer vote leakage.",
                code="blind_mode_active",
            )
        if archive_format == "json":
            return export_review_backup_json(self.db, review_id)
        return export_review_backup_zip(self.db, review_id)

    def restore_review_backup(
        self,
        caller_user_id: str,
        *,
        raw_bytes: bytes,
        title_override: str | None = None,
    ) -> ReviewBackupSummary:
        """Restore a portable `.crivo.json` or `.zip` review backup under `caller_user_id`."""
        caller = self.auth.get_user_by_id(caller_user_id)
        if caller.is_system_agent:
            raise ValidationError("System AI agents cannot restore review backups.")
        return restore_review_backup_bytes(
            self.db,
            self.settings,
            self.auth,
            caller_user_id=caller_user_id,
            raw_bytes=raw_bytes,
            title_override=title_override,
        )

    def list_review_audit_logs(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        limit: int = 100,
    ) -> list[AuditLogEntry]:
        """Return chronological audit trail entries for a review, redacting peer judgments while Blind Mode is ON."""
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        review = self.get_review(review_id, caller_user_id)
        entries = self.db.list_audit_logs(review_id=review_id, limit=limit)
        if not review.blind_mode:
            return entries
        sensitive_prefixes = ("screening.", "extraction.", "rob.", "ai.reviewer_")
        redacted: list[AuditLogEntry] = []
        for entry in entries:
            if entry.user_id != caller_user_id and any(
                entry.action.startswith(p) for p in sensitive_prefixes
            ):
                redacted.append(
                    entry.model_copy(
                        update={
                            "user_id": None,
                            "details": {"blind_redacted": True},
                        }
                    )
                )
            else:
                redacted.append(entry)
        return redacted

    # -------------------------------------------------------------------------
    # Personal My Library (Subtask 21)
    # -------------------------------------------------------------------------

    def get_library_quota(self, caller_user_id: str) -> LibraryQuotaInfo:
        self.auth.get_user_by_id(caller_user_id)
        return library_mod.get_library_quota(self.db, self.settings, caller_user_id)

    def upload_library_file(
        self,
        caller_user_id: str,
        *,
        filename: str,
        pdf_bytes: bytes,
        display_name: str | None = None,
        allow_duplicate: bool = False,
    ) -> LibraryUploadResult:
        caller = self.auth.get_user_by_id(caller_user_id)
        if caller.is_system_agent:
            raise ValidationError("System AI agents cannot maintain a personal My Library.")
        return library_mod.upload_library_file(
            self.db,
            self.settings,
            user_id=caller_user_id,
            filename=filename,
            pdf_bytes=pdf_bytes,
            display_name=display_name,
            allow_duplicate=allow_duplicate,
        )

    def list_library_files(
        self,
        caller_user_id: str,
        *,
        search: str = "",
        limit: int = 200,
        offset: int = 0,
    ) -> list[LibraryFileRecord]:
        self.auth.get_user_by_id(caller_user_id)
        return library_mod.list_library_files(
            self.db,
            user_id=caller_user_id,
            search=search,
            limit=limit,
            offset=offset,
        )

    def get_library_file(self, caller_user_id: str, file_id: str) -> LibraryFileRecord:
        self.auth.get_user_by_id(caller_user_id)
        return library_mod.get_library_file(self.db, user_id=caller_user_id, file_id=file_id)

    def get_library_file_path(
        self, caller_user_id: str, file_id: str
    ) -> tuple[Path, str]:
        self.auth.get_user_by_id(caller_user_id)
        return library_mod.get_library_file_path(
            self.db, self.settings, user_id=caller_user_id, file_id=file_id
        )

    def rename_library_file(
        self, caller_user_id: str, file_id: str, display_name: str
    ) -> LibraryFileRecord:
        self.auth.get_user_by_id(caller_user_id)
        return library_mod.rename_library_file(
            self.db, user_id=caller_user_id, file_id=file_id, display_name=display_name
        )

    def preview_library_file_deletion(
        self, caller_user_id: str, file_id: str
    ) -> LibraryDeletePreview:
        self.auth.get_user_by_id(caller_user_id)
        return library_mod.preview_library_file_deletion(
            self.db, user_id=caller_user_id, file_id=file_id
        )

    def delete_library_file(
        self, caller_user_id: str, file_id: str, *, force: bool = False
    ) -> dict[str, Any]:
        self.auth.get_user_by_id(caller_user_id)
        return library_mod.delete_library_file(
            self.db, self.settings, user_id=caller_user_id, file_id=file_id, force=force
        )

    def attach_library_file_to_article(
        self,
        caller_user_id: str,
        *,
        file_id: str,
        review_id: str,
        article_id: str,
    ) -> ArticlePdfInfo:
        self.auth.get_user_by_id(caller_user_id)
        return library_mod.attach_library_file_to_article(
            self.db,
            self.settings,
            self.auth,
            user_id=caller_user_id,
            file_id=file_id,
            review_id=review_id,
            article_id=article_id,
        )

    def detach_article_pdf(
        self,
        review_id: str,
        caller_user_id: str,
        article_id: str,
    ) -> dict[str, Any]:
        self.auth.get_user_by_id(caller_user_id)
        return library_mod.detach_article_pdf(
            self.db,
            self.auth,
            user_id=caller_user_id,
            review_id=review_id,
            article_id=article_id,
        )

    def bulk_attach_library_files_to_review(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        file_ids: list[str] | None = None,
    ) -> BulkLibraryAttachReport:
        self.auth.get_user_by_id(caller_user_id)
        return library_mod.bulk_attach_library_files_to_review(
            self.db,
            self.settings,
            self.auth,
            user_id=caller_user_id,
            review_id=review_id,
            file_ids=file_ids,
        )

    def create_library_item(
        self,
        caller_user_id: str,
        req: LibraryItemCreateRequest | dict[str, Any],
    ) -> LibraryItemRecord:
        self.auth.get_user_by_id(caller_user_id)
        parsed = (
            req
            if isinstance(req, LibraryItemCreateRequest)
            else LibraryItemCreateRequest.model_validate(req)
        )
        return library_mod.create_library_item(self.db, user_id=caller_user_id, req=parsed)

    def list_library_items(
        self,
        caller_user_id: str,
        *,
        search: str = "",
        limit: int = 200,
        offset: int = 0,
    ) -> list[LibraryItemRecord]:
        self.auth.get_user_by_id(caller_user_id)
        return library_mod.list_library_items(
            self.db,
            user_id=caller_user_id,
            search=search,
            limit=limit,
            offset=offset,
        )

    def delete_library_item(self, caller_user_id: str, item_id: str) -> dict[str, Any]:
        self.auth.get_user_by_id(caller_user_id)
        return library_mod.delete_library_item(
            self.db, user_id=caller_user_id, item_id=item_id
        )

    # -------------------------------------------------------------------------
    # Independent Risk of Bias (RoB 2, MMAT, NOS)
    # -------------------------------------------------------------------------

    def list_rob_instruments(self) -> list[RobInstrumentSpec]:
        return rob_mod.list_rob_instruments()

    def list_review_rob_summary(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        instrument_key: RobInstrumentKey | None = None,
    ) -> list[RobSummaryItem]:
        review = self.get_review(review_id, caller_user_id)
        with self.db.connect() as conn:
            return rob_mod.list_review_rob_summary(
                conn,
                review_id=review_id,
                requester_id=caller_user_id,
                blind_mode=review.blind_mode,
                instrument_key=instrument_key,
            )

    def _require_active_article(self, review_id: str, article_id: str) -> None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT id FROM articles WHERE id = ? AND review_id = ? AND record_status = 'active'",
                (article_id, review_id),
            ).fetchone()
        if row is None:
            raise NotFoundError(f"Active article '{article_id}' not found in review.")

    def get_article_rob(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        instrument_key: RobInstrumentKey,
        outcome_label: str = "",
    ) -> ArticleRobView:
        review = self.get_review(review_id, caller_user_id)
        self._require_active_article(review_id, article_id)
        with self.db.connect() as conn:
            return rob_mod.get_article_rob_view(
                conn,
                review_id=review_id,
                article_id=article_id,
                instrument_key=instrument_key,
                outcome_label=outcome_label,
                requester_id=caller_user_id,
                blind_mode=review.blind_mode,
            )

    def submit_rob_assessment(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        payload: RobSubmitRequest | dict[str, Any],
    ) -> RobAssessmentRecord:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        self._require_active_article(review_id, article_id)
        req = (
            payload
            if isinstance(payload, RobSubmitRequest)
            else RobSubmitRequest.model_validate(payload)
        )
        try:
            with self.db.connect() as conn:
                record = rob_mod.save_rob_assessment(
                    conn,
                    review_id=review_id,
                    article_id=article_id,
                    assessor_id=caller_user_id,
                    req=req,
                    is_consensus=False,
                )
                self.db.record_audit(
                    conn,
                    review_id=review_id,
                    user_id=caller_user_id,
                    action="rob.assessment.saved",
                    target_type="rob_assessment",
                    target_id=record.id,
                    details={
                        "article_id": article_id,
                        "instrument_key": record.instrument_key,
                        "instrument_version_id": record.instrument_version_id,
                        "outcome_label": record.outcome_label,
                        "status": record.status,
                        "suggested_overall_judgment": record.suggested_overall_judgment,
                        "final_overall_judgment": record.final_overall_judgment,
                    },
                )
        except ValueError as exc:
            raise ValidationError(str(exc), code="rob_validation_error") from exc
        return record

    def save_rob_consolidation(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        article_id: str,
        payload: RobSubmitRequest | dict[str, Any],
    ) -> RobAssessmentRecord:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.TOGGLE_BLIND_AND_RESOLVE
        )
        review = self.get_review(review_id, caller_user_id)
        if review.blind_mode:
            raise PermissionDeniedError(
                "Turn Blind Mode OFF before consolidating Risk of Bias assessments.",
                code="blind_mode_active",
            )
        self._require_active_article(review_id, article_id)
        req = (
            payload
            if isinstance(payload, RobSubmitRequest)
            else RobSubmitRequest.model_validate(payload)
        )
        try:
            with self.db.connect() as conn:
                record = rob_mod.save_rob_assessment(
                    conn,
                    review_id=review_id,
                    article_id=article_id,
                    assessor_id=caller_user_id,
                    req=req,
                    is_consensus=True,
                )
                self.db.record_audit(
                    conn,
                    review_id=review_id,
                    user_id=caller_user_id,
                    action="rob.consensus.saved",
                    target_type="rob_assessment",
                    target_id=record.id,
                    details={
                        "article_id": article_id,
                        "instrument_key": record.instrument_key,
                        "instrument_version_id": record.instrument_version_id,
                        "outcome_label": record.outcome_label,
                        "status": record.status,
                        "final_overall_judgment": record.final_overall_judgment,
                    },
                )
        except ValueError as exc:
            raise ValidationError(str(exc), code="rob_validation_error") from exc
        return record

    def export_rob_assessments(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        fmt: Literal["csv", "json"] = "csv",
        instrument_key: RobInstrumentKey | None = None,
        consensus_only: bool = False,
    ) -> RobExportResult:
        review = self.get_review(review_id, caller_user_id)
        try:
            with self.db.connect() as conn:
                return rob_mod.export_rob_assessments(
                    conn,
                    review_id=review_id,
                    requester_id=caller_user_id,
                    blind_mode=review.blind_mode,
                    fmt=fmt,
                    instrument_key=instrument_key,
                    consensus_only=consensus_only,
                )
        except ValueError as exc:
            raise ValidationError(str(exc), code="rob_export_error") from exc

    # -------------------------------------------------------------------------
    # Scientific Export Center, Screening Report & Audit ZIP (Subtask 25)
    # -------------------------------------------------------------------------

    def preview_export_scope(
        self,
        review_id: str,
        caller_user_id: str,
        req: export_mod.ExportCenterRequest | dict[str, Any] | None = None,
    ) -> export_mod.ExportScopePreview:
        review = self.get_review(review_id, caller_user_id)
        parsed = (
            req
            if isinstance(req, export_mod.ExportCenterRequest)
            else export_mod.ExportCenterRequest.model_validate(req or {})
        )
        with self.db.connect() as conn:
            return export_mod.preview_export_scope(
                conn,
                review_id=review_id,
                requester_id=caller_user_id,
                blind_mode=review.blind_mode,
                req=parsed,
            )

    def export_scoped_references(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        fmt: Literal["ris", "bib", "enw", "csv"],
        req: export_mod.ExportCenterRequest | dict[str, Any] | None = None,
    ) -> str:
        self.get_review(review_id, caller_user_id)
        parsed = (
            req
            if isinstance(req, export_mod.ExportCenterRequest)
            else export_mod.ExportCenterRequest.model_validate(req or {})
        )
        with self.db.connect() as conn:
            return export_mod.export_filtered_references(
                conn,
                review_id=review_id,
                fmt=fmt,
                req=parsed,
            )

    def export_screening_report(
        self,
        review_id: str,
        caller_user_id: str,
        req: export_mod.ExportCenterRequest | dict[str, Any] | None = None,
    ) -> str:
        review = self.get_review(review_id, caller_user_id)
        parsed = (
            req
            if isinstance(req, export_mod.ExportCenterRequest)
            else export_mod.ExportCenterRequest.model_validate(req or {})
        )
        with self.db.connect() as conn:
            return export_mod.export_screening_report_csv(
                conn,
                review_id=review_id,
                requester_id=caller_user_id,
                blind_mode=review.blind_mode,
                req=parsed,
            )

    def export_deleted_duplicates(
        self,
        review_id: str,
        caller_user_id: str,
    ) -> str:
        self.get_review(review_id, caller_user_id)
        with self.db.connect() as conn:
            return export_mod.export_deleted_duplicates_csv(conn, review_id=review_id)

    def export_full_audit_log(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        fmt: Literal["csv", "json"] = "json",
    ) -> str:
        review = self.get_review(review_id, caller_user_id)
        with self.db.connect() as conn:
            return export_mod.export_full_audit_log(
                conn,
                review_id=review_id,
                requester_id=caller_user_id,
                blind_mode=review.blind_mode,
                fmt=fmt,
            )

    def export_scientific_zip(
        self,
        review_id: str,
        caller_user_id: str,
        req: export_mod.ExportCenterRequest | dict[str, Any] | None = None,
    ) -> bytes:
        review = self.get_review(review_id, caller_user_id)
        parsed = (
            req
            if isinstance(req, export_mod.ExportCenterRequest)
            else export_mod.ExportCenterRequest.model_validate(req or {})
        )
        return export_mod.export_scientific_zip_bytes(
            self.db,
            review_id=review_id,
            requester_id=caller_user_id,
            blind_mode=review.blind_mode,
            req=parsed,
        )

    # -------------------------------------------------------------------------
    # ResearchPilot Integrated AI Suite (Subtask 29 / Issue #31)
    # -------------------------------------------------------------------------

    def get_ai_config(self, review_id: str, caller_user_id: str) -> AiProviderConfig:
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT ai_config_json FROM reviews WHERE id = ? LIMIT 1",
                (review_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Review '{review_id}' not found.")
            raw = json_loads(row["ai_config_json"], {})
            if not isinstance(raw, dict):
                raw = {}
            return AiProviderConfig.model_validate(raw)

    def update_ai_config(
        self,
        review_id: str,
        caller_user_id: str,
        config: AiProviderConfig | dict[str, Any],
    ) -> AiProviderConfig:
        self.auth.require_permission(review_id, caller_user_id, Permission.EDIT_PROTOCOL)
        parsed = (
            config
            if isinstance(config, AiProviderConfig)
            else AiProviderConfig.model_validate(config)
        )
        try:
            validate_ai_provider_settings(parsed.base_url, parsed.api_key_env)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE reviews SET ai_config_json = ?, updated_at = ? WHERE id = ?",
                (json_dumps(parsed.model_dump()), now, review_id),
            )
            self.db.record_audit(
                conn,
                action="ai.config_updated",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "provider": parsed.provider,
                    "model_name": parsed.model_name,
                    "timeout_seconds": parsed.timeout_seconds,
                },
            )
        return parsed

    def _resolve_ai_provider(
        self,
        review_id: str,
        caller_user_id: str,
        provider_override: AiProvider | None = None,
    ) -> tuple[AiProviderConfig, AiProvider]:
        cfg = self.get_ai_config(review_id, caller_user_id)
        if provider_override is not None:
            return cfg, provider_override
        runtime = ProviderRuntimeConfig(
            provider=cfg.provider,
            model_name=cfg.model_name,
            base_url=cfg.base_url,
            api_key_env=cfg.api_key_env,
            timeout_seconds=cfg.timeout_seconds,
            max_retries=cfg.max_retries,
            max_tokens=cfg.max_tokens,
            temperature=cfg.temperature,
        )
        return cfg, build_ai_provider(runtime)

    def _load_article_and_pdf_pages_for_ai(
        self, conn: sqlite3.Connection, review_id: str, article_id: str
    ) -> tuple[dict[str, Any], list[tuple[int, str]]]:
        art_row = conn.execute(
            "SELECT * FROM articles WHERE id = ? AND review_id = ? LIMIT 1",
            (article_id, review_id),
        ).fetchone()
        if art_row is None:
            raise NotFoundError(
                f"Article '{article_id}' not found in review '{review_id}'."
            )
        art_dict = row_to_article_dict(art_row)
        pages: list[tuple[int, str]] = []
        att_rows = conn.execute(
            """
            SELECT ocr_pages_json, extracted_pages_json
            FROM article_attachments
            WHERE article_id = ? AND review_id = ? AND status = 'active'
            ORDER BY is_primary DESC, created_at DESC
            """,
            (article_id, review_id),
        ).fetchall()
        for att in att_rows:
            raw_json = att["ocr_pages_json"] or att["extracted_pages_json"]
            raw_pages = json_loads(raw_json, []) if raw_json else []
            if isinstance(raw_pages, list) and raw_pages:
                for p in raw_pages:
                    if isinstance(p, dict) and p.get("text"):
                        pages.append((self._safe_int(p.get("page")) or 1, str(p["text"])))
                if pages:
                    break
        if not pages:
            pdf_row = conn.execute(
                """
                SELECT extracted_pages_json FROM article_pdfs
                WHERE article_id = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (article_id,),
            ).fetchone()
            if pdf_row and pdf_row["extracted_pages_json"]:
                raw_pages = json_loads(pdf_row["extracted_pages_json"], [])
                if isinstance(raw_pages, list):
                    for p in raw_pages:
                        if isinstance(p, dict) and p.get("text"):
                            pages.append((self._safe_int(p.get("page")) or 1, str(p["text"])))
        return art_dict, pages

    @staticmethod
    def _safe_int(val: Any) -> int | None:
        if val is None or isinstance(val, bool):
            return None
        try:
            return int(val)
        except (TypeError, ValueError):
            return None

    def _record_ai_run(
        self,
        *,
        review_id: str,
        task_type: AiTaskType,
        provider_name: str,
        model_name: str,
        prompt_template: str,
        params: dict[str, Any],
        article_id: str | None,
        requested_by: str,
        status: AiRunStatus,
        output: dict[str, Any],
        error_message: str,
        duration_ms: int,
    ) -> AiRunRecord:
        run_id = new_id()
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO ai_runs (
                    id, review_id, task_type, provider_name, model_name, prompt_template,
                    params_json, article_id, requested_by, status,
                    input_summary_json, output_json, error_message, duration_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', ?, ?, ?, ?)
                """,
                (
                    run_id,
                    review_id,
                    task_type,
                    provider_name,
                    model_name,
                    prompt_template,
                    json_dumps(params),
                    article_id,
                    requested_by,
                    status,
                    json_dumps(output),
                    error_message,
                    duration_ms,
                    now,
                ),
            )
            self.db.record_audit(
                conn,
                action=f"ai.{task_type}_{status}",
                target_type="ai_run",
                target_id=run_id,
                user_id=requested_by,
                review_id=review_id,
                details={
                    "provider": provider_name,
                    "model": model_name,
                    "article_id": article_id,
                    "duration_ms": duration_ms,
                },
            )
        return AiRunRecord(
            id=run_id,
            review_id=review_id,
            task_type=task_type,
            provider_name=provider_name,
            model_name=model_name,
            prompt_template=prompt_template,
            params_json=params,
            article_id=article_id,
            requested_by=requested_by,
            status=status,
            output_json=output,
            error_message=error_message,
            duration_ms=duration_ms,
            created_at=now,
        )

    def list_ai_runs(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        task_type: AiTaskType | None = None,
        article_id: str | None = None,
        limit: int = 50,
    ) -> list[AiRunRecord]:
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        clauses = ["review_id = ?"]
        params: list[Any] = [review_id]
        if task_type is not None:
            clauses.append("task_type = ?")
            params.append(task_type)
        if article_id is not None:
            clauses.append("article_id = ?")
            params.append(article_id)
        params.append(max(1, min(limit, 200)))
        with self.db.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM ai_runs
                WHERE {' AND '.join(clauses)}
                ORDER BY created_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [
            AiRunRecord(
                id=r["id"],
                review_id=r["review_id"],
                task_type=r["task_type"],
                provider_name=r["provider_name"],
                model_name=r["model_name"],
                prompt_template=r["prompt_template"],
                params_json=json_loads(r["params_json"], {}),
                article_id=r["article_id"],
                requested_by=r["requested_by"],
                status=r["status"],
                output_json=json_loads(r["output_json"], {}),
                error_message=r["error_message"],
                duration_ms=int(r["duration_ms"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def run_ai_analyzer(
        self,
        review_id: str,
        caller_user_id: str,
        article_id: str,
        *,
        stage: ScreeningStage = ScreeningStage.TIAB,
        provider_override: AiProvider | None = None,
    ) -> AiAnalyzerResult:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        protocol = self.get_review_protocol(review_id, caller_user_id).model_dump()
        cfg, provider = self._resolve_ai_provider(review_id, caller_user_id, provider_override)
        with self.db.connect() as conn:
            art_dict, pdf_pages = self._load_article_and_pdf_pages_for_ai(conn, review_id, article_id)

        sources = [str(art_dict.get("title") or ""), str(art_dict.get("abstract") or "")] + [
            txt for _, txt in pdf_pages
        ]
        t0 = time.monotonic()
        try:
            raw = provider.analyze_article(protocol=protocol, article=art_dict, pdf_pages=pdf_pages)
            duration_ms = int((time.monotonic() - t0) * 1000)
        except AiProviderError as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            status: AiRunStatus = "timeout" if "timed out" in str(exc).lower() else "failed"
            self._record_ai_run(
                review_id=review_id,
                task_type="analyzer",
                provider_name=getattr(provider, "name", cfg.provider),
                model_name=getattr(provider, "model_name", cfg.model_name),
                prompt_template="analyzer_v1",
                params={"stage": stage.value, "timeout_seconds": cfg.timeout_seconds},
                article_id=article_id,
                requested_by=caller_user_id,
                status=status,
                output={},
                error_message=str(exc),
                duration_ms=duration_ms,
            )
            raise ValidationError(str(exc)) from exc

        verified_quotes: list[AiEvidenceQuote] = []
        for q in raw.get("evidence_quotes") or []:
            if isinstance(q, dict) and verify_quote_in_sources(q.get("quote"), sources):
                verified_quotes.append(
                    AiEvidenceQuote(
                        criterion=str(q.get("criterion") or "evidence"),
                        quote=str(q["quote"]),
                        page=self._safe_int(q.get("page")),
                    )
                )

        evals: list[AiCriterionEvaluation] = []
        for ev in raw.get("criteria_evaluations") or []:
            if not isinstance(ev, dict):
                continue
            ev_q = ev.get("evidence_quote")
            if ev_q and not verify_quote_in_sources(str(ev_q), sources):
                ev_q = None
            evals.append(
                AiCriterionEvaluation(
                    code=str(ev.get("code") or ""),
                    kind="exclusion" if ev.get("kind") == "exclusion" else "inclusion",
                    text=str(ev.get("text") or ""),
                    status=ev.get("status") if ev.get("status") in ("pass", "fail", "uncertain") else "uncertain",
                    rationale=str(ev.get("rationale") or ""),
                    evidence_quote=str(ev_q) if ev_q else None,
                    evidence_page=self._safe_int(ev.get("evidence_page")) if ev_q else None,
                )
            )

        dec_raw = str(raw.get("suggested_decision") or "maybe").lower()
        suggested_decision = DecisionValue(
            dec_raw if dec_raw in ("include", "exclude", "maybe") else "maybe"
        )
        run = self._record_ai_run(
            review_id=review_id,
            task_type="analyzer",
            provider_name=getattr(provider, "name", cfg.provider),
            model_name=getattr(provider, "model_name", cfg.model_name),
            prompt_template="analyzer_v1",
            params={"stage": stage.value, "timeout_seconds": cfg.timeout_seconds},
            article_id=article_id,
            requested_by=caller_user_id,
            status="completed",
            output=raw,
            error_message="",
            duration_ms=duration_ms,
        )
        return AiAnalyzerResult(
            ai_run_id=run.id,
            review_id=review_id,
            article_id=article_id,
            stage=stage,
            suggested_decision=suggested_decision,
            confidence=float(raw.get("confidence") or 0.5),
            exclusion_reason=raw.get("exclusion_reason"),
            summary=str(raw.get("summary") or ""),
            criteria_evaluations=evals,
            evidence_quotes=verified_quotes,
            provider_name=run.provider_name,
            model_name=run.model_name,
        )

    def run_ai_reviewer(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        stage: ScreeningStage = ScreeningStage.TIAB,
        limit: int = 10,
        provider_override: AiProvider | None = None,
    ) -> AiReviewerBatchResult:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        review = self.get_review(review_id, caller_user_id)
        agent = self.auth.ensure_agent_reviewer(review_id, actor_user_id=caller_user_id).user
        queue = self.get_screening_queue(review_id, agent.id, stage=stage, limit=limit)
        protocol = self.get_review_protocol(review_id, caller_user_id).model_dump()
        cfg, provider = self._resolve_ai_provider(review_id, caller_user_id, provider_override)

        t0 = time.monotonic()
        decisions_payload: list[dict[str, Any]] = []
        items_out: list[AiReviewerQueueItemResult] = []
        try:
            for art in queue.items:
                with self.db.connect() as conn:
                    art_dict, pdf_pages = self._load_article_and_pdf_pages_for_ai(conn, review_id, art.id)
                sources = [str(art_dict.get("title") or ""), str(art_dict.get("abstract") or "")] + [
                    txt for _, txt in pdf_pages
                ]
                raw = provider.analyze_article(protocol=protocol, article=art_dict, pdf_pages=pdf_pages)
                dec_raw = str(raw.get("suggested_decision") or "maybe").lower()
                dec = DecisionValue(dec_raw if dec_raw in ("include", "exclude", "maybe") else "maybe")
                exc_reason = raw.get("exclusion_reason") if dec == DecisionValue.EXCLUDE else None
                if dec == DecisionValue.EXCLUDE and not exc_reason:
                    exc_reason = (protocol.get("exclusion_reasons") or ["Out of scope"])[0]
                first_q = None
                first_p = None
                for q in raw.get("evidence_quotes") or []:
                    if isinstance(q, dict) and verify_quote_in_sources(q.get("quote"), sources):
                        first_q = str(q["quote"])
                        first_p = self._safe_int(q.get("page"))
                        break
                decisions_payload.append(
                    {
                        "article_id": art.id,
                        "decision": dec.value,
                        "exclusion_reason": exc_reason,
                        "notes": str(raw.get("summary") or "")[:1000],
                        "evidence_quote": first_q or "",
                        "evidence_page": first_p,
                    }
                )
                if review.blind_mode:
                    items_out.append(
                        AiReviewerQueueItemResult(
                            article_id=art.id,
                            decision=None,
                            exclusion_reason=None,
                            evidence_quote=None,
                            evidence_page=None,
                            blind_redacted=True,
                        )
                    )
                else:
                    items_out.append(
                        AiReviewerQueueItemResult(
                            article_id=art.id,
                            decision=dec,
                            exclusion_reason=exc_reason,
                            evidence_quote=first_q,
                            evidence_page=first_p,
                            blind_redacted=False,
                        )
                    )
        except AiProviderError as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            status: AiRunStatus = "timeout" if "timed out" in str(exc).lower() else "failed"
            self._record_ai_run(
                review_id=review_id,
                task_type="reviewer",
                provider_name=getattr(provider, "name", cfg.provider),
                model_name=getattr(provider, "model_name", cfg.model_name),
                prompt_template="reviewer_queue_v1",
                params={"stage": stage.value, "limit": limit},
                article_id=None,
                requested_by=caller_user_id,
                status=status,
                output={},
                error_message=str(exc),
                duration_ms=duration_ms,
            )
            raise ValidationError(str(exc)) from exc

        if decisions_payload:
            # Always record strictly as `agent:antigravity` — never as human caller
            self.submit_screening_decisions(
                review_id,
                agent.id,
                stage=stage,
                decisions=decisions_payload,
                source="mcp",
            )

        duration_ms = int((time.monotonic() - t0) * 1000)
        run = self._record_ai_run(
            review_id=review_id,
            task_type="reviewer",
            provider_name=getattr(provider, "name", cfg.provider),
            model_name=getattr(provider, "model_name", cfg.model_name),
            prompt_template="reviewer_queue_v1",
            params={"stage": stage.value, "limit": limit},
            article_id=None,
            requested_by=caller_user_id,
            status="completed",
            output={"processed_count": len(items_out)},
            error_message="",
            duration_ms=duration_ms,
        )
        return AiReviewerBatchResult(
            ai_run_id=run.id,
            review_id=review_id,
            stage=stage,
            reviewer_username=agent.username,
            processed_count=len(items_out),
            items=items_out,
        )

    def run_ai_review_articles(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        question: str,
        article_ids: list[str] | None = None,
        provider_override: AiProvider | None = None,
    ) -> AiCorpusAnswerResult:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        cfg, provider = self._resolve_ai_provider(review_id, caller_user_id, provider_override)
        unique_ids = deduplicate_clean_strings(article_ids or [])

        with self.db.connect() as conn:
            if unique_ids:
                placeholders = ",".join("?" for _ in unique_ids)
                rows = conn.execute(
                    f"SELECT id FROM articles WHERE review_id = ? AND id IN ({placeholders}) AND COALESCE(record_status, 'active') = 'active'",
                    [review_id, *unique_ids],
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id FROM articles WHERE review_id = ? AND COALESCE(record_status, 'active') = 'active' ORDER BY created_at DESC LIMIT 20",
                    (review_id,),
                ).fetchall()
            target_ids = [str(r["id"]) for r in rows]
            if unique_ids and len(target_ids) != len(unique_ids):
                raise PermissionDeniedError(
                    "One or more requested articles do not belong to this review."
                )
            corpus: list[dict[str, Any]] = []
            sources_by_art: dict[str, list[str]] = {}
            for aid in target_ids:
                art_dict, pages = self._load_article_and_pdf_pages_for_ai(conn, review_id, aid)
                art_dict["pdf_pages"] = pages
                corpus.append(art_dict)
                sources_by_art[aid] = [
                    str(art_dict.get("title") or ""),
                    str(art_dict.get("abstract") or ""),
                ] + [txt for _, txt in pages]

        t0 = time.monotonic()
        try:
            raw = provider.answer_corpus_question(question=question, articles=corpus)
        except AiProviderError as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            status: AiRunStatus = "timeout" if "timed out" in str(exc).lower() else "failed"
            self._record_ai_run(
                review_id=review_id,
                task_type="review_articles",
                provider_name=getattr(provider, "name", cfg.provider),
                model_name=getattr(provider, "model_name", cfg.model_name),
                prompt_template="review_articles_v1",
                params={"article_count": len(corpus)},
                article_id=None,
                requested_by=caller_user_id,
                status=status,
                output={},
                error_message=str(exc),
                duration_ms=duration_ms,
            )
            raise ValidationError(str(exc)) from exc
        duration_ms = int((time.monotonic() - t0) * 1000)

        verified_citations: list[AiCorpusCitation] = []
        for c in raw.get("citations") or []:
            if not isinstance(c, dict):
                continue
            aid = str(c.get("article_id") or "")
            if aid not in sources_by_art:
                continue
            q = str(c.get("quote") or "")
            if not verify_quote_in_sources(q, sources_by_art[aid]):
                continue
            verified_citations.append(
                AiCorpusCitation(
                    article_id=aid,
                    article_title=str(c.get("article_title") or ""),
                    quote=q,
                    page=self._safe_int(c.get("page")),
                )
            )

        insufficient = bool(raw.get("insufficient_evidence")) or len(verified_citations) == 0
        answer = (
            "Insufficient evidence: no verifiable passages in the selected articles support an answer to this question."
            if insufficient
            else str(raw.get("answer") or "")
        )
        run = self._record_ai_run(
            review_id=review_id,
            task_type="review_articles",
            provider_name=getattr(provider, "name", cfg.provider),
            model_name=getattr(provider, "model_name", cfg.model_name),
            prompt_template="review_articles_v1",
            params={"article_count": len(corpus)},
            article_id=None,
            requested_by=caller_user_id,
            status="completed",
            output={"insufficient_evidence": insufficient, "citations": [c.model_dump() for c in verified_citations]},
            error_message="",
            duration_ms=duration_ms,
        )
        return AiCorpusAnswerResult(
            ai_run_id=run.id,
            review_id=review_id,
            question=question,
            answer=answer,
            insufficient_evidence=insufficient,
            citations=verified_citations,
        )

    def run_ai_auto_extraction(
        self,
        review_id: str,
        caller_user_id: str,
        article_id: str,
        *,
        provider_override: AiProvider | None = None,
    ) -> AiAutoExtractionResult:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        schema = self.get_extraction_schema(review_id, caller_user_id)
        if schema is None or not schema.fields:
            raise ValidationError("No extraction schema configured for this review.")
        cfg, provider = self._resolve_ai_provider(review_id, caller_user_id, provider_override)
        with self.db.connect() as conn:
            art_dict, pdf_pages = self._load_article_and_pdf_pages_for_ai(conn, review_id, article_id)

        sources = [str(art_dict.get("title") or ""), str(art_dict.get("abstract") or "")] + [
            txt for _, txt in pdf_pages
        ]
        fields_dicts = [f.model_dump() for f in schema.fields]
        t0 = time.monotonic()
        try:
            raw = provider.extract_fields(fields=fields_dicts, article=art_dict, pdf_pages=pdf_pages)
        except AiProviderError as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            status: AiRunStatus = "timeout" if "timed out" in str(exc).lower() else "failed"
            self._record_ai_run(
                review_id=review_id,
                task_type="auto_extraction",
                provider_name=getattr(provider, "name", cfg.provider),
                model_name=getattr(provider, "model_name", cfg.model_name),
                prompt_template="auto_extraction_v1",
                params={"field_count": len(fields_dicts)},
                article_id=article_id,
                requested_by=caller_user_id,
                status=status,
                output={},
                error_message=str(exc),
                duration_ms=duration_ms,
            )
            raise ValidationError(str(exc)) from exc
        duration_ms = int((time.monotonic() - t0) * 1000)

        run = self._record_ai_run(
            review_id=review_id,
            task_type="auto_extraction",
            provider_name=getattr(provider, "name", cfg.provider),
            model_name=getattr(provider, "model_name", cfg.model_name),
            prompt_template="auto_extraction_v1",
            params={"field_count": len(fields_dicts)},
            article_id=article_id,
            requested_by=caller_user_id,
            status="completed",
            output=raw,
            error_message="",
            duration_ms=duration_ms,
        )

        valid_field_ids = {f.id for f in schema.fields}
        now = utc_now_iso()
        records: list[AiExtractionSuggestionRecord] = []
        with self.db.connect() as conn:
            # Replace prior unreviewed suggestions for this article
            conn.execute(
                "DELETE FROM ai_extraction_suggestions WHERE review_id = ? AND article_id = ? AND status = 'suggested'",
                (review_id, article_id),
            )
            for item in raw.get("suggestions") or []:
                if not isinstance(item, dict):
                    continue
                fid = str(item.get("field_id") or "")
                if fid not in valid_field_ids:
                    continue
                quote = str(item.get("evidence_quote") or "")
                found = bool(item.get("found")) and verify_quote_in_sources(quote, sources)
                if not found:
                    continue
                sid = new_id()
                sval = item.get("suggested_value")
                epage = self._safe_int(item.get("evidence_page"))
                conf = float(item.get("confidence") or 0.5)
                conn.execute(
                    """
                    INSERT INTO ai_extraction_suggestions (
                        id, review_id, article_id, ai_run_id, field_id,
                        suggested_value_json, evidence_quote, evidence_page, confidence,
                        status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'suggested', ?)
                    """,
                    (
                        sid,
                        review_id,
                        article_id,
                        run.id,
                        fid,
                        json_dumps(sval),
                        quote,
                        epage,
                        conf,
                        now,
                    ),
                )
                records.append(
                    AiExtractionSuggestionRecord(
                        id=sid,
                        review_id=review_id,
                        article_id=article_id,
                        ai_run_id=run.id,
                        field_id=fid,
                        suggested_value=sval,
                        evidence_quote=quote,
                        evidence_page=epage,
                        confidence=conf,
                        status="suggested",
                        created_at=now,
                    )
                )
        return AiAutoExtractionResult(
            ai_run_id=run.id,
            review_id=review_id,
            article_id=article_id,
            suggestions=records,
        )

    def list_ai_extraction_suggestions(
        self,
        review_id: str,
        caller_user_id: str,
        article_id: str,
    ) -> list[AiExtractionSuggestionRecord]:
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM ai_extraction_suggestions
                WHERE review_id = ? AND article_id = ?
                ORDER BY created_at DESC, field_id ASC
                """,
                (review_id, article_id),
            ).fetchall()
        return [
            AiExtractionSuggestionRecord(
                id=r["id"],
                review_id=r["review_id"],
                article_id=r["article_id"],
                ai_run_id=r["ai_run_id"],
                field_id=r["field_id"],
                suggested_value=json_loads(r["suggested_value_json"], None),
                evidence_quote=r["evidence_quote"],
                evidence_page=r["evidence_page"],
                confidence=float(r["confidence"]),
                status=r["status"],
                reviewed_by=r["reviewed_by"],
                reviewed_at=r["reviewed_at"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def review_ai_extraction_suggestion(
        self,
        review_id: str,
        caller_user_id: str,
        suggestion_id: str,
        *,
        action: Literal["accept", "reject"],
        edited_value: Any = None,
    ) -> AiExtractionSuggestionRecord:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        now = utc_now_iso()
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM ai_extraction_suggestions WHERE id = ? AND review_id = ? LIMIT 1",
                (suggestion_id, review_id),
            ).fetchone()
            if row is None:
                raise NotFoundError(
                    f"Suggestion '{suggestion_id}' not found in review '{review_id}'."
                )
            new_status: AiSuggestionStatus = "accepted" if action == "accept" else "rejected"
            final_val = (
                edited_value
                if (action == "accept" and edited_value is not None)
                else json_loads(row["suggested_value_json"], None)
            )
            conn.execute(
                """
                UPDATE ai_extraction_suggestions
                SET status = ?, suggested_value_json = ?, reviewed_by = ?, reviewed_at = ?
                WHERE id = ?
                """,
                (new_status, json_dumps(final_val), caller_user_id, now, suggestion_id),
            )
            self.db.record_audit(
                conn,
                action=f"ai.extraction_suggestion_{new_status}",
                target_type="ai_extraction_suggestion",
                target_id=suggestion_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={"article_id": row["article_id"], "field_id": row["field_id"]},
            )
            updated = conn.execute(
                "SELECT * FROM ai_extraction_suggestions WHERE id = ?", (suggestion_id,)
            ).fetchone()
            assert updated is not None

        if action == "accept":
            # Write accepted value to caller's extraction draft without marking completed=True
            ext_view = self.get_article_extractions(
                review_id, caller_user_id, article_id=str(updated["article_id"])
            )
            own_values: dict[str, Any] = (
                dict(ext_view.my_extraction.values)
                if ext_view.my_extraction is not None
                else {}
            )
            own_values[str(updated["field_id"])] = {
                "value": final_val,
                "evidence_quote": updated["evidence_quote"],
                "evidence_page": updated["evidence_page"],
            }
            self.submit_extraction(
                review_id,
                caller_user_id,
                article_id=str(updated["article_id"]),
                values=own_values,
                mark_completed=False,
            )

        return AiExtractionSuggestionRecord(
            id=updated["id"],
            review_id=updated["review_id"],
            article_id=updated["article_id"],
            ai_run_id=updated["ai_run_id"],
            field_id=updated["field_id"],
            suggested_value=json_loads(updated["suggested_value_json"], None),
            evidence_quote=updated["evidence_quote"],
            evidence_page=updated["evidence_page"],
            confidence=float(updated["confidence"]),
            status=updated["status"],
            reviewed_by=updated["reviewed_by"],
            reviewed_at=updated["reviewed_at"],
            created_at=updated["created_at"],
        )

    def run_ai_help_center(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        question: str,
        provider_override: AiProvider | None = None,
    ) -> AiHelpResponse:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        protocol = self.get_review_protocol(review_id, caller_user_id).model_dump()
        cfg, provider = self._resolve_ai_provider(review_id, caller_user_id, provider_override)
        t0 = time.monotonic()
        try:
            raw = provider.answer_help(question=question, protocol=protocol)
        except AiProviderError as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            status: AiRunStatus = "timeout" if "timed out" in str(exc).lower() else "failed"
            self._record_ai_run(
                review_id=review_id,
                task_type="help_center",
                provider_name=getattr(provider, "name", cfg.provider),
                model_name=getattr(provider, "model_name", cfg.model_name),
                prompt_template="help_center_v1",
                params={},
                article_id=None,
                requested_by=caller_user_id,
                status=status,
                output={},
                error_message=str(exc),
                duration_ms=duration_ms,
            )
            raise ValidationError(str(exc)) from exc
        duration_ms = int((time.monotonic() - t0) * 1000)
        run = self._record_ai_run(
            review_id=review_id,
            task_type="help_center",
            provider_name=getattr(provider, "name", cfg.provider),
            model_name=getattr(provider, "model_name", cfg.model_name),
            prompt_template="help_center_v1",
            params={},
            article_id=None,
            requested_by=caller_user_id,
            status="completed",
            output=raw,
            error_message="",
            duration_ms=duration_ms,
        )
        return AiHelpResponse(
            ai_run_id=run.id,
            review_id=review_id,
            question=question,
            answer=str(raw.get("answer") or ""),
            sources=[str(s) for s in (raw.get("sources") or [])],
        )

    def get_review_readiness(
        self, review_id: str, caller_user_id: str
    ) -> ReviewReadinessChecklist:
        """Compute live setup/onboarding readiness checklist from actual backend state."""
        review = self.get_review(review_id, caller_user_id)
        inc_count = len(review.protocol.inclusion_criteria)
        exc_count = len(review.protocol.exclusion_criteria)
        has_criteria = inc_count > 0 or exc_count > 0
        member_count = len(review.members)
        has_multiple_reviewers = member_count >= max(2, review.required_reviewers)
        has_imported_batches = review.total_articles > 0
        with self.db.connect() as conn:
            pending_duplicates = int(
                conn.execute(
                    "SELECT COUNT(*) FROM articles WHERE review_id = ? AND dedup_status = 'pending_duplicate' AND COALESCE(record_status, 'active') = 'active'",
                    (review.id,),
                ).fetchone()[0]
            )
        dedup_completed = review.total_articles > 0 and pending_duplicates == 0

        warnings: list[str] = []
        if not has_criteria:
            warnings.append("no_criteria_defined")
        if not has_multiple_reviewers:
            warnings.append("insufficient_reviewers")
        if not has_imported_batches:
            warnings.append("no_references_imported")
        elif pending_duplicates > 0:
            warnings.append("pending_duplicates_unresolved")

        return ReviewReadinessChecklist(
            review_id=review.id,
            has_criteria=has_criteria,
            inclusion_criteria_count=inc_count,
            exclusion_criteria_count=exc_count,
            decision_method_configured=True,
            conflict_resolution_method=review.conflict_resolution_method,
            required_reviewers=review.required_reviewers,
            has_multiple_reviewers=has_multiple_reviewers,
            member_count=member_count,
            blind_mode_enabled=review.blind_mode,
            has_imported_batches=has_imported_batches,
            total_articles=review.total_articles,
            pending_duplicates=pending_duplicates,
            dedup_completed=dedup_completed,
            warnings=warnings,
        )

    # -------------------------------------------------------------------------
    # Durable Background Jobs (Subtask 34 / Issue #36)
    # -------------------------------------------------------------------------

    def enqueue_background_job(
        self,
        review_id: str,
        caller_user_id: str,
        req: BackgroundJobCreateRequest | dict[str, Any],
        *,
        start_worker: bool = True,
    ) -> BackgroundJobRecord:
        parsed = (
            req
            if isinstance(req, BackgroundJobCreateRequest)
            else BackgroundJobCreateRequest.model_validate(req)
        )
        if parsed.job_type in ("deduplication", "snowballing"):
            self.auth.require_permission(
                review_id, caller_user_id, Permission.IMPORT_AND_CURATE
            )
        elif parsed.job_type in ("compute_ratings", "fetch_open_access_pdfs"):
            self.auth.require_permission(
                review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
            )
        else:
            self.auth.require_permission(
                review_id, caller_user_id, Permission.VIEW_REVIEW
            )
        job = self.jobs.enqueue_job(
            review_id=review_id,
            requested_by=caller_user_id,
            job_type=parsed.job_type,
            payload=parsed.payload,
            idempotency_key=parsed.idempotency_key,
            max_attempts=parsed.max_attempts,
        )
        if start_worker:
            self.jobs.start_background_worker()
        return job

    def list_background_jobs(
        self, review_id: str, caller_user_id: str, *, limit: int = 50
    ) -> list[BackgroundJobRecord]:
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        return self.jobs.list_jobs(review_id, limit=limit)

    def get_background_job(
        self, review_id: str, caller_user_id: str, job_id: str
    ) -> BackgroundJobRecord:
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        return self.jobs.get_job(review_id, job_id)

    def cancel_background_job(
        self, review_id: str, caller_user_id: str, job_id: str
    ) -> BackgroundJobRecord:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        return self.jobs.cancel_job(review_id, job_id, caller_user_id)

    def retry_background_job(
        self, review_id: str, caller_user_id: str, job_id: str, *, start_worker: bool = True
    ) -> BackgroundJobRecord:
        self.auth.require_permission(
            review_id, caller_user_id, Permission.SCREEN_AND_EXTRACT
        )
        job = self.jobs.retry_job(review_id, job_id, caller_user_id)
        if start_worker:
            self.jobs.start_background_worker()
        return job
