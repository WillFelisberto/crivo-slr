"""Tests for Subtask 23 (Issue #25): Data Extraction explicit enrollment, >200 pagination, typed/required validation, schema snapshots, progress & Blind Mode."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from fastmcp import Client
import pytest

from crivo.api import create_app
from crivo.auth import AuthService, PermissionDeniedError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.mcp_server import create_mcp_server
from crivo.models import (
    ArticleInput,
    ArticleLifecycleRequest,
    DecisionValue,
    ExtractionEnrollRequest,
    ExtractionStatus,
    ReviewCreateRequest,
    ReviewRole,
    ScreeningStage,
    UserRegisterRequest,
    WorkbenchFilterParams,
)
from crivo.service import CrivoService


@pytest.fixture
def env(tmp_path: Path) -> tuple[CrivoSettings, Database, AuthService, CrivoService]:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "crivo_s23")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    auth.bootstrap_defaults()
    service = CrivoService(db, settings, auth)
    return settings, db, auth, service


def test_extraction_explicit_enrollment_no_fallback_and_idempotency(
    env: tuple[CrivoSettings, Database, AuthService, CrivoService],
) -> None:
    _, _, auth, service = env
    owner = auth.get_local_owner()
    rev = service.create_review(owner.id, ReviewCreateRequest(title="S23 Enrollment", blind_mode=False))

    service.import_articles_direct(
        rev.id,
        owner.id,
        source_name="PubMed",
        run_dedup=False,
        articles=[
            ArticleInput(title="Included Study 1", doi="10.1000/s23.1"),
            ArticleInput(title="Maybe Study 2", doi="10.1000/s23.2"),
            ArticleInput(title="Labelled Study 3", doi="10.1000/s23.3"),
            ArticleInput(title="Excluded Study 4", doi="10.1000/s23.4"),
        ],
    )
    rows = service.query_workbench_articles(rev.id, owner.id)
    by_title = {r.article.title: r.article.id for r in rows}

    # Before any enrollment, queue MUST be empty (never fallback to all articles)
    empty_q = service.list_extraction_queue(rev.id, owner.id)
    assert empty_q.total_count == 0
    assert empty_q.items == []

    # When no articles are eligible for 'included', enroll returns 0 without fallback
    zero_res = service.enroll_extraction_articles(
        rev.id,
        owner.id,
        ExtractionEnrollRequest(source_stage="tiab", selection="included"),
    )
    assert zero_res.eligible_count == 0
    assert zero_res.enrolled_count == 0
    assert service.list_extraction_queue(rev.id, owner.id).total_count == 0

    # Cast decisions & labels
    service.submit_screening_decisions(
        rev.id,
        owner.id,
        stage=ScreeningStage.TIAB,
        decisions=[
            {"article_id": by_title["Included Study 1"], "decision": DecisionValue.INCLUDE},
            {"article_id": by_title["Maybe Study 2"], "decision": DecisionValue.MAYBE},
            {"article_id": by_title["Excluded Study 4"], "decision": DecisionValue.EXCLUDE, "exclusion_reason": "Wrong population"},
        ],
    )
    service.resolve_conflict(
        rev.id,
        owner.id,
        article_id=by_title["Included Study 1"],
        stage=ScreeningStage.TIAB,
        decision=DecisionValue.INCLUDE,
    )
    service.resolve_conflict(
        rev.id,
        owner.id,
        article_id=by_title["Maybe Study 2"],
        stage=ScreeningStage.TIAB,
        decision=DecisionValue.MAYBE,
    )
    service.save_article_annotation(
        rev.id,
        owner.id,
        by_title["Labelled Study 3"],
        stage=ScreeningStage.TIAB,
        annotation={"labels": ["priority_rct"]},
    )

    # Preview then confirm included
    prev = service.enroll_extraction_articles(
        rev.id,
        owner.id,
        ExtractionEnrollRequest(source_stage="tiab", selection="included", preview_only=True),
    )
    assert prev.eligible_count == 1 and prev.enrolled_count == 0
    enr1 = service.enroll_extraction_articles(
        rev.id,
        owner.id,
        ExtractionEnrollRequest(source_stage="tiab", selection="included"),
    )
    assert enr1.enrolled_count == 1

    # Idempotent re-run does not duplicate
    enr1_dup = service.enroll_extraction_articles(
        rev.id,
        owner.id,
        ExtractionEnrollRequest(source_stage="tiab", selection="included"),
    )
    assert enr1_dup.enrolled_count == 0 and enr1_dup.already_enrolled_count == 1

    # Enroll Maybe + Label
    enr_maybe = service.enroll_extraction_articles(
        rev.id,
        owner.id,
        ExtractionEnrollRequest(source_stage="tiab", selection="maybe"),
    )
    assert enr_maybe.enrolled_count == 1
    enr_lbl = service.enroll_extraction_articles(
        rev.id,
        owner.id,
        ExtractionEnrollRequest(source_stage="tiab", selection="label", label="priority_rct"),
    )
    assert enr_lbl.enrolled_count == 1

    q_all = service.list_extraction_queue(rev.id, owner.id)
    assert q_all.total_count == 3
    enrolled_titles = {i.article.title for i in q_all.items}
    assert enrolled_titles == {"Included Study 1", "Maybe Study 2", "Labelled Study 3"}


def test_extraction_pagination_over_200_articles(
    env: tuple[CrivoSettings, Database, AuthService, CrivoService],
) -> None:
    _, _, auth, service = env
    owner = auth.get_local_owner()
    rev = service.create_review(owner.id, ReviewCreateRequest(title="S23 >200 Pagination", blind_mode=False))

    batch = [ArticleInput(title=f"Study #{idx:03d}", year=2024) for idx in range(1, 226)]
    service.import_articles_direct(rev.id, owner.id, articles=batch, source_name="Scopus", run_dedup=False)
    all_rows = service.query_workbench_articles(rev.id, owner.id, WorkbenchFilterParams(limit=300))
    all_ids = [r.article.id for r in all_rows]
    assert len(all_ids) == 225

    res = service.enroll_extraction_articles(
        rev.id,
        owner.id,
        ExtractionEnrollRequest(selection="explicit", article_ids=all_ids),
    )
    assert res.enrolled_count == 225

    p1 = service.list_extraction_queue(rev.id, owner.id, limit=100, offset=0)
    p2 = service.list_extraction_queue(rev.id, owner.id, limit=100, offset=100)
    p3 = service.list_extraction_queue(rev.id, owner.id, limit=100, offset=200)
    assert p1.total_count == 225 and p1.has_more is True and len(p1.items) == 100
    assert p2.has_more is True and len(p2.items) == 100
    assert p3.has_more is False and len(p3.items) == 25

    collected = {i.article.id for page in (p1, p2, p3) for i in page.items}
    assert collected == set(all_ids)


def test_extraction_all_field_types_required_and_evidence_validation(
    env: tuple[CrivoSettings, Database, AuthService, CrivoService],
) -> None:
    _, _, auth, service = env
    owner = auth.get_local_owner()
    rev = service.create_review(owner.id, ReviewCreateRequest(title="S23 Typed Fields"))
    service.import_articles_direct(
        rev.id,
        owner.id,
        articles=[ArticleInput(title="Typed Study", year=2025)],
        source_name="PubMed",
        run_dedup=False,
    )
    aid = service.query_workbench_articles(rev.id, owner.id)[0].article.id
    service.enroll_extraction_articles(
        rev.id, owner.id, ExtractionEnrollRequest(selection="explicit", article_ids=[aid])
    )

    service.save_extraction_schema(
        rev.id,
        owner.id,
        fields=[
            {"id": "short_title", "label": "Short Name", "field_type": "text", "required": True, "group": "Meta"},
            {"id": "summary", "label": "Summary", "field_type": "textarea", "required": False, "group": "Meta"},
            {"id": "sample_n", "label": "Sample N", "field_type": "number", "required": True, "evidence_required": True, "group": "Methods"},
            {"id": "design", "label": "Design", "field_type": "select", "options": ["RCT", "Cohort"], "required": True, "group": "Methods"},
            {"id": "outcomes", "label": "Outcomes", "field_type": "multi_select", "options": ["Mortality", "Readmission", "QoL"], "required": True, "group": "Results"},
            {"id": "randomized", "label": "Randomized?", "field_type": "boolean", "required": True, "group": "Methods"},
        ],
    )

    # Partial progress saves cleanly as in_progress even with missing required fields
    partial = service.submit_extraction(
        rev.id,
        owner.id,
        article_id=aid,
        values={"short_title": "S1", "sample_n": "140"},
        mark_completed=False,
    )
    assert partial.status == ExtractionStatus.IN_PROGRESS
    assert partial.values["sample_n"].value == 140

    # Invalid number rejected immediately
    with pytest.raises(ValidationError, match="numeric"):
        service.submit_extraction(
            rev.id, owner.id, article_id=aid, values={"sample_n": "not-a-number"}
        )

    # Completing with missing required or missing evidence_quote is rejected
    with pytest.raises(ValidationError, match="Required fields missing"):
        service.submit_extraction(
            rev.id,
            owner.id,
            article_id=aid,
            values={"short_title": "S1", "sample_n": 140},
            mark_completed=True,
        )

    with pytest.raises(ValidationError, match="Evidence quotes required"):
        service.submit_extraction(
            rev.id,
            owner.id,
            article_id=aid,
            values={
                "short_title": "S1",
                "sample_n": 140,
                "design": "RCT",
                "outcomes": ["Mortality", "QoL"],
                "randomized": True,
            },
            mark_completed=True,
        )

    # Full valid submission completes and preserves native types
    done = service.submit_extraction(
        rev.id,
        owner.id,
        article_id=aid,
        values={
            "short_title": "S1",
            "sample_n": {"value": 140, "evidence_quote": "140 patients randomized", "evidence_page": 2},
            "design": "RCT",
            "outcomes": ["Mortality", "QoL"],
            "randomized": True,
        },
        mark_completed=True,
    )
    assert done.status == ExtractionStatus.COMPLETED
    assert done.completed_at is not None

    reopened = service.get_article_extractions(rev.id, owner.id, article_id=aid).my_extraction
    assert reopened is not None
    assert reopened.values["sample_n"].value == 140
    assert reopened.values["outcomes"].value == ["Mortality", "QoL"]
    assert reopened.values["randomized"].value is True


def test_extraction_schema_versioning_snapshots_and_deactivation(
    env: tuple[CrivoSettings, Database, AuthService, CrivoService],
) -> None:
    _, _, auth, service = env
    owner = auth.get_local_owner()
    rev = service.create_review(owner.id, ReviewCreateRequest(title="S23 Schema Versioning"))
    service.import_articles_direct(
        rev.id,
        owner.id,
        articles=[ArticleInput(title="Versioned Study", year=2025)],
        source_name="PubMed",
        run_dedup=False,
    )
    aid = service.query_workbench_articles(rev.id, owner.id)[0].article.id

    s1 = service.save_extraction_schema(
        rev.id,
        owner.id,
        fields=[{"id": "legacy_metric", "label": "Legacy Metric", "field_type": "text"}],
    )
    assert s1.version == 1
    saved_v1 = service.submit_extraction(
        rev.id,
        owner.id,
        article_id=aid,
        values={"legacy_metric": "AUROC 0.91"},
    )
    assert saved_v1.schema_version == 1

    # Deleting answered field with allow_breaking_removal=False is blocked
    with pytest.raises(ValidationError, match="Cannot delete fields"):
        service.save_extraction_schema(
            rev.id,
            owner.id,
            fields=[{"id": "new_metric", "label": "New Metric", "field_type": "number"}],
            allow_breaking_removal=False,
        )

    # Deactivating (`active=False`) succeeds -> creates v2 without erasing v1 snapshot or saved value
    s2 = service.save_extraction_schema(
        rev.id,
        owner.id,
        fields=[
            {"id": "legacy_metric", "label": "Legacy Metric", "field_type": "text", "active": False},
            {"id": "new_metric", "label": "New Metric", "field_type": "number"},
        ],
        allow_breaking_removal=False,
    )
    assert s2.version == 2
    history = service.list_extraction_schema_history(rev.id, owner.id)
    assert [h.version for h in history] == [2, 1]

    view = service.get_article_extractions(rev.id, owner.id, article_id=aid)
    assert view.my_extraction is not None
    assert view.my_extraction.schema_version == 1
    assert view.my_extraction.values["legacy_metric"].value == "AUROC 0.91"
    assert view.saved_schema_def is not None
    assert view.saved_schema_def.version == 1


async def test_extraction_progress_blind_mode_and_rest_mcp_parity(
    env: tuple[CrivoSettings, Database, AuthService, CrivoService],
) -> None:
    settings, _, auth, service = env
    owner = auth.get_local_owner()
    rev = service.create_review(owner.id, ReviewCreateRequest(title="S23 Progress Blind", blind_mode=True))
    peer = auth.register_user(
        UserRegisterRequest(
            username="peer_ext",
            email="peerext@lab.org",
            display_name="Peer Ext",
            password="StrongPass!2026",
        )
    )
    auth.add_review_member(rev.id, owner.id, "peer_ext", ReviewRole.REVIEWER)

    service.import_articles_direct(
        rev.id,
        owner.id,
        articles=[
            ArticleInput(title="Active Study 1", year=2025),
            ArticleInput(title="Trashed Study 2", year=2025),
        ],
        source_name="PubMed",
        run_dedup=False,
    )
    rows = service.query_workbench_articles(rev.id, owner.id)
    by_title = {r.article.title: r.article.id for r in rows}
    a1, a2 = by_title["Active Study 1"], by_title["Trashed Study 2"]

    service.enroll_extraction_articles(
        rev.id, owner.id, ExtractionEnrollRequest(selection="explicit", article_ids=[a1, a2])
    )
    service.save_extraction_schema(
        rev.id,
        owner.id,
        fields=[{"id": "n", "label": "N", "field_type": "number", "required": True}],
    )
    service.submit_extraction(rev.id, owner.id, article_id=a1, values={"n": 50}, mark_completed=True)
    service.submit_extraction(rev.id, peer.id, article_id=a1, values={"n": 55}, mark_completed=True)
    service.submit_extraction(rev.id, owner.id, article_id=a2, values={"n": 99}, mark_completed=True)

    # Soft-delete Trashed Study 2 -> matrix export must NOT include trashed articles!
    service.soft_delete_articles(rev.id, owner.id, ArticleLifecycleRequest(article_ids=[a2]))

    # While blind_mode=True: owner sees ONLY own progress and NO peer extraction
    prog_blind = service.get_extraction_progress(rev.id, owner.id)
    assert prog_blind.blind_mode is True
    assert prog_blind.total_enrolled == 1
    assert prog_blind.my_completed == 1
    assert len(prog_blind.by_reviewer) == 1
    assert prog_blind.by_reviewer[0].user_id == owner.id

    view_blind = service.get_article_extractions(rev.id, owner.id, article_id=a1)
    assert view_blind.peer_extractions == []

    mat_json = json.loads(service.export_extraction_matrix(rev.id, owner.id, export_format="json"))
    assert len(mat_json) == 1 and mat_json[0]["article_id"] == a1

    # Turn Blind Mode OFF -> progress shows both reviewers and consensus works
    service.set_blind_mode(rev.id, owner.id, False)
    prog_open = service.get_extraction_progress(rev.id, owner.id)
    assert len(prog_open.by_reviewer) == 2

    # REST + MCP parity
    app = create_app(settings=settings)
    client = TestClient(app)
    login_res = client.post(
        "/api/auth/login",
        json={"identifier": settings.owner_username, "password": settings.owner_password},
    )
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}
    q_resp = client.get(f"/api/reviews/{rev.id}/extraction/queue", headers=headers)
    assert q_resp.status_code == 200 and q_resp.json()["total_count"] == 1
    p_resp = client.get(f"/api/reviews/{rev.id}/extraction/progress", headers=headers)
    assert p_resp.status_code == 200 and p_resp.json()["my_completed"] == 1

    mcp = create_mcp_server(settings=settings)
    async with Client(mcp) as mcp_client:
        mq = await mcp_client.call_tool("app_list_extraction_queue", {"review_id": rev.id})
        assert mq.data["total_count"] == 1
        mp = await mcp_client.call_tool("app_get_extraction_progress", {"review_id": rev.id})
        assert mp.data["my_completed"] == 1
