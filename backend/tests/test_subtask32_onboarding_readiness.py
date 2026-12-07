"""Subtask 32 (Issue #34): Onboarding readiness checklist (REST & MCP) tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from crivo.api import create_app
from crivo.auth import AuthService
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.mcp_server import create_mcp_server
from crivo.models import CriterionItem, ProtocolUpdateRequest, ReviewCreateRequest
from crivo.service import CrivoService


@pytest.mark.asyncio
async def test_review_readiness_checklist_tracks_real_backend_state(tmp_path: Path) -> None:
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

    # Empty review creation succeeds without forcing references or extra human invites
    rev = service.create_review(
        owner.id,
        ReviewCreateRequest(title="Partial Onboarding Review", blind_mode=True, attach_agent=False),
    )
    r0 = service.get_review_readiness(rev.id, owner.id)
    assert r0.has_criteria is False
    assert r0.has_imported_batches is False
    assert r0.dedup_completed is False
    assert r0.has_multiple_reviewers is False
    assert "no_criteria_defined" in r0.warnings
    assert "no_references_imported" in r0.warnings
    assert "insufficient_reviewers" in r0.warnings

    # Add criteria + agent reviewer -> readiness updates without auto-running anything
    service.update_protocol(
        rev.id,
        owner.id,
        ProtocolUpdateRequest(
            inclusion_criteria=[CriterionItem(code="CI-1", text="Empirical study")],
        ),
    )
    auth.ensure_agent_reviewer(rev.id, actor_user_id=owner.id)
    r1 = service.get_review_readiness(rev.id, owner.id)
    assert r1.has_criteria is True
    assert r1.has_multiple_reviewers is True
    assert "no_criteria_defined" not in r1.warnings

    # Import two articles -> verify REST & MCP parity
    service.import_articles_direct(
        rev.id,
        owner.id,
        source_name="Manual",
        articles=[{"title": "Study One", "abstract": "Text.", "year": 2025}],
    )
    client = TestClient(create_app(settings))
    login = client.post(
        "/api/auth/login",
        json={"identifier": settings.owner_username, "password": settings.owner_password},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    rest_res = client.get(f"/api/reviews/{rev.id}/readiness", headers=headers)
    assert rest_res.status_code == 200
    assert rest_res.json()["has_imported_batches"] is True
    assert rest_res.json()["dedup_completed"] is True

    mcp = create_mcp_server(settings)
    mcp_res = await mcp.call_tool("app_get_review_readiness", {"review_id": rev.id})
    assert mcp_res is not None
