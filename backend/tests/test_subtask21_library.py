"""Subtask 21 (Issue #23): Personal My Library (isolation, SHA-256 dedup, quotas, multi-review attach, REST/MCP)."""

from __future__ import annotations

import base64
from pathlib import Path

from fastapi.testclient import TestClient
from fastmcp import Client
import pymupdf as fitz
import pytest

from crivo.api import create_app
from crivo.auth import AuthService, ConflictError, NotFoundError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.mcp_server import create_mcp_server
from crivo.models import (
    LibraryItemCreateRequest,
    ReviewCreateRequest,
    ReviewRole,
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


def _setup_env(
    tmp_path: Path,
    *,
    max_file_bytes: int | None = None,
    user_quota_bytes: int | None = None,
    dedup_by_hash: bool | None = None,
) -> tuple[CrivoSettings, Database, AuthService, CrivoService, str, str]:
    settings = CrivoSettings.from_env(
        data_dir=tmp_path / "st21",
        library_max_file_bytes=max_file_bytes,
        library_user_quota_bytes=user_quota_bytes,
        library_dedup_by_hash=dedup_by_hash,
    )
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    owner, _ = auth.bootstrap_defaults()
    user_b = auth.register_user(
        UserRegisterRequest(
            username="researcher_b",
            email="resb@lab.org",
            display_name="Researcher B",
            password="StrongPassword!2026",
        )
    )
    service = CrivoService(db, settings, auth)
    return settings, db, auth, service, owner.id, user_b.id


def test_user_isolation_and_hash_deduplication_per_user(tmp_path: Path) -> None:
    """User B cannot see, download, rename, attach, or delete User A's files; hash dedup is per-user."""
    settings, _, _, service, user_a_id, user_b_id = _setup_env(tmp_path)
    pdf_bytes = _make_pdf("Private study full text\nDOI: 10.1000/lib.1")

    # User A uploads PDF
    up_a1 = service.upload_library_file(user_a_id, filename="study1.pdf", pdf_bytes=pdf_bytes)
    assert up_a1.deduplicated is False
    assert up_a1.file.detected_doi == "10.1000/lib.1"
    assert up_a1.file.page_count == 1
    assert up_a1.quota.used_bytes == len(pdf_bytes)

    # Re-upload by User A deduplicates without increasing quota or duplicating disk bytes
    up_a2 = service.upload_library_file(user_a_id, filename="copy_study1.pdf", pdf_bytes=pdf_bytes)
    assert up_a2.deduplicated is True
    assert up_a2.file.id == up_a1.file.id
    assert up_a2.quota.file_count == 1
    assert up_a2.quota.used_bytes == len(pdf_bytes)

    # User B uploads identical PDF -> gets own isolated record (deduplicated == False; zero cross-user leakage!)
    up_b = service.upload_library_file(user_b_id, filename="study1.pdf", pdf_bytes=pdf_bytes)
    assert up_b.deduplicated is False
    assert up_b.file.id != up_a1.file.id
    assert (settings.library_dir / user_a_id / f"{up_a1.file.sha256}.pdf").exists()
    assert (settings.library_dir / user_b_id / f"{up_b.file.sha256}.pdf").exists()

    # User B cannot read, rename, download, or delete User A's file
    assert [f.id for f in service.list_library_files(user_b_id)] == [up_b.file.id]
    with pytest.raises(NotFoundError):
        service.get_library_file(user_b_id, up_a1.file.id)
    with pytest.raises(NotFoundError):
        service.get_library_file_path(user_b_id, up_a1.file.id)
    with pytest.raises(NotFoundError):
        service.rename_library_file(user_b_id, up_a1.file.id, "Hijacked")
    with pytest.raises(NotFoundError):
        service.delete_library_file(user_b_id, up_a1.file.id, force=True)

    # User A rename succeeds
    renamed = service.rename_library_file(user_a_id, up_a1.file.id, "Canonical Screening Study (2025)")
    assert renamed.display_name == "Canonical Screening Study (2025)"


def test_attach_reuse_across_reviews_detach_and_force_delete(tmp_path: Path) -> None:
    """One library PDF can be attached to 2 reviews with zero disk byte duplication; detach preserves library."""
    settings, db, _, service, owner_id, _ = _setup_env(tmp_path)
    pdf_bytes = _make_pdf("Multi-review shared paper content")
    up = service.upload_library_file(owner_id, filename="shared_paper.pdf", pdf_bytes=pdf_bytes)
    file_id = up.file.id

    r1 = service.create_review(owner_id, ReviewCreateRequest(title="Review One", blind_mode=False))
    r2 = service.create_review(owner_id, ReviewCreateRequest(title="Review Two", blind_mode=False))
    service.import_articles_direct(r1.id, owner_id, source_name="Scopus", run_dedup=False, articles=[{"title": "Study R1"}])
    service.import_articles_direct(r2.id, owner_id, source_name="PubMed", run_dedup=False, articles=[{"title": "Study R2"}])
    a1_id = service.query_workbench_articles(r1.id, owner_id, WorkbenchFilterParams())[0].article.id
    a2_id = service.query_workbench_articles(r2.id, owner_id, WorkbenchFilterParams())[0].article.id

    # Attach to both reviews
    service.attach_library_file_to_article(owner_id, file_id=file_id, review_id=r1.id, article_id=a1_id)
    service.attach_library_file_to_article(owner_id, file_id=file_id, review_id=r2.id, article_id=a2_id)

    # Zero duplicate bytes written under data/pdfs/<review_id>
    assert list((settings.pdfs_dir).rglob("*.pdf")) == []
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT file_path, library_file_id FROM article_pdfs WHERE article_id IN (?, ?)",
            (a1_id, a2_id),
        ).fetchall()
        assert len(rows) == 2
        assert {r["library_file_id"] for r in rows} == {file_id}
        assert len({r["file_path"] for r in rows}) == 1  # single physical file!

    rec = service.get_library_file(owner_id, file_id)
    assert len(rec.links) == 2
    assert {lk.review_id for lk in rec.links} == {r1.id, r2.id}

    # Detach from Review 1 -> Review 2 & My Library file + physical bytes stay intact
    det = service.detach_article_pdf(r1.id, owner_id, a1_id)
    assert det["detached"] is True
    assert det["preserved_in_library"] is True
    assert service.get_article_screening_view(a1_id, owner_id).article.pdf_status == "none"
    assert service.get_article_screening_view(a2_id, owner_id).article.pdf_status == "uploaded"

    # Deleting library file without force fails with ConflictError when still linked to R2
    preview = service.preview_library_file_deletion(owner_id, file_id)
    assert preview.affected_links_count == 1
    assert preview.affected_links[0].review_id == r2.id
    with pytest.raises(ConflictError):
        service.delete_library_file(owner_id, file_id, force=False)

    # Force delete cleans up link, resets R2 article pdf_status to none, and removes physical blob
    lib_path, _ = service.get_library_file_path(owner_id, file_id)
    del_res = service.delete_library_file(owner_id, file_id, force=True)
    assert del_res["deleted"] is True
    assert del_res["detached_articles_count"] == 1
    assert not lib_path.exists()
    assert service.get_article_screening_view(a2_id, owner_id).article.pdf_status == "none"


