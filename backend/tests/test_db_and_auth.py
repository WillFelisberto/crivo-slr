"""Unit tests for Subtask 1: SQLite WAL schema, bcrypt + PyJWT auth, bootstrap principals, and RBAC."""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError as PydanticValidationError

from crivo.auth import (
    AuthenticationError,
    AuthService,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
    hash_password,
    verify_password,
)
from crivo.config import AGENT_USERNAME, CrivoSettings
from crivo.db import EXPECTED_TABLES, Database, new_id, utc_now_iso
from crivo.models import (
    Permission,
    ReviewRole,
    UserRegisterRequest,
)


@pytest.fixture
def env_setup(tmp_path: Path) -> tuple[CrivoSettings, Database, AuthService]:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "crivo_data")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    return settings, db, auth


def _insert_sample_review(db: Database, owner_id: str, title: str = "SLR on AI Screening") -> str:
    review_id = new_id()
    now = utc_now_iso()
    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO reviews (id, title, description, framework, blind_mode, created_by, created_at, updated_at)
            VALUES (?, ?, 'Test description', 'PICOC', 1, ?, ?, ?)
            """,
            (review_id, title, owner_id, now, now),
        )
        conn.execute(
            """
            INSERT INTO review_members (review_id, user_id, role, added_at)
            VALUES (?, ?, 'owner', ?)
            """,
            (review_id, owner_id, now),
        )
    return review_id


def test_sqlite_wal_pragmas_and_complete_schema(
    env_setup: tuple[CrivoSettings, Database, AuthService],
) -> None:
    _, db, _ = env_setup
    pragmas = db.get_pragmas()
    assert pragmas["journal_mode"] == "wal"
    assert pragmas["foreign_keys"] == 1
    assert pragmas["busy_timeout"] == 5000

    tables = db.list_tables()
    assert EXPECTED_TABLES.issubset(tables)
    assert len(EXPECTED_TABLES) == 15

    # Calling init_schema repeatedly is idempotent
    db.init_schema()
    assert EXPECTED_TABLES.issubset(db.list_tables())


def test_schema_constraints_and_cascading_deletes(
    env_setup: tuple[CrivoSettings, Database, AuthService],
) -> None:
    _, db, auth = env_setup
    owner, agent = auth.bootstrap_defaults()
    review_id = _insert_sample_review(db, owner.id)

    article_id = new_id()
    now = utc_now_iso()
    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO articles (id, review_id, title, normalized_title, ai_rating, created_at)
            VALUES (?, ?, 'Sample Paper', 'sample paper', 4.5, ?)
            """,
            (article_id, review_id, now),
        )
        conn.execute(
            """
            INSERT INTO screening_decisions (
                id, article_id, review_id, user_id, stage, decision, updated_at
            ) VALUES (?, ?, ?, ?, 'tiab', 'include', ?)
            """,
            (new_id(), article_id, review_id, owner.id, now),
        )
        conn.execute(
            """
            INSERT INTO screening_decisions (
                id, article_id, review_id, user_id, stage, decision, updated_at
            ) VALUES (?, ?, ?, ?, 'tiab', 'exclude', ?)
            """,
            (new_id(), article_id, review_id, agent.id, now),
        )

    # Duplicate vote on same (article_id, user_id, stage) must violate UNIQUE constraint
    with pytest.raises(sqlite3.IntegrityError), db.connect() as conn:
        conn.execute(
            """
            INSERT INTO screening_decisions (
                id, article_id, review_id, user_id, stage, decision, updated_at
            ) VALUES (?, ?, ?, ?, 'tiab', 'maybe', ?)
            """,
            (new_id(), article_id, review_id, owner.id, now),
        )

    # Out-of-range ai_rating (> 5.0) must violate CHECK constraint
    with pytest.raises(sqlite3.IntegrityError), db.connect() as conn:
        conn.execute(
            """
            INSERT INTO articles (id, review_id, title, ai_rating, created_at)
            VALUES (?, ?, 'Bad Rating Paper', 5.5, ?)
            """,
            (new_id(), review_id, now),
        )

    # Deleting the review cascades cleanly to members, articles, and decisions
    with db.connect() as conn:
        conn.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
        remaining_articles = conn.execute(
            "SELECT COUNT(*) FROM articles WHERE review_id = ?", (review_id,)
        ).fetchone()[0]
        remaining_decisions = conn.execute(
            "SELECT COUNT(*) FROM screening_decisions WHERE review_id = ?", (review_id,)
        ).fetchone()[0]
        remaining_members = conn.execute(
            "SELECT COUNT(*) FROM review_members WHERE review_id = ?", (review_id,)
        ).fetchone()[0]

    assert remaining_articles == 0
    assert remaining_decisions == 0
    assert remaining_members == 0


