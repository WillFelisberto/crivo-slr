from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from crivo.api import create_app
from crivo.auth import AuthService, AuthenticationError, ValidationError, _hash_token
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.models import UserRegisterRequest


def test_production_config_fails_closed_on_missing_or_weak_secrets(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CRIVO_ENV", "production")
    monkeypatch.delenv("CRIVO_JWT_SECRET", raising=False)
    monkeypatch.delenv("CRIVO_OWNER_PASSWORD", raising=False)

    # Missing owner password -> fail closed
    with pytest.raises(ValueError):
        CrivoSettings.from_env(data_dir=tmp_path / "prod1", jwt_secret="A" * 40)

    # Known default password -> fail closed
    monkeypatch.setenv("CRIVO_OWNER_PASSWORD", "crivo-local-owner")
    with pytest.raises(ValueError):
        CrivoSettings.from_env(data_dir=tmp_path / "prod2", jwt_secret="A" * 40)

    # Short JWT secret (< 32 bytes) -> fail closed (no zero-padding in production!)
    monkeypatch.setenv("CRIVO_OWNER_PASSWORD", "StrongProdPassword123!")
    monkeypatch.setenv("CRIVO_JWT_SECRET", "short-secret")
    with pytest.raises(ValueError):
        CrivoSettings.from_env(data_dir=tmp_path / "prod3")

    # Valid production config succeeds
    monkeypatch.setenv("CRIVO_JWT_SECRET", "S" * 48)
    cfg = CrivoSettings.from_env(data_dir=tmp_path / "prod4")
    assert cfg.environment == "production"
    assert cfg.jwt_secret == "S" * 48


def test_password_reset_single_use_expiry_enumeration_and_session_invalidation(tmp_path: Path) -> None:
    captured_urls: list[str] = []
    settings = CrivoSettings.from_env(data_dir=tmp_path / "data")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    auth.bootstrap_defaults()

    user = auth.register_user(
        UserRegisterRequest(
            username="reset_user",
            email="reset_user@example.com",
            display_name="Reset User",
            password="InitialPassword123!",
        )
    )
    old_token, _ = auth.create_access_token(user)

    # Capture reset URL from outbox mailer
    orig_send = auth.mailer.send

    def spy_send(to_email, rendered):
        captured_urls.append(rendered.text_body)
        return orig_send(to_email, rendered)

    auth.mailer.send = spy_send  # type: ignore[method-assign]

    # Non-enumeration: unknown email returns identical response shape
    res_unknown = auth.request_password_reset("nobody@example.com")
    res_known = auth.request_password_reset("reset_user@example.com")
    assert res_unknown == res_known
    assert len(captured_urls) == 1

    match = re.search(r"reset_token=([^\s]+)", captured_urls[0])
    assert match is not None
    raw_token = match.group(1)

    # Raw token is NOT stored in DB (only SHA-256 hash)
    with db.connect() as conn:
        row = conn.execute(
            "SELECT token_hash FROM email_tokens WHERE user_id = ? AND purpose = 'password_reset'",
            (user.id,),
        ).fetchone()
    assert row is not None
    assert row["token_hash"] == _hash_token(raw_token)
    assert row["token_hash"] != raw_token

    # Reset password -> invalidates old JWT session via token_version
    auth.confirm_password_reset(raw_token, "NewStrongPassword456!")
    with pytest.raises(AuthenticationError):
        auth.decode_access_token(old_token)

    # Reusing the same reset token fails
    with pytest.raises(ValidationError):
        auth.confirm_password_reset(raw_token, "AnotherPassword789!")

    # New login works with new password
    auth_res = auth.authenticate_user("reset_user", "NewStrongPassword456!")
    assert auth_res.user.id == user.id

    # Expired token fails
    auth.request_password_reset("reset_user@example.com")
    match2 = re.search(r"reset_token=([^\s]+)", captured_urls[-1])
    assert match2 is not None
    expired_token = match2.group(1)
    with db.connect() as conn:
        past = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
        conn.execute(
            "UPDATE email_tokens SET expires_at = ? WHERE token_hash = ?",
            (past, _hash_token(expired_token)),
        )
    with pytest.raises(ValidationError):
        auth.confirm_password_reset(expired_token, "ExpiredAttempt123!")


def test_rate_limiting_security_headers_and_path_traversal_guard(tmp_path: Path) -> None:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "data")
    app = create_app(settings=settings)
    client = TestClient(app)

    # Security headers present on responses
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"
    assert health.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

    # Rate limit on /api/auth/forgot-password (max 5 / 60s)
    for _ in range(5):
        r = client.post("/api/auth/forgot-password", json={"email": "x@example.com"})
        assert r.status_code == 200
    r_limited = client.post("/api/auth/forgot-password", json={"email": "x@example.com"})
    assert r_limited.status_code == 429
    assert "Retry-After" in r_limited.headers

    # Path traversal in library/PDF endpoints cannot escape
    reg = client.post(
        "/api/auth/register",
        json={
            "username": "sec_user",
            "email": "sec_user@example.com",
            "display_name": "Sec User",
            "password": "StrongPassword123!",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    trav = client.get(
        "/api/library/files/..%2F..%2Fetc%2Fpasswd/download",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert trav.status_code in (400, 404)
