"""Unit tests for Subtask 5: PDF full-text (PyMuPDF), Bulk Auto-Match, Click-to-Evidence, Open Access waterfall, extraction templates (incl. NOS), Blind extraction, consensus, and matrix export."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import httpx
import pymupdf as fitz
import pytest

from crivo.auth import AuthService, PermissionDeniedError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.models import (
    ExtractionTemplateId,
    PdfSource,
    ReviewCreateRequest,
    ScreeningStage,
)
from crivo.service import CrivoService


def make_pdf(pages: list[str], title: str = "") -> bytes:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(50, 50, 550, 800), text, fontsize=10)
    if title:
        doc.set_metadata({"title": title})
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def env(tmp_path: Path) -> tuple[CrivoService, AuthService]:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "crivo_subtask5")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    auth.bootstrap_defaults()
    return CrivoService(db, settings, auth), auth


def _seed(service: CrivoService, owner_id: str) -> tuple[str, dict[str, str]]:
    review = service.create_review(owner_id, ReviewCreateRequest(title="Full-Text Review"))
    service.import_articles_direct(
        review.id,
        owner_id,
        source_name="Scopus",
        run_dedup=False,
        articles=[
            {"title": "Federated Learning for Hospital Readmission Prediction", "doi": "10.1000/fl.2025.001", "year": 2025},
            {"title": "Semaglutide Cohort Outcomes in Elderly Patients", "pmid": "39000111", "year": 2024},
            {"title": "Quantized Transformers on Edge Microcontrollers", "arxiv_id": "2501.01234", "year": 2025},
            {"title": "Graph Neural Networks for Drug Repurposing Discovery", "year": 2023},
            {"title": "Unmatched Paper Without Any PDF Available", "doi": "10.1000/none.999", "year": 2022},
        ],
    )
    arts = {a.title: a.id for a in service.list_articles(review.id, owner_id)}
    return review.id, arts


def test_pdf_upload_fulltext_and_click_to_evidence(env: tuple[CrivoService, AuthService]) -> None:
    service, auth = env
    owner = auth.get_local_owner()
    agent = auth.get_system_agent()
    review_id, arts = _seed(service, owner.id)
    aid = arts["Federated Learning for Hospital Readmission Prediction"]

    with pytest.raises(ValidationError):
        service.upload_article_pdf(review_id, owner.id, article_id=aid, filename="bad.pdf", pdf_bytes=b"not a pdf")

    pdf = make_pdf([
        "Introduction. Hospitals struggle with readmissions.",
        "Methods. We trained a federated model across 12 hospitals.",
        "Results. The federated model achieved an AUROC of 0.87 on held-out data.",
    ])
    info = service.upload_article_pdf(review_id, owner.id, article_id=aid, filename="fl.pdf", pdf_bytes=pdf)
    assert info.page_count == 3
    assert service.get_article(aid, owner.id).pdf_status.value == "uploaded"

    full = service.get_article_fulltext(aid, agent.id)
    assert len(full.pages) == 3
    only_p3 = service.get_article_fulltext(aid, agent.id, pages=[3])
    assert [p.page for p in only_p3.pages] == [3]

    loc = service.locate_evidence_quote(aid, owner.id, quote="achieved an AUROC of 0.87")
    assert loc.found and loc.page == 3
    assert not service.locate_evidence_quote(aid, owner.id, quote="completely absent sentence xyz").found

    path, fname, source, pages = service.get_article_pdf_file(aid, owner.id)
    assert path.is_file() and fname == "fl.pdf" and source == PdfSource.UPLOAD and pages == 3

    # Screening vote with quote but no page -> page auto-resolved
    saved = service.submit_screening_decisions(
        review_id,
        agent.id,
        stage=ScreeningStage.TIAB,
        decisions=[{"article_id": aid, "decision": "include", "evidence_quote": "trained a federated model across 12 hospitals"}],
    )
    assert saved[0].evidence_page == 2


def test_bulk_pdf_auto_match(env: tuple[CrivoService, AuthService]) -> None:
    service, auth = env
    owner = auth.get_local_owner()
    review_id, arts = _seed(service, owner.id)

    files = [
        ("random_name_1.pdf", make_pdf(["Journal X. DOI: 10.1000/FL.2025.001\nFederated stuff."])),
        ("download (3).pdf", make_pdf(["Clinical cohort. PMID: 39000111\nElderly outcomes."])),
        ("2501.01234v2.pdf", make_pdf(["Edge AI preprint body text."])),
        ("paper.pdf", make_pdf(["Graph Neural Networks for Drug Repurposing Discovery\nAbstract..."])),
        ("mystery.pdf", make_pdf(["Totally unrelated cooking recipes and pasta."])),
        ("corrupt.pdf", b"garbage-bytes"),
    ]
    report = service.bulk_upload_pdfs(review_id, owner.id, files=files)
    assert report.total_files == 6
    assert report.matched_count == 4
    methods = {m.article_id: m.match_method for m in report.matched}
    assert methods[arts["Federated Learning for Hospital Readmission Prediction"]] == "exact_doi"
    assert methods[arts["Semaglutide Cohort Outcomes in Elderly Patients"]] == "exact_pmid"
    assert methods[arts["Quantized Transformers on Edge Microcontrollers"]] == "exact_arxiv"
    assert methods[arts["Graph Neural Networks for Drug Repurposing Discovery"]] == "fuzzy_title"
    assert {u.filename for u in report.unmatched} == {"mystery.pdf", "corrupt.pdf"}


def test_open_access_waterfall_with_mocked_http(env: tuple[CrivoService, AuthService]) -> None:
    service, auth = env
    owner = auth.get_local_owner()
    review_id, arts = _seed(service, owner.id)
    oa_pdf = make_pdf(["Open access full text."])

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://arxiv.org/pdf/2501.01234"):
            return httpx.Response(200, content=oa_pdf)
        if "api.unpaywall.org" in url and "fl.2025.001" in url:
            return httpx.Response(200, json={"best_oa_location": {"url_for_pdf": "https://repo.example.org/fl.pdf"}})
        if url == "https://repo.example.org/fl.pdf":
            return httpx.Response(200, content=oa_pdf)
        if "ebi.ac.uk/europepmc" in url and "39000111" in url:
            return httpx.Response(200, json={"resultList": {"result": [{"pmcid": "PMC123"}]}})
        if "ptpmcrender" in url:
            return httpx.Response(200, content=oa_pdf)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    report = service.fetch_open_access_pdfs(review_id, owner.id, http_client=client)
    by_id = {r.article_id: r for r in report.results}

    assert by_id[arts["Quantized Transformers on Edge Microcontrollers"]].source == PdfSource.ARXIV
    assert by_id[arts["Federated Learning for Hospital Readmission Prediction"]].source == PdfSource.UNPAYWALL
    assert by_id[arts["Semaglutide Cohort Outcomes in Elderly Patients"]].source == PdfSource.EUROPEPMC
    assert by_id[arts["Graph Neural Networks for Drug Repurposing Discovery"]].status == "not_found"
    assert by_id[arts["Unmatched Paper Without Any PDF Available"]].status == "not_found"
    assert report.downloaded_count == 3

    # Second run: already uploaded are skipped
    again = service.fetch_open_access_pdfs(review_id, owner.id, http_client=client)
    assert again.already_uploaded_count == 3 and again.downloaded_count == 0


def test_templates_blind_extraction_consensus_and_matrix_export(env: tuple[CrivoService, AuthService]) -> None:
    service, auth = env
    owner = auth.get_local_owner()
    agent = auth.get_system_agent()
    review_id, arts = _seed(service, owner.id)
    aid = arts["Semaglutide Cohort Outcomes in Elderly Patients"]
    service.upload_article_pdf(
        review_id, owner.id, article_id=aid, filename="sema.pdf",
        pdf_bytes=make_pdf(["Cohort of 4,512 elderly patients.", "Follow-up lasted a median of 5 years."]),
    )

    # Reviewer (agent) cannot edit schema
    with pytest.raises(PermissionDeniedError):
        service.apply_extraction_templates(review_id, agent.id, templates=["newcastle_ottawa"])
    with pytest.raises(ValidationError):
        service.apply_extraction_templates(review_id, owner.id, templates=["unknown_tpl"])

    schema = service.apply_extraction_templates(
        review_id, owner.id, templates=[ExtractionTemplateId.SLR_MATRIX, ExtractionTemplateId.NEWCASTLE_OTTAWA]
    )
    assert schema.max_quality_score == 9.0  # NOS max 9 stars
    schema2 = service.apply_extraction_templates(review_id, owner.id, templates=["kitchenham_qa"], append_to_existing=True)
    assert schema2.version == 2 and schema2.max_quality_score == 17.0  # 9 NOS + 8 Kitchenham

    service.apply_extraction_templates(review_id, owner.id, templates=["slr_matrix", "newcastle_ottawa"])

    # Invalid select option rejected
    with pytest.raises(ValidationError):
        service.submit_extraction(review_id, owner.id, article_id=aid, values={"nos_c1_comparability": "5 stars"})

    nos_full = {
        "nos_s1_representativeness": "1 star", "nos_s2_non_exposed": "1 star",
        "nos_s3_exposure": "1 star", "nos_s4_baseline_outcome": "1 star",
        "nos_c1_comparability": "2 stars", "nos_o1_assessment": "1 star",
        "nos_o2_followup_length": "1 star", "nos_o3_followup_adequacy": "1 star",
    }
    owner_ext = service.submit_extraction(
        review_id, owner.id, article_id=aid,
        values={
            "population_dataset": {"value": "4,512 elderly patients", "evidence_quote": "Cohort of 4,512 elderly patients"},
            **nos_full,
        },
    )
    assert owner_ext.quality_total_score == 9.0
    assert owner_ext.values["population_dataset"].evidence_page == 1

    agent_ext = service.submit_extraction(
        review_id, agent.id, article_id=aid,
        values={
            "population_dataset": {"value": "4512 older adults", "evidence_quote": "median of 5 years"},
            **{**nos_full, "nos_c1_comparability": "1 star", "nos_o3_followup_adequacy": "0 stars"},
        },
    )
    assert agent_ext.quality_total_score == 7.0
    assert agent_ext.values["population_dataset"].evidence_page == 2

    # Blind ON: agent sees only own extraction; no consensus allowed
    view = service.get_article_extractions(review_id, agent.id, article_id=aid)
    assert view.blind_mode and view.peer_extractions == [] and view.consensus_extraction is None
    assert view.my_extraction is not None and view.my_extraction.user_id == agent.id
    with pytest.raises(PermissionDeniedError):
        service.save_consensus_extraction(review_id, owner.id, article_id=aid, values=nos_full)
    with pytest.raises(PermissionDeniedError):
        service.export_extraction_matrix(review_id, owner.id, consensus_only=True)

    blind_csv = service.export_extraction_matrix(review_id, agent.id, export_format="csv")
    blind_rows = list(csv.DictReader(io.StringIO(blind_csv)))
    assert len(blind_rows) == 1 and blind_rows[0]["extractor"] == agent.username

    # Blind OFF: peers visible, owner consolidates consensus
    service.set_blind_mode(review_id, owner.id, False)
    view_open = service.get_article_extractions(review_id, owner.id, article_id=aid)
    assert len(view_open.peer_extractions) == 1
    cons = service.save_consensus_extraction(
        review_id, owner.id, article_id=aid,
        values={"population_dataset": {"value": "4,512 elderly patients", "evidence_page": 1}, **nos_full},
    )
    assert cons.is_consensus and cons.quality_total_score == 9.0
    # Upsert keeps a single consensus row
    service.save_consensus_extraction(review_id, owner.id, article_id=aid, values=nos_full)
    assert service.get_article_extractions(review_id, owner.id, article_id=aid).consensus_extraction is not None

    all_csv = list(csv.DictReader(io.StringIO(service.export_extraction_matrix(review_id, owner.id))))
    assert len(all_csv) == 3
    cons_json = json.loads(service.export_extraction_matrix(review_id, owner.id, export_format="json", consensus_only=True))
    assert len(cons_json) == 1 and cons_json[0]["is_consensus"] is True
    assert cons_json[0]["max_quality_score"] == 9.0
