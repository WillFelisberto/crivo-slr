"""Integration tests for Subtask 6: FastAPI REST server, FastMCP server (Agent + App-only tools + UI Resource), and Antigravity plugin."""

from __future__ import annotations

import base64
import json
from pathlib import Path

from fastapi.testclient import TestClient
from fastmcp import Client
import pymupdf as fitz
import pytest

from crivo.api import create_app
from crivo.config import CrivoSettings
from crivo.mcp_server import APP_URI, create_mcp_server


def _make_pdf(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(50, 50, 550, 800), text, fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


def test_fastapi_rest_end_to_end_workflow(tmp_path: Path) -> None:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "rest_data")
    app = create_app(settings=settings)
    client = TestClient(app)

    # 1. Health check & WAL verification
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["journal_mode"] == "wal"

    # Unauthenticated access rejected with 401
    assert client.get("/api/reviews").status_code == 401

    # 2. Register & Login
    reg = client.post(
        "/api/auth/register",
        json={
            "username": "willian_slr",
            "email": "willian@lab.org",
            "display_name": "Willian Researcher",
            "password": "StrongPassword!2026",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == "willian_slr"

    # 3. Create Review + Update Protocol + Set Quorum
    rev_res = client.post(
        "/api/reviews",
        headers=headers,
        json={
            "title": "REST Integration SLR",
            "framework": "PICOC",
            "inclusion_criteria": [{"text": "Evaluates SLR automation"}],
            "blind_mode": True,
            "required_reviewers": 1,
        },
    )
    assert rev_res.status_code == 201
    review_id = rev_res.json()["id"]

    # 4. Import .ris file via multipart/form-data
    ris_bytes = (
        "TY  - JOUR\n"
        "TI  - Automated SLR Screening Benchmark\n"
        "AU  - Silva, Willian\n"
        "PY  - 2025\n"
        "DO  - 10.1000/rest.1\n"
        "AB  - Evaluating automated screening recall across 10 datasets.\n"
        "ER  - \n"
    ).encode("utf-8")
    imp = client.post(
        f"/api/reviews/{review_id}/import/file",
        headers=headers,
        files={"file": ("scopus.ris", ris_bytes, "application/x-research-info-systems")},
        data={"source_name": "Scopus", "search_query": "SLR AND automation"},
    )
    assert imp.status_code == 201
    assert imp.json()["imported_count"] == 1

    # 5. Facets & Workbench Query
    facets = client.get(f"/api/reviews/{review_id}/facets", headers=headers)
    assert facets.status_code == 200
    assert facets.json()["total_active_articles"] == 1
    assert facets.json()["decisions"]["conflict"] is None  # Blind Mode ON

    wb = client.post(f"/api/reviews/{review_id}/workbench/query", headers=headers, json={})
    assert wb.status_code == 200
    article_id = wb.json()[0]["article"]["id"]

    # Conflicts blocked while Blind Mode ON (403)
    conf_blocked = client.get(f"/api/reviews/{review_id}/conflicts", headers=headers)
    assert conf_blocked.status_code == 403
    assert conf_blocked.json()["code"] == "blind_mode_active"

    # 6. Upload PDF, stream it inline, read fulltext, locate evidence
    pdf_bytes = _make_pdf("Results: automated screening achieved 98% recall on held-out reviews.")
    up_pdf = client.post(
        f"/api/reviews/{review_id}/articles/{article_id}/pdf",
        headers=headers,
        files={"file": ("benchmark.pdf", pdf_bytes, "application/pdf")},
    )
    assert up_pdf.status_code == 200
    assert up_pdf.json()["page_count"] == 1

    stream_pdf = client.get(f"/api/articles/{article_id}/pdf", headers=headers)
    assert stream_pdf.status_code == 200
    assert stream_pdf.headers["content-type"].startswith("application/pdf")
    assert stream_pdf.content.startswith(b"%PDF-")

    loc = client.post(
        f"/api/articles/{article_id}/locate-evidence",
        headers=headers,
        json={"quote": "achieved 98% recall"},
    )
    assert loc.status_code == 200
    assert loc.json()["found"] is True
    assert loc.json()["page"] == 1

    # 7. Vote, Unblind, Extraction Template, PRISMA, PRISMA-S, Backup & Restore
    vote = client.post(
        f"/api/reviews/{review_id}/screening/decisions",
        headers=headers,
        json={
            "stage": "tiab",
            "decisions": [{"article_id": article_id, "decision": "include"}],
        },
    )
    assert vote.status_code == 200

    unblind = client.post(
        f"/api/reviews/{review_id}/blind",
        headers=headers,
        json={"blind_mode": False},
    )
    assert unblind.status_code == 200
    assert unblind.json()["blind_mode"] is False

    tpl = client.post(
        f"/api/reviews/{review_id}/extraction/templates",
        headers=headers,
        json={"templates": ["slr_matrix", "kitchenham_qa"]},
    )
    assert tpl.status_code == 200

    ext = client.post(
        f"/api/reviews/{review_id}/articles/{article_id}/extractions",
        headers=headers,
        json={
            "values": {
                "study_objective": {"value": "Benchmark recall", "evidence_quote": "achieved 98% recall"},
                "qa_aims": "Yes",
            }
        },
    )
    assert ext.status_code == 200
    assert ext.json()["quality_total_score"] == 1.0
    assert ext.json()["values"]["study_objective"]["evidence_page"] == 1

    prisma = client.get(f"/api/reviews/{review_id}/prisma", headers=headers)
    assert prisma.status_code == 200
    assert prisma.json()["total_identified"] == 1

    prisma_s = client.get(f"/api/reviews/{review_id}/prisma-s", headers=headers)
    assert prisma_s.status_code == 200
    assert prisma_s.json()["total_searches"] == 1

    backup = client.get(f"/api/reviews/{review_id}/backup?archive_format=zip", headers=headers)
    assert backup.status_code == 200
    assert backup.content[:2] == b"PK"

    restored = client.post(
        "/api/reviews/restore",
        headers=headers,
        files={"file": ("backup.zip", backup.content, "application/zip")},
        data={"title_override": "Restored Via REST"},
    )
    assert restored.status_code == 201
    assert restored.json()["title"] == "Restored Via REST"
    assert restored.json()["pdfs_restored"] == 1


async def test_fastmcp_agent_app_only_tools_and_ui_resource(tmp_path: Path) -> None:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "mcp_data")
    mcp = create_mcp_server(settings=settings)

    async with Client(mcp) as client:
        tools = await client.list_tools()
        tool_map = {t.name: t for t in tools}

        assert "open_crivo" in tool_map
        assert tool_map["open_crivo"].meta["ui"]["resourceUri"] == APP_URI
        entrypoints = tool_map["open_crivo"].meta["com.google.antigravity/ui"]["entrypoints"]
        assert {e["type"] for e in entrypoints} == {"aux_pane", "global"}

        # App-only tools must carry visibility: ["app"]
        assert tool_map["app_get_session"].meta["ui"] == {"visibility": ["app"]}
        assert tool_map["app_submit_decisions"].meta["ui"] == {"visibility": ["app"]}

        # UI Resource must exist with text/html;profile=mcp-app
        resources = await client.list_resources()
        ui_res = next(r for r in resources if str(r.uri) == APP_URI)
        assert ui_res.mime_type == "text/html;profile=mcp-app"
        res_contents = await client.read_resource(APP_URI)
        assert "<!doctype html>" in res_contents[0].text.lower()

        # 1. Owner creates review via app_create_review & injects 2 articles via Agent tool
        created_res = await client.call_tool(
            "app_create_review",
            {"payload": {"title": "MCP Blind Screening Test", "blind_mode": True}},
        )
        review_id = created_res.data["id"]

        imp_res = await client.call_tool(
            "import_articles",
            {
                "review_id": review_id,
                "source_name": "OpenAlex",
                "articles": [
                    {"title": "Paper Alpha", "doi": "10.1000/alpha", "abstract": "Relevant RCT study."},
                    {"title": "Paper Beta", "doi": "10.1000/beta", "abstract": "Unrelated editorial."},
                ],
            },
        )
        assert imp_res.data["imported_count"] == 2

        wb_res = await client.call_tool(
            "app_query_workbench",
            {"review_id": review_id, "filters": {}},
        )
        art_ids = [item["article"]["id"] for item in wb_res.data]

        # 2. Human Owner votes via app_submit_decisions (while Blind Mode ON)
        await client.call_tool(
            "app_submit_decisions",
            {
                "review_id": review_id,
                "stage": "tiab",
                "decisions": [
                    {"article_id": art_ids[0], "decision": "include", "labels": ["OwnerSecret"]},
                    {"article_id": art_ids[1], "decision": "exclude", "exclusion_reason": "Out of scope"},
                ],
            },
        )

        # 3. Antigravity Agent calls get_screening_queue -> ZERO leakage of human votes!
        queue_res = await client.call_tool(
            "get_screening_queue",
            {"review_id": review_id, "stage": "tiab"},
        )
        assert queue_res.data["blind_mode"] is True
        assert queue_res.data["total_undecided"] == 2

        # 4. Agent submits independent votes (creating 1 conflict on art_ids[1])
        await client.call_tool(
            "submit_screening_decisions",
            {
                "review_id": review_id,
                "stage": "tiab",
                "decisions": [
                    {"article_id": art_ids[0], "decision": "include", "evidence_quote": "Relevant RCT study"},
                    {"article_id": art_ids[1], "decision": "include", "evidence_quote": "Unrelated editorial"},
                ],
            },
        )

        # 5. Upload PDF via app_upload_pdf_base64 and let Agent read fulltext
        pdf_b64 = base64.b64encode(_make_pdf("Full text page 1 for MCP Agent.")).decode("ascii")
        await client.call_tool(
            "app_upload_pdf_base64",
            {
                "review_id": review_id,
                "article_id": art_ids[0],
                "filename": "alpha.pdf",
                "content_base64": pdf_b64,
            },
        )
        ft_res = await client.call_tool("get_article_fulltext", {"article_id": art_ids[0]})
        assert "Full text page 1 for MCP Agent." in ft_res.data["pages"][0]["text"]

        # 6. Unblind via app_set_blind_mode -> conflict & Kappa become visible
        await client.call_tool(
            "app_set_blind_mode", {"review_id": review_id, "blind_mode": False}
        )
        conflicts_res = await client.call_tool(
            "get_conflicts", {"review_id": review_id, "stage": "tiab"}
        )
        assert len(conflicts_res.data) == 1
        assert conflicts_res.data[0]["article"]["id"] == art_ids[1]

        open_res = await client.call_tool("open_crivo", {"review_id": review_id})
        assert open_res.structured_content["active_review"]["id"] == review_id
