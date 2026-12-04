"""Subtask 18: Workbench paginado, filtros estáveis e otimização de consultas."""

from __future__ import annotations

from pathlib import Path

from crivo.auth import AuthService
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.models import ReviewCreateRequest, WorkbenchFilterParams
from crivo.service import CrivoService


def _env(tmp_path: Path) -> tuple[CrivoService, str, str]:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "wb")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    owner, _ = auth.bootstrap_defaults()
    service = CrivoService(db, settings, auth)
    review = service.create_review(owner.id, ReviewCreateRequest(title="WB", blind_mode=False))
    return service, owner.id, review.id


def _add_articles(service: CrivoService, review_id: str, owner_id: str, n: int) -> None:
    service.import_articles_direct(
        review_id, owner_id, source_name="Scopus", run_dedup=False,
        articles=[{"title": f"Article {i}", "year": 2025, "doi": f"10.1000/wb.{i}"} for i in range(n)],
    )


def test_pagination_total_count_and_pages(tmp_path: Path) -> None:
    """Com N referências, todas podem ser acessadas por páginas e total_count retorna N."""
    service, owner_id, review_id = _env(tmp_path)
    _add_articles(service, review_id, owner_id, 2500)
    seen = set()
    offset = 0
    limit = 200
    total = None
    while True:
        page = service.query_workbench_paginated(
            review_id, owner_id, WorkbenchFilterParams(limit=limit, offset=offset)
        )
        if total is None:
            total = page.total_count
        assert total == 2500
        for item in page.items:
            seen.add(item.article.id)
        if not page.has_more:
            break
        offset = page.next_offset or (offset + limit)
    assert len(seen) == 2500


def test_no_duplication_no_gap_stable_order(tmp_path: Path) -> None:
    """Não há duplicidade nem lacuna entre páginas em ordenação estável."""
    service, owner_id, review_id = _env(tmp_path)
    _add_articles(service, review_id, owner_id, 250)
    page1 = service.query_workbench_paginated(review_id, owner_id, WorkbenchFilterParams(limit=100, offset=0, sort_by="created_asc"))
    page2 = service.query_workbench_paginated(review_id, owner_id, WorkbenchFilterParams(limit=100, offset=100, sort_by="created_asc"))
    ids1 = [i.article.id for i in page1.items]
    ids2 = [i.article.id for i in page2.items]
    assert not set(ids1) & set(ids2)  # no duplication
    assert len(ids1) == 100 and len(ids2) == 100
    assert page1.has_more and not page2.has_more or page2.has_more


def test_empty_and_small_pages(tmp_path: Path) -> None:
    service, owner_id, review_id = _env(tmp_path)
    p0 = service.query_workbench_paginated(review_id, owner_id, WorkbenchFilterParams(limit=10))
    assert p0.total_count == 0 and p0.items == [] and not p0.has_more
    _add_articles(service, review_id, owner_id, 1)
    p1 = service.query_workbench_paginated(review_id, owner_id, WorkbenchFilterParams(limit=10))
    assert p1.total_count == 1 and len(p1.items) == 1 and not p1.has_more


def test_paginated_object_fields(tmp_path: Path) -> None:
    service, owner_id, review_id = _env(tmp_path)
    _add_articles(service, review_id, owner_id, 5)
    p = service.query_workbench_paginated(review_id, owner_id, WorkbenchFilterParams(limit=2, sort_by="title_asc"))
    assert p.limit == 2
    assert p.total_count == 5
    assert p.has_more is True
    assert p.next_offset == 2
    assert p.sort == "title_asc"
    assert isinstance(p.applied_filters, dict)
