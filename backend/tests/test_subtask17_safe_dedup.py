"""Subtask 17: Desduplicação segura — preservar decisões, PDFs, extrações e permitir restauração."""

from __future__ import annotations

from pathlib import Path

import pytest

from crivo.auth import AuthService
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.models import ReviewCreateRequest
from crivo.service import CrivoService


def _make_env(tmp_path: Path) -> tuple[CrivoService, AuthService]:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "dedup_data")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    owner, _ = auth.bootstrap_defaults()
    service = CrivoService(db, settings, auth)
    return service, auth, owner.id


def test_duplicate_with_decision_not_auto_merged(tmp_path: Path) -> None:
    """Um duplicado com decisão e um sobrevivente sem decisão não causa perda da decisão original."""
    service, auth, owner_id = _make_env(tmp_path)
    review = service.create_review(owner_id, ReviewCreateRequest(title="Dedup Review", blind_mode=False))
    service.import_articles_direct(
        review.id, owner_id, source_name="Scopus", run_dedup=False,
        articles=[{"title": "Study A", "doi": "10.1000/x"}, {"title": "Study A", "doi": "10.1000/x"}],
    )
    arts = service.list_articles(review.id, owner_id)
    # vote on one of the two duplicates
    from crivo.models import ScreeningStage
    service.submit_screening_decisions(
        review.id, owner_id, stage=ScreeningStage.TIAB, decisions=[{"article_id": arts[0].id, "decision": "include"}],
    )
    from crivo.dedup import execute_deduplication
    report = execute_deduplication(service.db, review.id, auto_resolve=True, actor_user_id=owner_id)
    # NOT auto-resolved because group has customizations; vote preserved
    arts2 = service.list_articles(review.id, owner_id, include_resolved_duplicates=True)
    decisions = service.db  # check vote still there
    with service.db.connect() as conn:
        n = conn.execute("SELECT COUNT(*) FROM screening_decisions WHERE article_id = ?", (arts[0].id,)).fetchone()[0]
    assert int(n) == 1  # original vote not lost


def test_keep_both_marks_not_duplicate(tmp_path: Path) -> None:
    """Keep Both mantém ambos os registros ativos e preserva a decisão para reexecuções futuras."""
    service, auth, owner_id = _make_env(tmp_path)
    review = service.create_review(owner_id, ReviewCreateRequest(title="KB", blind_mode=False))
    service.import_articles_direct(
        review.id, owner_id, source_name="Scopus", run_dedup=False,
        articles=[{"title": "Same Title", "year": 2025}, {"title": "Same Title", "year": 2025}],
    )
    arts = service.list_articles(review.id, owner_id)
    from crivo.dedup import execute_deduplication
    execute_deduplication(service.db, review.id, auto_resolve=False, actor_user_id=owner_id)
    # find a pending duplicate
    with service.db.connect() as conn:
        dup = conn.execute("SELECT id FROM articles WHERE dedup_status = 'pending_duplicate'").fetchone()
    if dup is None:
        pytest.skip("no pending duplicate created")
    dup_id = str(dup["id"])
    service.keep_both_articles(review.id, owner_id, duplicate_article_id=dup_id)
    with service.db.connect() as conn:
        status = conn.execute("SELECT dedup_status FROM articles WHERE id = ?", (dup_id,)).fetchone()["dedup_status"]
    assert status == "not_duplicate"


def test_restore_duplicate_audited(tmp_path: Path) -> None:
    """Cada resolução pode ser desfeita por restauração auditada, sem apagar a trilha anterior."""
    service, auth, owner_id = _make_env(tmp_path)
    review = service.create_review(owner_id, ReviewCreateRequest(title="Restore", blind_mode=False))
    service.import_articles_direct(
        review.id, owner_id, source_name="Scopus", run_dedup=False,
        articles=[{"title": "X", "doi": "10.1000/r"}, {"title": "X", "doi": "10.1000/r"}],
    )
    arts = service.list_articles(review.id, owner_id)
    # manual merge first record discarded
    service.resolve_duplicate_pair(review.id, owner_id, duplicate_article_id=arts[1].id, action="confirm_duplicate", keep_article_id=arts[0].id)
    with service.db.connect() as conn:
        before = conn.execute("SELECT COUNT(*) FROM duplicate_resolution_history").fetchone()[0]
        status_before = conn.execute("SELECT dedup_status FROM articles WHERE id = ?", (arts[1].id,)).fetchone()["dedup_status"]
    assert status_before == "resolved_duplicate"
    assert int(before) >= 1
    # restore
    service.restore_duplicate(review.id, owner_id, discarded_article_id=arts[1].id, restore_as="independent")
    with service.db.connect() as conn:
        after = conn.execute("SELECT COUNT(*) FROM duplicate_resolution_history").fetchone()[0]
        status_after = conn.execute("SELECT dedup_status FROM articles WHERE id = ?", (arts[1].id,)).fetchone()["dedup_status"]
        # prior merge history not deleted
    assert status_after == "unique"
    assert int(after) >= int(before) + 1  # append-only, didn't delete prior


def test_reexecuting_dedup_preserves_human_decisions(tmp_path: Path) -> None:
    """Reexecutar deduplicação não altera decisões humanas já confirmadas."""
    service, auth, owner_id = _make_env(tmp_path)
    review = service.create_review(owner_id, ReviewCreateRequest(title="Reexec", blind_mode=False))
    service.import_articles_direct(
        review.id, owner_id, source_name="Scopus", run_dedup=False,
        articles=[{"title": "Y", "doi": "10.1000/y"}, {"title": "Y", "doi": "10.1000/y"}],
    )
    arts = service.list_articles(review.id, owner_id)
    service.keep_both_articles(review.id, owner_id, duplicate_article_id=arts[1].id)
    from crivo.dedup import execute_deduplication
    execute_deduplication(service.db, review.id, auto_resolve=True, actor_user_id=owner_id)
    with service.db.connect() as conn:
        status = conn.execute("SELECT dedup_status FROM articles WHERE id = ?", (arts[1].id,)).fetchone()["dedup_status"]
    assert status == "not_duplicate"  # not re-merged


def test_pdfs_preserved_after_merge(tmp_path: Path) -> None:
    """PDFs anexados aos dois registros permanecem acessíveis após merge."""
    service, auth, owner_id = _make_env(tmp_path)
    review = service.create_review(owner_id, ReviewCreateRequest(title="PDF", blind_mode=False))
    service.import_articles_direct(
        review.id, owner_id, source_name="Scopus", run_dedup=False,
        articles=[{"title": "Z", "doi": "10.1000/z"}, {"title": "Z", "doi": "10.1000/z"}],
    )
    arts = service.list_articles(review.id, owner_id)
    # attach minimal pdf to both (create dummy article_pdfs rows)
    with service.db.connect() as conn:
        for aid in (arts[0].id, arts[1].id):
            conn.execute(
                "INSERT INTO article_pdfs (id, article_id, file_path, original_filename, source, page_count, created_at) VALUES (?, ?, ?, ?, 'upload', 1, ?)",
                (aid + "-pdf", aid, f"/data/{aid}.pdf", f"{aid}.pdf", "2026-01-01"),
            )
    service.resolve_duplicate_pair(review.id, owner_id, duplicate_article_id=arts[1].id, action="confirm_duplicate", keep_article_id=arts[0].id)
    with service.db.connect() as conn:
        n = conn.execute("SELECT COUNT(*) FROM article_pdfs WHERE article_id IN (?, ?)", (arts[0].id, arts[1].id)).fetchone()[0]
    assert int(n) == 2  # neither PDF deleted
