"""Unified domain service for Crivo SLR (Reviews, Multidisciplinary Protocol, Blind Mode, Catalogs)."""

from __future__ import annotations

import sqlite3
from typing import Literal

from pydantic import ValidationError as PydanticValidationError

from crivo.auth import AuthService, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database, json_dumps, json_loads, new_id, utc_now_iso
from crivo.models import (
    DEFAULT_EXCLUSION_REASONS,
    CriterionItem,
    FrameworkDimension,
    HighlightConfig,
    HighlightDimensionGroup,
    Permission,
    ProtocolFramework,
    ProtocolUpdateRequest,
    ResearchQuestion,
    ReviewCreateRequest,
    ReviewDetail,
    ReviewMetadataUpdateRequest,
    ReviewProtocol,
    ReviewRole,
    ReviewSummary,
    deduplicate_clean_strings,
    normalize_criteria,
    normalize_framework_data,
    normalize_research_questions,
)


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
