"""Pydantic v2 domain models, enums, and DTOs for Crivo SLR."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ReviewRole(StrEnum):
    OWNER = "owner"
    REVIEW_ADMIN = "review_admin"
    COLLABORATOR = "collaborator"
    REVIEWER = "reviewer"
    VIEWER = "viewer"


class Permission(StrEnum):
    VIEW_REVIEW = "view_review"
    SCREEN_AND_EXTRACT = "screen_and_extract"
    IMPORT_AND_CURATE = "import_and_curate"
    EDIT_PROTOCOL = "edit_protocol"
    TOGGLE_BLIND_AND_RESOLVE = "toggle_blind_and_resolve"
    MANAGE_MEMBERS = "manage_members"
    MANAGE_REVIEW_LIFECYCLE = "manage_review_lifecycle"
    DELETE_REVIEW = "delete_review"
    MANAGE_TEAM_AND_REVIEW = "manage_team_and_review"


class ProtocolFramework(StrEnum):
    PICO = "PICO"
    PICOC = "PICOC"
    PECO = "PECO"
    SPIDER = "SPIDER"
    FREE = "FREE"


FRAMEWORK_DIMENSIONS: dict[ProtocolFramework, tuple[tuple[str, str, str], ...]] = {
    ProtocolFramework.PICO: (
        ("population", "Population (P)", "purple"),
        ("intervention", "Intervention (I)", "blue"),
        ("comparison", "Comparison (C)", "amber"),
        ("outcome", "Outcome (O)", "emerald"),
    ),
    ProtocolFramework.PICOC: (
        ("population", "Population (P)", "purple"),
        ("intervention", "Intervention (I)", "blue"),
        ("comparison", "Comparison (C)", "amber"),
        ("outcome", "Outcome (O)", "emerald"),
        ("context", "Context (C)", "cyan"),
    ),
    ProtocolFramework.PECO: (
        ("population", "Population (P)", "purple"),
        ("exposure", "Exposure (E)", "blue"),
        ("comparison", "Comparator (C)", "amber"),
        ("outcome", "Outcome (O)", "emerald"),
    ),
    ProtocolFramework.SPIDER: (
        ("sample", "Sample (S)", "purple"),
        ("phenomenon_of_interest", "Phenomenon of Interest (PI)", "blue"),
        ("design", "Design (D)", "amber"),
        ("evaluation", "Evaluation (E)", "emerald"),
        ("research_type", "Research Type (R)", "cyan"),
    ),
    ProtocolFramework.FREE: (),
}

DEFAULT_EXCLUSION_REASONS: tuple[str, ...] = (
    "Wrong population",
    "Wrong intervention / method",
    "Wrong outcome",
    "Wrong study design",
    "Out of scope",
    "Secondary study / review",
    "No empirical evaluation",
    "Wrong publication type",
    "Foreign language",
)


def deduplicate_clean_strings(items: list[str]) -> list[str]:
    """Strip whitespace, discard empties, and deduplicate case-insensitively while preserving order."""
    seen: set[str] = set()
    result: list[str] = []
    for raw in items:
        cleaned = str(raw).strip()
        if not cleaned:
            continue
        lowered = cleaned.casefold()
        if lowered not in seen:
            seen.add(lowered)
            result.append(cleaned)
    return result


class DedupStatus(StrEnum):
    UNIQUE = "unique"
    PENDING_DUPLICATE = "pending_duplicate"
    RESOLVED_DUPLICATE = "resolved_duplicate"
    NOT_DUPLICATE = "not_duplicate"


class ArticleStage(StrEnum):
    SCREENING = "screening"
    FULLTEXT = "fulltext"
    INCLUDED = "included"
    EXCLUDED = "excluded"


class ScreeningStage(StrEnum):
    TIAB = "tiab"
    FULLTEXT = "fulltext"


class DecisionValue(StrEnum):
    INCLUDE = "include"
    EXCLUDE = "exclude"
    MAYBE = "maybe"


class ConflictResolutionMethod(StrEnum):
    """Método de resolução de conflitos de triagem por revisão."""
    CONSENSUS = "consensus"
    MAJORITY = "majority"


class ConsensusValue(StrEnum):
    UNDECIDED = "undecided"
    INCLUDE = "include"
    EXCLUDE = "exclude"
    MAYBE = "maybe"


class PdfStatus(StrEnum):
    NONE = "none"
    UPLOADED = "uploaded"
    NOT_RETRIEVED = "not_retrieved"


class FullTextStatus(StrEnum):
    """Explicit independent full-text retrieval/assessment state (PRISMA 2020)."""
    NOT_SOUGHT = "not_sought"
    SOUGHT = "sought"
    RETRIEVED = "retrieved"
    NOT_RETRIEVED = "not_retrieved"
    ASSESSED = "assessed"
    EXCLUDED = "excluded"
    INCLUDED = "included"


class PdfSource(StrEnum):
    UPLOAD = "upload"
    LIBRARY = "library"
    PDF_IMPORT = "pdf_import"
    UNPAYWALL = "unpaywall"
    OPENALEX = "openalex"
    EUROPEPMC = "europepmc"
    ARXIV = "arxiv"


class AttachmentType(StrEnum):
    PUBLISHED = "published"
    PREPRINT = "preprint"
    SUPPLEMENT = "supplement"
    CORRECTION = "correction"
    OTHER = "other"


class PdfPipelineStatus(StrEnum):
    UPLOADED = "uploaded"
    VALIDATING = "validating"
    EXTRACTING = "extracting"
    OCR_PENDING = "ocr_pending"
    READY = "ready"
    FAILED = "failed"


class ReferenceFormat(StrEnum):
    RIS = "ris"
    BIB = "bib"
    ENW = "enw"
    NBIB = "nbib"
    CSV = "csv"
    TSV = "tsv"
    XML = "xml"
    MCP = "mcp"


class BatchSourceType(StrEnum):
    DATABASE = "database"
    CITATION_SEARCHING = "citation_searching"
    OTHER = "other"


class SnowballDirection(StrEnum):
    BACKWARD = "backward"
    FORWARD = "forward"
    BOTH = "both"


# -----------------------------------------------------------------------------
# User, Auth & RBAC Models
# -----------------------------------------------------------------------------


class UserPublic(BaseModel):
    """Public user representation safe to serialize over REST and MCP (excludes password_hash)."""

    model_config = ConfigDict(frozen=True)

    id: str
    username: str
    email: str
    display_name: str
    is_system_agent: bool = False
    is_local_owner: bool = False
    email_verified: bool = False
    created_at: str


class UserRegisterRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    email: str = Field(min_length=5, max_length=254)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=256)

    @field_validator("username")
    @classmethod
    def _validate_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Username cannot be empty.")
        if cleaned.lower().startswith("agent:"):
            raise ValueError("Prefix 'agent:' is reserved for system AI reviewers.")
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("Username cannot contain whitespace.")
        return cleaned

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned or cleaned.startswith("@") or cleaned.endswith("@"):
            raise ValueError("Invalid email address.")
        return cleaned

    @field_validator("display_name")
    @classmethod
    def _validate_display_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Display name cannot be empty.")
        return cleaned


class UserLoginRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class TokenClaims(BaseModel):
    model_config = ConfigDict(frozen=True)

    sub: str
    username: str
    iat: int
    exp: int


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserPublic


class ReviewMemberInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    user: UserPublic
    role: ReviewRole
    added_at: str


class AddMemberRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=254)
    role: ReviewRole = ReviewRole.REVIEWER


class UpdateMemberRoleRequest(BaseModel):
    role: ReviewRole


class AuditLogEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str | None = None
    user_id: str | None = None
    action: str
    target_type: str
    target_id: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


# -----------------------------------------------------------------------------
# Protocol & Review Domain Models (Subtask 2)
# -----------------------------------------------------------------------------


class FrameworkDimension(BaseModel):
    """Single dimension of PICO / PICOC / PECO / SPIDER / FREE with highlight terms."""

    model_config = ConfigDict(frozen=True)

    label: str = ""
    description: str = ""
    terms: list[str] = Field(default_factory=list)
    color: str = "purple"

    @field_validator("label", "description", "color")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("terms")
    @classmethod
    def _clean_terms(cls, value: list[str]) -> list[str]:
        return deduplicate_clean_strings(value)


def normalize_framework_data(
    framework: ProtocolFramework,
    raw_data: dict[str, Any] | None,
) -> dict[str, FrameworkDimension]:
    """Normalize raw dict/strings into structured FrameworkDimension entries for the chosen framework."""
    source = raw_data or {}
    canonical = FRAMEWORK_DIMENSIONS[framework]
    canonical_map = {key: (label, color) for key, label, color in canonical}
    palette = ("purple", "blue", "amber", "emerald", "cyan", "indigo")

    normalized: dict[str, FrameworkDimension] = {}

    # Seed canonical dimensions in deterministic order
    for key, label, default_color in canonical:
        val = source.get(key)
        if isinstance(val, FrameworkDimension):
            normalized[key] = FrameworkDimension(
                label=val.label or label,
                description=val.description,
                terms=val.terms,
                color=val.color or default_color,
            )
        elif isinstance(val, str):
            normalized[key] = FrameworkDimension(
                label=label,
                description=val,
                terms=[],
                color=default_color,
            )
        elif isinstance(val, dict):
            normalized[key] = FrameworkDimension(
                label=str(val.get("label") or label),
                description=str(val.get("description") or ""),
                terms=list(val.get("terms") or []),
                color=str(val.get("color") or default_color),
            )
        else:
            normalized[key] = FrameworkDimension(
                label=label,
                description="",
                terms=[],
                color=default_color,
            )

    # Preserve custom dimensions (always allowed in FREE, and preserved if explicitly supplied)
    extra_idx = len(normalized)
    for raw_key, val in source.items():
        key = str(raw_key).strip()
        if not key or key in canonical_map:
            continue
        fallback_color = palette[extra_idx % len(palette)]
        extra_idx += 1
        default_label = key.replace("_", " ").title()
        if isinstance(val, FrameworkDimension):
            normalized[key] = FrameworkDimension(
                label=val.label or default_label,
                description=val.description,
                terms=val.terms,
                color=val.color or fallback_color,
            )
        elif isinstance(val, str):
            normalized[key] = FrameworkDimension(
                label=default_label,
                description=val,
                terms=[],
                color=fallback_color,
            )
        elif isinstance(val, dict):
            normalized[key] = FrameworkDimension(
                label=str(val.get("label") or default_label),
                description=str(val.get("description") or ""),
                terms=list(val.get("terms") or []),
                color=str(val.get("color") or fallback_color),
            )

    return normalized


class ResearchQuestion(BaseModel):
    """Research Question (RQ-1..RQ-n) supporting Kitchenham & Scoping Reviews."""

    model_config = ConfigDict(frozen=True)

    id: str = ""
    question: str = Field(min_length=1, max_length=2000)
    motivation: str = Field(default="", max_length=2000)

    @field_validator("id", "question", "motivation")
    @classmethod
    def _strip_fields(cls, value: str) -> str:
        return value.strip()

    @field_validator("question")
    @classmethod
    def _ensure_non_empty_question(cls, value: str) -> str:
        if not value:
            raise ValueError("Research question text cannot be empty.")
        return value


class CriterionItem(BaseModel):
    """Numbered Inclusion (`CI-1..n`) or Exclusion (`CE-1..n`) criterion."""

    model_config = ConfigDict(frozen=True)

    code: str = ""
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("code", "text")
    @classmethod
    def _strip_fields(cls, value: str) -> str:
        return value.strip()

    @field_validator("text")
    @classmethod
    def _ensure_non_empty_text(cls, value: str) -> str:
        if not value:
            raise ValueError("Criterion text cannot be empty.")
        return value


def normalize_research_questions(items: list[ResearchQuestion | dict[str, Any]]) -> list[ResearchQuestion]:
    """Ensure every RQ has a clean unique ID (`RQ-1`, `RQ-2`, ...)."""
    parsed = [
        item if isinstance(item, ResearchQuestion) else ResearchQuestion.model_validate(item)
        for item in items
    ]
    seen_ids: set[str] = set()
    normalized: list[ResearchQuestion] = []
    for idx, rq in enumerate(parsed, start=1):
        rq_id = rq.id.upper() if rq.id else f"RQ-{idx}"
        if rq_id.casefold() in seen_ids:
            raise ValueError(f"Duplicate research question ID '{rq_id}'.")
        seen_ids.add(rq_id.casefold())
        normalized.append(
            ResearchQuestion(id=rq_id, question=rq.question, motivation=rq.motivation)
        )
    return normalized


def normalize_criteria(
    items: list[CriterionItem | dict[str, Any]],
    *,
    prefix: str,
) -> list[CriterionItem]:
    """Ensure every criterion has a unique code (`CI-1..n` or `CE-1..n`)."""
    parsed = [
        item if isinstance(item, CriterionItem) else CriterionItem.model_validate(item)
        for item in items
    ]
    seen_codes: set[str] = set()
    normalized: list[CriterionItem] = []
    for idx, crit in enumerate(parsed, start=1):
        code = crit.code.upper() if crit.code else f"{prefix}-{idx}"
        if code.casefold() in seen_codes:
            raise ValueError(f"Duplicate criterion code '{code}'.")
        seen_codes.add(code.casefold())
        normalized.append(CriterionItem(code=code, text=crit.text))
    return normalized


class ReviewProtocol(BaseModel):
    """Full structured SLR / Scoping Review protocol."""

    model_config = ConfigDict(frozen=True)

    framework: ProtocolFramework = ProtocolFramework.PICO
    framework_data: dict[str, FrameworkDimension] = Field(default_factory=dict)
    research_questions: list[ResearchQuestion] = Field(default_factory=list)
    inclusion_criteria: list[CriterionItem] = Field(default_factory=list)
    exclusion_criteria: list[CriterionItem] = Field(default_factory=list)
    exclusion_reasons: list[str] = Field(default_factory=list)
    labels_catalog: list[str] = Field(default_factory=list)
    keywords_include: list[str] = Field(default_factory=list)
    keywords_exclude: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_cross_criteria_codes(self) -> ReviewProtocol:
        inc_codes = {c.code.casefold() for c in self.inclusion_criteria}
        exc_codes = {c.code.casefold() for c in self.exclusion_criteria}
        overlap = inc_codes & exc_codes
        if overlap:
            dup = sorted(overlap)[0].upper()
            raise ValueError(
                f"Criterion code '{dup}' cannot appear in both inclusion and exclusion criteria."
            )
        return self


class HighlightDimensionGroup(BaseModel):
    """Structured highlight group for Rayyan Workbench `Highlights: ON | OFF`."""

    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    color: str
    terms: list[str]


class HighlightConfig(BaseModel):
    """Complete highlight configuration consumed by the Workbench reader."""

    model_config = ConfigDict(frozen=True)

    framework: ProtocolFramework
    include_keywords: list[str]
    exclude_keywords: list[str]
    dimensions: list[HighlightDimensionGroup]


class ReviewCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    description: str = Field(default="", max_length=5000)
    framework: ProtocolFramework = ProtocolFramework.PICO
    framework_data: dict[str, Any] = Field(default_factory=dict)
    research_questions: list[ResearchQuestion | dict[str, Any]] = Field(default_factory=list)
    inclusion_criteria: list[CriterionItem | dict[str, Any]] = Field(default_factory=list)
    exclusion_criteria: list[CriterionItem | dict[str, Any]] = Field(default_factory=list)
    exclusion_reasons: list[str] | None = None
    labels_catalog: list[str] = Field(default_factory=list)
    keywords_include: list[str] = Field(default_factory=list)
    keywords_exclude: list[str] = Field(default_factory=list)
    blind_mode: bool = True
    required_reviewers: int = Field(default=2, ge=1, le=20)
    conflict_resolution_method: ConflictResolutionMethod = Field(default=ConflictResolutionMethod.CONSENSUS)
    attach_agent: bool = True

    @field_validator("title")
    @classmethod
    def _validate_title(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Review title must have at least 2 characters.")
        return cleaned

    @field_validator("description")
    @classmethod
    def _strip_description(cls, value: str) -> str:
        return value.strip()


class ReviewMetadataUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    conflict_resolution_method: ConflictResolutionMethod | None = None

    @field_validator("title")
    @classmethod
    def _validate_optional_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Review title must have at least 2 characters.")
        return cleaned

    @field_validator("description")
    @classmethod
    def _strip_optional_description(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class ProtocolUpdateRequest(BaseModel):
    """Partial or complete protocol update payload."""

    framework: ProtocolFramework | None = None
    framework_data: dict[str, Any] | None = None
    research_questions: list[ResearchQuestion | dict[str, Any]] | None = None
    inclusion_criteria: list[CriterionItem | dict[str, Any]] | None = None
    exclusion_criteria: list[CriterionItem | dict[str, Any]] | None = None
    exclusion_reasons: list[str] | None = None
    labels_catalog: list[str] | None = None
    keywords_include: list[str] | None = None
    keywords_exclude: list[str] | None = None
    conflict_resolution_method: ConflictResolutionMethod | None = None


class ReviewSummary(BaseModel):
    """Lightweight review card item for Dashboard and `list_reviews`."""

    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    description: str
    framework: ProtocolFramework
    blind_mode: bool
    required_reviewers: int = 2
    conflict_resolution_method: ConflictResolutionMethod = ConflictResolutionMethod.CONSENSUS
    my_role: ReviewRole
    member_count: int
    total_articles: int
    lifecycle_status: Literal["active", "archived", "deleted"] = "active"
    archived_at: str | None = None
    archived_by: str | None = None
    deleted_at: str | None = None
    deleted_by: str | None = None
    retention_days: int = 30
    created_by: str
    created_at: str
    updated_at: str


class ReviewDetail(BaseModel):
    """Full review detail including protocol, Blind Mode status, and team members."""

    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    description: str
    blind_mode: bool
    required_reviewers: int = 2
    conflict_resolution_method: ConflictResolutionMethod = ConflictResolutionMethod.CONSENSUS
    my_role: ReviewRole
    protocol: ReviewProtocol
    members: list[ReviewMemberInfo]
    total_articles: int
    lifecycle_status: Literal["active", "archived", "deleted"] = "active"
    archived_at: str | None = None
    archived_by: str | None = None
    deleted_at: str | None = None
    deleted_by: str | None = None
    retention_days: int = 30
    created_by: str
    created_at: str
    updated_at: str


# -----------------------------------------------------------------------------
# Search Batches, Articles & Deduplication Models (Subtask 3)
# -----------------------------------------------------------------------------


class ArticleInput(BaseModel):
    """Normalized bibliographic record produced by file parsers or direct MCP injection."""

    title: str = Field(min_length=1, max_length=3000)
    abstract: str = ""
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    journal: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    doi: str | None = None
    pmid: str | None = None
    arxiv_id: str | None = None
    url: str = ""
    language: str = ""
    publication_type: str = ""
    keywords: list[str] = Field(default_factory=list)
    raw_payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Article title cannot be empty.")
        return cleaned

    @field_validator(
        "abstract",
        "journal",
        "volume",
        "issue",
        "pages",
        "url",
        "language",
        "publication_type",
    )
    @classmethod
    def _strip_str(cls, value: str) -> str:
        return value.strip()

    @field_validator("authors", "keywords")
    @classmethod
    def _clean_list(cls, value: list[str]) -> list[str]:
        return deduplicate_clean_strings(value)


class SearchBatchInfo(BaseModel):
    """Metadata for a single bibliographic import batch (e.g., PubMed, Scopus, IEEE, OpenAlex Snowballing)."""

    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str
    source_name: str
    source_type: BatchSourceType = BatchSourceType.DATABASE
    search_query: str
    filename: str
    file_format: ReferenceFormat
    records_imported: int
    records_skipped: int = 0
    database_total_reported: int | None = None
    searched_at: str | None = None
    imported_at: str | None = None
    search_timezone: str = ""
    platform_interface: str = ""
    collection_index: str = ""
    date_coverage_start: str = ""
    date_coverage_end: str = ""
    language_filters: str = ""
    limits_filters: str = ""
    peer_reviewed_by: str = ""
    peer_review_notes: str = ""
    is_update_search: bool = False
    prior_work_reuse: str = ""
    notes: str = ""
    snowball_direction: str | None = None
    snowball_seed_count: int | None = None
    snowball_provider: str | None = None
    status: Literal["active", "deleted"] = "active"
    deleted_at: str | None = None
    deleted_by: str | None = None
    active_articles_count: int = 0
    created_by: str
    created_at: str


class SearchBatchMetadataInput(BaseModel):
    source_name: str | None = None
    source_type: BatchSourceType | None = None
    search_query: str | None = None
    searched_at: str | None = None
    search_timezone: str | None = None
    platform_interface: str | None = None
    collection_index: str | None = None
    date_coverage_start: str | None = None
    date_coverage_end: str | None = None
    language_filters: str | None = None
    limits_filters: str | None = None
    database_total_reported: int | None = Field(default=None, ge=0)
    peer_reviewed_by: str | None = None
    peer_review_notes: str | None = None
    is_update_search: bool | None = None
    prior_work_reuse: str | None = None
    notes: str | None = None


class BatchDeletionImpact(BaseModel):
    """Preview of impact before logically deleting a Search Batch."""

    model_config = ConfigDict(frozen=True)

    batch_id: str
    source_name: str
    total_linked_articles: int
    exclusive_articles_count: int
    shared_preserved_count: int
    exclusive_with_decisions_count: int
    exclusive_article_ids: list[str] = Field(default_factory=list)
    shared_article_ids: list[str] = Field(default_factory=list)


class BatchLifecycleResult(BaseModel):
    """Outcome of a batch delete/restore operation."""

    model_config = ConfigDict(frozen=True)

    batch: SearchBatchInfo
    affected_articles_count: int
    shared_preserved_count: int


class ArticleRecord(BaseModel):
    """Persisted article record inside a review (Blind-safe metadata view)."""

    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str
    batch_id: str | None = None
    title: str
    normalized_title: str
    abstract: str
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    journal: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    doi: str | None = None
    pmid: str | None = None
    arxiv_id: str | None = None
    url: str = ""
    language: str = ""
    publication_type: str = ""
    keywords: list[str] = Field(default_factory=list)
    dedup_status: DedupStatus = DedupStatus.UNIQUE
    duplicate_of_id: str | None = None
    duplicate_similarity: float | None = None
    ai_rating: float | None = None
    stage: ArticleStage = ArticleStage.SCREENING
    consensus_tiab: ConsensusValue = ConsensusValue.UNDECIDED
    consensus_fulltext: ConsensusValue = ConsensusValue.UNDECIDED
    consensus_exclusion_reason: str | None = None
    labels: list[str] = Field(default_factory=list)
    pdf_status: PdfStatus = PdfStatus.NONE
    is_pilot: bool = False
    record_status: Literal["active", "deleted"] = "active"
    deleted_at: str | None = None
    deleted_by: str | None = None
    copied_from_review_id: str | None = None
    copied_from_article_id: str | None = None
    created_at: str


class ArticleLifecycleRequest(BaseModel):
    """Request to soft-delete, restore, or permanently purge articles."""

    article_ids: list[str] = Field(min_length=1)
    reason: str = ""
    confirm: bool = False


class ArticleLifecycleResult(BaseModel):
    """Result summary for article lifecycle actions."""

    model_config = ConfigDict(frozen=True)

    review_id: str
    action: Literal["soft_delete", "restore", "purge"]
    affected_count: int
    article_ids: list[str] = Field(default_factory=list)


class CopyArticlesRequest(BaseModel):
    """Request to copy selected references between reviews."""

    target_review_id: str = Field(min_length=1)
    article_ids: list[str] = Field(min_length=1)
    fields: list[str] | None = None
    copy_pdfs: bool = False
    copy_labels: bool = False
    copy_decisions: bool = False
    skip_duplicates: bool = True


class CopyArticlesResult(BaseModel):
    """Result summary for copying references between reviews."""

    model_config = ConfigDict(frozen=True)

    source_review_id: str
    target_review_id: str
    target_batch_id: str
    copied_count: int
    skipped_duplicate_count: int
    pdfs_copied_count: int
    copied_article_ids: list[str] = Field(default_factory=list)
    skipped_article_ids: list[str] = Field(default_factory=list)


class DeduplicationReport(BaseModel):
    """Summary returned by automatic or on-demand deduplication runs."""

    model_config = ConfigDict(frozen=True)

    review_id: str
    total_scanned: int
    auto_resolved_count: int
    pending_duplicates_count: int
    unique_remaining_count: int
    resolved_total_in_review: int


class ImportBatchResult(BaseModel):
    """Result of importing a reference file or direct MCP article list."""

    model_config = ConfigDict(frozen=True)

    batch: SearchBatchInfo
    imported_count: int
    skipped_empty_count: int
    deduplication: DeduplicationReport | None = None


class DuplicatePairItem(BaseModel):
    """Side-by-side comparison item for manual duplicate review (85%–97% or unconfirmed)."""

    model_config = ConfigDict(frozen=True)

    duplicate: ArticleRecord
    survivor: ArticleRecord
    similarity: float
    similarity_pct: float
    match_reason: str


# -----------------------------------------------------------------------------
# Screening (Blind Mode), Compute Ratings, Conflicts & Analytics Models (Subtask 4)
# -----------------------------------------------------------------------------


class CriterionCheckStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    UNCLEAR = "unclear"


class ScreeningDecisionInput(BaseModel):
    """Single screening vote submitted by a human reviewer or `agent:antigravity`."""

    article_id: str = Field(min_length=1)
    decision: DecisionValue
    exclusion_reason: str | None = None
    criteria_checks: dict[str, str] = Field(default_factory=dict)
    labels: list[str] = Field(default_factory=list)
    notes: str = Field(default="", max_length=10000)
    evidence_quote: str = Field(default="", max_length=5000)
    evidence_page: int | None = Field(default=None, ge=1)

    @field_validator("exclusion_reason")
    @classmethod
    def _clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("notes", "evidence_quote")
    @classmethod
    def _strip_notes(cls, value: str) -> str:
        return value.strip()

    @field_validator("labels")
    @classmethod
    def _clean_labels(cls, value: list[str]) -> list[str]:
        return deduplicate_clean_strings(value)


class ScreeningDecisionRecord(BaseModel):
    """Persisted screening vote with reviewer identity metadata."""

    model_config = ConfigDict(frozen=True)

    id: str
    article_id: str
    review_id: str
    user_id: str
    username: str
    display_name: str
    is_system_agent: bool
    stage: ScreeningStage
    decision: DecisionValue
    exclusion_reason: str | None = None
    criteria_checks: dict[str, str] = Field(default_factory=dict)
    labels: list[str] = Field(default_factory=list)
    notes: str = ""
    evidence_quote: str = ""
    evidence_page: int | None = None
    version: int = 1
    updated_at: str


class ArticleAnnotationInput(BaseModel):
    """Independent per-user article annotation payload (valid without a screening vote)."""

    notes: str | None = Field(default=None, max_length=10000)
    labels: list[str] | None = None
    criteria_checks: dict[str, Any] | None = None
    evidence_quote: str | None = Field(default=None, max_length=2000)
    evidence_page: int | None = Field(default=None, ge=1)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("notes", "evidence_quote")
    @classmethod
    def _strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip()

    @field_validator("labels")
    @classmethod
    def _clean_optional_labels(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return deduplicate_clean_strings(value)


class ArticleAnnotationRecord(BaseModel):
    """Persisted independent annotation for an article, user, and stage."""

    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str
    article_id: str
    user_id: str
    username: str
    display_name: str
    stage: ScreeningStage
    notes: str = ""
    labels: list[str] = Field(default_factory=list)
    criteria_checks: dict[str, Any] = Field(default_factory=dict)
    evidence_quote: str = ""
    evidence_page: int | None = None
    version: int = 1
    created_at: str
    updated_at: str


class ScreeningHistoryEntry(BaseModel):
    """Append-only event recording screening decision, annotation, or undo transitions."""

    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str
    article_id: str
    user_id: str
    username: str
    display_name: str
    stage: ScreeningStage
    action_type: Literal["decision", "annotation", "undo"]
    prev_decision: DecisionValue | None = None
    new_decision: DecisionValue | None = None
    prev_reason: str | None = None
    new_reason: str | None = None
    prev_labels: list[str] = Field(default_factory=list)
    new_labels: list[str] = Field(default_factory=list)
    prev_notes: str = ""
    new_notes: str = ""
    prev_evidence_quote: str = ""
    new_evidence_quote: str = ""
    prev_evidence_page: int | None = None
    new_evidence_page: int | None = None
    actor_id: str
    source: Literal["web", "mcp", "ai"] = "web"
    correlation_id: str = ""
    target_version: int = 1
    undoes_history_id: str | None = None
    created_at: str


class UndoActionRequest(BaseModel):
    """Request to undo the caller's most recent decision or annotation on an article/stage."""

    article_id: str = Field(min_length=1)
    stage: ScreeningStage = ScreeningStage.TIAB
    expected_version: int | None = Field(default=None, ge=1)