def test_validation_invalid_signature_size_and_quota_enforcement(tmp_path: Path) -> None:
    """Reject non-PDF signatures, oversized files, and quota bypass via repeated copies."""
    sample_pdf = _make_pdf("Quota boundary test document")
    pdf_len = len(sample_pdf)

    # Quota allows 1 copy cleanly, rejects 2nd copy even via allow_duplicate=True
    _, _, _, service, owner_id, _ = _setup_env(
        tmp_path,
        max_file_bytes=pdf_len + 500,
        user_quota_bytes=int(pdf_len * 1.5),
    )

    with pytest.raises(ValidationError):
        service.upload_library_file(owner_id, filename="fake.pdf", pdf_bytes=b"Not actually a PDF")

    oversized = sample_pdf + b" " * 1000
    with pytest.raises(ValidationError):
        service.upload_library_file(owner_id, filename="too_big.pdf", pdf_bytes=oversized)

    ok = service.upload_library_file(owner_id, filename="valid.pdf", pdf_bytes=sample_pdf)
    assert ok.file.size_bytes == pdf_len

    # Repeating with allow_duplicate=True still counts against quota -> rejected!
    with pytest.raises(ValidationError):
        service.upload_library_file(
            owner_id,
            filename="valid_copy.pdf",
            pdf_bytes=sample_pdf,
            allow_duplicate=True,
        )


def test_bulk_attach_library_files_and_personal_items(tmp_path: Path) -> None:
    """Bulk attach matches library PDFs to review articles by DOI/title without byte duplication."""
    _, _, _, service, owner_id, _ = _setup_env(tmp_path)
    p1 = service.upload_library_file(
        owner_id,
        filename="p1.pdf",
        pdf_bytes=_make_pdf("Body text mentioning DOI: 10.1000/bulk.1"),
    )
    service.upload_library_file(
        owner_id,
        filename="unmatched_random.pdf",
        pdf_bytes=_make_pdf("Completely unrelated paper"),
    )

    rev = service.create_review(owner_id, ReviewCreateRequest(title="Bulk Lib SLR", blind_mode=False))
    service.import_articles_direct(
        rev.id,
        owner_id,
        source_name="PubMed",
        run_dedup=False,
        articles=[
            {"title": "Matched Paper One", "doi": "10.1000/bulk.1"},
            {"title": "Another Paper", "doi": "10.1000/bulk.2"},
        ],
    )
    report = service.bulk_attach_library_files_to_review(rev.id, owner_id)
    assert report.total_files_checked == 2
    assert report.matched_count == 1
    assert report.unmatched_count == 1
    assert report.matched[0].file_id == p1.file.id
    assert report.matched[0].match_method == "exact_doi"

    # Personal bibliographic items CRUD scoped to owner
    item = service.create_library_item(
        owner_id,
        LibraryItemCreateRequest(
            title="My Personal Seed Reference",
            authors=["Felisberto, W."],
            year=2025,
            doi="10.1000/seed.1",
            library_file_id=p1.file.id,
        ),
    )
    assert item.library_file_id == p1.file.id
    assert len(service.list_library_items(owner_id)) == 1
    assert service.delete_library_item(owner_id, item.id)["deleted"] is True
    assert service.list_library_items(owner_id) == []


