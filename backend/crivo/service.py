"""Unified domain service for Crivo SLR (Reviews, Multidisciplinary Protocol, Blind Mode, Catalogs)."""

from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Any, Literal

from pydantic import ValidationError as PydanticValidationError

from crivo.auth import AuthService, NotFoundError, PermissionDeniedError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database, json_dumps, json_loads, new_id, utc_now_iso
from crivo.dedup import (
    execute_deduplication,
    fetch_duplicate_pairs,
    merge_missing_metadata_into_survivor,
    normalize_arxiv_id,
    normalize_doi,
    normalize_pmid,
    normalize_title,
    row_to_article_dict,
    row_to_article_record,
)
from crivo.models import (
    DEFAULT_EXCLUSION_REASONS,
    ArticleInput,
    ArticleRecord,
    CriterionItem,
    DeduplicationReport,
    DedupStatus,
    DuplicatePairItem,
    FrameworkDimension,
    HighlightConfig,
    HighlightDimensionGroup,
    ImportBatchResult,
    Permission,
    ProtocolFramework,
    ProtocolUpdateRequest,
    ReferenceFormat,
    ResearchQuestion,
    ReviewCreateRequest,
    ReviewDetail,
    ReviewMetadataUpdateRequest,
    ReviewProtocol,
    ReviewRole,
    ReviewSummary,
    SearchBatchInfo,
    deduplicate_clean_strings,
    normalize_criteria,
    normalize_framework_data,
    normalize_research_questions,
)
from crivo.parsers import export_bibtex, export_csv, export_ris, parse_references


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
                    blind_mode, created_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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

    def list_reviews(self, caller_user_id: str) -> list[ReviewSummary]:
        """Return all reviews accessible to `caller_user_id`, ordered by most recently updated."""
        self.auth.get_user_by_id(caller_user_id)
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    r.id,
                    r.title,
                    r.description,
                    r.framework,
                    r.blind_mode,
                    r.created_by,
                    r.created_at,
                    r.updated_at,
                    rm.role AS my_role,
                    (SELECT COUNT(*) FROM review_members m WHERE m.review_id = r.id) AS member_count,
                    (
                        SELECT COUNT(*) FROM articles a
                        WHERE a.review_id = r.id AND a.dedup_status != 'resolved_duplicate'
                    ) AS total_articles
                FROM reviews r
                JOIN review_members rm
                    ON rm.review_id = r.id AND rm.user_id = ?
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
                my_role=ReviewRole(row["my_role"]),
                member_count=int(row["member_count"]),
                total_articles=int(row["total_articles"]),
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
                        WHERE a.review_id = r.id AND a.dedup_status != 'resolved_duplicate'
                    ) AS total_articles
                FROM reviews r
                WHERE r.id = ?
                """,
                (review_id,),
            ).fetchone()
            assert row is not None

        protocol = _row_to_protocol(row)
        return ReviewDetail(
            id=row["id"],
            title=row["title"],
            description=row["description"],
            blind_mode=bool(row["blind_mode"]),
            my_role=my_role,
            protocol=protocol,
            members=members,
            total_articles=int(row["total_articles"]),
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
                "SELECT title, description FROM reviews WHERE id = ?",
                (review_id,),
            ).fetchone()
            assert row is not None
            new_title = req.title if req.title is not None else row["title"]
            new_desc = req.description if req.description is not None else row["description"]
            now = utc_now_iso()
            conn.execute(
                "UPDATE reviews SET title = ?, description = ?, updated_at = ? WHERE id = ?",
                (new_title, new_desc, now, review_id),
            )
            self.db.record_audit(
                conn,
                action="review.metadata_updated",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={"title": new_title},
            )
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

    def delete_review(self, review_id: str, caller_user_id: str) -> None:
        """Permanently delete a review and all child records (restricted strictly to `owner`)."""
        self.auth.require_permission(
            review_id, caller_user_id, Permission.MANAGE_TEAM_AND_REVIEW
        )
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT title FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert row is not None
            title = row["title"]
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
                },
            )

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
        search_query: str,
        filename: str,
        file_format: ReferenceFormat,
        items: list[ArticleInput],
        skipped_empty_count: int,
        run_dedup: bool,
        auto_resolve_duplicates: bool,
        auto_resolve_threshold: float,
    ) -> ImportBatchResult:
        cleaned_source = source_name.strip() or "Unspecified Source"
        batch_id = new_id()
        now = utc_now_iso()

        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO search_batches (
                    id, review_id, source_name, search_query, filename,
                    file_format, records_imported, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    review_id,
                    cleaned_source,
                    search_query.strip(),
                    filename.strip(),
                    file_format.value,
                    len(items),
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
            search_query=search_query.strip(),
            filename=filename.strip(),
            file_format=file_format,
            records_imported=len(items),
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
        self, review_id: str, caller_user_id: str
    ) -> list[SearchBatchInfo]:
        """List all Search Batches imported into a review."""
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM search_batches
                WHERE review_id = ?
                ORDER BY created_at DESC, rowid DESC
                """,
                (review_id,),
            ).fetchall()
        return [
            SearchBatchInfo(
                id=row["id"],
                review_id=row["review_id"],
                source_name=row["source_name"],
                search_query=row["search_query"],
                filename=row["filename"],
                file_format=ReferenceFormat(row["file_format"]),
                records_imported=int(row["records_imported"]),
                created_by=row["created_by"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def get_article(self, article_id: str, caller_user_id: str) -> ArticleRecord:
        """Fetch metadata for a single article (requires `VIEW_REVIEW` on its parent review)."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM articles WHERE id = ?", (article_id,)
            ).fetchone()
        if row is None:
            raise NotFoundError(f"Article '{article_id}' not found.")
        self.auth.require_permission(
            row["review_id"], caller_user_id, Permission.VIEW_REVIEW
        )
        return row_to_article_record(row)

    def list_articles(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        include_resolved_duplicates: bool = False,
        dedup_status: DedupStatus | None = None,
        batch_id: str | None = None,
        search: str = "",
        limit: int = 200,
        offset: int = 0,
    ) -> list[ArticleRecord]:
        """Query article records in a review with optional batch, dedup status, and text filters."""
        self.auth.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        clauses = ["review_id = ?"]
        params: list[Any] = [review_id]

        if dedup_status is not None:
            clauses.append("dedup_status = ?")
            params.append(dedup_status.value)
        elif not include_resolved_duplicates:
            clauses.append("dedup_status != 'resolved_duplicate'")

        if batch_id is not None:
            clauses.append("batch_id = ?")
            params.append(batch_id)

        if search.strip():
            q = f"%{search.strip()}%"
            clauses.append(
                "(title LIKE ? OR abstract LIKE ? OR authors LIKE ? OR doi LIKE ? OR journal LIKE ?)"
            )
            params.extend([q, q, q, q, q])

        where_sql = " AND ".join(clauses)
        params.extend([max(1, limit), max(0, offset)])

        with self.db.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM articles
                WHERE {where_sql}
                ORDER BY created_at ASC, id ASC
                LIMIT ? OFFSET ?
                """,
                params,
            ).fetchall()
        return [row_to_article_record(row) for row in rows]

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
            final_surv = conn.execute(
                "SELECT * FROM articles WHERE id = ?", (survivor_id,)
            ).fetchone()
            assert final_surv is not None
            return row_to_article_record(final_surv)

    def export_review_articles(
        self,
        review_id: str,
        caller_user_id: str,
        *,
        export_format: Literal["ris", "bib", "csv"],
        include_resolved_duplicates: bool = False,
    ) -> str:
        """Export non-duplicate (or all) articles in `.ris`, `.bib`, or `.csv` format."""
        articles = self.list_articles(
            review_id,
            caller_user_id,
            include_resolved_duplicates=include_resolved_duplicates,
            limit=100_000,
        )
        if export_format == "ris":
            return export_ris(articles)
        if export_format == "bib":
            return export_bibtex(articles)
        if export_format == "csv":
            return export_csv(articles)
        raise ValidationError(f"Unsupported export format '{export_format}'.")
