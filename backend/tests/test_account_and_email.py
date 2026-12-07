"""Tests for User Account Area, password change, HTML email templates, verification, and invitations."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from crivo.api import create_app
from crivo.auth import AuthenticationError, AuthService, ConflictError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.mailer import (
    EmailService,
    RenderedEmail,
    render_review_invitation_email,
    render_verification_email,
)
from crivo.models import (
    ChangePasswordRequest,
    ReviewCreateRequest,
    ReviewRole,
    UserProfileUpdateRequest,
    UserRegisterRequest,
)
from crivo.service import CrivoService


def _make_settings(tmp_path: Path) -> CrivoSettings:
    data_dir = tmp_path / "crivo_data"
    return CrivoSettings(
        data_dir=data_dir,
        db_path=data_dir / "crivo.sqlite",
        pdfs_dir=data_dir / "pdfs",
        jwt_secret="test-jwt-secret-key-32-bytes-minimum!",
        app_base_url="http://localhost:8000",
    )


def test_html_email_templates_bilingual() -> None:
    pt_ver = render_verification_email(
        display_name="Ana Silva",
        verify_url="http://localhost:8000/?verify_token=abc123",
        locale="pt-BR",
    )
    assert "Confirme seu e-mail" in pt_ver.subject
    assert "Ana Silva" in pt_ver.html_body
    assert "http://localhost:8000/?verify_token=abc123" in pt_ver.html_body
    assert "<!doctype html>" in pt_ver.html_body.lower()

    en_inv = render_review_invitation_email(
        inviter_name="Dr. Will",
        review_title="AI in Systematic Reviews",
        role="reviewer",
        invite_url="http://localhost:8000/?invite_token=xyz789",
        locale="en",
    )
    assert "AI in Systematic Reviews" in en_inv.subject
    assert "Dr. Will" in en_inv.html_body
    assert "http://localhost:8000/?invite_token=xyz789" in en_inv.html_body
    assert "reviewer" in en_inv.html_body.lower()


def test_profile_update_and_password_change(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    auth.bootstrap_defaults()

    alice = auth.register_user(
        UserRegisterRequest(
            username="alice_slr",
            email="alice@uni.edu",
            display_name="Alice",
            password="initial-password-123",
        )
    )
    bob = auth.register_user(
        UserRegisterRequest(
            username="bob_slr",
            email="bob@uni.edu",
            display_name="Bob",
            password="bob-password-123",
        )
    )

    # Profile update changes display_name and username, never email
    updated = auth.update_user_profile(
        alice.id,
        UserProfileUpdateRequest(display_name="Dra. Alice", username="alice_new"),
    )
    assert updated.display_name == "Dra. Alice"
    assert updated.username == "alice_new"
    assert updated.email == "alice@uni.edu"

    # Duplicate username conflict
    with pytest.raises(ConflictError):
        auth.update_user_profile(
            alice.id, UserProfileUpdateRequest(username=bob.username)
        )

    # Wrong current password fails
    with pytest.raises(AuthenticationError):
        auth.change_user_password(
            alice.id,
            ChangePasswordRequest(
                current_password="wrong-password",
                new_password="brand-new-password-1",
            ),
        )

    # Valid password change -> old fails, new succeeds
    auth.change_user_password(
        alice.id,
        ChangePasswordRequest(
            current_password="initial-password-123",
            new_password="brand-new-password-1",
        ),
    )
    with pytest.raises(AuthenticationError):
        auth.authenticate_user("alice_new", "initial-password-123")
    token_bundle = auth.authenticate_user("alice_new", "brand-new-password-1")
    assert token_bundle.user.id == alice.id


def test_email_verification_outbox_and_single_use(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    owner, _ = auth.bootstrap_defaults()
    assert owner.email_verified is True

    carol = auth.register_user(
        UserRegisterRequest(
            username="carol_slr",
            email="carol@uni.edu",
            display_name="Carol",
            password="carol-password-123",
        )
    )
    assert carol.email_verified is False

    outbox_dir = settings.data_dir / "outbox"
    html_files = list(outbox_dir.glob("*.html"))
    assert len(html_files) == 1
    html_text = html_files[0].read_text(encoding="utf-8")
    match = re.search(r"verify_token=([A-Za-z0-9_\-]+)", html_text)
    assert match is not None
    raw_token = match.group(1)

    verified = auth.verify_email_token(raw_token)
    assert verified.email_verified is True

    # Single-use enforcement
    with pytest.raises(ValidationError):
        auth.verify_email_token(raw_token)


def test_review_email_invitation_auto_join_and_revoke(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    sent_emails: list[tuple[str, RenderedEmail]] = []
    mailer = EmailService(
        settings,
        custom_sender=lambda to_addr, rendered: sent_emails.append((to_addr, rendered)),
    )
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings, mailer=mailer)
    owner, _ = auth.bootstrap_defaults()
    service = CrivoService(db, settings, auth)

    review = service.create_review(
        owner.id,
        ReviewCreateRequest(title="LLM Screening Review"),
    )

    # Invite an unregistered colleague by email
    res = auth.invite_to_review(
        review.id,
        owner.id,
        "new.colleague@lab.org",
        ReviewRole.COLLABORATOR,
        locale="pt-BR",
    )
    assert res.outcome == "invitation_sent"
    assert res.email_dispatched is True
    assert res.invitation is not None
    assert len(sent_emails) == 1
    assert sent_emails[0][0] == "new.colleague@lab.org"

    # Colleague registers -> automatically attached to review
    colleague = auth.register_user(
        UserRegisterRequest(
            username="new_colleague",
            email="new.colleague@lab.org",
            display_name="New Colleague",
            password="colleague-pass-123",
        )
    )
    members = auth.list_review_members(review.id, owner.id)
    member_map = {m.user.id: m.role for m in members}
    assert member_map.get(colleague.id) == ReviewRole.COLLABORATOR

    # Invite a second email and revoke it
    res2 = auth.invite_to_review(
        review.id, owner.id, "revoked@lab.org", ReviewRole.VIEWER
    )
    assert res2.invitation is not None
    auth.revoke_review_invitation(review.id, owner.id, res2.invitation.id)
    invs = auth.list_review_invitations(review.id, owner.id)
    statuses = {i.id: i.status for i in invs}
    assert statuses[res2.invitation.id] == "revoked"


def test_http_account_and_invitation_endpoints(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    app = create_app(settings)
    client = TestClient(app)

    # Register user
    reg = client.post(
        "/api/auth/register",
        json={
            "username": "http_user",
            "email": "http@uni.edu",
            "display_name": "HTTP User",
            "password": "http-password-123",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # PATCH /api/auth/me
    patch = client.patch(
        "/api/auth/me",
        headers=headers,
        json={"display_name": "HTTP Updated", "username": "http_updated"},
    )
    assert patch.status_code == 200
    assert patch.json()["display_name"] == "HTTP Updated"
    assert patch.json()["username"] == "http_updated"
    assert patch.json()["email"] == "http@uni.edu"

    # POST /api/auth/change-password
    cp = client.post(
        "/api/auth/change-password",
        headers=headers,
        json={
            "current_password": "http-password-123",
            "new_password": "http-password-456",
        },
    )
    assert cp.status_code == 200
    assert cp.json()["changed"] is True

    # Old JWT token is invalidated by token_version bump after password change
    assert (
        client.post("/api/auth/resend-verification?locale=en", headers=headers).status_code
        == 401
    )
    relogin = client.post(
        "/api/auth/login",
        json={"identifier": "http_updated", "password": "http-password-456"},
    )
    assert relogin.status_code == 200
    headers = {"Authorization": f"Bearer {relogin.json()['access_token']}"}

    # POST /api/auth/resend-verification
    rv = client.post("/api/auth/resend-verification?locale=en", headers=headers)
    assert rv.status_code == 200
    assert rv.json()["sent"] is True

    # Create review & invite unregistered email
    cr = client.post(
        "/api/reviews",
        headers=headers,
        json={"title": "API Invite Review"},
    )
    assert cr.status_code == 201
    review_id = cr.json()["id"]

    inv = client.post(
        f"/api/reviews/{review_id}/invitations?locale=pt-BR",
        headers=headers,
        json={"identifier": "guest@uni.edu", "role": "reviewer"},
    )
    assert inv.status_code == 201
    assert inv.json()["outcome"] == "invitation_sent"

    inv_list = client.get(f"/api/reviews/{review_id}/invitations", headers=headers)
    assert inv_list.status_code == 200
    assert len(inv_list.json()) == 1
