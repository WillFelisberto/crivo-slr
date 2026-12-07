"""Tests for Subtask 22 (Issue #24): Advanced PDFs (PDF-as-reference, Multi-attachments, OCR, Hardened Limits, Auto-match & REST/MCP Parity)."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

from fastapi.testclient import TestClient
from fastmcp import Client
import httpx
import pymupdf as fitz
import pytest

from crivo.api import create_app
from crivo.auth import AuthService, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.mcp_server import create_mcp_server
from crivo.models import (
    ArticleInput,
    AttachmentType,
    DecisionValue,
    PdfPageText,
    PdfPipelineStatus,
    PdfSource,
    ReviewCreateRequest,
    ScreeningStage,
)
from crivo.pdf_manager import extract_pdf_document
from crivo.service import CrivoService


def make_pdf(pages: list[str], title: str = "") -> bytes:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_textbox(fitz.Rect(50, 50, 550, 800), text, fontsize=10)
    if title:
        doc.set_metadata({"title": title})
    data = doc.tobytes()
    doc.close()
    return data


def make_scanned_pdf(page_count: int = 2) -> bytes:
    """Create a real valid PDF containing vector/raster content with zero extractable text."""
    doc = fitz.open()
    for _ in range(page_count):
        page = doc.new_page()
        # Draw a solid rectangle (simulating scanned raster content with no text layer)
        page.draw_rect(fitz.Rect(40, 40, 200, 200), color=(0, 0, 0), fill=(0.9, 0.9, 0.9))
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def env(tmp_path: Path) -> tuple[CrivoSettings, Database, AuthService, CrivoService]:
    settings = CrivoSettings.from_env(
        data_dir=tmp_path / "crivo_s22",
        pdf_max_file_bytes=512 * 1024,
        pdf_max_pages=10,
    )
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    auth.bootstrap_defaults()
    service = CrivoService(db, settings, auth)
    return settings, db, auth, service


def _create_review(service: CrivoService, owner_id: str, title: str = "Subtask 22 PDF Review") -> str:
    rev = service.create_review(owner_id, ReviewCreateRequest(title=title))
    return rev.id


def _seed_articles(service: CrivoService, owner_id: str, review_id: str, items: list[ArticleInput]) -> dict[str, str]:
    res = service.import_articles_direct(
        review_id,
        owner_id,
        articles=items,
        source_name="Seed",
        run_dedup=False,
    )
    assert res.imported_count == len(items)
    rows = service.query_workbench_articles(review_id, owner_id)
    return {r.article.title: r.article.id for r in rows}


def test_pdf_as_reference_unique_doi_requires_confirmation_and_imports(
    env: tuple[CrivoSettings, Database, AuthService, CrivoService],
) -> None:
    _, db, auth, service = env
    owner = auth.get_local_owner()
    review_id = _create_review(service, owner.id)

    pdf_bytes = make_pdf(
        [
            "Clinical Efficacy Study\nDOI: 10.1234/crivo.2026.001\nAbstract: Evaluation of SLR automation."
        ],
        title="Raw Internal Title",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if "api.crossref.org/works/10.1234/crivo.2026.001" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "message": {
                        "DOI": "10.1234/crivo.2026.001",
                        "title": ["Clinical Efficacy of Systematic Review Automation"],
                        "author": [{"family": "Silva", "given": "Ana"}],
                        "published-print": {"date-parts": [[2025, 3]]},
                        "container-title": ["Journal of Evidence Synthesis"],
                        "abstract": "<jats:p>Randomized validation across 10 reviews.</jats:p>",
                    }
                },
            )
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        suggestion = service.inspect_pdf_as_reference(
            review_id,
            owner.id,
            filename="study_001.pdf",
            pdf_bytes=pdf_bytes,
            http_client=client,
        )

    assert suggestion.status == "ready_for_confirmation"
    assert suggestion.requires_confirmation is True
    assert suggestion.detected_doi == "10.1234/crivo.2026.001"
    assert suggestion.metadata_source == "crossref"
    assert suggestion.suggested_article.title == "Clinical Efficacy of Systematic Review Automation"
    assert suggestion.suggested_article.authors == ["Silva, Ana"]
    assert suggestion.suggested_article.year == 2025

    # CRITICAL: Nothing is inserted into `articles` before explicit confirmation
    assert service.query_workbench_articles(review_id, owner.id) == []

    # Reject explicit confirm=False
    with pytest.raises(ValidationError):
        service.confirm_pdf_as_reference(
            review_id,
            owner.id,
            staging_id=suggestion.staging_id,
            article=suggestion.suggested_article,
            confirm=False,
        )

    # Now confirm=True inserts article, primary attachment, and audit events
    imported = service.confirm_pdf_as_reference(
        review_id,
        owner.id,
        staging_id=suggestion.staging_id,
        article=suggestion.suggested_article,
        confirm=True,
        attachment_type=AttachmentType.PUBLISHED,
    )
    assert imported.article.doi == "10.1234/crivo.2026.001"
    assert imported.article.pdf_status.value == "uploaded"
    assert imported.attachment.sha256 == hashlib.sha256(pdf_bytes).hexdigest()
    assert imported.attachment.source == PdfSource.PDF_IMPORT
    assert imported.attachment.is_primary is True

    audits = db.list_audit_logs(review_id=review_id, limit=20)
    actions = {a.action for a in audits}
    assert "pdf.reference_imported" in actions
    assert "pdf.attachment_added" in actions


def test_pdf_as_reference_missing_and_ambiguous_doi_never_auto_inserts(
    env: tuple[CrivoSettings, Database, AuthService, CrivoService],
) -> None:
    _, _, auth, service = env
    owner = auth.get_local_owner()
    review_id = _create_review(service, owner.id)

    no_doi_pdf = make_pdf(["Exploratory qualitative synthesis without identifier.\nAbstract: Focus groups."])
    ambig_pdf = make_pdf(
        [
            "Commentary on 10.1000/alpha.2024 and also 10.1000/beta.2024.\nSee both studies."
        ]
    )

    sug_missing = service.inspect_pdf_as_reference(
        review_id, owner.id, filename="no_doi.pdf", pdf_bytes=no_doi_pdf
    )
    assert sug_missing.status == "missing_doi"
    assert sug_missing.requires_confirmation is True
    assert sug_missing.detected_doi is None

    sug_ambig = service.inspect_pdf_as_reference(
        review_id, owner.id, filename="two_dois.pdf", pdf_bytes=ambig_pdf
    )
    assert sug_ambig.status == "ambiguous_doi"
    assert sug_ambig.requires_confirmation is True
    assert len(sug_ambig.candidate_dois) == 2

    # Neither missing DOI nor ambiguous DOI auto-creates any article in the review
    assert service.query_workbench_articles(review_id, owner.id) == []


def test_pdf_validation_malformed_oversized_and_too_many_pages(
    env: tuple[CrivoSettings, Database, AuthService, CrivoService],
) -> None:
    settings, _, auth, service = env
    owner = auth.get_local_owner()
    review_id = _create_review(service, owner.id)
    arts = _seed_articles(
        service,
        owner.id,
        review_id,
        [ArticleInput(title="Target Security Article", year=2025)],
    )
    aid = arts["Target Security Article"]

    # 1. Invalid header / corrupt file
    with pytest.raises(ValidationError):
        service.add_article_attachment(
            review_id,
            owner.id,
            article_id=aid,
            filename="fake.pdf",
            pdf_bytes=b"not-a-pdf-at-all",
        )

    # 2. Corrupt %PDF- payload
    with pytest.raises(ValidationError):
        service.add_article_attachment(
            review_id,
            owner.id,
            article_id=aid,
            filename="corrupt.pdf",
            pdf_bytes=b"%PDF-1.7\n%%broken-body-bytes",
        )

    # 3. Oversized payload (> settings.pdf_max_file_bytes = 512 KiB in fixture)
    oversized = b"%PDF-1.7\n" + (b"0" * (settings.pdf_max_file_bytes + 64))
    with pytest.raises(ValidationError, match="maximum allowed size"):
        service.add_article_attachment(
            review_id,
            owner.id,
            article_id=aid,
            filename="huge.pdf",
            pdf_bytes=oversized,
        )

    # 4. Too many pages (> settings.pdf_max_pages = 10 in fixture)
    too_many_pages_pdf = make_pdf([f"Page {i}" for i in range(1, 13)])
    with pytest.raises(ValidationError, match="maximum allowed page count"):
        extract_pdf_document(too_many_pages_pdf, settings=settings)


def test_bulk_auto_match_divergent_doi_guard_and_preview_confirm(
    env: tuple[CrivoSettings, Database, AuthService, CrivoService],
) -> None:
    _, _, auth, service = env
    owner = auth.get_local_owner()
    review_id = _create_review(service, owner.id)

    arts = _seed_articles(
        service,
        owner.id,
        review_id,
        [
            ArticleInput(
                title="Transformer Models for Clinical Entity Extraction",
                doi="10.5555/clinical.correct",
                year=2024,
            ),
            ArticleInput(
                title="Deep Reinforcement Learning for Supply Chain Control",
                doi="10.5555/supply.002",
                year=2023,
            ),
            ArticleInput(
                title="Federated Evaluation of Diagnostic Imaging Systems Alpha",
                year=2025,
            ),
            ArticleInput(
                title="Federated Evaluation of Diagnostic Imaging Systems Beta",
                year=2024,
            ),
        ],
    )

    # File 1: Exact identical title as Article 1, BUT explicit divergent DOI -> MUST NOT auto-match!
    divergent_pdf = make_pdf(
        ["Transformer Models for Clinical Entity Extraction\nDOI: 10.5555/different.wrong.999"]
    )
    # File 2: Exact DOI match to Article 2
    exact_pdf = make_pdf(["Some generic filename\nDOI: 10.5555/supply.002\nBody text."])
    # File 3: Ambiguous close-tie title between Article 3 and 4 (no DOI)
    ambig_pdf = make_pdf(["Federated Evaluation of Diagnostic Imaging Systems"])
    # File 4: Corrupt file
    corrupt_pdf = b"invalid-binary"

    preview = service.preview_bulk_pdf_matches(
        review_id,
        owner.id,
        files=[
            ("similar_title_wrong_doi.pdf", divergent_pdf),
            ("random.pdf", exact_pdf),
            ("fed.pdf", ambig_pdf),
            ("broken.pdf", corrupt_pdf),
        ],
    )
    assert preview.total_files == 4
    by_name = {i.filename: i for i in preview.items}
    assert by_name["similar_title_wrong_doi.pdf"].match_status == "unmatched"
    assert "divergent DOI" in by_name["similar_title_wrong_doi.pdf"].reason
    assert by_name["random.pdf"].match_status == "matched"
    assert by_name["random.pdf"].suggested_article_id == arts["Deep Reinforcement Learning for Supply Chain Control"]
    assert by_name["fed.pdf"].match_status == "ambiguous"
    assert len(by_name["fed.pdf"].candidates) >= 2
    assert by_name["broken.pdf"].match_status == "failed"
    assert by_name["broken.pdf"].pipeline_status == PdfPipelineStatus.FAILED

    # Confirm manual assignment for random.pdf (exact) + fed.pdf (manually resolved to Article 3)
    attached = service.confirm_bulk_pdf_matches(
        review_id,
        owner.id,
        assignments=[
            {
                "staging_id": by_name["random.pdf"].staging_id,
                "article_id": arts["Deep Reinforcement Learning for Supply Chain Control"],
                "attachment_type": "published",
                "is_primary": True,
            },
            {
                "staging_id": by_name["fed.pdf"].staging_id,
                "article_id": arts["Federated Evaluation of Diagnostic Imaging Systems Alpha"],
                "attachment_type": "preprint",
                "is_primary": True,
            },
        ],
    )
    assert len(attached) == 2

    # Also verify legacy bulk_upload_pdfs never matches divergent DOI
    direct = service.bulk_upload_pdfs(
        review_id,
        owner.id,
        files=[("similar_title_wrong_doi.pdf", divergent_pdf)],
    )
    assert direct.matched_count == 0
    assert len(direct.unmatched) == 1


def test_multiple_attachments_versioning_replace_and_remove_preserve_decisions_and_extractions(
    env: tuple[CrivoSettings, Database, AuthService, CrivoService],
) -> None:
    _, db, auth, service = env
    owner = auth.get_local_owner()
    review_id = _create_review(service, owner.id)
    arts = _seed_articles(
        service,
        owner.id,
        review_id,
        [ArticleInput(title="Multi-Attachment Clinical Trial", doi="10.9000/multi.1")],
    )
    aid = arts["Multi-Attachment Clinical Trial"]

    # Record a screening decision AND an extraction BEFORE attachment mutations
    service.submit_screening_decisions(
        review_id,
        owner.id,
        stage=ScreeningStage.TIAB,
        decisions=[
            {
                "article_id": aid,
                "decision": DecisionValue.INCLUDE,
                "notes": "Keep this important decision",
                "labels": ["rct"],
            }
        ],
    )
    service.save_extraction_schema(
        review_id,
        owner.id,
        fields=[{"id": "sample_size", "label": "Sample Size", "field_type": "number"}],
    )
    service.submit_extraction(
        review_id,
        owner.id,
        article_id=aid,
        values={"sample_size": {"value": 120, "evidence_quote": "120 patients enrolled", "evidence_page": 1}},
    )

    pub_bytes = make_pdf(["Published journal version main text."])
    preprint_bytes = make_pdf(["Preprint early manuscript version text."])
    supp_bytes = make_pdf(["Online supplementary appendix tables."])

    att_pub = service.add_article_attachment(
        review_id, owner.id, article_id=aid, filename="published_v1.pdf", pdf_bytes=pub_bytes, attachment_type=AttachmentType.PUBLISHED
    )
    att_pre = service.add_article_attachment(
        review_id, owner.id, article_id=aid, filename="preprint.pdf", pdf_bytes=preprint_bytes, attachment_type=AttachmentType.PREPRINT
    )
    att_sup = service.add_article_attachment(
        review_id, owner.id, article_id=aid, filename="supplement.pdf", pdf_bytes=supp_bytes, attachment_type=AttachmentType.SUPPLEMENT
    )

    active = service.list_article_attachments(review_id, owner.id, aid)
    assert len(active) == 3
    assert att_pub.is_primary is True
    assert att_pre.is_primary is False

    # Switch primary to preprint and verify fulltext switches cleanly
    promoted = service.set_primary_attachment(review_id, owner.id, article_id=aid, attachment_id=att_pre.id)
    assert promoted.is_primary is True
    ft = service.get_article_fulltext(aid, owner.id)
    assert "Preprint early manuscript" in ft.pages[0].text
    assert ft.attachment_id == att_pre.id

    # Replace published v1 with published v2
    pub_v2_bytes = make_pdf(["Published journal version CORRECTED v2 text."])
    att_pub_v2 = service.replace_article_attachment(
        review_id, owner.id, article_id=aid, attachment_id=att_pub.id, filename="published_v2.pdf", pdf_bytes=pub_v2_bytes
    )
    assert att_pub_v2.version == 2
    assert att_pub_v2.sha256 == hashlib.sha256(pub_v2_bytes).hexdigest()

    history_all = service.list_article_attachments(review_id, owner.id, aid, include_inactive=True)
    by_id = {a.id: a for a in history_all}
    assert by_id[att_pub.id].status == "replaced"
    assert by_id[att_pub.id].replaced_by_id == att_pub_v2.id

    # Remove all active attachments one by one and confirm decisions + extractions are preserved!
    for rem_id in (att_pre.id, att_sup.id, att_pub_v2.id):
        service.remove_article_attachment(
            review_id, owner.id, article_id=aid, attachment_id=rem_id, reason="Cleanup test"
        )

    assert service.list_article_attachments(review_id, owner.id, aid) == []
    view = service.query_workbench_articles(review_id, owner.id)[0]
    assert view.my_tiab_decision is not None
    assert view.my_tiab_decision.decision == DecisionValue.INCLUDE
    assert view.my_tiab_decision.notes == "Keep this important decision"
    assert view.article.pdf_status.value == "none"

    ext_view = service.get_article_extractions(review_id, owner.id, article_id=aid)
    assert ext_view.my_extraction is not None
    assert ext_view.my_extraction.values["sample_size"].value == 120

    audits = db.list_audit_logs(review_id=review_id, limit=50)
    audit_actions = [a.action for a in audits]
    assert "pdf.attachment_added" in audit_actions
    assert "pdf.primary_changed" in audit_actions
    assert "pdf.attachment_replaced" in audit_actions
    assert "pdf.attachment_removed" in audit_actions


def test_scanned_pdf_ocr_success_and_failure_preserve_original_pdf_and_hash(
    env: tuple[CrivoSettings, Database, AuthService, CrivoService],
) -> None:
    _, db, auth, service = env
    owner = auth.get_local_owner()
    review_id = _create_review(service, owner.id)
    arts = _seed_articles(
        service,
        owner.id,
        review_id,
        [ArticleInput(title="Legacy Scanned Manuscript", year=1998)],
    )
    aid = arts["Legacy Scanned Manuscript"]

    scanned_bytes = make_scanned_pdf(page_count=2)
    expected_sha = hashlib.sha256(scanned_bytes).hexdigest()

    att = service.add_article_attachment(
        review_id,
        owner.id,
        article_id=aid,
        filename="scanned_1998.pdf",
        pdf_bytes=scanned_bytes,
        attachment_type=AttachmentType.PUBLISHED,
    )
    assert att.pipeline_status == PdfPipelineStatus.OCR_PENDING
    assert att.sha256 == expected_sha
    assert att.ocr_applied is False

    # 1. Failing OCR must NOT alter original PDF bytes, hash, or prevent reading/downloading original PDF
    def failing_ocr(_bytes: bytes, _pages: int) -> list[PdfPageText]:
        raise RuntimeError("Simulated Tesseract crash")

    fail_res = service.run_ocr_on_attachment(
        review_id,
        owner.id,
        article_id=aid,
        attachment_id=att.id,
        ocr_fn=failing_ocr,
        provider_name="mock_tesseract",
    )
    assert fail_res.success is False
    assert fail_res.sha256_preserved is True
    assert fail_res.original_readable is True
    assert "Simulated Tesseract crash" in fail_res.attachment.ocr_error

    pdf_path, _, _, pcount = service.get_article_pdf_file(aid, owner.id, attachment_id=att.id)
    assert pcount == 2
    assert hashlib.sha256(pdf_path.read_bytes()).hexdigest() == expected_sha

    # 2. Successful OCR stores derived text with provenance (`text_source='ocr'`), preserving native & hash
    def success_ocr(_bytes: bytes, page_count: int) -> list[PdfPageText]:
        assert page_count == 2
        return [
            PdfPageText(page=1, text="Digitized Page 1: Cohort of 85 participants."),
            PdfPageText(page=2, text="Digitized Page 2: Significant effect p < 0.01."),
        ]

    ok_res = service.run_ocr_on_attachment(
        review_id,
        owner.id,
        article_id=aid,
        attachment_id=att.id,
        ocr_fn=success_ocr,
        provider_name="mock_tesseract",
    )
    assert ok_res.success is True
    assert ok_res.sha256_preserved is True
    assert ok_res.attachment.pipeline_status == PdfPipelineStatus.READY
    assert ok_res.attachment.ocr_applied is True
    assert ok_res.attachment.ocr_provider == "mock_tesseract"
    assert hashlib.sha256(pdf_path.read_bytes()).hexdigest() == expected_sha

    # Reading fulltext with prefer_ocr=True vs prefer_ocr=False distinguishes derived OCR from native text
    ft_ocr = service.get_article_fulltext(aid, owner.id, prefer_ocr=True)
    assert ft_ocr.text_source == "ocr"
    assert ft_ocr.ocr_applied is True
    assert "Cohort of 85 participants" in ft_ocr.pages[0].text

    ft_native = service.get_article_fulltext(aid, owner.id, prefer_ocr=False)
    assert ft_native.text_source == "empty"

    # Click-to-Evidence finds quotes from derived OCR layer
    loc = service.locate_evidence_quote(aid, owner.id, quote="Significant effect p < 0.01")
    assert loc.found is True and loc.page == 2


async def test_subtask22_rest_and_mcp_parity(
    env: tuple[CrivoSettings, Database, AuthService, CrivoService],
) -> None:
    settings, _, auth, service = env
    owner = auth.get_local_owner()
    review_id = _create_review(service, owner.id)
    app = create_app(settings=settings)
    client = TestClient(app)

    login_res = client.post(
        "/api/auth/login",
        json={"identifier": settings.owner_username, "password": settings.owner_password},
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

    # REST: inspect-reference -> confirm-reference
    pdf_a = make_pdf(["Rest Paper A\nAbstract: Testing REST multi-attachment workflow."])
    inspect_resp = client.post(
        f"/api/reviews/{review_id}/pdfs/inspect-reference",
        headers=headers,
        files={"file": ("rest_a.pdf", pdf_a, "application/pdf")},
    )
    assert inspect_resp.status_code == 200
    sug = inspect_resp.json()
    assert sug["status"] == "missing_doi"

    confirm_resp = client.post(
        f"/api/reviews/{review_id}/pdfs/confirm-reference",
        headers=headers,
        json={
            "staging_id": sug["staging_id"],
            "confirm": True,
            "article": sug["suggested_article"],
            "attachment_type": "published",
        },
    )
    assert confirm_resp.status_code == 200
    article_id = confirm_resp.json()["article"]["id"]

    # REST: add supplement attachment & list
    supp_pdf = make_pdf(["Supplementary appendix file via REST."])
    add_att_resp = client.post(
        f"/api/reviews/{review_id}/articles/{article_id}/attachments",
        headers=headers,
        files={"file": ("appendix.pdf", supp_pdf, "application/pdf")},
        data={"attachment_type": "supplement", "is_primary": "false"},
    )
    assert add_att_resp.status_code == 200
    supp_id = add_att_resp.json()["id"]

    list_resp = client.get(
        f"/api/reviews/{review_id}/articles/{article_id}/attachments",
        headers=headers,
    )
    assert list_resp.status_code == 200 and len(list_resp.json()) == 2

    # REST: set primary -> fulltext reflects supplement -> remove
    prim_resp = client.patch(
        f"/api/reviews/{review_id}/articles/{article_id}/attachments/{supp_id}/primary",
        headers=headers,
    )
    assert prim_resp.status_code == 200 and prim_resp.json()["is_primary"] is True

    ft_resp = client.get(f"/api/articles/{article_id}/fulltext", headers=headers)
    assert ft_resp.status_code == 200 and "Supplementary appendix" in ft_resp.json()["pages"][0]["text"]

    # MCP parity check via registered app_* tools
    mcp = create_mcp_server(settings=settings)
    async with Client(mcp) as mcp_client:
        b64_corr = base64.b64encode(make_pdf(["Author correction notice via MCP."])).decode("ascii")
        added_res = await mcp_client.call_tool(
            "app_add_attachment_base64",
            {
                "review_id": review_id,
                "article_id": article_id,
                "filename": "correction.pdf",
                "content_base64": b64_corr,
                "attachment_type": "correction",
                "is_primary": False,
            },
        )
        assert added_res.data["attachment_type"] == "correction"

        listed_res = await mcp_client.call_tool(
            "app_list_article_attachments",
            {"review_id": review_id, "article_id": article_id},
        )
        assert len(listed_res.data) == 3

        removed_res = await mcp_client.call_tool(
            "app_remove_article_attachment",
            {
                "review_id": review_id,
                "article_id": article_id,
                "attachment_id": supp_id,
                "reason": "MCP cleanup",
            },
        )
        assert removed_res.data["status"] == "removed"
