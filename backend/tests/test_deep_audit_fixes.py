"""Regression tests for all security, Blind Mode, RBAC, SSRF, and Jobs bugs found in the deep audit."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from crivo.api import create_app
from crivo.auth import AuthService, PermissionDeniedError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.mcp_server import create_mcp_server
from crivo.models import (
    ReviewCreateRequest,
    ReviewRole,
    RobInstrumentKey,
    RobSubmitRequest,
    ScreeningStage,
    UserRegisterRequest,
)
from crivo.service import CrivoService


@pytest.fixture()
def audit_env(tmp_path: Path):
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
    peer = auth.register_user(
        UserRegisterRequest(
            username="peer1",
            email="peer1@example.com",
            password="StrongPassword123!",
            display_name="Peer Reviewer",
        )
    )
    viewer = auth.register_user(
        UserRegisterRequest(
            username="viewer1",
            email="viewer1@example.com",
            password="StrongPassword123!",
            display_name="Read Only Viewer",
        )
    )
    rev = service.create_review(owner.id, ReviewCreateRequest(title="Deep Audit Rev", blind_mode=True))
    auth.add_review_member(rev.id, owner.id, peer.username, ReviewRole.REVIEWER)
    auth.add_review_member(rev.id, owner.id, viewer.username, ReviewRole.VIEWER)
    service.import_articles_direct(
        rev.id,
        owner.id,
        source_name="PubMed",
        articles=[
            {
                "title": "Systematic review of deep learning",
                "abstract": "We evaluated clinical screening models.",
                "year": 2025,
                "doi": "10.1000/da-1",
            }
        ],
    )
    art_id = service.get_screening_queue(rev.id, owner.id).items[0].id
    return {
        "settings": settings,
        "db": db,
        "auth": auth,
        "service": service,
        "owner": owner,
        "peer": peer,
        "viewer": viewer,
        "rev": rev,
        "art_id": art_id,
    }


def test_blind_mode_blocks_backup_redacts_audit_log_and_ai_reviewer(audit_env) -> None:
    service: CrivoService = audit_env["service"]
    owner = audit_env["owner"]
    peer = audit_env["peer"]
    viewer = audit_env["viewer"]
    rev = audit_env["rev"]
    art_id = audit_env["art_id"]

    # Peer casts screening vote + RoB assessment while blind_mode=True
    service.submit_screening_decisions(
        rev.id,
        peer.id,
        stage=ScreeningStage.TIAB,
        decisions=[{"article_id": art_id, "decision": "include", "notes": "Peer secret"}],
    )
    service.submit_rob_assessment(
        rev.id,
        peer.id,
        article_id=art_id,
        payload=RobSubmitRequest(
            instrument_key="rob2",
            responses=[],
            final_overall_judgment="high",
            mark_completed=True,
        ),
    )

    # 1. Backup export blocked for viewer and blocked while blind_mode=True
    with pytest.raises(PermissionDeniedError):
        service.export_review_backup(rev.id, viewer.id, archive_format="json")
    with pytest.raises(PermissionDeniedError):
        service.export_review_backup(rev.id, owner.id, archive_format="json")

    # 2. list_review_audit_logs redacts peer rob/screening details while blind_mode=True
    owner_logs = service.list_review_audit_logs(rev.id, owner.id, limit=50)
    peer_rob_logs = [
        e for e in owner_logs if e.action.startswith("rob.") or e.action.startswith("screening.")
    ]
    assert len(peer_rob_logs) >= 1
    for entry in peer_rob_logs:
        assert entry.user_id is None
        assert entry.details == {"blind_redacted": True}

    # 3. run_ai_reviewer redacts agent decisions while blind_mode=True
    batch = service.run_ai_reviewer(rev.id, owner.id, stage=ScreeningStage.TIAB, limit=5)
    assert batch.processed_count == 1
    assert batch.items[0].blind_redacted is True
    assert batch.items[0].decision is None
    assert batch.items[0].exclusion_reason is None

    # Turn off blind mode -> backup & audit logs are revealed
    service.set_blind_mode(rev.id, owner.id, False)
    unblind_logs = service.list_review_audit_logs(rev.id, owner.id, limit=50)
    assert any(
        e.action.startswith("rob.") and e.user_id == peer.id for e in unblind_logs
    )
    backup_json = service.export_review_backup(rev.id, owner.id, archive_format="json")
    assert isinstance(backup_json, str) and "Deep Audit Rev" in backup_json


def test_ssrf_secret_exfiltration_and_viewer_rbac_blocked(audit_env) -> None:
    service: CrivoService = audit_env["service"]
    owner = audit_env["owner"]
    viewer = audit_env["viewer"]
    rev = audit_env["rev"]
    art_id = audit_env["art_id"]

    # SSRF & arbitrary env var exfiltration blocked
    for bad_url in (
        "http://127.0.0.1:8080/v1",
        "http://localhost:8000/v1",
        "http://169.254.169.254/latest/meta-data",
    ):
        with pytest.raises(ValidationError):
            service.update_ai_config(
                rev.id,
                owner.id,
                {"provider": "openai_compatible", "base_url": bad_url},
            )

    with pytest.raises(ValidationError):
        service.update_ai_config(
            rev.id,
            owner.id,
            {"provider": "openai_compatible", "api_key_env": "CRIVO_JWT_SECRET"},
        )

    # Viewer cannot run ResearchPilot AI endpoints or cancel/retry jobs
    with pytest.raises(PermissionDeniedError):
        service.run_ai_analyzer(rev.id, viewer.id, art_id)
    with pytest.raises(PermissionDeniedError):
        service.run_ai_review_articles(rev.id, viewer.id, question="test")
    with pytest.raises(PermissionDeniedError):
        service.run_ai_help_center(rev.id, viewer.id, question="help")

    job = service.enqueue_background_job(
        rev.id, owner.id, {"job_type": "deduplication"}, start_worker=False
    )
    with pytest.raises(PermissionDeniedError):
        service.cancel_background_job(rev.id, viewer.id, job.id)
    with pytest.raises(PermissionDeniedError):
        service.retry_background_job(rev.id, viewer.id, job.id, start_worker=False)


@pytest.mark.asyncio
async def test_export_zip_job_download_and_mcp_history_user_filter(audit_env) -> None:
    settings: CrivoSettings = audit_env["settings"]
    service: CrivoService = audit_env["service"]
    owner = audit_env["owner"]
    peer = audit_env["peer"]
    rev = audit_env["rev"]
    art_id = audit_env["art_id"]

    # Export ZIP job persists artifact & serves via download endpoint
    job = service.enqueue_background_job(
        rev.id, owner.id, {"job_type": "export_zip"}, start_worker=False
    )
    done = service.jobs.process_next_job()
    assert done is not None and done.status == "completed"
    assert (settings.data_dir / "exports" / f"{job.id}.zip").is_file()

    client = TestClient(create_app(settings))
    login = client.post(
        "/api/auth/login",
        json={"identifier": settings.owner_username, "password": settings.owner_password},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    dl = client.get(f"/api/reviews/{rev.id}/jobs/{job.id}/download", headers=headers)
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/zip"
    assert len(dl.content) > 100

    # MCP app_get_history supports user_id filtering
    service.set_blind_mode(rev.id, owner.id, False)
    service.submit_screening_decisions(
        rev.id,
        peer.id,
        stage=ScreeningStage.TIAB,
        decisions=[{"article_id": art_id, "decision": "include"}],
    )
    mcp = create_mcp_server(settings)
    res = await mcp.call_tool(
        "app_get_history",
        {"review_id": rev.id, "user_id": peer.id},
    )
    assert res is not None

    # MCP app_import_reference_path imports directly from disk for sandboxed plugin iframe
    ris_file = settings.data_dir / "sample.ris"
    ris_file.write_text(
        "TY  - JOUR\nTI  - Disk Path Import Test\nPY  - 2026\nER  - \n",
        encoding="utf-8",
    )
    imp_res = await mcp.call_tool(
        "app_import_reference_path",
        {
            "review_id": rev.id,
            "file_path": f'"{ris_file}"',
            "source_name": "LocalRIS",
        },
    )
    assert imp_res is not None
