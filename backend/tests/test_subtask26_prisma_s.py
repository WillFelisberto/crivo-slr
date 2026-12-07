from __future__ import annotations

from pathlib import Path

import pytest

from crivo.auth import AuthService, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.models import ReviewCreateRequest
from crivo.service import CrivoService


@pytest.fixture
def env(tmp_path: Path):
    settings = CrivoSettings.from_env(data_dir=tmp_path / "data")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    owner, _ = auth.bootstrap_defaults()
    service = CrivoService(db, settings, auth)
    review = service.create_review(
        owner.id,
        ReviewCreateRequest(title="PRISMA-S Reproducibility Review"),
    )
    return service, owner, review.id


def test_verbatim_query_and_separate_searched_vs_imported_dates(env) -> None:
    service, owner, review_id = env

    verbatim_query = (
        '("revisão sistemática"[Title/Abstract] OR "systematic review"[MeSH Terms])\n'
        'AND ("machine learning"[tiab] OR LLM[tiab])\n'
        'NOT editorial[pt]'
    )
    ris_content = (
        "TY  - JOUR\n"
        "TI  - Study One on ML Screening\n"
        "PY  - 2024\n"
        "ER  - \n\n"
        "TY  - JOUR\n"
        "ER  - \n"  # missing title -> skipped = 1
    )

    res = service.import_reference_content(
        review_id,
        owner.id,
        content=ris_content,
        source_name="PubMed",
        filename="pubmed.ris",
        search_query=verbatim_query,
        metadata={
            "searched_at": "2025-11-15T14:30:00",
            "search_timezone": "America/Sao_Paulo",
            "platform_interface": "NCBI Entrez / PubMed Web",
            "collection_index": "MEDLINE",
            "date_coverage_start": "2015-01-01",
            "date_coverage_end": "2025-11-15",
            "language_filters": "English, Portuguese",
            "limits_filters": "Humans; 2015-2025",
            "database_total_reported": 250,
            "peer_reviewed_by": "Librarian PRESS",
        },
    )
    assert res.batch.search_query == verbatim_query
    assert res.batch.searched_at == "2025-11-15T14:30:00"
    assert res.batch.imported_at is not None
    assert res.batch.imported_at != res.batch.searched_at
    assert res.batch.database_total_reported == 250
    assert res.batch.records_imported == 1
    assert res.batch.records_skipped == 1

    # Second batch without searched_at: searched_at MUST stay None (never silently filled with imported_at)
    res2 = service.import_reference_content(
        review_id,
        owner.id,
        content="TY  - JOUR\nTI  - Study Two\nPY  - 2024\nER  - \n",
        source_name="Scopus",
        filename="scopus.ris",
        search_query="TITLE-ABS-KEY(screening)",
    )
    assert res2.batch.searched_at is None
    assert res2.batch.imported_at is not None

    # Update batch metadata post-upload
    updated = service.update_batch_metadata(
        review_id,
        owner.id,
        res2.batch.id,
        {
            "searched_at": "2025-11-16T09:00:00",
            "platform_interface": "Elsevier Scopus",
            "limits_filters": "Articles only",
        },
    )
    assert updated.searched_at == "2025-11-16T09:00:00"
    assert updated.platform_interface == "Elsevier Scopus"

    appendix = service.get_prisma_s_appendix(review_id, owner.id)
    assert appendix.total_searches == 2
    assert verbatim_query in appendix.markdown
    assert "2025-11-15T14:30:00" in appendix.markdown
    assert "Elsevier Scopus" in appendix.csv_text


def test_prisma_s_16_item_checklist_and_na_justification(env) -> None:
    service, owner, review_id = env

    # Even after importing a batch, checklist items remain 'missing' until explicitly updated
    service.import_reference_content(
        review_id,
        owner.id,
        content="TY  - JOUR\nTI  - Checklist Test\nPY  - 2024\nER  - \n",
        source_name="PubMed",
        filename="check.ris",
    )
    checklist = service.get_prisma_s_checklist(review_id, owner.id)
    assert len(checklist) == 16
    assert all(item.status == "missing" for item in checklist)

    # Marking 'not_applicable' without comment must fail
    with pytest.raises(ValidationError):
        service.update_prisma_s_checklist(
            review_id,
            owner.id,
            {"items": [{"item_number": 6, "status": "not_applicable", "comment": "   "}]},
        )

    # Valid updates persist and appear in PRISMA-S Markdown
    updated = service.update_prisma_s_checklist(
        review_id,
        owner.id,
        {
            "items": [
                {"item_number": 1, "status": "complete", "comment": "PubMed & Scopus"},
                {"item_number": 6, "status": "not_applicable", "comment": "No author contact planned in protocol"},
            ]
        },
    )
    by_num = {i.item_number: i for i in updated}
    assert by_num[1].status == "complete"
    assert by_num[6].status == "not_applicable"
    assert "No author contact planned" in by_num[6].comment

    appendix = service.get_prisma_s_appendix(review_id, owner.id)
    assert len(appendix.checklist) == 16
    assert "No author contact planned in protocol" in appendix.markdown
