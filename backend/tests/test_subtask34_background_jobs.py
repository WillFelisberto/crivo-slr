"""Subtask 34 (Issue #36): Durable background jobs, retries, idempotency, crash recovery & limits tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from crivo.api import create_app
from crivo.auth import AuthService, RateLimitError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database, utc_now_iso
from crivo.jobs import MAX_ACTIVE_JOBS_PER_REVIEW, TransientJobError
from crivo.mcp_server import create_mcp_server
from crivo.models import ReviewCreateRequest
from crivo.service import CrivoService


@pytest.fixture()
def jobs_env(tmp_path: Path):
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
    rev = service.create_review(owner.id, ReviewCreateRequest(title="Async Jobs Review"))
    service.import_articles_direct(
        rev.id,
        owner.id,
        source_name="PubMed",
        articles=[
            {"title": "Duplicate Paper", "abstract": "Study A.", "year": 2025, "doi": "10.1000/j1"},
            {"title": "Duplicate Paper", "abstract": "Study A.", "year": 2025, "doi": "10.1000/j1"},
        ],
    )
    return {"settings": settings, "db": db, "auth": auth, "service": service, "owner": owner, "rev": rev}


def test_job_idempotency_execution_cancel_and_limits(jobs_env) -> None:
    service: CrivoService = jobs_env["service"]
    owner = jobs_env["owner"]
    rev = jobs_env["rev"]

    # 1. Enqueue with idempotency_key -> duplicate enqueue returns same job ID
    j1 = service.enqueue_background_job(
        rev.id,
        owner.id,
        {"job_type": "deduplication", "payload": {"auto_resolve": True}, "idempotency_key": "dedup-1"},
        start_worker=False,
    )
    j1_dup = service.enqueue_background_job(
        rev.id,
        owner.id,
        {"job_type": "deduplication", "payload": {"auto_resolve": True}, "idempotency_key": "dedup-1"},
        start_worker=False,
    )
    assert j1.id == j1_dup.id
    assert j1.status == "queued"

    # Process synchronously -> completes with progress=100
    done = service.jobs.process_next_job()
    assert done is not None
    assert done.id == j1.id
    assert done.status == "completed"
    assert done.progress == 100

    # 2. Cancel queued job
    j_cancel = service.enqueue_background_job(
        rev.id,
        owner.id,
        {"job_type": "compute_ratings"},
        start_worker=False,
    )
    cancelled = service.cancel_background_job(rev.id, owner.id, j_cancel.id)
    assert cancelled.status == "cancelled"

    # 3. Concurrency / fairness limit per review
    for i in range(MAX_ACTIVE_JOBS_PER_REVIEW):
        service.enqueue_background_job(
            rev.id,
            owner.id,
            {"job_type": "compute_ratings", "idempotency_key": f"lim-{i}"},
            start_worker=False,
        )
    with pytest.raises(RateLimitError):
        service.enqueue_background_job(
            rev.id,
            owner.id,
            {"job_type": "compute_ratings", "idempotency_key": "lim-overflow"},
            start_worker=False,
        )


def test_transient_retry_permanent_failure_and_crash_recovery(jobs_env, monkeypatch) -> None:
    service: CrivoService = jobs_env["service"]
    db: Database = jobs_env["db"]
    owner = jobs_env["owner"]
    rev = jobs_env["rev"]

    # 1. Transient error -> schedules retry with backoff, succeeds on 2nd attempt
    calls = {"n": 0}

    def flaky_dedup(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TransientJobError("Temporary SQLite lock")
        return type("Res", (), {"model_dump": lambda self: {"ok": True}})()

    monkeypatch.setattr(service, "run_deduplication", flaky_dedup)
    j_flaky = service.enqueue_background_job(
        rev.id,
        owner.id,
        {"job_type": "deduplication", "max_attempts": 3},
        start_worker=False,
    )
    first_try = service.jobs.process_next_job()
    assert first_try is not None
    assert first_try.status == "queued"
    assert first_try.error_kind == "transient"
    assert first_try.next_retry_at is not None

    # Fast-forward next_retry_at to past and run again -> completes!
    with db.connect() as conn:
        conn.execute(
            "UPDATE background_jobs SET next_retry_at = ? WHERE id = ?",
            ("2020-01-01T00:00:00+00:00", j_flaky.id),
        )
    second_try = service.jobs.process_next_job()
    assert second_try is not None
    assert second_try.status == "completed"
    assert second_try.attempts == 2

    # 2. Permanent error -> fails immediately without retrying
    def perm_fail(*args, **kwargs):
        raise ValidationError("Invalid permanent parameter")

    monkeypatch.setattr(service, "compute_ai_ratings", perm_fail)
    j_perm = service.enqueue_background_job(
        rev.id,
        owner.id,
        {"job_type": "compute_ratings", "max_attempts": 3},
        start_worker=False,
    )
    perm_res = service.jobs.process_next_job()
    assert perm_res is not None
    assert perm_res.status == "failed"
    assert perm_res.error_kind == "permanent"
    assert perm_res.attempts == 1

    # Manual retry after failure
    retried = service.retry_background_job(rev.id, owner.id, j_perm.id, start_worker=False)
    assert retried.status == "queued"

    # 3. Crash recovery: job stuck in 'running' is recovered to 'queued'
    with db.connect() as conn:
        conn.execute(
            "UPDATE background_jobs SET status = 'running', updated_at = ? WHERE id = ?",
            (utc_now_iso(), j_perm.id),
        )
    recovered_count = service.jobs.recover_interrupted_jobs()
    assert recovered_count == 1
    assert service.get_background_job(rev.id, owner.id, j_perm.id).status == "queued"


@pytest.mark.asyncio
async def test_jobs_rest_and_mcp_parity(jobs_env) -> None:
    settings: CrivoSettings = jobs_env["settings"]
    rev = jobs_env["rev"]
    client = TestClient(create_app(settings))
    login = client.post(
        "/api/auth/login",
        json={"identifier": settings.owner_username, "password": settings.owner_password},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    r_post = client.post(
        f"/api/reviews/{rev.id}/jobs",
        json={"job_type": "deduplication", "payload": {"auto_resolve": False}, "idempotency_key": "rest-1"},
        headers=headers,
    )
    assert r_post.status_code == 202
    job_id = r_post.json()["id"]

    r_list = client.get(f"/api/reviews/{rev.id}/jobs", headers=headers)
    assert r_list.status_code == 200
    assert any(j["id"] == job_id for j in r_list.json())

    mcp = create_mcp_server(settings)
    mcp_res = await mcp.call_tool("app_get_job", {"review_id": rev.id, "job_id": job_id})
    assert mcp_res is not None
