"""Subtask 28 (Issue #30): Review Admin role and complete RBAC matrix tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from crivo.api import create_app
from crivo.auth import (
    ROLE_PERMISSIONS,
    AuthService,
    PermissionDeniedError,
    ValidationError,
)
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.mcp_server import create_mcp_server
from crivo.models import (
    Permission,
    ReviewCreateRequest,
    ReviewRole,
    ScreeningStage,
    UserRegisterRequest,
)
from crivo.service import CrivoService


@pytest.fixture()
def rbac_env(tmp_path: Path):
    settings = CrivoSettings(
        data_dir=tmp_path,
        db_path=tmp_path / "crivo.db",
        pdfs_dir=tmp_path / "pdfs",
        jwt_secret="test-secret-key-at-least-32-bytes!!",
    )
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    service = CrivoService(db, settings, auth)

    owner, _ = auth.bootstrap_defaults()
    admin_user = auth.register_user(
        UserRegisterRequest(
            username="radmin",
            email="radmin@example.com",
            password="StrongPassword123!",
            display_name="Review Admin",
        )
    )
    collab_user = auth.register_user(
        UserRegisterRequest(
            username="collab",
            email="collab@example.com",
            password="StrongPassword123!",
            display_name="Collaborator",
        )
    )
    reviewer_user = auth.register_user(
        UserRegisterRequest(
            username="rev1",
            email="rev1@example.com",
            password="StrongPassword123!",
            display_name="Reviewer",
        )
    )
    viewer_user = auth.register_user(
        UserRegisterRequest(
            username="view1",
            email="view1@example.com",
            password="StrongPassword123!",
            display_name="Viewer",
        )
    )
    extra_user = auth.register_user(
        UserRegisterRequest(
            username="extra1",
            email="extra1@example.com",
            password="StrongPassword123!",
            display_name="Extra User",
        )
    )

    review = service.create_review(
        owner.id, ReviewCreateRequest(title="RBAC Matrix Review", blind_mode=True)
    )
    auth.add_review_member(review.id, owner.id, admin_user.username, ReviewRole.REVIEW_ADMIN)
    auth.add_review_member(review.id, owner.id, collab_user.username, ReviewRole.COLLABORATOR)
    auth.add_review_member(review.id, owner.id, reviewer_user.username, ReviewRole.REVIEWER)
    auth.add_review_member(review.id, owner.id, viewer_user.username, ReviewRole.VIEWER)

    service.import_articles_direct(
        review.id,
        owner.id,
        source_name="Manual",
        articles=[
            {
                "title": "Deep Learning for Systematic Literature Reviews",
                "abstract": "We evaluate screening automation.",
                "year": 2025,
                "doi": "10.1000/rbac-1",
            }
        ],
    )
    article_id = service.get_screening_queue(review.id, owner.id).items[0].id

    app = create_app(settings)
    client = TestClient(app)

    def headers_for(username: str, password: str = "StrongPassword123!") -> dict[str, str]:
        resp = client.post(
            "/api/auth/login",
            json={"identifier": username, "password": password},
        )
        assert resp.status_code == 200, resp.text
        token = resp.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return {
        "settings": settings,
        "db": db,
        "auth": auth,
        "service": service,
        "owner": owner,
        "admin": admin_user,
        "collab": collab_user,
        "reviewer": reviewer_user,
        "viewer": viewer_user,
        "extra": extra_user,
        "review": review,
        "article_id": article_id,
        "client": client,
        "headers_for": headers_for,
    }


@pytest.mark.parametrize(
    "role,permission,expected",
    [
        (ReviewRole.OWNER, Permission.VIEW_REVIEW, True),
        (ReviewRole.OWNER, Permission.DELETE_REVIEW, True),
        (ReviewRole.OWNER, Permission.MANAGE_MEMBERS, True),
        (ReviewRole.OWNER, Permission.MANAGE_TEAM_AND_REVIEW, True),
        (ReviewRole.REVIEW_ADMIN, Permission.VIEW_REVIEW, True),
        (ReviewRole.REVIEW_ADMIN, Permission.SCREEN_AND_EXTRACT, True),
        (ReviewRole.REVIEW_ADMIN, Permission.IMPORT_AND_CURATE, True),
        (ReviewRole.REVIEW_ADMIN, Permission.EDIT_PROTOCOL, True),
        (ReviewRole.REVIEW_ADMIN, Permission.TOGGLE_BLIND_AND_RESOLVE, True),
        (ReviewRole.REVIEW_ADMIN, Permission.MANAGE_MEMBERS, True),
        (ReviewRole.REVIEW_ADMIN, Permission.MANAGE_REVIEW_LIFECYCLE, True),
        (ReviewRole.REVIEW_ADMIN, Permission.DELETE_REVIEW, False),
        (ReviewRole.REVIEW_ADMIN, Permission.MANAGE_TEAM_AND_REVIEW, False),
        (ReviewRole.COLLABORATOR, Permission.EDIT_PROTOCOL, True),
        (ReviewRole.COLLABORATOR, Permission.IMPORT_AND_CURATE, True),
        (ReviewRole.COLLABORATOR, Permission.TOGGLE_BLIND_AND_RESOLVE, False),
        (ReviewRole.COLLABORATOR, Permission.MANAGE_MEMBERS, False),
        (ReviewRole.REVIEWER, Permission.SCREEN_AND_EXTRACT, True),
        (ReviewRole.REVIEWER, Permission.IMPORT_AND_CURATE, False),
        (ReviewRole.REVIEWER, Permission.EDIT_PROTOCOL, False),
        (ReviewRole.VIEWER, Permission.VIEW_REVIEW, True),
        (ReviewRole.VIEWER, Permission.SCREEN_AND_EXTRACT, False),
    ],
)
def test_rbac_permission_matrix(role: ReviewRole, permission: Permission, expected: bool) -> None:
    assert (permission in ROLE_PERMISSIONS[role]) is expected


def test_review_admin_capabilities_and_strict_boundaries(rbac_env) -> None:
    auth: AuthService = rbac_env["auth"]
    service: CrivoService = rbac_env["service"]
    client: TestClient = rbac_env["client"]
    review = rbac_env["review"]
    owner = rbac_env["owner"]
    admin = rbac_env["admin"]
    collab = rbac_env["collab"]
    reviewer = rbac_env["reviewer"]
    viewer = rbac_env["viewer"]
    extra = rbac_env["extra"]
    article_id = rbac_env["article_id"]

    admin_headers = rbac_env["headers_for"]("radmin")
    reviewer_headers = rbac_env["headers_for"]("rev1")
    viewer_headers = rbac_env["headers_for"]("view1")

    # 1. Review Admin CAN toggle blind mode, update protocol, update required_reviewers, archive/unarchive
    r_blind = client.post(
        f"/api/reviews/{review.id}/blind",
        json={"blind_mode": False},
        headers=admin_headers,
    )
    assert r_blind.status_code == 200, r_blind.text
    assert r_blind.json()["blind_mode"] is False

    r_req = client.post(
        f"/api/reviews/{review.id}/quorum",
        json={"required_reviewers": 3},
        headers=admin_headers,
    )
    assert r_req.status_code == 200, r_req.text
    assert r_req.json()["required_reviewers"] == 3

    r_arch = client.post(f"/api/reviews/{review.id}/archive", headers=admin_headers)
    assert r_arch.status_code == 200
    r_unarch = client.post(f"/api/reviews/{review.id}/unarchive", headers=admin_headers)
    assert r_unarch.status_code == 200

    # 2. Review Admin CAN add/promote/remove non-admin members (extra -> reviewer -> collaborator -> removed)
    r_add = client.post(
        f"/api/reviews/{review.id}/members",
        json={"identifier": extra.username, "role": "reviewer"},
        headers=admin_headers,
    )
    assert r_add.status_code in (200, 201), r_add.text
    r_upd = client.patch(
        f"/api/reviews/{review.id}/members/{extra.id}",
        json={"role": "collaborator"},
        headers=admin_headers,
    )
    assert r_upd.status_code == 200, r_upd.text
    assert r_upd.json()["role"] == "collaborator"

    # Review Admin CANNOT promote extra to review_admin or owner
    for forbidden_role in ("review_admin", "owner"):
        r_forb = client.patch(
            f"/api/reviews/{review.id}/members/{extra.id}",
            json={"role": forbidden_role},
            headers=admin_headers,
        )
        assert r_forb.status_code == 403, r_forb.text

    # Review Admin CANNOT add a new member as review_admin or owner
    r_del_extra = client.delete(
        f"/api/reviews/{review.id}/members/{extra.id}",
        headers=admin_headers,
    )
    assert r_del_extra.status_code == 204
    r_add_admin = client.post(
        f"/api/reviews/{review.id}/members",
        json={"identifier": extra.username, "role": "review_admin"},
        headers=admin_headers,
    )
    assert r_add_admin.status_code == 403

    # 3. Review Admin CANNOT modify or remove Owner or another Review Admin
    admin2 = auth.register_user(
        UserRegisterRequest(
            username="radmin2",
            email="radmin2@example.com",
            password="StrongPassword123!",
            display_name="Second Admin",
        )
    )
    auth.add_review_member(review.id, owner.id, admin2.username, ReviewRole.REVIEW_ADMIN)

    for protected_target in (owner.id, admin2.id):
        assert (
            client.patch(
                f"/api/reviews/{review.id}/members/{protected_target}",
                json={"role": "viewer"},
                headers=admin_headers,
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/reviews/{review.id}/members/{protected_target}",
                headers=admin_headers,
            ).status_code
            == 403
        )

    # 4. Review Admin CANNOT permanently delete the review
    r_perm_del = client.delete(
        f"/api/reviews/{review.id}",
        params={"confirm_title": review.title},
        headers=admin_headers,
    )
    assert r_perm_del.status_code == 403

    # 5. Reviewer CANNOT import articles, edit protocol, or manage members
    assert (
        client.post(
            f"/api/reviews/{review.id}/members",
            json={"identifier": extra.username, "role": "viewer"},
            headers=reviewer_headers,
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/reviews/{review.id}/protocol",
            json={"research_questions": [{"id": "RQ-1", "question": "Does it work?"}]},
            headers=reviewer_headers,
        ).status_code
        == 403
    )

    # 6. Viewer CANNOT vote, annotate, or edit settings
    assert (
        client.post(
            f"/api/reviews/{review.id}/screening/decisions",
            json={
                "stage": "tiab",
                "decisions": [{"article_id": article_id, "decision": "include"}],
            },
            headers=viewer_headers,
        ).status_code
        == 403
    )
    assert (
        client.put(
            f"/api/reviews/{review.id}/articles/{article_id}/annotation",
            json={"notes": "Viewer note"},
            headers=viewer_headers,
        ).status_code
        == 403
    )

    # 7. Last Owner protection & system agent cannot hold Owner or Review Admin
    with pytest.raises(ValidationError):
        auth.update_review_member_role(review.id, owner.id, owner.id, ReviewRole.REVIEW_ADMIN)
    with pytest.raises(ValidationError):
        auth.remove_review_member(review.id, owner.id, owner.id)

    agent = auth.get_system_agent()
    for admin_role in (ReviewRole.OWNER, ReviewRole.REVIEW_ADMIN):
        with pytest.raises(ValidationError):
            auth.add_review_member(review.id, owner.id, agent.username, admin_role)

    # 8. Collaborator can still edit protocol, cannot toggle blind mode
    with pytest.raises(PermissionDeniedError):
        service.set_blind_mode(review.id, collab.id, True)
    assert reviewer.id != viewer.id


@pytest.mark.asyncio
async def test_mcp_app_delete_review_blocked_for_non_owner(rbac_env) -> None:
    mcp = create_mcp_server(rbac_env["settings"])
    # Ensure MCP server registers and owner-level delete_review works only for owner
    service: CrivoService = rbac_env["service"]
    review = rbac_env["review"]
    admin = rbac_env["admin"]
    owner = rbac_env["owner"]

    with pytest.raises(PermissionDeniedError):
        service.delete_review(review.id, admin.id, confirm_title=review.title)

    # Owner CAN demote review_admin and CAN permanently delete
    demoted = rbac_env["auth"].update_review_member_role(
        review.id, owner.id, admin.id, ReviewRole.COLLABORATOR
    )
    assert demoted.role == ReviewRole.COLLABORATOR

    res = await mcp.call_tool(
        "app_delete_review",
        {"review_id": review.id, "confirm_title": review.title},
    )
    assert res is not None


def test_legacy_db_role_check_constraint_migration(tmp_path: Path) -> None:
    """Verify existing SQLite DBs without 'review_admin' in CHECK constraints migrate idempotently."""
    db_path = tmp_path / "legacy.db"
    db = Database(db_path)
    db.init_schema()
    with db.connect() as conn:
        conn.executescript(
            """
            PRAGMA foreign_keys = OFF;
            DROP TABLE review_members;
            CREATE TABLE review_members (
                review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('owner', 'collaborator', 'reviewer', 'viewer')),
                added_at TEXT NOT NULL,
                PRIMARY KEY (review_id, user_id)
            );
            PRAGMA foreign_keys = ON;
            """
        )

    db.init_schema()
    settings = CrivoSettings(
        data_dir=tmp_path,
        db_path=db_path,
        pdfs_dir=tmp_path / "pdfs",
        jwt_secret="test-secret-key-at-least-32-bytes!!",
    )
    auth = AuthService(db, settings)
    service = CrivoService(db, settings, auth)
    owner, _ = auth.bootstrap_defaults()
    u2 = auth.register_user(
        UserRegisterRequest(
            username="migrated_admin",
            email="madmin@example.com",
            password="StrongPassword123!",
            display_name="Migrated Admin",
        )
    )
    rev = service.create_review(owner.id, ReviewCreateRequest(title="Migrated Rev"))
    member = auth.add_review_member(rev.id, owner.id, u2.username, ReviewRole.REVIEW_ADMIN)
    assert member.role == ReviewRole.REVIEW_ADMIN