class UndoActionResult(BaseModel):
    """Result returned after an auditable undo transition."""

    model_config = ConfigDict(frozen=True)

    undone_history_id: str
    new_history_id: str
    article_id: str
    stage: ScreeningStage
    restored_decision: DecisionValue | None = None
    restored_annotation: ArticleAnnotationRecord | None = None
    current_version: int


class ArticleStageMembership(BaseModel):
    """Association between an article and a screening stage (tiab/fulltext).

    Tracks explicit enrolment of articles into a stage so that Full Text
    screening is an independent, auditable action — not a side effect of
    TIAB consensus.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str
    article_id: str
    stage: ScreeningStage
    added_at: str
    added_by: str
    added_by_username: str
    source_stage: str
    source_rule: str
    removed_at: str | None = None
    removed_by: str | None = None
    removal_reason: str | None = None
    status: str  # 'active' | 'removed'


class StageMembershipRequest(BaseModel):
    """Request to enrol articles into a stage."""

    article_ids: list[str] = Field(min_length=1)
    stage: ScreeningStage
    source_rule: str = "manual"  # 'manual' | 'auto_consensus' | 'label_based'


class BatchStageMembershipResult(BaseModel):
    """Result of a batch stage enrolment operation."""

    enrolled: list[str]  # article_ids newly enrolled
    already_enrolled: list[str]  # article_ids already active in stage
    skipped: list[str]  # article_ids not found or ineligible
    count: int


class ArticleScreeningView(BaseModel):
    """
    Blind-aware view of an article for the Workbench and MCP tools.
    When `blind_mode == True`, `peer_decisions` is always `[]`, `has_conflict` is `None`,
    and `consensus_tiab` / `consensus_fulltext` are redacted unless finalized into a later stage.
    """

    model_config = ConfigDict(frozen=True)

    article: ArticleRecord
    blind_mode: bool
    my_tiab_decision: ScreeningDecisionRecord | None = None
    my_fulltext_decision: ScreeningDecisionRecord | None = None
    my_annotation: ArticleAnnotationRecord | None = None
    visible_labels: list[str] = Field(default_factory=list)
    peer_decisions: list[ScreeningDecisionRecord] = Field(default_factory=list)
    peer_annotations: list[ArticleAnnotationRecord] = Field(default_factory=list)
    has_conflict: bool | None = None


class ScreeningQueueResponse(BaseModel):
    """Queue payload returned to `agent:antigravity` or human reviewers for blind screening."""

    model_config = ConfigDict(frozen=True)

    review_id: str
    stage: ScreeningStage
    blind_mode: bool
    total_undecided: int
    protocol: ReviewProtocol
    items: list[ArticleRecord]


class WorkbenchFilterParams(BaseModel):
    """Multi-facet query parameters for the Rayyan-style Workbench."""

    stage: ArticleStage | None = None
    screening_stage: ScreeningStage = ScreeningStage.TIAB
    record_status: Literal["active", "deleted", "all"] = "active"
    my_decision: Literal["undecided", "include", "exclude", "maybe"] | None = None
    consensus_filter: Literal[
        "undecided", "include", "exclude", "maybe", "conflict"
    ] | None = None
    reviewer_id: str | None = None
    reviewer_decision: DecisionValue | None = None
    min_rating: float | None = Field(default=None, ge=0.5, le=5.0)
    unrated_only: bool = False
    dedup_status: DedupStatus | None = None
    exclusion_reason: str | None = None
    label: str | None = None
    pdf_status: PdfStatus | None = None
    batch_id: str | None = None
    pilot_only: bool | None = None
    year: int | None = None
    year_min: int | None = None
    year_max: int | None = None
    journal: str | None = None
    author: str | None = None
    language: str | None = None
    publication_type: str | None = None
    highlight_term: str | None = None
    search: str = ""
    sort_by: Literal[
        "rating_desc",
        "rating_asc",
        "year_desc",
        "year_asc",
        "title_asc",
        "created_asc",
        "created_desc",
    ] = "created_asc"
    limit: int = Field(default=100, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)


class PaginatedWorkbench(BaseModel):
    """Paginated Workbench response with total count, cursor, applied filters, sort."""
    model_config = ConfigDict(frozen=True)

    items: list[ArticleScreeningView]
    total_count: int
    limit: int
    offset: int = 0
    next_offset: int | None = None
    next_cursor: str | None = None
    has_more: bool
    applied_filters: dict[str, Any] = Field(default_factory=dict)
    sort: str = ""


class ComputeRatingsReport(BaseModel):
    """Summary of local TF-IDF + LogisticRegression 0.5–5.0★ rating computation."""

    model_config = ConfigDict(frozen=True)

    review_id: str
    trained_on_count: int
    include_train_count: int
    exclude_train_count: int
    articles_rated_count: int
    rating_distribution: dict[str, int]
    top_positive_terms: list[str]
    top_negative_terms: list[str]


class ConflictItem(BaseModel):
    """Disagreement record shown in the Conflicts Hub once `blind_mode == False`."""

    model_config = ConfigDict(frozen=True)

    article: ArticleRecord
    stage: ScreeningStage
    conflict_type: Literal["hard_conflict", "maybe_conflict"]
    decisions: list[ScreeningDecisionRecord]


class ReviewerPairAgreement(BaseModel):
    """Pairwise inter-rater reliability metrics including Cohen's Kappa and Landis & Koch band."""

    model_config = ConfigDict(frozen=True)

    reviewer_a_id: str
    reviewer_a_name: str
    reviewer_b_id: str
    reviewer_b_name: str
    stage: ScreeningStage
    overlapping_articles: int
    agreements_count: int
    conflicts_count: int
    percent_agreement: float
    cohens_kappa: float
    binary_kappa: float | None = None
    landis_koch_interpretation: Literal[
        "poor",
        "slight",
        "fair",
        "moderate",
        "substantial",
        "almost_perfect",
    ]
    confusion_matrix: dict[str, dict[str, int]]


class InterRaterStatsResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    stage: ScreeningStage
    total_conflicts_open: int
    pairs: list[ReviewerPairAgreement]


class ReviewerProgressFacet(BaseModel):
    model_config = ConfigDict(frozen=True)

    user_id: str
    username: str
    display_name: str
    is_system_agent: bool
    decided: int
    undecided: int
    include: int
    exclude: int
    maybe: int


class BatchFacetCount(BaseModel):
    model_config = ConfigDict(frozen=True)

    batch_id: str
    source_name: str
    count: int


class WorkbenchFacets(BaseModel):
    """15+ live dynamic sidebar facets for the Rayyan-faithful Workbench."""

    model_config = ConfigDict(frozen=True)

    review_id: str
    blind_mode: bool
    total_active_articles: int
    decisions: dict[str, int | None]
    my_decisions: dict[str, int]
    reviewer_progress: list[ReviewerProgressFacet]
    stages: dict[str, int]
    minimum_rating: dict[str, int]
    highlights: dict[str, dict[str, int]]
    duplicates: dict[str, int]
    exclusion_reasons: dict[str, int]
    labels: dict[str, int]
    pdf_status: dict[str, int]
    batches: list[BatchFacetCount]
    years: dict[str, int]
    journals: dict[str, int]
    authors: dict[str, int]
    languages: dict[str, int]
    publication_types: dict[str, int]
    pilot: dict[str, int] = Field(default_factory=dict)
    deleted_articles_count: int = 0