def test_wal_concurrent_connections_read_during_write(
    env_setup: tuple[CrivoSettings, Database, AuthService],
) -> None:
    settings, db_api, auth = env_setup
    db_mcp = Database(settings.db_path)
    owner, _ = auth.bootstrap_defaults()
    review_id = _insert_sample_review(db_api, owner.id)

    # Simulate FastAPI holding an open write transaction while FastMCP reads simultaneously
    with db_api.connect() as write_conn:
        write_conn.execute(
            "INSERT INTO articles (id, review_id, title, created_at) VALUES (?, ?, ?, ?)",
            (new_id(), review_id, "Concurrent Write Paper", utc_now_iso()),
        )
        with db_mcp.connect() as read_conn:
            row = read_conn.execute(
                "SELECT title FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert row["title"] == "SLR on AI Screening"


def test_bootstrap_local_owner_and_antigravity_idempotency(
    env_setup: tuple[CrivoSettings, Database, AuthService],
) -> None:
    settings, _, auth = env_setup
    owner_1, agent_1 = auth.bootstrap_defaults()
    owner_2, agent_2 = auth.bootstrap_defaults()

    assert owner_1.id == owner_2.id
    assert owner_1.is_local_owner is True
    assert owner_1.is_system_agent is False
    assert owner_1.username == settings.owner_username

    assert agent_1.id == agent_2.id
    assert agent_1.username == AGENT_USERNAME
    assert agent_1.is_system_agent is True
    assert agent_1.is_local_owner is False

    assert auth.get_local_owner().id == owner_1.id
    assert auth.get_system_agent().id == agent_1.id

    # System agent cannot log in with password or mint interactive HTTP JWTs
    with pytest.raises(AuthenticationError):
        auth.authenticate_user(AGENT_USERNAME, "!system-agent-locked!")

    with pytest.raises(PermissionDeniedError):
        auth.create_access_token(agent_1)


def test_bcrypt_registration_login_and_jwt_lifecycle(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "persist_data"
    settings_1 = CrivoSettings.from_env(data_dir=data_dir)
    settings_2 = CrivoSettings.from_env(data_dir=data_dir)
    # Persistent .jwt_secret survives process restarts
    assert settings_1.jwt_secret == settings_2.jwt_secret
    assert len(settings_1.jwt_secret) >= 32

    db = Database(settings_1.db_path)
    db.init_schema()
    auth = AuthService(db, settings_1)
    auth.bootstrap_defaults()

    hashed = hash_password("S3curePass!2026")
    assert hashed.startswith("$2")
    assert verify_password("S3curePass!2026", hashed) is True
    assert verify_password("WrongPass", hashed) is False

    alice = auth.register_user(
        UserRegisterRequest(
            username="alice_res",
            email="Alice@University.EDU",
            display_name="Dra. Alice Silva",
            password="StrongPassword!123",
        )
    )
    assert alice.email == "alice@university.edu"
    assert not hasattr(alice, "password_hash")

    # Duplicate username or email (case-insensitive) raises ConflictError
    with pytest.raises(ConflictError):
        auth.register_user(
            UserRegisterRequest(
                username="ALICE_RES",
                email="other@university.edu",
                display_name="Duplicate",
                password="StrongPassword!123",
            )
        )
    with pytest.raises(ConflictError):
        auth.register_user(
            UserRegisterRequest(
                username="alice_two",
                email="ALICE@university.edu",
                display_name="Duplicate Email",
                password="StrongPassword!123",
            )
        )

    # Reserved prefix 'agent:' blocked for human registration
    with pytest.raises(PydanticValidationError):
        UserRegisterRequest(
            username="agent:spoof",
            email="spoof@example.com",
            display_name="Spoofer",
            password="StrongPassword!123",
        )

    # Login works by username and by case-insensitive email
    token_by_user = auth.authenticate_user("alice_res", "StrongPassword!123")
    assert token_by_user.token_type == "bearer"
    assert token_by_user.user.id == alice.id
    resolved = auth.get_current_user(token_by_user.access_token)
    assert resolved.id == alice.id

    token_by_email = auth.authenticate_user("ALICE@UNIVERSITY.EDU", "StrongPassword!123")
    assert auth.get_current_user(token_by_email.access_token).username == "alice_res"

    # Wrong password rejected
    with pytest.raises(AuthenticationError):
        auth.authenticate_user("alice_res", "WrongPassword!999")

    # Expired token rejected with specific code
    expired_token, _ = auth.create_access_token(alice, expires_delta=timedelta(seconds=-10))
    with pytest.raises(AuthenticationError) as exc_info:
        auth.decode_access_token(expired_token)
    assert exc_info.value.code == "token_expired"

    # Tampered token rejected
    tampered = token_by_user.access_token[:-4] + "XXXX"
    with pytest.raises(AuthenticationError) as exc_tampered:
        auth.decode_access_token(tampered)
    assert exc_tampered.value.code == "token_invalid"


def test_team_roles_rbac_matrix_and_last_owner_protection(
    env_setup: tuple[CrivoSettings, Database, AuthService],
) -> None:
    _, db, auth = env_setup
    owner, _ = auth.bootstrap_defaults()
    review_id = _insert_sample_review(db, owner.id)

    collab = auth.register_user(
        UserRegisterRequest(
            username="collab_user",
            email="collab@lab.org",
            display_name="Collaborator",
            password="Password!123",
        )
    )
    reviewer = auth.register_user(
        UserRegisterRequest(
            username="rev_user",
            email="rev@lab.org",
            display_name="Reviewer",
            password="Password!123",
        )
    )
    viewer = auth.register_user(
        UserRegisterRequest(
            username="view_user",
            email="view@lab.org",
            display_name="Viewer",
            password="Password!123",
        )
    )
    outsider = auth.register_user(
        UserRegisterRequest(
            username="outsider",
            email="out@lab.org",
            display_name="Outsider",
            password="Password!123",
        )
    )

    auth.add_review_member(review_id, owner.id, "collab_user", ReviewRole.COLLABORATOR)
    auth.add_review_member(review_id, owner.id, "rev@lab.org", ReviewRole.REVIEWER)
    auth.add_review_member(review_id, owner.id, "view_user", ReviewRole.VIEWER)
    agent_member = auth.ensure_agent_reviewer(review_id, actor_user_id=owner.id)
    assert agent_member.role == ReviewRole.REVIEWER
    # Idempotent agent attachment
    assert auth.ensure_agent_reviewer(review_id).user.username == AGENT_USERNAME

    members = auth.list_review_members(review_id, viewer.id)
    assert len(members) == 5

    # Outsider has zero access
    with pytest.raises(PermissionDeniedError):
        auth.require_permission(review_id, outsider.id, Permission.VIEW_REVIEW)

    # Non-existent review raises NotFoundError
    with pytest.raises(NotFoundError):
        auth.require_permission("missing-review-id", owner.id, Permission.VIEW_REVIEW)

    # Collaborator permissions: can edit protocol & import, cannot toggle blind or manage team
    assert (
        auth.require_permission(review_id, collab.id, Permission.EDIT_PROTOCOL)
        == ReviewRole.COLLABORATOR
    )
    assert (
        auth.require_permission(review_id, collab.id, Permission.IMPORT_AND_CURATE)
        == ReviewRole.COLLABORATOR
    )
    with pytest.raises(PermissionDeniedError):
        auth.require_permission(review_id, collab.id, Permission.TOGGLE_BLIND_AND_RESOLVE)
    with pytest.raises(PermissionDeniedError):
        auth.require_permission(review_id, collab.id, Permission.MANAGE_TEAM_AND_REVIEW)

    # Reviewer (human and agent:antigravity): can screen/extract, cannot edit protocol or import
    for rev_uid in (reviewer.id, agent_member.user.id):
        assert (
            auth.require_permission(review_id, rev_uid, Permission.SCREEN_AND_EXTRACT)
            == ReviewRole.REVIEWER
        )
        with pytest.raises(PermissionDeniedError):
            auth.require_permission(review_id, rev_uid, Permission.EDIT_PROTOCOL)

    # Viewer: read-only
    assert (
        auth.require_permission(review_id, viewer.id, Permission.VIEW_REVIEW)
        == ReviewRole.VIEWER
    )
    with pytest.raises(PermissionDeniedError):
        auth.require_permission(review_id, viewer.id, Permission.SCREEN_AND_EXTRACT)

    # System AI agent can never become Owner
    with pytest.raises(ValidationError):
        auth.update_review_member_role(
            review_id, owner.id, agent_member.user.id, ReviewRole.OWNER
        )

    # Last-Owner protection: cannot remove or demote the sole owner
    with pytest.raises(ValidationError):
        auth.remove_review_member(review_id, owner.id, owner.id)
    with pytest.raises(ValidationError):
        auth.update_review_member_role(
            review_id, owner.id, owner.id, ReviewRole.COLLABORATOR
        )

    # Once a second owner is promoted, the original owner can be demoted or removed
    promoted = auth.update_review_member_role(
        review_id, owner.id, collab.id, ReviewRole.OWNER
    )
    assert promoted.role == ReviewRole.OWNER

    demoted = auth.update_review_member_role(
        review_id, collab.id, owner.id, ReviewRole.COLLABORATOR
    )
    assert demoted.role == ReviewRole.COLLABORATOR

    auth.remove_review_member(review_id, collab.id, viewer.id)
    assert auth.get_member_role(review_id, viewer.id) is None

    # Audit log captures team lifecycle events
    review_logs = db.list_audit_logs(review_id=review_id)
    actions = {entry.action for entry in review_logs}
    assert {
        "member.added",
        "member.agent_attached",
        "member.role_updated",
        "member.removed",
    }.issubset(actions)
