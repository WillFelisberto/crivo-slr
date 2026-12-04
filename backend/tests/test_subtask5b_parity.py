"""Unit tests for Subtask 5B (Issue #11): XML parser, OpenAlex Snowballing, Quorum/Tie-Breaker, Calibration Pilot Sample, PRISMA-S & Portable Backup/Restore."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from urllib.parse import unquote

import httpx
import pymupdf as fitz
import pytest

from crivo.auth import AuthService, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.models import (
    BatchSourceType,
    ConsensusValue,
    ReferenceFormat,
    ReviewCreateRequest,
    ReviewRole,
    ScreeningStage,
    SnowballDirection,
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


@pytest.fixture
def env(tmp_path: Path) -> tuple[CrivoService, AuthService]:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "crivo_subtask5b")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    auth.bootstrap_defaults()
    return CrivoService(db, settings, auth), auth


def test_pubmed_and_endnote_xml_parsers(env: tuple[CrivoService, AuthService]) -> None:
    service, auth = env
    owner = auth.get_local_owner()
    review = service.create_review(owner.id, ReviewCreateRequest(title="XML Import Test"))

    pubmed_xml = """<?xml version="1.0" encoding="UTF-8"?>
<PubmedArticleSet>
  <PubmedArticle>
    <MedlineCitation>
      <PMID Version="1">39990001</PMID>
      <Article>
        <Journal>
          <JournalIssue>
            <Volume>12</Volume>
            <Issue>3</Issue>
            <PubDate><Year>2025</Year></PubDate>
          </JournalIssue>
          <Title>Nature Digital Medicine</Title>
        </Journal>
        <ArticleTitle>Autonomous Clinical Screening with LLMs.</ArticleTitle>
        <Pagination><MedlinePgn>101-112</MedlinePgn></Pagination>
        <Abstract>
          <AbstractText Label="BACKGROUND">Screening is time-consuming.</AbstractText>
          <AbstractText Label="RESULTS">Recall reached 99%.</AbstractText>
        </Abstract>
        <AuthorList>
          <Author><LastName>Silva</LastName><ForeName>Willian</ForeName></Author>
          <Author><LastName>Costa</LastName><ForeName>Ana</ForeName></Author>
        </AuthorList>
        <Language>eng</Language>
        <PublicationTypeList>
          <PublicationType>Journal Article</PublicationType>
          <PublicationType>Evaluation Study</PublicationType>
        </PublicationTypeList>
      </Article>
      <MeshHeadingList>
        <MeshHeading><DescriptorName>Artificial Intelligence</DescriptorName></MeshHeading>
      </MeshHeadingList>
    </MedlineCitation>
    <PubmedData>
      <ArticleIdList>
        <ArticleId IdType="doi">10.1038/s41746-025-99001-x</ArticleId>
      </ArticleIdList>
    </PubmedData>
  </PubmedArticle>
</PubmedArticleSet>"""

    endnote_xml = """<?xml version="1.0" encoding="UTF-8"?>
<xml>
  <records>
    <record>
      <ref-type name="Conference Paper">47</ref-type>
      <contributors>
        <authors>
          <author>Oliveira, Marcos</author>
        </authors>
      </contributors>
      <titles>
        <title>PRISMA Automation in Software Engineering</title>
        <secondary-title>Proceedings of ICSE</secondary-title>
      </titles>
      <dates><year>2026</year></dates>
      <pages>12-22</pages>
      <electronic-resource-num>10.1145/icse.2026.012</electronic-resource-num>
      <abstract>EndNote XML structured abstract test.</abstract>
      <keywords><keyword>SLR</keyword><keyword>SE</keyword></keywords>
    </record>
  </records>
