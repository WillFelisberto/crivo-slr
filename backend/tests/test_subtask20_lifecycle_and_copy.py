"""Subtask 20 (Issue #22): Review/batch/article lifecycle, safe batch provenance, duplicate recovery & cross-review copy."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
from fastmcp import Client
import pymupdf as fitz
import pytest

from crivo.api import create_app
from crivo.auth import AuthService, PermissionDeniedError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.mcp_server import create_mcp_server
from crivo.models import (
    ArticleLifecycleRequest,
    CopyArticlesRequest,
    DecisionValue,
    PdfSource,
    ProtocolUpdateRequest,
    ReviewCreateRequest,
    ReviewRole,
    ScreeningDecisionInput,
    UserRegisterRequest,
    WorkbenchFilterParams,
)
from crivo.service import CrivoService


def _make_pdf(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(50, 50, 550, 800), text, fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


def _setup_env(tmp_path: Path) -> tuple[CrivoSettings, Database, AuthService, CrivoService, str, str]:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "st20")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    owner, _ = auth.bootstrap_defaults()
    collab = auth.register_user(
        UserRegisterRequest(
            username="collab_st20",
            email="collab20@lab.org",
            display_name="Collab 20",
            password="StrongPassword!2026",
        )
    )
    service = CrivoService(db, settings, auth)
    return settings, db, auth, service, owner.id, collab.id


def test_review_archive_soft_delete_restore_and_confirmed_permanent_delete(tmp_path: Path) -> None:
    """Archive/unarchive & soft-delete/restore preserve members, PDFs, decisions, protocol & audit log."""
    _, db, auth, service, owner_id, collab_id = _setup_env(tmp_path)
    review = service.create_review(
        owner_id,
        ReviewCreateRequest(title="Lifecycle SLR", blind_mode=False, required_reviewers=1),
    )
    auth.add_review_member(review.id, owner_id, "collab_st20", role=ReviewRole.COLLABORATOR)
    service.update_protocol(
        review.id,
        owner_id,
        ProtocolUpdateRequest(inclusion_criteria=[{"text": "Includes randomized studies"}]),
    )
    imp = service.import_articles_direct(
        review.id,
        owner_id,
        source_name="PubMed",
        run_dedup=False,
        articles=[{"title": "Preserved Paper", "doi": "10.1000/lc.1", "abstract": "Text."}],
    )
    art_id = service.query_workbench_articles(review.id, owner_id, WorkbenchFilterParams())[0].article.id
    service.submit_screening_decisions(
        review.id,
        owner_id,
        decisions=[ScreeningDecisionInput(article_id=art_id, decision=DecisionValue.INCLUDE)],
    )
    service.upload_article_pdf(
        review.id,
        owner_id,
        article_id=art_id,
        filename="preserved.pdf",
        pdf_bytes=_make_pdf("Preserved full text PDF."),
        source=PdfSource.UPLOAD,
    )

    # Non-owner cannot archive or soft-delete
    with pytest.raises(PermissionDeniedError):
        service.archive_review(review.id, collab_id)
    with pytest.raises(PermissionDeniedError):
        service.soft_delete_review(review.id, collab_id)

    # Archive hides from default list_reviews("active"), visible in "archived"
    archived = service.archive_review(review.id, owner_id)
    assert archived.lifecycle_status == "archived"
    assert archived.archived_at is not None
    assert service.list_reviews(owner_id, status_filter="active") == []
    assert [r.id for r in service.list_reviews(owner_id, status_filter="archived")] == [review.id]

    # Unarchive restores cleanly with members, protocol, PDF, decisions, audit log intact
    restored = service.unarchive_review(review.id, owner_id)
    assert restored.lifecycle_status == "active"
    assert len(restored.members) >= 3
    assert len(restored.protocol.inclusion_criteria) == 1
    assert restored.total_articles == imp.imported_count
    view = service.get_article_screening_view(art_id, owner_id)
    assert view.my_tiab_decision is not None
    assert view.article.pdf_status == "uploaded"

    # Soft-delete -> Trash, then restore
    soft_del = service.soft_delete_review(review.id, owner_id)
    assert soft_del.lifecycle_status == "deleted"
    assert service.list_reviews(owner_id, status_filter="active") == []
    assert [r.id for r in service.list_reviews(owner_id, status_filter="deleted")] == [review.id]

    back = service.restore_review(review.id, owner_id)
    assert back.lifecycle_status == "active"
    assert [r.id for r in service.list_reviews(owner_id, status_filter="active")] == [review.id]

    # Permanent delete rejects wrong confirm_title & non-owner, succeeds with exact title + writes tombstone
    with pytest.raises(PermissionDeniedError):
        service.delete_review(review.id, collab_id, confirm_title="Lifecycle SLR")
    with pytest.raises(ValidationError):
        service.delete_review(review.id, owner_id, confirm_title="Wrong Title")

    service.delete_review(review.id, owner_id, confirm_title="Lifecycle SLR")
    assert service.list_reviews(owner_id, status_filter="all") == []
    tombstones = [e for e in db.list_audit_logs(limit=20) if e.action == "review.deleted"]
    assert any(e.target_id == review.id for e in tombstones)


def test_batch_deletion_impact_shared_merged_articles_and_restore(tmp_path: Path) -> None:
    """Deleting a batch preserves canonical articles shared via deduplication with another active batch."""
    _, _, _, service, owner_id, _ = _setup_env(tmp_path)
    review = service.create_review(
        owner_id,
        ReviewCreateRequest(title="Multi-Batch Dedup SLR", blind_mode=False, required_reviewers=1),
    )

    # Batch A: 1 shared paper (DOI 10.1000/shared) + 1 exclusive paper (DOI 10.1000/onlyA)
    res_a = service.import_articles_direct(
        review.id,
        owner_id,
        source_name="Scopus",
        run_dedup=False,
        articles=[
            {"title": "Shared Meta-Paper", "doi": "10.1000/shared", "abstract": "Shared abstract."},
            {"title": "Exclusive Batch A Paper", "doi": "10.1000/onlyA", "abstract": "Exclusive A."},
        ],
    )
    # Batch B: duplicate of Shared Meta-Paper + 1 exclusive paper (DOI 10.1000/onlyB)
    res_b = service.import_articles_direct(
        review.id,
        owner_id,
        source_name="PubMed",
        run_dedup=True,
        auto_resolve_duplicates=True,
        articles=[
            {"title": "Shared Meta-Paper", "doi": "10.1000/shared", "abstract": "Shared abstract."},
            {"title": "Exclusive Batch B Paper", "doi": "10.1000/onlyB", "abstract": "Exclusive B."},
        ],
    )
    batch_a_id = res_a.batch.id
    batch_b_id = res_b.batch.id

    # Vote on Exclusive Batch A Paper so preview reports exclusive_with_decisions_count == 1
    all_active = service.query_workbench_articles(review.id, owner_id, WorkbenchFilterParams())
    only_a = next(i.article for i in all_active if i.article.doi == "10.1000/onlya")
    shared_art = next(i.article for i in all_active if i.article.doi == "10.1000/shared")
    service.submit_screening_decisions(
        review.id,
        owner_id,
        decisions=[ScreeningDecisionInput(article_id=only_a.id, decision=DecisionValue.EXCLUDE, exclusion_reason="Out of scope")],
    )

    # Preview impact of deleting Batch A: 1 exclusive, 1 shared preserved, 1 with decisions
    preview = service.preview_batch_deletion(review.id, owner_id, batch_a_id)
    assert preview.exclusive_articles_count == 1
    assert preview.shared_preserved_count == 1
    assert preview.exclusive_with_decisions_count == 1
    assert only_a.id in preview.exclusive_article_ids
    assert shared_art.id in preview.shared_article_ids

    # Delete Batch A -> Exclusive A moved to Trash; Shared remains active & linked to Batch B!
    del_res = service.delete_search_batch(review.id, owner_id, batch_a_id)
    assert del_res.batch.status == "deleted"
    assert del_res.affected_articles_count == 1
    assert del_res.shared_preserved_count == 1

    active_after = service.query_workbench_articles(review.id, owner_id, WorkbenchFilterParams())
    active_dois = {i.article.doi for i in active_after}
    assert active_dois == {"10.1000/shared", "10.1000/onlyb"}

    trashed = service.query_workbench_articles(
        review.id, owner_id, WorkbenchFilterParams(record_status="deleted")
    )
    assert len(trashed) == 1
    assert trashed[0].article.id == only_a.id
    assert trashed[0].article.dedup_status != "resolved_duplicate"  # dedup_status never hijacked!

    # PRISMA reconciles cleanly after batch deletion
    prisma = service.get_prisma_report(review.id, owner_id)
    assert prisma.reconciliation_errors == []
    assert prisma.records_screened == 2
    assert prisma.records_removed_administratively >= 1

    # Restore Batch A -> Exclusive A comes back to active corpus & Batch A is active
    rest_res = service.restore_search_batch(review.id, owner_id, batch_a_id)
    assert rest_res.batch.status == "active"
    restored_active = service.query_workbench_articles(review.id, owner_id, WorkbenchFilterParams())
    assert {i.article.doi for i in restored_active} == {
        "10.1000/shared",
        "10.1000/onlya",
        "10.1000/onlyb",
    }


def test_article_soft_delete_restore_trash_export_and_confirmed_purge(tmp_path: Path) -> None:
    """Soft-delete does not mutate dedup_status; Trash export works; Purge requires Owner + confirm=True."""
    settings, _, auth, service, owner_id, collab_id = _setup_env(tmp_path)
    review = service.create_review(owner_id, ReviewCreateRequest(title="Trash SLR", blind_mode=False))
    auth.add_review_member(review.id, owner_id, "collab_st20", role=ReviewRole.COLLABORATOR)
    service.import_articles_direct(
        review.id,
        owner_id,
        source_name="Scopus",
        run_dedup=False,
        articles=[
            {"title": "Keep Paper", "doi": "10.1000/tr.1"},
            {"title": "Trash Paper 1", "doi": "10.1000/tr.2"},
            {"title": "Trash Paper 2", "doi": "10.1000/tr.3"},
        ],
    )
    items = service.query_workbench_articles(review.id, owner_id, WorkbenchFilterParams())
    by_title = {i.article.title: i.article.id for i in items}
    ids = [by_title["Keep Paper"], by_title["Trash Paper 1"], by_title["Trash Paper 2"]]
    pdf_info = service.upload_article_pdf(
        review.id,
        owner_id,
        article_id=ids[1],
        filename="trash1.pdf",
        pdf_bytes=_make_pdf("Trashed PDF bytes"),
    )
    assert pdf_info.article_id == ids[1]
    expected_pdf_path = (settings.pdfs_dir / review.id / f"{ids[1]}.pdf").resolve()
    assert expected_pdf_path.exists()

    # Collab soft-deletes 2 articles in bulk
    sd_res = service.soft_delete_articles(
        review.id,
        collab_id,
        ArticleLifecycleRequest(article_ids=[ids[1], ids[2]], reason="Corrupted import"),
    )
    assert sd_res.affected_count == 2
    assert len(service.query_workbench_articles(review.id, owner_id, WorkbenchFilterParams())) == 1
    assert (
        len(
            service.query_workbench_articles(
                review.id, owner_id, WorkbenchFilterParams(record_status="deleted")
            )
        )
        == 2
    )
    assert service.get_workbench_facets(review.id, owner_id).deleted_articles_count == 2

    # Export Trash CSV before purge
    trash_csv = service.export_review_articles(
        review.id, owner_id, export_format="csv", record_status="deleted"
    )
    assert "Trash Paper 1" in trash_csv
    assert "Trash Paper 2" in trash_csv
    assert "Keep Paper" not in trash_csv

    # Restore 1 article, leave ids[1] in Trash
    rest_res = service.restore_articles(
        review.id, collab_id, ArticleLifecycleRequest(article_ids=[ids[2]])
    )
    assert rest_res.affected_count == 1
    assert len(service.query_workbench_articles(review.id, owner_id, WorkbenchFilterParams())) == 2

    # Purge guards: Collaborator denied; Owner without confirm denied; active article cannot be purged
    with pytest.raises(PermissionDeniedError):
        service.purge_deleted_articles(
            review.id, collab_id, ArticleLifecycleRequest(article_ids=[ids[1]], confirm=True)
        )
    with pytest.raises(ValidationError):
        service.purge_deleted_articles(
            review.id, owner_id, ArticleLifecycleRequest(article_ids=[ids[1]], confirm=False)
        )

    purge_res = service.purge_deleted_articles(
        review.id,
        owner_id,
        ArticleLifecycleRequest(article_ids=[ids[0], ids[1]], confirm=True),  # ids[0] is active -> skipped
    )
    assert purge_res.affected_count == 1
    assert purge_res.article_ids == [ids[1]]
    assert not expected_pdf_path.exists()
    assert service.get_workbench_facets(review.id, owner_id).deleted_articles_count == 0


def test_cross_review_copy_fields_dedup_pdf_and_blind_mode_decisions(tmp_path: Path) -> None:
    """Copy references between reviews respects field subset, dedup, independent PDF copy, and Blind Mode."""
    settings, db, _, service, owner_id, _ = _setup_env(tmp_path)
    src = service.create_review(
        owner_id,
        ReviewCreateRequest(title="Source Review", blind_mode=True, required_reviewers=1),
    )
    tgt = service.create_review(
        owner_id,
        ReviewCreateRequest(title="Target Review", blind_mode=False, required_reviewers=1),
    )
    service.import_articles_direct(
        src.id,
        owner_id,
        source_name="Scopus",
        run_dedup=False,
        articles=[
            {
                "title": "Transferable Study Alpha",
                "abstract": "Original detailed abstract.",
                "doi": "10.1000/copy.1",
                "year": 2025,
                "journal": "Nature SE",
            },
            {
                "title": "Transferable Study Beta",
                "abstract": "Already exists in target.",
                "doi": "10.1000/copy.2",
                "year": 2024,
            },
        ],
    )
    src_items = service.query_workbench_articles(src.id, owner_id, WorkbenchFilterParams())
    alpha_id = next(i.article.id for i in src_items if i.article.doi == "10.1000/copy.1")
    beta_id = next(i.article.id for i in src_items if i.article.doi == "10.1000/copy.2")

    service.upload_article_pdf(
        src.id,
        owner_id,
        article_id=alpha_id,
        filename="alpha.pdf",
        pdf_bytes=_make_pdf("Alpha PDF full content"),
    )
    service.submit_screening_decisions(
        src.id,
        owner_id,
        decisions=[
            ScreeningDecisionInput(
                article_id=alpha_id,
                decision=DecisionValue.INCLUDE,
                labels=["SrcTag"],
            )
        ],
    )

    # Pre-seed duplicate of Beta in target review
    service.import_articles_direct(
        tgt.id,
        owner_id,
        source_name="Existing Target",
        run_dedup=False,
        articles=[{"title": "Transferable Study Beta", "doi": "10.1000/copy.2"}],
    )

    # Attempting to copy decisions while source has blind_mode=True is blocked
    with pytest.raises(PermissionDeniedError):
        service.copy_articles_between_reviews(
            src.id,
            owner_id,
            CopyArticlesRequest(
                target_review_id=tgt.id,
                article_ids=[alpha_id],
                copy_decisions=True,
            ),
        )

    # Default copy: subset of fields, skip_duplicates=True, copy_pdfs=True, copy_decisions=False
    res1 = service.copy_articles_between_reviews(
        src.id,
        owner_id,
        CopyArticlesRequest(
            target_review_id=tgt.id,
            article_ids=[alpha_id, beta_id],
            fields=["doi", "year"],  # omit abstract & journal intentionally
            copy_pdfs=True,
            copy_labels=False,
            copy_decisions=False,
            skip_duplicates=True,
        ),
    )
    assert res1.copied_count == 1
    assert res1.skipped_duplicate_count == 1
    assert res1.pdfs_copied_count == 1
    copied_id = res1.copied_article_ids[0]

    copied_view = service.get_article_screening_view(copied_id, owner_id)
    assert copied_view.article.doi == "10.1000/copy.1"
    assert copied_view.article.year == 2025
    assert copied_view.article.abstract == ""  # omitted from fields!
    assert copied_view.article.journal == ""
    assert copied_view.article.copied_from_review_id == src.id
    assert copied_view.article.copied_from_article_id == alpha_id
    assert copied_view.my_tiab_decision is None  # NO votes copied by default
    assert copied_view.article.consensus_tiab == "undecided"
    assert copied_view.article.pdf_status == "uploaded"
    # Verify physical PDF file copied to target directory independently
    tgt_pdf_path = (settings.pdfs_dir / tgt.id / f"{copied_id}.pdf").resolve()
    assert tgt_pdf_path.exists()

    # Unblind source & copy with explicit opt-in copy_decisions=True (skip_duplicates=False to create fresh copy)
    service.set_blind_mode(src.id, owner_id, False)
    res2 = service.copy_articles_between_reviews(
        src.id,
        owner_id,
        CopyArticlesRequest(
            target_review_id=tgt.id,
            article_ids=[alpha_id],
            copy_labels=True,
            copy_decisions=True,
            skip_duplicates=False,
        ),
    )
    assert res2.copied_count == 1
    copied2_view = service.get_article_screening_view(res2.copied_article_ids[0], owner_id)
    assert copied2_view.my_tiab_decision is not None
    assert copied2_view.my_tiab_decision.decision == DecisionValue.INCLUDE
    assert "SrcTag" in copied2_view.visible_labels
    assert copied2_view.article.consensus_tiab == "include"

    # Audit logs recorded in both source and target
    src_actions = {e.action for e in db.list_audit_logs(review_id=src.id, limit=20)}
    tgt_actions = {e.action for e in db.list_audit_logs(review_id=tgt.id, limit=20)}
    assert "articles.copied_out" in src_actions
    assert "articles.copied_in" in tgt_actions


async def test_rest_and_mcp_lifecycle_and_duplicate_recovery_parity(tmp_path: Path) -> None:
    """REST and MCP expose aligned review/batch/article lifecycle, dedup recovery, and cross-review copy."""
    settings = CrivoSettings.from_env(data_dir=tmp_path / "parity_st20")
    app = create_app(settings=settings)
    client = TestClient(app)

    reg = client.post(
        "/api/auth/register",
        json={
            "username": "rest_owner20",
            "email": "r20@lab.org",
            "display_name": "REST Owner 20",
            "password": "StrongPassword!2026",
        },
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    r1 = client.post("/api/reviews", headers=headers, json={"title": "R1 Origin", "blind_mode": False}).json()["id"]
    r2 = client.post("/api/reviews", headers=headers, json={"title": "R2 Dest", "blind_mode": False}).json()["id"]

    # Import duplicate pair via REST -> auto-resolve -> verify history + restore via REST
    client.post(
        f"/api/reviews/{r1}/import/articles",
        headers=headers,
        json={
            "source_name": "OpenAlex",
            "auto_resolve_duplicates": True,
            "articles": [
                {"title": "Duplicate Pair Paper", "doi": "10.1000/dup.1"},
                {"title": "Duplicate Pair Paper", "doi": "10.1000/dup.1"},
            ],
        },
    )
    hist = client.get(f"/api/reviews/{r1}/dedup/history", headers=headers)
    assert hist.status_code == 200
    assert len(hist.json()) == 1
    discarded_id = hist.json()[0]["discarded_id"]

    restored_dup = client.post(
        f"/api/reviews/{r1}/dedup/restore",
        headers=headers,
        json={"discarded_article_id": discarded_id, "restore_as": "independent"},
    )
    assert restored_dup.status_code == 200
    assert restored_dup.json()["dedup_status"] == "unique"

    # REST Copy + Trash + Archive/Unarchive
    wb = client.post(f"/api/reviews/{r1}/workbench/query", headers=headers, json={}).json()
    art_id = wb[0]["article"]["id"]
    copy_res = client.post(
        f"/api/reviews/{r1}/articles/copy",
        headers=headers,
        json={"target_review_id": r2, "article_ids": [art_id]},
    )
    assert copy_res.status_code == 200
    assert copy_res.json()["copied_count"] == 1

    assert client.post(f"/api/reviews/{r1}/archive", headers=headers).json()["lifecycle_status"] == "archived"
    assert client.get("/api/reviews?status=archived", headers=headers).json()[0]["id"] == r1
    assert client.post(f"/api/reviews/{r1}/unarchive", headers=headers).json()["lifecycle_status"] == "active"

    # MCP App tools parity (running on same DB via bootstrapped local Owner)
    mcp = create_mcp_server(settings=settings)
    async with Client(mcp) as mcp_client:
        m_rev = await mcp_client.call_tool("app_create_review", {"payload": {"title": "MCP Life Rev", "blind_mode": False}})
        mr_id = m_rev.data["id"]
        await mcp_client.call_tool(
            "import_articles",
            {
                "review_id": mr_id,
                "source_name": "Scopus",
                "articles": [{"title": "MCP Item", "doi": "10.1000/mcplife.1"}],
            },
        )
        m_batches = await mcp_client.call_tool("app_list_batches", {"review_id": mr_id})
        mb_id = m_batches.data[0]["id"]
        m_prev = await mcp_client.call_tool("app_preview_batch_deletion", {"review_id": mr_id, "batch_id": mb_id})
        assert m_prev.data["exclusive_articles_count"] == 1
        await mcp_client.call_tool("app_delete_batch", {"review_id": mr_id, "batch_id": mb_id})
        m_trash = await mcp_client.call_tool(
            "app_export_articles",
            {"review_id": mr_id, "export_format": "csv", "record_status": "deleted"},
        )
        assert "MCP Item" in m_trash.data["content"]
        await mcp_client.call_tool("app_restore_batch", {"review_id": mr_id, "batch_id": mb_id})
        await mcp_client.call_tool("app_archive_review", {"review_id": mr_id})
        arch_list = await mcp_client.call_tool("app_list_reviews", {"status": "archived"})
        assert any(r["id"] == mr_id for r in arch_list.data)
        await mcp_client.call_tool("app_delete_review", {"review_id": mr_id, "confirm_title": "MCP Life Rev"})


def test_legacy_migration_backfills_article_source_records_idempotently(tmp_path: Path) -> None:
    """Upgrading a pre-Subtask-20 DB adds lifecycle columns, backfills article_source_records, and is idempotent."""
    db_path = tmp_path / "legacy_st20.db"
    db = Database(db_path)
    db.init_schema()
    auth = AuthService(db, CrivoSettings.from_env(data_dir=tmp_path / "leg20_cfg"))
    owner, _ = auth.bootstrap_defaults()
    service = CrivoService(db, CrivoSettings.from_env(data_dir=tmp_path / "leg20_cfg"), auth)
    rev = service.create_review(owner.id, ReviewCreateRequest(title="Legacy 20", blind_mode=False))
    service.import_articles_direct(
        rev.id,
        owner.id,
        source_name="Batch 1",
        run_dedup=False,
        articles=[{"title": "Merged Paper", "doi": "10.1000/m.1"}],
    )
    service.import_articles_direct(
        rev.id,
        owner.id,
        source_name="Batch 2",
        run_dedup=True,
        auto_resolve_duplicates=True,
        articles=[{"title": "Merged Paper", "doi": "10.1000/m.1"}],
    )

    # Clear article_source_records as if DB pre-dated Subtask 20 provenance table
    conn = sqlite3.connect(str(db_path))
    conn.execute("DELETE FROM article_source_records;")
    conn.commit()
    conn.close()

    # Running init_schema twice backfills both own batch & merged duplicate batch provenance idempotently
    db.init_schema()
    db.init_schema()

    with db.connect() as c2:
        surv = c2.execute(
            "SELECT id FROM articles WHERE review_id = ? AND dedup_status != 'resolved_duplicate'",
            (rev.id,),
        ).fetchone()
        assert surv is not None
        links = c2.execute(
            "SELECT batch_id FROM article_source_records WHERE review_id = ? AND article_id = ?",
            (rev.id, surv["id"]),
        ).fetchall()
        assert len({str(r["batch_id"]) for r in links}) == 2
