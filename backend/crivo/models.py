"""Pydantic v2 domain models, enums, and DTOs for Crivo SLR."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ReviewRole(StrEnum):
    OWNER = "owner"
    COLLABORATOR = "collaborator"
    REVIEWER = "reviewer"
    VIEWER = "viewer"


class Permission(StrEnum):
    VIEW_REVIEW = "view_review"
    SCREEN_AND_EXTRACT = "screen_and_extract"
    IMPORT_AND_CURATE = "import_and_curate"
    EDIT_PROTOCOL = "edit_protocol"
    TOGGLE_BLIND_AND_RESOLVE = "toggle_blind_and_resolve"
    MANAGE_TEAM_AND_REVIEW = "manage_team_and_review"


class ProtocolFramework(StrEnum):
    PICO = "PICO"
    PICOC = "PICOC"
    PECO = "PECO"
    SPIDER = "SPIDER"
    FREE = "FREE"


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


class ConsensusValue(StrEnum):
    UNDECIDED = "undecided"
    INCLUDE = "include"
    EXCLUDE = "exclude"
    MAYBE = "maybe"


class PdfStatus(StrEnum):
    NONE = "none"
    UPLOADED = "uploaded"
    NOT_RETRIEVED = "not_retrieved"


class PdfSource(StrEnum):
    UPLOAD = "upload"
    UNPAYWALL = "unpaywall"
    OPENALEX = "openalex"
    EUROPEPMC = "europepmc"
    ARXIV = "arxiv"


class UserPublic(BaseModel):
    """Public user representation safe to serialize over REST and MCP (excludes password_hash)."""

    model_config = ConfigDict(frozen=True)

    id: str
    username: str
    email: str
    display_name: str
    is_system_agent: bool = False
    is_local_owner: bool = False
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