</xml>"""

    res_pm = service.import_reference_content(
        review.id,
        owner.id,
        content=pubmed_xml,
        filename="pubmed_results.xml",
        source_name="PubMed",
        search_query='("LLM"[Title/Abstract]) AND ("screening"[Title/Abstract])',
        run_dedup=False,
    )
    assert res_pm.batch.file_format == ReferenceFormat.XML
    assert res_pm.imported_count == 1

    res_en = service.import_reference_content(
        review.id,
        owner.id,
        content=endnote_xml,
        filename="endnote_export.xml",
        source_name="ACM / EndNote",
        search_query="SLR AND Automation",
        run_dedup=False,
    )
    assert res_en.batch.file_format == ReferenceFormat.XML
    assert res_en.imported_count == 1

    articles = {a.title: a for a in service.list_articles(review.id, owner.id)}
    pm_art = articles["Autonomous Clinical Screening with LLMs"]
    assert pm_art.pmid == "39990001"
    assert pm_art.doi == "10.1038/s41746-025-99001-x"
    assert "BACKGROUND: Screening is time-consuming." in pm_art.abstract
    assert pm_art.authors == ["Silva, Willian", "Costa, Ana"]
    assert pm_art.publication_type == "Evaluation Study"

    en_art = articles["PRISMA Automation in Software Engineering"]
    assert en_art.doi == "10.1145/icse.2026.012"
    assert en_art.journal == "Proceedings of ICSE"
    assert en_art.year == 2026


def test_openalex_snowballing_and_prisma_other_methods(
    env: tuple[CrivoService, AuthService],
) -> None:
    service, auth = env
    owner = auth.get_local_owner()
    review = service.create_review(
        owner.id, ReviewCreateRequest(title="Snowballing PRISMA Test", blind_mode=False)
    )
    service.import_articles_direct(
        review.id,
        owner.id,
        source_name="Scopus",
        run_dedup=False,
        articles=[
            {
                "title": "Seed Study on Crivo SLR",
                "doi": "10.1000/seed.2025",
                "year": 2025,
            }
        ],
    )
    seed_art = service.list_articles(review.id, owner.id)[0]
    # Promote seed to 'included'
    service.submit_screening_decisions(
        review.id,
        owner.id,
        stage=ScreeningStage.TIAB,
        decisions=[{"article_id": seed_art.id, "decision": "include"}],
    )
    # Enrol seed article in Full Text stage before voting
    service.enroll_articles_in_stage(
        review.id,
        owner.id,
        stage=ScreeningStage.FULLTEXT,
        article_ids=[seed_art.id],
        source_rule="manual",
    )
    service.submit_screening_decisions(
        review.id,
        owner.id,
        stage=ScreeningStage.FULLTEXT,
        decisions=[{"article_id": seed_art.id, "decision": "include"}],
    )

    def handler(request: httpx.Request) -> httpx.Response:
        url = unquote(str(request.url))
        if "/works/https://doi.org/10.1000/seed.2025" in url:
            return httpx.Response(
                200,
                json={
                    "id": "https://openalex.org/W100",
                    "referenced_works": ["https://openalex.org/W200"],
                },
            )
        if "openalex_id:W200" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "https://openalex.org/W200",
                            "display_name": "Backward Cited Classic Paper",
                            "publication_year": 2020,
                            "doi": "https://doi.org/10.1000/back.2020",
                            "authorships": [{"author": {"display_name": "Kitchenham, Barbara"}}],
                            "abstract_inverted_index": {"Systematic": [0], "guidelines.": [1]},
                        }
                    ]
                },
            )
        if "cites:W100" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "https://openalex.org/W300",
                            "display_name": "Forward Citing Follow-up Study",
                            "publication_year": 2026,
                            "doi": "https://doi.org/10.1000/fwd.2026",
                            "authorships": [{"author": {"display_name": "Santos, Clara"}}],
                            "abstract_inverted_index": {"Follow-up": [0], "replication.": [1]},
                        }
                    ]
                },
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    sb_report = service.run_snowballing(
        review.id,
        owner.id,
        direction=SnowballDirection.BOTH,
        http_client=client,
    )
    assert sb_report.seed_articles_count == 1
    assert sb_report.seeds_resolved_in_openalex == 1
    assert sb_report.candidates_fetched == 2
    assert sb_report.imported_count == 2
    assert sb_report.batch_id is not None

    batches = service.list_search_batches(review.id, owner.id)
    sb_batch = next(b for b in batches if b.id == sb_report.batch_id)
    assert sb_batch.source_type == BatchSourceType.CITATION_SEARCHING

    prisma = service.get_prisma_report(review.id, owner.id)
    assert prisma.database_identified == 1
    assert prisma.other_methods_identified == 2
    assert prisma.total_identified == 3
    assert "citation searching / snowballing): **2**" in prisma.markdown


def test_quorum_tie_breaker_and_calibration_pilot_sample(
    env: tuple[CrivoService, AuthService],
) -> None:
    service, auth = env
    owner = auth.get_local_owner()
    agent = auth.get_system_agent()
    rev3 = auth.register_user(
        UserRegisterRequest(
            username="tiebreaker_prof",
            email="tie@lab.edu",
            display_name="Prof. Tie-Breaker",
            password="Password!123",
        )
    )

    # Team of 3 voters (Owner + Agent + 3rd Human), but quorum = 2!
    review = service.create_review(
        owner.id,
        ReviewCreateRequest(
            title="Quorum & Pilot Test",
            blind_mode=False,
            required_reviewers=2,
        ),
    )
    auth.add_review_member(review.id, owner.id, rev3.username, ReviewRole.REVIEWER)

    service.import_articles_direct(
        review.id,
        owner.id,
        source_name="IEEE",
        run_dedup=False,
        articles=[
            {"title": f"Empirical Study #{i}", "year": 2025, "doi": f"10.1109/e.{i}"}
            for i in range(1, 11)
        ],
    )
    arts = service.list_articles(review.id, owner.id)
    assert len(arts) == 10

    # Reproducible Calibration Pilot Sample of 4 articles
    pilot_a = service.draw_calibration_sample(review.id, owner.id, sample_size=4, seed=123)
    pilot_b = service.draw_calibration_sample(
        review.id, owner.id, sample_size=4, seed=123, reset=True
    )
    assert pilot_a.pilot_articles_count == 4
    assert pilot_a.pilot_article_ids == pilot_b.pilot_article_ids

    facets = service.get_workbench_facets(review.id, owner.id)
    assert facets.pilot == {"pilot": 4, "non_pilot": 6}
    pilot_views = service.query_workbench_articles(
        review.id, owner.id, WorkbenchFilterParams(pilot_only=True)
    )
    assert len(pilot_views) == 4
    assert all(v.article.is_pilot for v in pilot_views)

    # Owner + Agent + 3rd Reviewer all vote on pilot articles:
    # - On pilot[0], Owner + Agent agree INCLUDE -> quorum=2 settles immediately WITHOUT waiting for 3rd!
    # - On pilot[1], Owner=INCLUDE vs Agent=EXCLUDE -> conflict!
    pilot_ids = pilot_a.pilot_article_ids
    service.submit_screening_decisions(
        review.id,
        owner.id,
        stage=ScreeningStage.TIAB,
        decisions=[
            {"article_id": pilot_ids[0], "decision": "include"},
            {"article_id": pilot_ids[1], "decision": "include"},
        ],
    )
    service.submit_screening_decisions(
        review.id,
        agent.id,
        stage=ScreeningStage.TIAB,
        decisions=[
            {"article_id": pilot_ids[0], "decision": "include"},
            {"article_id": pilot_ids[1], "decision": "exclude", "exclusion_reason": "Out of scope"},
        ],
    )
    # Also have 3rd reviewer vote on pilot[2] to make active_voters = 3
    service.submit_screening_decisions(
        review.id,
        rev3.id,
        stage=ScreeningStage.TIAB,
        decisions=[{"article_id": pilot_ids[2], "decision": "include"}],
    )
    # Re-trigger sync: pilot[0] stays settled by quorum=2!
    assert service.get_article(pilot_ids[0], owner.id).consensus_tiab == ConsensusValue.INCLUDE

    # Pilot[1] is tied 1-1 -> tie-breaker fails while tied
    with pytest.raises(ValidationError):
        service.resolve_conflict_by_tie_breaker(
            review.id, owner.id, article_id=pilot_ids[1], stage=ScreeningStage.TIAB
        )

    # 3rd reviewer votes INCLUDE on pilot[1] -> 2-1 majority -> tie-breaker resolves cleanly!
    service.submit_screening_decisions(
        review.id,
        rev3.id,
        stage=ScreeningStage.TIAB,
        decisions=[{"article_id": pilot_ids[1], "decision": "include"}],
    )
    resolved = service.resolve_conflict_by_tie_breaker(
        review.id, owner.id, article_id=pilot_ids[1], stage=ScreeningStage.TIAB
    )
    assert resolved.consensus_tiab == ConsensusValue.INCLUDE

    # Pilot-only inter-rater stats
    pilot_stats = service.get_inter_rater_stats(
        review.id, owner.id, stage=ScreeningStage.TIAB, pilot_only=True
    )
    assert len(pilot_stats.pairs) >= 1


def test_prisma_s_appendix_and_portable_zip_backup_restore(
    env: tuple[CrivoService, AuthService],
) -> None:
    service, auth = env
    owner = auth.get_local_owner()
    review = service.create_review(
        owner.id,
        ReviewCreateRequest(
            title="Portable Backup Review",
            blind_mode=False,
            required_reviewers=1,
        ),
    )
    service.apply_extraction_templates(review.id, owner.id, templates=["slr_matrix", "kitchenham_qa"])
    service.import_articles_direct(
        review.id,
        owner.id,
        source_name="Scopus",
        search_query='TITLE-ABS-KEY("systematic review")',
        articles=[{"title": "Study With PDF Backup", "doi": "10.1000/bak.1", "year": 2025}],
    )
    art = service.list_articles(review.id, owner.id)[0]
    service.upload_article_pdf(
        review.id,
        owner.id,
        article_id=art.id,
        filename="backup_paper.pdf",
        pdf_bytes=_make_pdf("Backup PDF page 1 content."),
    )
    service.submit_screening_decisions(
        review.id,
        owner.id,
        stage=ScreeningStage.TIAB,
        decisions=[{"article_id": art.id, "decision": "include"}],
    )
    service.submit_extraction(
        review.id,
        owner.id,
        article_id=art.id,
        values={"study_objective": {"value": "Verify backup", "evidence_quote": "Backup PDF page 1"}},
    )

    # 1. PRISMA-S Appendix
    prisma_s = service.get_prisma_s_appendix(review.id, owner.id)
    assert prisma_s.total_searches == 1
    assert prisma_s.total_records_retrieved == 1
    assert 'TITLE-ABS-KEY("systematic review")' in prisma_s.markdown
    csv_rows = list(csv.DictReader(io.StringIO(prisma_s.csv_text)))
    assert len(csv_rows) == 1
    assert csv_rows[0]["source_name"] == "Scopus"

    # 2. JSON & ZIP Backup + Restore
    json_backup = service.export_review_backup(review.id, owner.id, archive_format="json")
    assert isinstance(json_backup, str)
    assert json.loads(json_backup)["crivo_backup_version"] == 1

    zip_backup = service.export_review_backup(review.id, owner.id, archive_format="zip")
    assert isinstance(zip_backup, bytes) and zip_backup[:2] == b"PK"

    summary = service.restore_review_backup(
        owner.id,
        raw_bytes=zip_backup,
        title_override="Restored Copy",
    )
    assert summary.review_id != review.id
    assert summary.title == "Restored Copy"
    assert summary.batches_restored == 1
    assert summary.articles_restored == 1
    assert summary.decisions_restored == 1
    assert summary.extractions_restored == 1
    assert summary.pdfs_restored == 1

    restored_arts = service.list_articles(summary.review_id, owner.id)
    assert len(restored_arts) == 1
    ft = service.get_article_fulltext(restored_arts[0].id, owner.id)
    assert "Backup PDF page 1 content." in ft.pages[0].text
    logs = service.list_review_audit_logs(summary.review_id, owner.id)
    assert any(l.action == "review.restored_from_backup" for l in logs)