class PrismaSourceCount(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_name: str
    source_type: BatchSourceType = BatchSourceType.DATABASE
    batches_count: int
    records_identified: int


class PrismaFlowReport(BaseModel):
    """Complete PRISMA 2020 flow counts (Databases + Citation Searching) + Markdown report."""

    model_config = ConfigDict(frozen=True)

    review_id: str
    review_title: str
    records_by_source: list[PrismaSourceCount]
    total_identified: int
    database_identified: int = 0
    other_methods_identified: int = 0
    duplicates_removed: int
    records_screened: int
    records_excluded_tiab: int
    records_pending_tiab: int
    reports_sought_for_retrieval: int
    reports_not_retrieved: int
    reports_assessed_for_eligibility: int
    reports_excluded_fulltext_total: int
    reports_excluded_fulltext_by_reason: dict[str, int]
    studies_included: int
    reports_included: int = 0
    reports_retrieved: int = 0
    records_removed_administratively: int = 0
    reconciliation_errors: list[str] = Field(default_factory=list)
    markdown: str


# -----------------------------------------------------------------------------
# Full-Text PDF, Open Access, Dynamic Extraction & Quality Models (Subtask 5)
# -----------------------------------------------------------------------------


class PdfPageText(BaseModel):
    model_config = ConfigDict(frozen=True)

    page: int = Field(ge=1)
    text: str


class ArticlePdfInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    article_id: str
    original_filename: str
    source: PdfSource
    page_count: int
    created_at: str
    sha256: str = ""
    attachment_type: str = "published"
    version: int = 1
    is_primary: bool = True
    pipeline_status: str = "ready"
    ocr_applied: bool = False


class ArticleAttachmentInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str
    article_id: str
    attachment_type: AttachmentType = AttachmentType.PUBLISHED
    original_filename: str
    sha256: str
    size_bytes: int = 0
    source: PdfSource = PdfSource.UPLOAD
    version: int = 1
    is_primary: bool = False
    pipeline_status: PdfPipelineStatus = PdfPipelineStatus.READY
    pipeline_error: str = ""
    page_count: int = 0
    ocr_applied: bool = False
    ocr_provider: str = ""
    ocr_error: str = ""
    library_file_id: str | None = None
    uploaded_by: str | None = None
    replaced_by_id: str | None = None
    status: Literal["active", "replaced", "removed"] = "active"
    removed_at: str | None = None
    removed_by: str | None = None
    created_at: str


class ArticleFullTextResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    article_id: str
    title: str
    original_filename: str
    source: PdfSource
    page_count: int
    pages: list[PdfPageText]
    attachment_id: str | None = None
    sha256: str = ""
    pipeline_status: str = "ready"
    ocr_applied: bool = False
    ocr_provider: str = ""
    text_source: Literal["native", "ocr", "empty"] = "native"


class EvidenceLocationMatch(BaseModel):
    model_config = ConfigDict(frozen=True)

    found: bool
    page: int | None = None
    matched_snippet: str = ""


class BulkPdfMatchEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    filename: str
    article_id: str
    article_title: str
    match_method: Literal["exact_doi", "exact_pmid", "exact_arxiv", "fuzzy_title"]
    confidence: float


class BulkPdfUnmatchedEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    filename: str
    reason: str


class BulkPdfCandidateMatch(BaseModel):
    model_config = ConfigDict(frozen=True)

    article_id: str
    article_title: str
    year: int | None = None
    doi: str | None = None
    match_method: str
    confidence: float
    reason: str = ""


class BulkPdfPreviewItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    staging_id: str | None = None
    filename: str
    sha256: str = ""
    size_bytes: int = 0
    page_count: int = 0
    pipeline_status: PdfPipelineStatus = PdfPipelineStatus.READY
    pipeline_error: str = ""
    match_status: Literal["matched", "ambiguous", "unmatched", "failed"] = "unmatched"
    suggested_article_id: str | None = None
    suggested_article_title: str | None = None
    match_method: str | None = None
    confidence: float = 0.0
    reason: str = ""
    candidates: list[BulkPdfCandidateMatch] = Field(default_factory=list)


class BulkPdfPreviewReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    total_files: int
    matched_count: int
    ambiguous_count: int
    unmatched_count: int
    failed_count: int
    items: list[BulkPdfPreviewItem] = Field(default_factory=list)


class BulkPdfConfirmAssignment(BaseModel):
    staging_id: str = Field(min_length=1)
    article_id: str = Field(min_length=1)
    attachment_type: AttachmentType = AttachmentType.PUBLISHED
    is_primary: bool = True


class BulkPdfConfirmRequest(BaseModel):
    assignments: list[BulkPdfConfirmAssignment] = Field(min_length=1)


class BulkPdfUploadReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    total_files: int
    matched_count: int
    matched: list[BulkPdfMatchEntry]
    unmatched: list[BulkPdfUnmatchedEntry]
    ambiguous_count: int = 0
    ambiguous: list[BulkPdfPreviewItem] = Field(default_factory=list)
    failed_count: int = 0
    items: list[BulkPdfPreviewItem] = Field(default_factory=list)


class PdfReferenceSuggestion(BaseModel):
    model_config = ConfigDict(frozen=True)

    staging_id: str
    filename: str
    sha256: str
    size_bytes: int
    page_count: int
    pipeline_status: PdfPipelineStatus
    status: Literal[
        "ready_for_confirmation",
        "missing_doi",
        "ambiguous_doi",
        "metadata_not_found",
    ]
    requires_confirmation: bool = True
    detected_doi: str | None = None
    candidate_dois: list[str] = Field(default_factory=list)
    detected_pmid: str | None = None
    detected_arxiv_id: str | None = None
    metadata_source: str = "pdf_heuristic"
    suggested_article: ArticleInput
    duplicate_article_id: str | None = None
    duplicate_article_title: str | None = None
    warnings: list[str] = Field(default_factory=list)


class ConfirmPdfReferenceRequest(BaseModel):
    staging_id: str = Field(min_length=1)
    confirm: bool = True
    article: ArticleInput
    attachment_type: AttachmentType = AttachmentType.PUBLISHED
    source_name: str = Field(default="PDF Import", min_length=1, max_length=200)


class ConfirmPdfReferenceResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    article: ArticleRecord
    attachment: ArticleAttachmentInfo
    batch_id: str


class OcrRunResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    attachment: ArticleAttachmentInfo
    success: bool
    ocr_provider: str = ""
    chars_extracted: int = 0
    error: str = ""
    sha256_preserved: bool = True
    original_readable: bool = True


class RemoveAttachmentRequest(BaseModel):
    reason: str = Field(default="", max_length=1000)


class OpenAccessItemResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    article_id: str
    title: str
    status: Literal["downloaded", "already_uploaded", "not_found", "error"]
    source: PdfSource | None = None
    detail: str = ""


class OpenAccessFetchReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    attempted_count: int
    downloaded_count: int
    already_uploaded_count: int
    not_found_count: int
    results: list[OpenAccessItemResult]


class ExtractionFieldType(StrEnum):
    TEXT = "text"
    TEXTAREA = "textarea"
    NUMBER = "number"
    SELECT = "select"
    MULTI_SELECT = "multi_select"
    BOOLEAN = "boolean"


class ExtractionSectionType(StrEnum):
    EXTRACTION = "extraction"
    QUALITY = "quality"


class ExtractionTemplateId(StrEnum):
    SLR_MATRIX = "slr_matrix"
    KITCHENHAM_QA = "kitchenham_qa"
    COCHRANE_ROB2 = "cochrane_rob2"
    NEWCASTLE_OTTAWA = "newcastle_ottawa"


class ExtractionStatus(StrEnum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class ExtractionFieldDef(BaseModel):
    """Single field definition in a review's dynamic Extraction & Quality form."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=300)
    section: ExtractionSectionType = ExtractionSectionType.EXTRACTION
    field_type: ExtractionFieldType = ExtractionFieldType.TEXTAREA
    description: str = Field(default="", max_length=1000)
    group: str = Field(default="General", max_length=120)
    order: int = Field(default=0, ge=0)
    active: bool = True
    required: bool = False
    evidence_required: bool = False
    options: list[str] = Field(default_factory=list)
    option_scores: dict[str, float] = Field(default_factory=dict)

    @field_validator("id", "label", "description", "group")
    @classmethod
    def _clean_str(cls, value: str) -> str:
        return value.strip()

    @field_validator("options")
    @classmethod
    def _clean_opts(cls, value: list[str]) -> list[str]:
        return deduplicate_clean_strings(value)


class ExtractionSchemaRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str
    version: int
    fields: list[ExtractionFieldDef]
    max_quality_score: float
    updated_at: str


class ExtractionFieldValue(BaseModel):
    """Extracted datum with verbatim quote and 1-based PDF page provenance."""

    model_config = ConfigDict(frozen=True)

    value: Any = None
    evidence_quote: str = Field(default="", max_length=5000)
    evidence_page: int | None = Field(default=None, ge=1)
    notes: str = Field(default="", max_length=5000)

    @field_validator("evidence_quote", "notes")
    @classmethod
    def _strip_txt(cls, value: str) -> str:
        return value.strip()


class ExtractionRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    article_id: str
    review_id: str
    user_id: str
    username: str
    display_name: str
    is_system_agent: bool
    is_consensus: bool
    schema_version: int = 1
    status: ExtractionStatus = ExtractionStatus.IN_PROGRESS
    completed_at: str | None = None
    values: dict[str, ExtractionFieldValue]
    quality_total_score: float | None = None
    updated_at: str


class ArticleExtractionsView(BaseModel):
    """
    Blind-aware view of structured extractions for an article.
    While `blind_mode == True`, `peer_extractions` is `[]` and `consensus_extraction` is `None`.
    """

    model_config = ConfigDict(frozen=True)

    article_id: str
    review_id: str
    blind_mode: bool
    schema_def: ExtractionSchemaRecord | None = None
    saved_schema_def: ExtractionSchemaRecord | None = None
    my_extraction: ExtractionRecord | None = None
    peer_extractions: list[ExtractionRecord] = Field(default_factory=list)
    consensus_extraction: ExtractionRecord | None = None


class ExtractionEnrollRequest(BaseModel):
    source_stage: Literal["tiab", "fulltext"] = "tiab"
    selection: Literal["included", "maybe", "label", "explicit"] = "included"
    label: str | None = None
    article_ids: list[str] | None = None
    preview_only: bool = False


class ExtractionEnrollmentItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str
    article_id: str
    source_stage: str
    source_filter: str
    source_label: str = ""
    added_by: str
    added_by_username: str = ""
    added_at: str
    status: Literal["active", "removed"] = "active"


class ExtractionEnrollResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    eligible_count: int
    already_enrolled_count: int
    enrolled_count: int
    preview_only: bool = False
    eligible_articles: list[ArticleRecord] = Field(default_factory=list)
    enrollments: list[ExtractionEnrollmentItem] = Field(default_factory=list)


class ExtractionQueueItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    article: ArticleRecord
    enrollment: ExtractionEnrollmentItem
    my_status: ExtractionStatus = ExtractionStatus.NOT_STARTED
    my_schema_version: int | None = None
    completed_reviewers_count: int = 0
    has_consensus: bool = False


class PaginatedExtractionQueue(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: list[ExtractionQueueItem]
    total_count: int
    limit: int
    offset: int
    has_more: bool


class ReviewerExtractionProgress(BaseModel):
    model_config = ConfigDict(frozen=True)

    user_id: str
    username: str
    display_name: str
    in_progress_count: int
    completed_count: int


class ExtractionProgressReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    blind_mode: bool
    total_enrolled: int
    my_not_started: int
    my_in_progress: int
    my_completed: int
    consensus_completed: int = 0
    by_reviewer: list[ReviewerExtractionProgress] = Field(default_factory=list)


# -----------------------------------------------------------------------------
# Extended Methodological Parity Models (Subtask 5B / Issue #11)
# -----------------------------------------------------------------------------


class SnowballReport(BaseModel):
    """Result of OpenAlex backward/forward Snowballing from seed/included articles."""

    model_config = ConfigDict(frozen=True)

    review_id: str
    direction: SnowballDirection
    seed_articles_count: int
    seeds_resolved_in_openalex: int
    candidates_fetched: int
    batch_id: str | None = None
    imported_count: int
    duplicates_flagged_or_resolved: int = 0


class CalibrationSampleReport(BaseModel):
    """Result of drawing or inspecting a reproducible Calibration Pilot Sample."""

    model_config = ConfigDict(frozen=True)

    review_id: str
    seed: int
    sample_size_requested: int
    pilot_articles_count: int
    pilot_article_ids: list[str]


PrismaSChecklistStatus = Literal["missing", "complete", "not_applicable"]


class PrismaSChecklistItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    item_number: int
    section: str
    title: str
    title_pt: str
    status: PrismaSChecklistStatus = "missing"
    comment: str = ""
    updated_at: str | None = None


class PrismaSChecklistItemUpdate(BaseModel):
    item_number: int = Field(ge=1, le=16)
    status: PrismaSChecklistStatus
    comment: str = ""


class PrismaSChecklistUpdateRequest(BaseModel):
    items: list[PrismaSChecklistItemUpdate]


class PrismaSRow(BaseModel):
    """Single row of a PRISMA-S Search Strategy Appendix table."""

    model_config = ConfigDict(frozen=True)

    batch_id: str
    source_name: str
    source_type: BatchSourceType
    search_query: str
    file_format: ReferenceFormat
    filename: str
    records_imported: int
    records_skipped: int = 0
    database_total_reported: int | None = None
    search_date: str | None = None
    searched_at: str | None = None
    imported_at: str
    search_timezone: str = ""
    platform_interface: str = ""
    collection_index: str = ""
    date_coverage_start: str = ""
    date_coverage_end: str = ""
    language_filters: str = ""
    limits_filters: str = ""
    peer_reviewed_by: str = ""
    peer_review_notes: str = ""
    is_update_search: bool = False
    prior_work_reuse: str = ""
    notes: str = ""
    snowball_direction: str | None = None
    snowball_seed_count: int | None = None
    snowball_provider: str | None = None


class PrismaSAppendix(BaseModel):
    """Complete PRISMA-S appendix (JSON rows, Markdown table, CSV, and 16-item checklist)."""

    model_config = ConfigDict(frozen=True)

    review_id: str
    review_title: str
    total_searches: int
    total_records_retrieved: int
    rows: list[PrismaSRow]
    checklist: list[PrismaSChecklistItem] = Field(default_factory=list)
    markdown: str
    csv_text: str


class ReviewBackupSummary(BaseModel):
    """Summary returned after restoring a portable `.crivo.json` or `.zip` review backup."""

    model_config = ConfigDict(frozen=True)

    review_id: str
    title: str
    batches_restored: int
    articles_restored: int
    decisions_restored: int
    extractions_restored: int
    pdfs_restored: int


# -----------------------------------------------------------------------------
# User Profile, Password Change, Email Verification & Invitations (Subtask 12)
# -----------------------------------------------------------------------------


class UserProfileUpdateRequest(BaseModel):
    """Update profile fields (display_name and/or username) without changing email."""

    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    username: str | None = Field(default=None, min_length=2, max_length=64)

    @field_validator("display_name")
    @classmethod
    def _clean_display(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Display name cannot be empty.")
        return cleaned

    @field_validator("username")
    @classmethod
    def _clean_username(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Username cannot be empty.")
        if cleaned.lower().startswith("agent:"):
            raise ValueError("Prefix 'agent:' is reserved for system AI reviewers.")
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("Username cannot contain whitespace.")
        return cleaned


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class ReviewInvitationInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str
    email: str
    role: ReviewRole
    status: Literal["pending", "accepted", "revoked"]
    invited_by: str
    expires_at: str
    created_at: str


class InviteMemberResult(BaseModel):
    """Outcome of inviting a colleague by username or email."""

    model_config = ConfigDict(frozen=True)

    outcome: Literal["member_added", "invitation_sent"]
    member: ReviewMemberInfo | None = None
    invitation: ReviewInvitationInfo | None = None
    email_dispatched: bool = False


# -----------------------------------------------------------------------------
# Personal Library ("My Library") Models (Subtask 21)
# -----------------------------------------------------------------------------


class LibraryReviewLinkInfo(BaseModel):
    """Link associating a private My Library PDF to a review article."""

    model_config = ConfigDict(frozen=True)

    id: str
    library_file_id: str
    review_id: str
    review_title: str
    article_id: str
    article_title: str
    created_at: str


class LibraryQuotaInfo(BaseModel):
    """Per-user storage quota and usage counters."""

    model_config = ConfigDict(frozen=True)

    used_bytes: int
    unique_disk_bytes: int
    quota_bytes: int
    max_file_bytes: int
    file_count: int
    percent_used: float


class LibraryFileRecord(BaseModel):
    """Private My Library PDF metadata and active review links."""

    model_config = ConfigDict(frozen=True)

    id: str
    user_id: str
    sha256: str
    size_bytes: int
    mime_type: str = "application/pdf"
    original_filename: str
    display_name: str
    page_count: int = 0
    extraction_status: Literal["pending", "ready", "failed"] = "ready"
    metadata_title: str = ""
    detected_doi: str | None = None
    detected_pmid: str | None = None
    detected_arxiv_id: str | None = None
    links: list[LibraryReviewLinkInfo] = Field(default_factory=list)
    created_at: str
    updated_at: str


class LibraryUploadResult(BaseModel):
    """Upload outcome including SHA-256 deduplication status and updated quota."""

    model_config = ConfigDict(frozen=True)

    file: LibraryFileRecord
    deduplicated: bool = False
    quota: LibraryQuotaInfo


class LibraryDeletePreview(BaseModel):
    """Preview of active review links affected before deleting a library file."""

    model_config = ConfigDict(frozen=True)

    file_id: str
    display_name: str
    affected_links_count: int
    affected_links: list[LibraryReviewLinkInfo] = Field(default_factory=list)


class LibraryRenameRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=300)

    @field_validator("display_name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Display name cannot be empty.")
        return cleaned


class LibraryAttachRequest(BaseModel):
    review_id: str = Field(min_length=1)
    article_id: str = Field(min_length=1)


class LibraryBulkAttachRequest(BaseModel):
    file_ids: list[str] | None = None


class LibraryItemCreateRequest(BaseModel):
    """Personal bibliographic item saved in My Library."""

    title: str = Field(min_length=1, max_length=3000)
    abstract: str = ""
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    journal: str = ""
    doi: str | None = None
    pmid: str | None = None
    arxiv_id: str | None = None
    url: str = ""
    tags: list[str] = Field(default_factory=list)
    notes: str = ""
    library_file_id: str | None = None

    @field_validator("title")
    @classmethod
    def _clean_item_title(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Library item title cannot be empty.")
        return cleaned


class LibraryItemRecord(BaseModel):
    """Persisted personal bibliographic record in My Library."""

    model_config = ConfigDict(frozen=True)

    id: str
    user_id: str
    library_file_id: str | None = None
    title: str
    abstract: str = ""
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    journal: str = ""
    doi: str | None = None
    pmid: str | None = None
    arxiv_id: str | None = None
    url: str = ""
    tags: list[str] = Field(default_factory=list)
    notes: str = ""
    created_at: str
    updated_at: str


class BulkLibraryAttachEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    file_id: str
    filename: str
    article_id: str
    article_title: str
    match_method: Literal["exact_doi", "exact_pmid", "exact_arxiv", "fuzzy_title"]
    confidence: float


class BulkLibraryAttachUnmatched(BaseModel):
    model_config = ConfigDict(frozen=True)

    file_id: str
    filename: str
    reason: str


class BulkLibraryAttachReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    total_files_checked: int
    matched_count: int
    unmatched_count: int
    matched: list[BulkLibraryAttachEntry] = Field(default_factory=list)
    unmatched: list[BulkLibraryAttachUnmatched] = Field(default_factory=list)


# -----------------------------------------------------------------------------
# Risk of Bias Independent Module Models (Subtask 24 / Issue #26)
# -----------------------------------------------------------------------------

RobInstrumentKey = Literal["rob2", "mmat", "nos_cohort", "nos_case_control"]
RobAssessmentStatus = Literal["not_started", "in_progress", "complete"]


class RobOptionDef(BaseModel):
    model_config = ConfigDict(frozen=True)

    value: str
    label: str
    label_pt: str
    score: float | None = None


class RobQuestionDef(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    domain_id: str
    prompt: str
    prompt_pt: str
    options: list[RobOptionDef] = Field(default_factory=list)
    required: bool = True
    conditional_note: str | None = None
    conditional_note_pt: str | None = None


class RobDomainDef(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    title_pt: str
    questions: list[RobQuestionDef] = Field(default_factory=list)
    max_stars: float | None = None


class RobCategoryDef(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    label_pt: str
    domains: list[RobDomainDef] = Field(default_factory=list)


class RobInstrumentSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    instrument_key: RobInstrumentKey
    name: str
    version: str
    reference_citation: str
    license_note: str
    adopted_at: str
    algorithm_disclaimer: str
    algorithm_disclaimer_pt: str
    requires_outcome: bool = False
    requires_study_category: bool = False
    domains: list[RobDomainDef] = Field(default_factory=list)
    categories: list[RobCategoryDef] = Field(default_factory=list)
    overall_options: list[str] = Field(default_factory=list)


class RobResponseInput(BaseModel):
    domain_id: str
    question_id: str
    response_value: str = ""
    justification: str = ""
    evidence_quote: str = ""
    evidence_page: int | None = Field(default=None, ge=1)


class RobDomainJudgment(BaseModel):
    model_config = ConfigDict(frozen=True)

    domain_id: str
    suggested_judgment: str | None = None
    final_judgment: str | None = None
    justification: str = ""
    evidence_quote: str = ""
    evidence_page: int | None = None


class RobSubmitRequest(BaseModel):
    instrument_key: RobInstrumentKey
    outcome_label: str = ""
    study_category: str | None = None
    responses: list[RobResponseInput] = Field(default_factory=list)
    domain_judgments: dict[str, RobDomainJudgment] = Field(default_factory=dict)
    final_overall_judgment: str | None = None
    notes: str = ""
    mark_complete: bool = False


class RobResponseRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    assessment_id: str
    domain_id: str
    question_id: str
    response_value: str
    justification: str = ""
    evidence_quote: str = ""
    evidence_page: int | None = None
    updated_at: str


class RobAssessmentRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str
    article_id: str
    assessor_id: str
    assessor_username: str | None = None
    assessor_display_name: str | None = None
    instrument_key: RobInstrumentKey
    instrument_version_id: str
    outcome_label: str = ""
    study_category: str | None = None
    status: RobAssessmentStatus
    is_consensus: bool = False
    suggested_overall_judgment: str | None = None
    final_overall_judgment: str | None = None
    domain_judgments: dict[str, RobDomainJudgment] = Field(default_factory=dict)
    score_total: float | None = None
    score_max: float | None = None
    notes: str = ""
    responses: list[RobResponseRecord] = Field(default_factory=list)
    created_at: str
    updated_at: str
    completed_at: str | None = None


class RobUnmatchedAnswer(BaseModel):
    model_config = ConfigDict(frozen=True)

    domain_id: str
    question_id: str | None = None
    kind: Literal["question", "domain_judgment", "overall_judgment"]
    assessor_values: dict[str, str] = Field(default_factory=dict)


class ArticleRobView(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    article_id: str
    instrument_key: RobInstrumentKey
    outcome_label: str = ""
    blind_mode_active: bool
    my_assessment: RobAssessmentRecord | None = None
    peer_assessments: list[RobAssessmentRecord] = Field(default_factory=list)
    consensus_assessment: RobAssessmentRecord | None = None
    unmatched_answers: list[RobUnmatchedAnswer] = Field(default_factory=list)
    existing_outcomes: list[str] = Field(default_factory=list)


class RobSummaryItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    article_id: str
    title: str
    outcome_label: str = ""
    instrument_key: RobInstrumentKey
    my_status: RobAssessmentStatus = "not_started"
    my_suggested_judgment: str | None = None
    my_final_judgment: str | None = None
    consensus_status: RobAssessmentStatus | None = None
    consensus_judgment: str | None = None
    has_unmatched_answers: bool = False
    peer_count: int = 0


class RobExportResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    format: Literal["csv", "json"]
    filename: str
    content: str
    record_count: int
    blind_mode_active: bool


# -----------------------------------------------------------------------------
# Overview & Review Progress Models (Subtask 27 / Issue #29)
# -----------------------------------------------------------------------------


class StageProgressCounts(BaseModel):
    model_config = ConfigDict(frozen=True)

    total_articles: int
    pending: int
    include: int
    exclude: int
    maybe: int = 0
    conflicts: int = 0


class FullTextRetrievalSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    sought: int
    retrieved: int
    not_retrieved: int
    assessed: int
    missing_pdfs: int


class ExtractionOverviewSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    enrolled: int
    not_started: int
    in_progress: int
    completed: int
    consensus_completed: int


class RobOverviewSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    total_assessments: int
    in_progress: int
    completed: int
    consensus_completed: int


class ReviewerOverviewProgress(BaseModel):
    model_config = ConfigDict(frozen=True)

    user_id: str
    username: str
    display_name: str
    role: ReviewRole
    tiab_voted: int
    tiab_remaining: int
    fulltext_voted: int
    fulltext_remaining: int
    extraction_completed: int
    rob_completed: int
    estimated_active_minutes: float
    is_self: bool = False


class OverviewAlert(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    severity: Literal["warning", "info"]
    target_tab: str
    count: int
    message: str
    message_pt: str


class ReviewProgressReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    blind_mode: bool
    total_active_articles: int
    pending_duplicates: int
    included_count: int
    excluded_count: int
    tiab: StageProgressCounts
    fulltext: StageProgressCounts
    fulltext_retrieval: FullTextRetrievalSummary
    extraction: ExtractionOverviewSummary
    risk_of_bias: RobOverviewSummary
    prisma_s_missing_count: int
    reviewers: list[ReviewerOverviewProgress] = Field(default_factory=list)
    alerts: list[OverviewAlert] = Field(default_factory=list)
    session_time_rule: str


# -----------------------------------------------------------------------------
# ResearchPilot Integrated AI Suite (Subtask 29 / Issue #31)
# -----------------------------------------------------------------------------

AiProviderType = Literal["local_heuristic", "openai_compatible", "mcp_agent"]
AiTaskType = Literal["analyzer", "reviewer", "review_articles", "auto_extraction", "help_center"]
AiRunStatus = Literal["completed", "failed", "timeout"]
AiSuggestionStatus = Literal["suggested", "accepted", "rejected"]


class AiProviderConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    provider: AiProviderType = "local_heuristic"
    model_name: str = "crivo-local-researchpilot-v1"
    base_url: str | None = None
    api_key_env: str = "CRIVO_AI_API_KEY"
    timeout_seconds: float = Field(default=20.0, ge=1.0, le=120.0)
    max_retries: int = Field(default=1, ge=0, le=5)
    max_tokens: int = Field(default=1200, ge=128, le=8192)
    temperature: float = Field(default=0.0, ge=0.0, le=1.0)


class AiCriterionEvaluation(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    kind: Literal["inclusion", "exclusion"]
    text: str
    status: Literal["pass", "fail", "uncertain"]
    rationale: str
    evidence_quote: str | None = None
    evidence_page: int | None = None


class AiEvidenceQuote(BaseModel):
    model_config = ConfigDict(frozen=True)

    criterion: str
    quote: str
    page: int | None = None


class AiRunRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str
    task_type: AiTaskType
    provider_name: str
    model_name: str
    prompt_template: str
    params_json: dict[str, Any] = Field(default_factory=dict)
    article_id: str | None = None
    requested_by: str
    status: AiRunStatus
    output_json: dict[str, Any] = Field(default_factory=dict)
    error_message: str = ""
    duration_ms: int = 0
    created_at: str


class AiAnalyzerRequest(BaseModel):
    article_id: str = Field(..., min_length=1)
    stage: ScreeningStage = ScreeningStage.TIAB


class AiAnalyzerResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    ai_run_id: str
    review_id: str
    article_id: str
    stage: ScreeningStage
    suggested_decision: DecisionValue
    confidence: float
    exclusion_reason: str | None = None
    summary: str
    criteria_evaluations: list[AiCriterionEvaluation] = Field(default_factory=list)
    evidence_quotes: list[AiEvidenceQuote] = Field(default_factory=list)
    provider_name: str
    model_name: str


class AiReviewerQueueRequest(BaseModel):
    stage: ScreeningStage = ScreeningStage.TIAB
    limit: int = Field(default=10, ge=1, le=50)


class AiReviewerQueueItemResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    article_id: str
    decision: DecisionValue | None = None
    exclusion_reason: str | None = None
    evidence_quote: str | None = None
    evidence_page: int | None = None
    blind_redacted: bool = False


class AiReviewerBatchResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    ai_run_id: str
    review_id: str
    stage: ScreeningStage
    reviewer_username: str
    processed_count: int
    items: list[AiReviewerQueueItemResult] = Field(default_factory=list)


class AiCorpusQuestionRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    article_ids: list[str] = Field(default_factory=list)


class AiCorpusCitation(BaseModel):
    model_config = ConfigDict(frozen=True)

    article_id: str
    article_title: str
    quote: str
    page: int | None = None


class AiCorpusAnswerResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    ai_run_id: str
    review_id: str
    question: str
    answer: str
    insufficient_evidence: bool
    citations: list[AiCorpusCitation] = Field(default_factory=list)


class AiAutoExtractRequest(BaseModel):
    article_id: str = Field(..., min_length=1)


class AiExtractionSuggestionRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str
    article_id: str
    ai_run_id: str
    field_id: str
    suggested_value: Any = None
    evidence_quote: str = ""
    evidence_page: int | None = None
    confidence: float = 0.0
    status: AiSuggestionStatus = "suggested"
    reviewed_by: str | None = None
    reviewed_at: str | None = None
    created_at: str


class AiAutoExtractionResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    ai_run_id: str
    review_id: str
    article_id: str
    suggestions: list[AiExtractionSuggestionRecord] = Field(default_factory=list)


class AiSuggestionDecisionRequest(BaseModel):
    action: Literal["accept", "reject"]
    edited_value: Any = None


class AiHelpRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)


class AiHelpResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    ai_run_id: str
    review_id: str
    question: str
    answer: str
    sources: list[str] = Field(default_factory=list)


class ReviewReadinessChecklist(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    has_criteria: bool
    inclusion_criteria_count: int
    exclusion_criteria_count: int
    decision_method_configured: bool
    conflict_resolution_method: ConflictResolutionMethod
    required_reviewers: int
    has_multiple_reviewers: bool
    member_count: int
    blind_mode_enabled: bool
    has_imported_batches: bool
    total_articles: int
    pending_duplicates: int
    dedup_completed: bool
    warnings: list[str] = Field(default_factory=list)


# -----------------------------------------------------------------------------
# Durable Background Jobs & Resiliency (Subtask 34 / Issue #36)
# -----------------------------------------------------------------------------

BackgroundJobType = Literal[
    "deduplication",
    "compute_ratings",
    "fetch_open_access_pdfs",
    "snowballing",
    "export_zip",
]
BackgroundJobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]


class BackgroundJobCreateRequest(BaseModel):
    job_type: BackgroundJobType
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str = ""
    max_attempts: int = Field(default=3, ge=1, le=10)


class BackgroundJobRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    review_id: str
    requested_by: str
    job_type: BackgroundJobType
    payload_json: dict[str, Any] = Field(default_factory=dict)
    status: BackgroundJobStatus
    progress: int = 0
    progress_message: str = ""
    attempts: int = 0
    max_attempts: int = 3
    next_retry_at: str | None = None
    idempotency_key: str = ""
    result_json: dict[str, Any] = Field(default_factory=dict)
    error: str = ""
    error_kind: str = ""
    cancel_requested: bool = False
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    updated_at: str