async def test_rest_and_mcp_library_endpoints_and_private_download(tmp_path: Path) -> None:
    """REST (private download + auth guards) and MCP App tools expose full My Library parity."""
    settings = CrivoSettings.from_env(data_dir=tmp_path / "rest_mcp_lib")
    app = create_app(settings=settings)
    client = TestClient(app)

    # Register Alice & Bob
    reg_a = client.post(
        "/api/auth/register",
        json={
            "username": "alice_lib",
            "email": "alicelib@lab.org",
            "display_name": "Alice Lib",
            "password": "StrongPassword!2026",
        },
    )
    headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}
    reg_b = client.post(
        "/api/auth/register",
        json={
            "username": "bob_lib",
            "email": "boblib@lab.org",
            "display_name": "Bob Lib",
            "password": "StrongPassword!2026",
        },
    )
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    # Unauthenticated library access rejected
    assert client.get("/api/library/files").status_code == 401

    pdf_bytes = _make_pdf("REST library paper content DOI: 10.1000/restlib.1")
    up_res = client.post(
        "/api/library/files/upload",
        headers=headers_a,
        files={"file": ("restlib.pdf", pdf_bytes, "application/pdf")},
        data={"display_name": "REST Lib Paper"},
    )
    assert up_res.status_code == 201
    fid = up_res.json()["file"]["id"]

    # Private download requires Alice's auth and sets no-store cache headers
    assert client.get(f"/api/library/files/{fid}/download").status_code == 401
    assert client.get(f"/api/library/files/{fid}/download", headers=headers_b).status_code == 404
    dl = client.get(f"/api/library/files/{fid}/download", headers=headers_a)
    assert dl.status_code == 200
    assert dl.content == pdf_bytes
    assert "no-store" in dl.headers.get("cache-control", "")

    # Attach via REST to Alice's review
    rev = client.post("/api/reviews", headers=headers_a, json={"title": "REST Lib Review"}).json()
    client.post(
        f"/api/reviews/{rev['id']}/import/articles",
        headers=headers_a,
        json={"source_name": "Scopus", "articles": [{"title": "REST Target", "doi": "10.1000/restlib.1"}]},
    )
    art_id = client.post(f"/api/reviews/{rev['id']}/workbench/query", headers=headers_a, json={}).json()[0]["article"]["id"]
    att = client.post(
        f"/api/library/files/{fid}/attach",
        headers=headers_a,
        json={"review_id": rev["id"], "article_id": art_id},
    )
    assert att.status_code == 200
    assert att.json()["article_id"] == art_id

    # MCP App tools parity
    mcp = create_mcp_server(settings=settings)
    async with Client(mcp) as mcp_client:
        b64 = base64.b64encode(_make_pdf("MCP Library Paper")).decode("ascii")
        m_up = await mcp_client.call_tool(
            "app_upload_library_file_base64",
            {"filename": "mcp_lib.pdf", "pdf_base64": b64},
        )
        m_fid = m_up.data["file"]["id"]
        m_list = await mcp_client.call_tool("app_list_library_files", {})
        assert any(f["id"] == m_fid for f in m_list.data)
        m_quota = await mcp_client.call_tool("app_get_library_quota", {})
        assert m_quota.data["file_count"] == 1
        m_rev = await mcp_client.call_tool("app_create_review", {"payload": {"title": "MCP Lib Rev"}})
        await mcp_client.call_tool(
            "import_articles",
            {"review_id": m_rev.data["id"], "source_name": "OpenAlex", "articles": [{"title": "MCP Lib Art"}]},
        )
        m_art_id = (
            await mcp_client.call_tool("app_query_workbench", {"review_id": m_rev.data["id"], "filters": {}})
        ).data[0]["article"]["id"]
        await mcp_client.call_tool(
            "app_attach_library_file",
            {"file_id": m_fid, "review_id": m_rev.data["id"], "article_id": m_art_id},
        )
        det = await mcp_client.call_tool(
            "app_detach_article_pdf",
            {"review_id": m_rev.data["id"], "article_id": m_art_id},
        )
        assert det.data["preserved_in_library"] is True
