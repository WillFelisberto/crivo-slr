"""FastMCP server for Crivo SLR (Antigravity Agent Tools + App-Only Tools + MCP App UI Resource)."""

from __future__ import annotations

import argparse
import base64
import os
from pathlib import Path
from typing import Any, Literal

from fastmcp import FastMCP
from fastmcp.tools import ToolResult

from crivo import __version__
from crivo.auth import AuthService
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.models import (
    AiTaskType,
    ArticleAnnotationInput,
    ArticleStage,
    AttachmentType,
    BackgroundJobType,
    ChangePasswordRequest,
    DecisionValue,
    DedupStatus,
    ExtractionTemplateId,
    PdfStatus,
    ProtocolFramework,
    ProtocolUpdateRequest,
    ReviewCreateRequest,
    ReviewMetadataUpdateRequest,
    ReviewRole,
    RobInstrumentKey,
    ScreeningStage,
    SnowballDirection,
    StageMembershipRequest,
    UserProfileUpdateRequest,
    WorkbenchFilterParams,
)
from crivo.service import CrivoService

APP_URI = "ui://crivo/app.html"

PANE_META: dict[str, Any] = {
    "ui": {"resourceUri": APP_URI},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "aux_pane", "title": "Crivo SLR"},
            {"type": "global", "title": "Crivo SLR"},
        ]
    },
}

APP_ONLY_META: dict[str, Any] = {
    "ui": {"visibility": ["app"]},
}

_FALLBACK_PLACEHOLDER_HTML = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Crivo SLR</title>
    <style>
      body {
        margin: 0;
        padding: 24px;
        font-family: var(--font-sans, system-ui, sans-serif);
        background: var(--color-background-primary, #0f172a);
        color: var(--color-text-primary, #f8fafc);
      }
      .card {
        max-width: 640px;
        margin: 40px auto;
        padding: 24px;
        border-radius: 12px;
        border: 1px solid var(--color-border-primary, #334155);
        background: var(--color-background-secondary, #1e293b);
      }
      h1 { margin: 0 0 8px; font-size: 20px; }
      p { margin: 8px 0; line-height: 1.5; color: var(--color-text-secondary, #cbd5e1); }
      code { padding: 2px 6px; border-radius: 4px; background: rgba(148,163,184,0.18); }
    </style>
  </head>
  <body>
    <div class="card">
      <h1>Crivo SLR — MCP App Bundle Pending</h1>
      <p>The backend FastMCP server is running, but the single-file frontend bundle has not been built yet.</p>
      <p>Run <code>npm --prefix frontend run build:mcp</code> (Subtask 10) or set <code>CRIVO_APP_HTML</code>.</p>
    </div>
  </body>
</html>
"""


def _resolve_app_html(explicit_path: Path | None = None) -> str:
    candidates = [
        explicit_path,
        Path(os.getenv("CRIVO_APP_HTML")) if os.getenv("CRIVO_APP_HTML") else None,
        Path(__file__).resolve().parents[2] / "frontend" / "dist-mcp" / "index.html",
    ]
    for cand in candidates:
        if cand is not None and cand.is_file():
            content = cand.read_text(encoding="utf-8")
            if content.strip():
                return content
    return _FALLBACK_PLACEHOLDER_HTML


def create_mcp_server(
    settings: CrivoSettings | None = None,
    *,
    app_html_path: Path | None = None,
) -> FastMCP:
    """Build and configure the FastMCP server with Agent tools, App-only UI tools, and `ui://crivo/app.html`."""
    cfg = settings or CrivoSettings.from_env()
    db = Database(cfg.db_path)
    db.init_schema()
    auth = AuthService(db, cfg)
    owner, agent = auth.bootstrap_defaults()
    service = CrivoService(db, cfg, auth)

    mcp = FastMCP(
        name="Crivo SLR",
        instructions=(
            "Systematic Literature Review (SLR) and Scoping Review platform. "
            "Respect True Blind Mode: never infer or reveal human decisions while blind_mode=True. "
            "Always cite verbatim evidence_quote (and evidence_page for PDFs) when screening or extracting."
        ),
    )

    # -------------------------------------------------------------------------
    # UI Resource (`ui://crivo/app.html`)
    # -------------------------------------------------------------------------

    @mcp.resource(
        APP_URI,
        name="Crivo SLR Workbench UI",
        description="Interactive Rayyan-style SLR Workbench & Management UI for Antigravity",
        mime_type="text/html;profile=mcp-app",
        meta={"ui": {"prefersBorder": False}},
    )
    def crivo_app_html() -> str:
        return _resolve_app_html(app_html_path)

    # -------------------------------------------------------------------------
    # Model-Visible Tools (Antigravity Agent + Entrypoints)
    # -------------------------------------------------------------------------

    @mcp.tool(
        name="open_crivo",
        title="Crivo SLR",
        description="Open the interactive Crivo Systematic Literature Review workspace in the Antigravity pane.",
        meta=PANE_META,
    )
    def open_crivo(review_id: str | None = None) -> ToolResult:
        reviews = service.list_reviews(owner.id)
        active_review = None
        if review_id:
            active_review = service.get_review(review_id, owner.id).model_dump()
        elif reviews:
            active_review = service.get_review(reviews[0].id, owner.id).model_dump()

        summary_lines = [
            f"- **{r.title}** (`{r.id}`) — {r.framework.value}, {r.total_articles} articles, Blind={'ON' if r.blind_mode else 'OFF'}"
            for r in reviews[:10]
        ]
        text = (
            "Crivo SLR workspace opened.\n"
            + ("\n".join(summary_lines) if summary_lines else "No reviews created yet.")
        )
        return ToolResult(
            content=text,
            structured_content={
                "user": owner.model_dump(),
                "reviews": [r.model_dump() for r in reviews],
                "active_review": active_review,
            },
        )

    @mcp.tool(
        description="List all Systematic Literature Reviews available in this Crivo workspace."
    )
    def list_reviews() -> list[dict[str, Any]]:
        return [r.model_dump() for r in service.list_reviews(owner.id)]

    @mcp.tool(
        description="Create a new Systematic Literature Review with protocol framework (PICO, PICOC, PECO, SPIDER, FREE), RQs, and CI/CE criteria."
    )
    def create_review(
        title: str,
        description: str = "",
        framework: ProtocolFramework = ProtocolFramework.PICO,
        framework_data: dict[str, Any] | None = None,
        research_questions: list[dict[str, Any]] | None = None,
        inclusion_criteria: list[dict[str, Any]] | None = None,
        exclusion_criteria: list[dict[str, Any]] | None = None,
        keywords_include: list[str] | None = None,
        keywords_exclude: list[str] | None = None,
        blind_mode: bool = True,
        required_reviewers: int = 2,
    ) -> dict[str, Any]:
        req = ReviewCreateRequest(
            title=title,
            description=description,
            framework=framework,
            framework_data=framework_data or {},
            research_questions=research_questions or [],
            inclusion_criteria=inclusion_criteria or [],
            exclusion_criteria=exclusion_criteria or [],
            keywords_include=keywords_include or [],
            keywords_exclude=keywords_exclude or [],
            blind_mode=blind_mode,
            required_reviewers=required_reviewers,
            attach_agent=True,
        )
        return service.create_review(owner.id, req).model_dump()

    @mcp.tool(
        description="Get the full SLR protocol (framework dimensions, RQs, CI/CE criteria, exclusion reasons, labels, highlight keywords) for a review."
    )
    def get_review_protocol(review_id: str) -> dict[str, Any]:
        return service.get_review(review_id, owner.id).model_dump()

    @mcp.tool(
        description="Update a review's protocol (framework, PICO/PICOC dimensions, RQs, CI/CE criteria, exclusion reasons, labels, or keywords)."
    )
    def update_review_protocol(
        review_id: str,
        framework: ProtocolFramework | None = None,
        framework_data: dict[str, Any] | None = None,
        research_questions: list[dict[str, Any]] | None = None,
        inclusion_criteria: list[dict[str, Any]] | None = None,
        exclusion_criteria: list[dict[str, Any]] | None = None,
        exclusion_reasons: list[str] | None = None,
        labels_catalog: list[str] | None = None,
        keywords_include: list[str] | None = None,
        keywords_exclude: list[str] | None = None,
    ) -> dict[str, Any]:
        req = ProtocolUpdateRequest(
            framework=framework,
            framework_data=framework_data,
            research_questions=research_questions,
            inclusion_criteria=inclusion_criteria,
            exclusion_criteria=exclusion_criteria,
            exclusion_reasons=exclusion_reasons,
            labels_catalog=labels_catalog,
            keywords_include=keywords_include,
            keywords_exclude=keywords_exclude,
        )
        return service.update_protocol(review_id, owner.id, req).model_dump()

    @mcp.tool(
        description="Import a bibliographic file (.ris, .bib, .enw, .nbib, .csv, .tsv, .xml) from disk into a review as a Search Batch."
    )
    def import_reference_file(
        review_id: str,
        file_path: str,
        source_name: str,
        search_query: str = "",
        run_dedup: bool = True,
        auto_resolve_duplicates: bool = False,
    ) -> dict[str, Any]:
        return service.import_reference_file(
            review_id,
            owner.id,
            file_path=file_path,
            source_name=source_name,
            search_query=search_query,
            run_dedup=run_dedup,
            auto_resolve_duplicates=auto_resolve_duplicates,
        ).model_dump()

    @mcp.tool(
        description="Directly inject structured articles (e.g., from PubMed, OpenAlex, Europe PMC, arXiv searches) into a review as an auditable Search Batch."
    )
    def import_articles(
        review_id: str,
        source_name: str,
        articles: list[dict[str, Any]],
        search_query: str = "",
        run_dedup: bool = True,
        auto_resolve_duplicates: bool = False,
    ) -> dict[str, Any]:
        auth.ensure_agent_reviewer(review_id, actor_user_id=owner.id)
        return service.import_articles_direct(
            review_id,
            agent.id,
            source_name=source_name,
            articles=articles,
            search_query=search_query,
            run_dedup=run_dedup,
            auto_resolve_duplicates=auto_resolve_duplicates,
        ).model_dump()

    @mcp.tool(
        description="Run backward/forward citation Snowballing via OpenAlex from included or specified seed articles."
    )
    def run_snowballing(
        review_id: str,
        seed_article_ids: list[str] | None = None,
        direction: SnowballDirection = SnowballDirection.BOTH,
        max_per_direction: int = 50,
        auto_resolve_duplicates: bool = True,
    ) -> dict[str, Any]:
        auth.ensure_agent_reviewer(review_id, actor_user_id=owner.id)
        return service.run_snowballing(
            review_id,
            agent.id,
            seed_article_ids=seed_article_ids,
            direction=direction,
            max_per_direction=max_per_direction,
            auto_resolve_duplicates=auto_resolve_duplicates,
        ).model_dump()

    @mcp.tool(
        description="Run exact (DOI/PMID) + RapidFuzz duplicate detection on a review, optionally auto-resolving >= 98% matches."
    )
    def run_deduplication(
        review_id: str,
        auto_resolve: bool = False,
        auto_resolve_threshold: float = 0.98,
    ) -> dict[str, Any]:
        return service.run_deduplication(
            review_id,
            owner.id,
            auto_resolve=auto_resolve,
            auto_resolve_threshold=auto_resolve_threshold,
        ).model_dump()

    @mcp.tool(
        description="Train local TF-IDF + LogisticRegression model (0.5-5.0 stars) on current screening decisions (Blind-safe)."
    )
    def compute_ai_ratings(review_id: str) -> dict[str, Any]:
        return service.compute_ai_ratings(review_id, owner.id).model_dump()

    @mcp.tool(
        description=(
            "Fetch the next batch of articles undecided by `agent:antigravity` along with the review protocol. "
            "Strictly enforces True Blind Mode: human votes are never exposed when blind_mode=True."
        )
    )
    def get_screening_queue(
        review_id: str,
        stage: ScreeningStage = ScreeningStage.TIAB,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        auth.ensure_agent_reviewer(review_id, actor_user_id=owner.id)
        return service.get_screening_queue(
            review_id,
            agent.id,
            stage=stage,
            limit=limit,
            offset=offset,
        ).model_dump()

    @mcp.tool(
        description=(
            "Submit screening decisions as `agent:antigravity` (`tiab` or `fulltext`). "
            "Each item accepts article_id, decision (include/exclude/maybe), exclusion_reason, "
            "criteria_checks ({CI-1: pass, CE-1: fail}), labels, notes, evidence_quote, and evidence_page."
        )
    )
    def submit_screening_decisions(
        review_id: str,
        stage: ScreeningStage,
        decisions: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        auth.ensure_agent_reviewer(review_id, actor_user_id=owner.id)
        saved = service.submit_screening_decisions(
            review_id,
            agent.id,
            stage=stage,
            decisions=decisions,
            source="mcp",
        )
        return [d.model_dump() for d in saved]

    @mcp.tool(
        description=(
            "Save independent notes, labels, criteria checks, or evidence quotes for an article "
            "as `agent:antigravity` without casting a vote."
        )
    )
    def save_article_annotation(
        review_id: str,
        article_id: str,
        stage: ScreeningStage = ScreeningStage.TIAB,
        notes: str | None = None,
        labels: list[str] | None = None,
        evidence_quote: str | None = None,
        evidence_page: int | None = None,
    ) -> dict[str, Any]:
        auth.ensure_agent_reviewer(review_id, actor_user_id=owner.id)
        payload = ArticleAnnotationInput(
            notes=notes,
            labels=labels,
            evidence_quote=evidence_quote,
            evidence_page=evidence_page,
        )
        return service.save_article_annotation(
            review_id,
            agent.id,
            article_id,
            stage=stage,
            annotation=payload,
            source="mcp",
        ).model_dump()

    @mcp.tool(
        description="Read paginated plain text extracted via PyMuPDF (or OCR layer) from an article's attached PDF for full-text screening and data extraction."
    )
    def get_article_fulltext(
        article_id: str,
        pages: list[int] | None = None,
        attachment_id: str | None = None,
        prefer_ocr: bool = True,
    ) -> dict[str, Any]:
        return service.get_article_fulltext(
            article_id,
            agent.id,
            attachment_id=attachment_id,
            prefer_ocr=prefer_ocr,
            pages=pages,
        ).model_dump()

    @mcp.tool(
        description="Automatically search and download free Open Access PDFs (arXiv, Unpaywall, OpenAlex, Europe PMC) for articles in a review."
    )
    def fetch_open_access_pdfs(
        review_id: str,
        article_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        auth.ensure_agent_reviewer(review_id, actor_user_id=owner.id)
        return service.fetch_open_access_pdfs(
            review_id, agent.id, article_ids=article_ids
        ).model_dump()

    @mcp.tool(
        description="Get the structured Data Extraction & Quality Assessment form schema for a review."
    )
    def get_extraction_schema(review_id: str) -> dict[str, Any] | None:
        auth.ensure_agent_reviewer(review_id, actor_user_id=owner.id)
        schema = service.get_extraction_schema(review_id, agent.id)
        return schema.model_dump() if schema is not None else None

    @mcp.tool(
        description="Submit structured Data Extraction & Quality Assessment values as `agent:antigravity` (with verbatim evidence_quote and evidence_page)."
    )
    def submit_extraction(
        review_id: str,
        article_id: str,
        values: dict[str, Any],
        mark_completed: bool = False,
    ) -> dict[str, Any]:
        auth.ensure_agent_reviewer(review_id, actor_user_id=owner.id)
        return service.submit_extraction(
            review_id,
            agent.id,
            article_id=article_id,
            values=values,
            mark_completed=mark_completed,
        ).model_dump()

    @mcp.tool(
        description="List reviewer conflicts (blocked while blind_mode=True)."
    )
    def get_conflicts(
        review_id: str,
        stage: ScreeningStage = ScreeningStage.TIAB,
    ) -> list[dict[str, Any]]:
        return [
            c.model_dump()
            for c in service.get_conflicts(review_id, owner.id, stage=stage)
        ]

    @mcp.tool(
        description="Compute pairwise % agreement and Cohen's Kappa (blocked while blind_mode=True)."
    )
    def get_inter_rater_stats(
        review_id: str,
        stage: ScreeningStage = ScreeningStage.TIAB,
        pilot_only: bool = False,
    ) -> dict[str, Any]:
        return service.get_inter_rater_stats(
            review_id, owner.id, stage=stage, pilot_only=pilot_only
        ).model_dump()

    @mcp.tool(
        description="Generate the live PRISMA 2020 flow report (counts + Markdown)."
    )
    def get_prisma_report(review_id: str) -> dict[str, Any]:
        return service.get_prisma_report(review_id, owner.id).model_dump()

    @mcp.tool(
        description="Generate the PRISMA-S Search Strategy Appendix (Markdown table + CSV)."
    )
    def get_prisma_s_appendix(review_id: str) -> dict[str, Any]:
        return service.get_prisma_s_appendix(review_id, owner.id).model_dump()

    # -------------------------------------------------------------------------
    # App-Only Tools (UI Surface `ui://crivo/app.html`, Auto-Authenticated as Local Owner)
    # -------------------------------------------------------------------------

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_session() -> dict[str, Any]:
        current_owner = auth.get_local_owner()
        return {"user": current_owner.model_dump(), "version": __version__}

    @mcp.tool(meta=APP_ONLY_META)
    def app_update_profile(payload: dict[str, Any]) -> dict[str, Any]:
        req = UserProfileUpdateRequest.model_validate(payload)
        return auth.update_user_profile(owner.id, req).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_change_password(payload: dict[str, Any]) -> dict[str, bool]:
        req = ChangePasswordRequest.model_validate(payload)
        auth.change_user_password(owner.id, req)
        return {"changed": True}

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_reviews(
        status: Literal["active", "archived", "deleted", "all"] = "active",
    ) -> list[dict[str, Any]]:
        return [r.model_dump() for r in service.list_reviews(owner.id, status_filter=status)]

    @mcp.tool(meta=APP_ONLY_META)
    def app_create_review(payload: dict[str, Any]) -> dict[str, Any]:
        req = ReviewCreateRequest.model_validate(payload)
        return service.create_review(owner.id, req).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_review(review_id: str) -> dict[str, Any]:
        return service.get_review(review_id, owner.id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_archive_review(review_id: str) -> dict[str, Any]:
        return service.archive_review(review_id, owner.id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_unarchive_review(review_id: str) -> dict[str, Any]:
        return service.unarchive_review(review_id, owner.id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_soft_delete_review(review_id: str) -> dict[str, Any]:
        return service.soft_delete_review(review_id, owner.id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_restore_review(review_id: str) -> dict[str, Any]:
        return service.restore_review(review_id, owner.id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_delete_review(review_id: str, confirm_title: str | None = None) -> dict[str, bool]:
        service.delete_review(review_id, owner.id, confirm_title=confirm_title)
        return {"deleted": True}

    @mcp.tool(meta=APP_ONLY_META)
    def app_restore_backup_path(
        file_path: str,
        title_override: str | None = None,
    ) -> dict[str, Any]:
        cleaned = (file_path or "").strip().strip('"').strip("'")
        if not cleaned:
            raise ValueError("file_path is required.")
        p = Path(cleaned).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"Backup file not found: {p}")
        return service.restore_review_backup(
            owner.id,
            raw_bytes=p.read_bytes(),
            title_override=title_override.strip() if title_override else None,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_restore_backup_content(
        content: str,
        title_override: str | None = None,
    ) -> dict[str, Any]:
        return service.restore_review_backup(
            owner.id,
            raw_bytes=content.encode("utf-8"),
            title_override=title_override.strip() if title_override else None,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_update_protocol(review_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        req = ProtocolUpdateRequest.model_validate(payload)
        return service.update_protocol(review_id, owner.id, req).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_set_blind_mode(review_id: str, blind_mode: bool) -> dict[str, Any]:
        return service.set_blind_mode(review_id, owner.id, blind_mode).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_update_quorum(review_id: str, required_reviewers: int) -> dict[str, Any]:
        return service.update_required_reviewers(
            review_id, owner.id, required_reviewers
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_update_review_metadata(
        review_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        req = ReviewMetadataUpdateRequest.model_validate(payload)
        return service.update_review_metadata(review_id, owner.id, req).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_draw_pilot(
        review_id: str, sample_size: int = 20, seed: int = 42, reset: bool = False
    ) -> dict[str, Any]:
        return service.draw_calibration_sample(
            review_id, owner.id, sample_size=sample_size, seed=seed, reset=reset
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_members(review_id: str) -> list[dict[str, Any]]:
        return [m.model_dump() for m in auth.list_review_members(review_id, owner.id)]

    @mcp.tool(meta=APP_ONLY_META)
    def app_add_member(
        review_id: str, identifier: str, role: ReviewRole = ReviewRole.REVIEWER
    ) -> dict[str, Any]:
        return auth.add_review_member(
            review_id, owner.id, identifier, role
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_invite_member(
        review_id: str,
        identifier: str,
        role: ReviewRole = ReviewRole.REVIEWER,
        locale: Literal["pt-BR", "en"] = "pt-BR",
    ) -> dict[str, Any]:
        return auth.invite_to_review(
            review_id, owner.id, identifier, role, locale=locale
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_invitations(review_id: str) -> list[dict[str, Any]]:
        return [
            inv.model_dump()
            for inv in auth.list_review_invitations(review_id, owner.id)
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_revoke_invitation(review_id: str, invitation_id: str) -> dict[str, bool]:
        auth.revoke_review_invitation(review_id, owner.id, invitation_id)
        return {"revoked": True}

    @mcp.tool(meta=APP_ONLY_META)
    def app_update_member_role(
        review_id: str, target_user_id: str, role: ReviewRole
    ) -> dict[str, Any]:
        return auth.update_review_member_role(
            review_id, owner.id, target_user_id, role
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_remove_member(review_id: str, target_user_id: str) -> dict[str, bool]:
        auth.remove_review_member(review_id, owner.id, target_user_id)
        return {"removed": True}

    @mcp.tool(meta=APP_ONLY_META)
    def app_import_reference_content(
        review_id: str,
        content: str,
        source_name: str,
        filename: str = "",
        search_query: str = "",
        run_dedup: bool = True,
        auto_resolve_duplicates: bool = False,
    ) -> dict[str, Any]:
        return service.import_reference_content(
            review_id,
            owner.id,
            content=content,
            source_name=source_name,
            filename=filename,
            search_query=search_query,
            run_dedup=run_dedup,
            auto_resolve_duplicates=auto_resolve_duplicates,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_import_reference_path(
        review_id: str,
        file_path: str,
        source_name: str,
        search_query: str = "",
        run_dedup: bool = True,
        auto_resolve_duplicates: bool = False,
    ) -> dict[str, Any]:
        cleaned = (file_path or "").strip().strip('"').strip("'")
        return service.import_reference_file(
            review_id,
            owner.id,
            file_path=cleaned,
            source_name=source_name,
            search_query=search_query,
            run_dedup=run_dedup,
            auto_resolve_duplicates=auto_resolve_duplicates,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_batches(
        review_id: str, include_deleted: bool = False
    ) -> list[dict[str, Any]]:
        return [
            b.model_dump()
            for b in service.list_search_batches(
                review_id, owner.id, include_deleted=include_deleted
            )
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_preview_batch_deletion(review_id: str, batch_id: str) -> dict[str, Any]:
        return service.preview_batch_deletion(
            review_id, owner.id, batch_id
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_delete_batch(review_id: str, batch_id: str) -> dict[str, Any]:
        return service.delete_search_batch(review_id, owner.id, batch_id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_restore_batch(review_id: str, batch_id: str) -> dict[str, Any]:
        return service.restore_search_batch(review_id, owner.id, batch_id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_soft_delete_articles(
        review_id: str, article_ids: list[str], reason: str = ""
    ) -> dict[str, Any]:
        return service.soft_delete_articles(
            review_id, owner.id, {"article_ids": article_ids, "reason": reason}
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_restore_articles(
        review_id: str, article_ids: list[str]
    ) -> dict[str, Any]:
        return service.restore_articles(
            review_id, owner.id, {"article_ids": article_ids}
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_purge_deleted_articles(
        review_id: str, article_ids: list[str], confirm: bool = False
    ) -> dict[str, Any]:
        return service.purge_deleted_articles(
            review_id, owner.id, {"article_ids": article_ids, "confirm": confirm}
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_copy_articles(
        review_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        return service.copy_articles_between_reviews(
            review_id, owner.id, payload
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_duplicate_history(
        review_id: str, limit: int = 100
    ) -> list[dict[str, Any]]:
        return service.list_duplicate_resolution_history(
            review_id, owner.id, limit=limit
        )

    @mcp.tool(meta=APP_ONLY_META)
    def app_restore_duplicate(
        review_id: str,
        discarded_article_id: str,
        restore_as: Literal["independent", "not_duplicate"] = "independent",
    ) -> dict[str, Any]:
        return service.restore_duplicate(
            review_id,
            owner.id,
            discarded_article_id=discarded_article_id,
            restore_as=restore_as,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_run_snowballing(
        review_id: str,
        seed_article_ids: list[str] | None = None,
        direction: SnowballDirection = SnowballDirection.BOTH,
        max_per_direction: int = 50,
    ) -> dict[str, Any]:
        return service.run_snowballing(
            review_id,
            owner.id,
            seed_article_ids=seed_article_ids,
            direction=direction,
            max_per_direction=max_per_direction,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_run_dedup(
        review_id: str,
        auto_resolve: bool = False,
        auto_resolve_threshold: float = 0.98,
    ) -> dict[str, Any]:
        return service.run_deduplication(
            review_id,
            owner.id,
            auto_resolve=auto_resolve,
            auto_resolve_threshold=auto_resolve_threshold,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_duplicate_candidates(review_id: str) -> list[dict[str, Any]]:
        return [
            p.model_dump()
            for p in service.list_duplicate_candidates(review_id, owner.id)
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_resolve_duplicate(
        review_id: str,
        duplicate_article_id: str,
        action: Literal["confirm_duplicate", "not_duplicate"],
        keep_article_id: str | None = None,
    ) -> dict[str, Any]:
        return service.resolve_duplicate_pair(
            review_id,
            owner.id,
            duplicate_article_id=duplicate_article_id,
            action=action,
            keep_article_id=keep_article_id,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_facets(
        review_id: str, screening_stage: ScreeningStage = ScreeningStage.TIAB
    ) -> dict[str, Any]:
        return service.get_workbench_facets(
            review_id, owner.id, screening_stage=screening_stage
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_query_workbench(
        review_id: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        parsed = WorkbenchFilterParams.model_validate(filters or {})
        return [
            v.model_dump()
            for v in service.query_workbench_articles(review_id, owner.id, parsed)
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_query_workbench_paginated(
        review_id: str, filters: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        parsed = WorkbenchFilterParams.model_validate(filters or {})
        return service.query_workbench_paginated(review_id, owner.id, parsed).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_stage_memberships(
        review_id: str, stage: ScreeningStage = ScreeningStage.FULLTEXT
    ) -> list[dict[str, Any]]:
        return [
            m.model_dump()
            for m in service.get_active_stage_memberships(
                review_id, owner.id, stage=stage
            )
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_enroll_stage(
        review_id: str,
        article_ids: list[str],
        stage: ScreeningStage = ScreeningStage.FULLTEXT,
        source_stage: str = "tiab",
        source_rule: str = "manual_promotion",
    ) -> dict[str, Any]:
        return service.enroll_articles_in_stage(
            review_id,
            owner.id,
            article_ids=article_ids,
            stage=stage,
            source_stage=source_stage,
            source_rule=source_rule,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_remove_stage_member(
        review_id: str,
        article_id: str,
        stage: ScreeningStage = ScreeningStage.FULLTEXT,
        reason: str = "manual_removal",
    ) -> dict[str, Any]:
        return service.remove_article_from_stage(
            review_id, owner.id, article_id=article_id, stage=stage, reason=reason
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_article_view(
        article_id: str, stage: ScreeningStage | None = None
    ) -> dict[str, Any]:
        return service.get_article_screening_view(
            article_id, owner.id, stage=stage
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_submit_decisions(
        review_id: str,
        stage: ScreeningStage,
        decisions: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        return [
            d.model_dump()
            for d in service.submit_screening_decisions(
                review_id, owner.id, stage=stage, decisions=decisions, source="mcp"
            )
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_save_annotation(
        review_id: str,
        article_id: str,
        stage: ScreeningStage = ScreeningStage.TIAB,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return service.save_article_annotation(
            review_id,
            owner.id,
            article_id,
            stage=stage,
            annotation=payload or {},
            source="mcp",
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_history(
        review_id: str,
        article_id: str | None = None,
        stage: ScreeningStage | None = None,
        user_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        return [
            h.model_dump()
            for h in service.get_screening_history(
                review_id,
                owner.id,
                article_id=article_id,
                stage=stage,
                target_user_id=user_id,
                limit=limit,
            )
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_undo_action(
        review_id: str,
        article_id: str,
        stage: ScreeningStage = ScreeningStage.TIAB,
        expected_version: int | None = None,
    ) -> dict[str, Any]:
        return service.undo_last_action(
            review_id,
            owner.id,
            article_id,
            stage=stage,
            expected_version=expected_version,
            source="mcp",
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_compute_ratings(review_id: str) -> dict[str, Any]:
        return service.compute_ai_ratings(review_id, owner.id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_conflicts(
        review_id: str, stage: ScreeningStage = ScreeningStage.TIAB
    ) -> list[dict[str, Any]]:
        return [
            c.model_dump()
            for c in service.get_conflicts(review_id, owner.id, stage=stage)
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_inter_rater_stats(
        review_id: str,
        stage: ScreeningStage = ScreeningStage.TIAB,
        pilot_only: bool = False,
    ) -> dict[str, Any]:
        return service.get_inter_rater_stats(
            review_id, owner.id, stage=stage, pilot_only=pilot_only
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_resolve_conflict(
        review_id: str,
        article_id: str,
        stage: ScreeningStage,
        decision: Literal["include", "exclude", "maybe"],
        exclusion_reason: str | None = None,
    ) -> dict[str, Any]:
        return service.resolve_conflict(
            review_id,
            owner.id,
            article_id=article_id,
            stage=stage,
            decision=decision,
            exclusion_reason=exclusion_reason,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_tie_break_conflict(
        review_id: str,
        article_id: str,
        stage: ScreeningStage,
        exclusion_reason: str | None = None,
    ) -> dict[str, Any]:
        return service.resolve_conflict_by_tie_breaker(
            review_id,
            owner.id,
            article_id=article_id,
            stage=stage,
            exclusion_reason=exclusion_reason,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_fetch_open_access_pdfs(
        review_id: str, article_ids: list[str] | None = None
    ) -> dict[str, Any]:
        return service.fetch_open_access_pdfs(
            review_id, owner.id, article_ids=article_ids
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_article_fulltext(
        article_id: str,
        pages: list[int] | None = None,
        attachment_id: str | None = None,
        prefer_ocr: bool = True,
    ) -> dict[str, Any]:
        return service.get_article_fulltext(
            article_id,
            owner.id,
            attachment_id=attachment_id,
            prefer_ocr=prefer_ocr,
            pages=pages,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_locate_evidence(article_id: str, quote: str) -> dict[str, Any]:
        return service.locate_evidence_quote(
            article_id, owner.id, quote=quote
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_upload_pdf_base64(
        review_id: str, article_id: str, filename: str, content_base64: str
    ) -> dict[str, Any]:
        pdf_bytes = base64.b64decode(content_base64)
        return service.upload_article_pdf(
            review_id,
            owner.id,
            article_id=article_id,
            filename=filename,
            pdf_bytes=pdf_bytes,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_extraction_schema(review_id: str) -> dict[str, Any] | None:
        schema = service.get_extraction_schema(review_id, owner.id)
        return schema.model_dump() if schema is not None else None

    @mcp.tool(meta=APP_ONLY_META)
    def app_save_extraction_schema(
        review_id: str,
        fields: list[dict[str, Any]],
        allow_breaking_removal: bool = True,
    ) -> dict[str, Any]:
        return service.save_extraction_schema(
            review_id,
            owner.id,
            fields=fields,
            allow_breaking_removal=allow_breaking_removal,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_extraction_schemas(review_id: str) -> list[dict[str, Any]]:
        return [
            s.model_dump()
            for s in service.list_extraction_schema_history(review_id, owner.id)
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_enroll_extraction_articles(
        review_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return service.enroll_extraction_articles(
            review_id, owner.id, payload
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_remove_extraction_enrollment(
        review_id: str, article_id: str
    ) -> dict[str, Any]:
        return service.remove_extraction_enrollment(
            review_id, owner.id, article_id=article_id
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_extraction_queue(
        review_id: str,
        status_filter: Literal["all", "not_started", "in_progress", "completed"] = "all",
        search: str = "",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        return service.list_extraction_queue(
            review_id,
            owner.id,
            status_filter=status_filter,
            search=search,
            limit=limit,
            offset=offset,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_extraction_progress(review_id: str) -> dict[str, Any]:
        return service.get_extraction_progress(review_id, owner.id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_apply_extraction_templates(
        review_id: str,
        templates: list[ExtractionTemplateId | str],
        append_to_existing: bool = False,
    ) -> dict[str, Any]:
        return service.apply_extraction_templates(
            review_id,
            owner.id,
            templates=templates,
            append_to_existing=append_to_existing,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_article_extractions(
        review_id: str, article_id: str
    ) -> dict[str, Any]:
        return service.get_article_extractions(
            review_id, owner.id, article_id=article_id
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_submit_extraction(
        review_id: str,
        article_id: str,
        values: dict[str, Any],
        mark_completed: bool = False,
    ) -> dict[str, Any]:
        return service.submit_extraction(
            review_id,
            owner.id,
            article_id=article_id,
            values=values,
            mark_completed=mark_completed,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_save_consensus_extraction(
        review_id: str,
        article_id: str,
        values: dict[str, Any],
        mark_completed: bool = True,
    ) -> dict[str, Any]:
        return service.save_consensus_extraction(
            review_id,
            owner.id,
            article_id=article_id,
            values=values,
            mark_completed=mark_completed,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_export_extraction_matrix(
        review_id: str,
        export_format: Literal["csv", "json"] = "csv",
        consensus_only: bool = False,
    ) -> dict[str, str]:
        content = service.export_extraction_matrix(
            review_id,
            owner.id,
            export_format=export_format,
            consensus_only=consensus_only,
        )
        return {"format": export_format, "content": content}

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_prisma(review_id: str) -> dict[str, Any]:
        return service.get_prisma_report(review_id, owner.id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_prisma_s(review_id: str) -> dict[str, Any]:
        return service.get_prisma_s_appendix(review_id, owner.id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_export_articles(
        review_id: str,
        export_format: Literal["ris", "bib", "csv"] = "csv",
        record_status: Literal["active", "deleted", "all"] = "active",
    ) -> dict[str, str]:
        return {
            "format": export_format,
            "content": service.export_review_articles(
                review_id,
                owner.id,
                export_format=export_format,
                record_status=record_status,
            ),
        }

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_audit_logs(review_id: str, limit: int = 100) -> list[dict[str, Any]]:
        return [
            e.model_dump()
            for e in service.list_review_audit_logs(review_id, owner.id, limit=limit)
        ]

    # -------------------------------------------------------------------------
    # Personal My Library App-Only Tools (Subtask 21)
    # -------------------------------------------------------------------------

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_library_quota() -> dict[str, Any]:
        return service.get_library_quota(owner.id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_library_files(
        search: str = "", limit: int = 200, offset: int = 0
    ) -> list[dict[str, Any]]:
        return [
            f.model_dump()
            for f in service.list_library_files(
                owner.id, search=search, limit=limit, offset=offset
            )
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_upload_library_file_base64(
        filename: str,
        pdf_base64: str,
        display_name: str | None = None,
        allow_duplicate: bool = False,
    ) -> dict[str, Any]:
        raw = base64.b64decode(pdf_base64)
        return service.upload_library_file(
            owner.id,
            filename=filename,
            pdf_bytes=raw,
            display_name=display_name,
            allow_duplicate=allow_duplicate,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_rename_library_file(
        file_id: str, display_name: str
    ) -> dict[str, Any]:
        return service.rename_library_file(
            owner.id, file_id, display_name
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_preview_library_file_deletion(file_id: str) -> dict[str, Any]:
        return service.preview_library_file_deletion(
            owner.id, file_id
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_delete_library_file(
        file_id: str, force: bool = False
    ) -> dict[str, Any]:
        return service.delete_library_file(owner.id, file_id, force=force)

    @mcp.tool(meta=APP_ONLY_META)
    def app_attach_library_file(
        file_id: str, review_id: str, article_id: str
    ) -> dict[str, Any]:
        return service.attach_library_file_to_article(
            owner.id,
            file_id=file_id,
            review_id=review_id,
            article_id=article_id,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_bulk_attach_library_files(
        review_id: str, file_ids: list[str] | None = None
    ) -> dict[str, Any]:
        return service.bulk_attach_library_files_to_review(
            review_id, owner.id, file_ids=file_ids
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_detach_article_pdf(
        review_id: str, article_id: str
    ) -> dict[str, Any]:
        return service.detach_article_pdf(review_id, owner.id, article_id)

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_library_items(
        search: str = "", limit: int = 200, offset: int = 0
    ) -> list[dict[str, Any]]:
        return [
            it.model_dump()
            for it in service.list_library_items(
                owner.id, search=search, limit=limit, offset=offset
            )
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_create_library_item(payload: dict[str, Any]) -> dict[str, Any]:
        return service.create_library_item(owner.id, payload).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_delete_library_item(item_id: str) -> dict[str, Any]:
        return service.delete_library_item(owner.id, item_id)

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_article_attachments(
        review_id: str, article_id: str, include_inactive: bool = False
    ) -> list[dict[str, Any]]:
        return [
            a.model_dump()
            for a in service.list_article_attachments(
                review_id, owner.id, article_id, include_inactive=include_inactive
            )
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_add_attachment_base64(
        review_id: str,
        article_id: str,
        filename: str,
        content_base64: str,
        attachment_type: str = "published",
        is_primary: bool | None = None,
    ) -> dict[str, Any]:
        pdf_bytes = base64.b64decode(content_base64)
        return service.add_article_attachment(
            review_id,
            owner.id,
            article_id=article_id,
            filename=filename,
            pdf_bytes=pdf_bytes,
            attachment_type=AttachmentType(attachment_type),
            is_primary=is_primary,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_set_primary_attachment(
        review_id: str, article_id: str, attachment_id: str
    ) -> dict[str, Any]:
        return service.set_primary_attachment(
            review_id, owner.id, article_id=article_id, attachment_id=attachment_id
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_replace_attachment_base64(
        review_id: str,
        article_id: str,
        attachment_id: str,
        filename: str,
        content_base64: str,
    ) -> dict[str, Any]:
        pdf_bytes = base64.b64decode(content_base64)
        return service.replace_article_attachment(
            review_id,
            owner.id,
            article_id=article_id,
            attachment_id=attachment_id,
            filename=filename,
            pdf_bytes=pdf_bytes,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_remove_article_attachment(
        review_id: str, article_id: str, attachment_id: str, reason: str = ""
    ) -> dict[str, Any]:
        return service.remove_article_attachment(
            review_id,
            owner.id,
            article_id=article_id,
            attachment_id=attachment_id,
            reason=reason,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_run_attachment_ocr(
        review_id: str, article_id: str, attachment_id: str
    ) -> dict[str, Any]:
        return service.run_ocr_on_attachment(
            review_id, owner.id, article_id=article_id, attachment_id=attachment_id
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_inspect_pdf_reference_base64(
        review_id: str, filename: str, content_base64: str
    ) -> dict[str, Any]:
        pdf_bytes = base64.b64decode(content_base64)
        return service.inspect_pdf_as_reference(
            review_id, owner.id, filename=filename, pdf_bytes=pdf_bytes
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_confirm_pdf_reference(
        review_id: str,
        staging_id: str,
        article: dict[str, Any],
        confirm: bool = True,
        attachment_type: str = "published",
        source_name: str = "PDF Import",
    ) -> dict[str, Any]:
        return service.confirm_pdf_as_reference(
            review_id,
            owner.id,
            staging_id=staging_id,
            article=article,
            confirm=confirm,
            attachment_type=AttachmentType(attachment_type),
            source_name=source_name,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_preview_bulk_pdfs_base64(
        review_id: str, files: list[dict[str, str]]
    ) -> dict[str, Any]:
        decoded = [
            (str(f.get("filename") or "document.pdf"), base64.b64decode(str(f.get("content_base64") or "")))
            for f in files
        ]
        return service.preview_bulk_pdf_matches(
            review_id, owner.id, files=decoded
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_confirm_bulk_pdf_matches(
        review_id: str, assignments: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        return [
            a.model_dump()
            for a in service.confirm_bulk_pdf_matches(
                review_id, owner.id, assignments=assignments
            )
        ]

    # -------------------------------------------------------------------------
    # Independent Risk of Bias (Subtask 24 / Issue #26)
    # -------------------------------------------------------------------------

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_rob_instruments() -> list[dict[str, Any]]:
        return [spec.model_dump() for spec in service.list_rob_instruments()]

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_review_rob_summary(
        review_id: str, instrument_key: RobInstrumentKey | None = None
    ) -> list[dict[str, Any]]:
        return [
            item.model_dump()
            for item in service.list_review_rob_summary(
                review_id, owner.id, instrument_key=instrument_key
            )
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_article_rob(
        review_id: str,
        article_id: str,
        instrument_key: RobInstrumentKey = "rob2",
        outcome_label: str = "",
    ) -> dict[str, Any]:
        return service.get_article_rob(
            review_id,
            owner.id,
            article_id=article_id,
            instrument_key=instrument_key,
            outcome_label=outcome_label,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_submit_rob_assessment(
        review_id: str, article_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        return service.submit_rob_assessment(
            review_id, owner.id, article_id=article_id, payload=payload
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_save_rob_consolidation(
        review_id: str, article_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        return service.save_rob_consolidation(
            review_id, owner.id, article_id=article_id, payload=payload
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_export_rob_assessments(
        review_id: str,
        export_format: Literal["csv", "json"] = "csv",
        instrument_key: RobInstrumentKey | None = None,
        consensus_only: bool = False,
    ) -> dict[str, Any]:
        return service.export_rob_assessments(
            review_id,
            owner.id,
            fmt=export_format,
            instrument_key=instrument_key,
            consensus_only=consensus_only,
        ).model_dump()

    @mcp.tool()
    def submit_rob_assessment(
        review_id: str, article_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Submit blind-isolated Risk of Bias assessment (RoB 2, MMAT, NOS) as agent:antigravity."""
        auth.ensure_agent_reviewer(review_id, actor_user_id=owner.id)
        return service.submit_rob_assessment(
            review_id, agent.id, article_id=article_id, payload=payload
        ).model_dump()

    @mcp.tool()
    def get_article_rob(
        review_id: str,
        article_id: str,
        instrument_key: RobInstrumentKey = "rob2",
        outcome_label: str = "",
    ) -> dict[str, Any]:
        """Inspect Risk of Bias assessment for an article (strictly honors Blind Mode)."""
        auth.ensure_agent_reviewer(review_id, actor_user_id=owner.id)
        return service.get_article_rob(
            review_id,
            agent.id,
            article_id=article_id,
            instrument_key=instrument_key,
            outcome_label=outcome_label,
        ).model_dump()

    # -------------------------------------------------------------------------
    # Scientific Export Center (Subtask 25)
    # -------------------------------------------------------------------------

    @mcp.tool(meta=APP_ONLY_META)
    def app_preview_export_scope(
        review_id: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return service.preview_export_scope(review_id, owner.id, payload).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_export_scoped_references(
        review_id: str,
        export_format: Literal["ris", "bib", "enw", "csv"],
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        content = service.export_scoped_references(
            review_id, owner.id, fmt=export_format, req=payload
        )
        return {"format": export_format, "content": content}

    @mcp.tool(meta=APP_ONLY_META)
    def app_export_screening_report(
        review_id: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return {
            "format": "csv",
            "filename": f"crivo_screening_report_{review_id}.csv",
            "content": service.export_screening_report(review_id, owner.id, payload),
        }

    @mcp.tool(meta=APP_ONLY_META)
    def app_export_deleted_duplicates(review_id: str) -> dict[str, Any]:
        return {
            "format": "csv",
            "filename": f"crivo_deleted_duplicates_{review_id}.csv",
            "content": service.export_deleted_duplicates(review_id, owner.id),
        }

    @mcp.tool(meta=APP_ONLY_META)
    def app_export_full_audit_log(
        review_id: str, export_format: Literal["json", "csv"] = "json"
    ) -> dict[str, Any]:
        return {
            "format": export_format,
            "filename": f"crivo_audit_log_{review_id}.{export_format}",
            "content": service.export_full_audit_log(
                review_id, owner.id, fmt=export_format
            ),
        }

    @mcp.tool(meta=APP_ONLY_META)
    def app_export_scientific_zip_base64(
        review_id: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        zip_bytes = service.export_scientific_zip(review_id, owner.id, payload)
        return {
            "filename": f"crivo_scientific_package_{review_id}.zip",
            "content_base64": base64.b64encode(zip_bytes).decode("ascii"),
            "size_bytes": len(zip_bytes),
        }

    # -------------------------------------------------------------------------
    # PRISMA-S Reproducibility & Checklist (Subtask 26)
    # -------------------------------------------------------------------------

    @mcp.tool(meta=APP_ONLY_META)
    def app_update_batch_metadata(
        review_id: str, batch_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        return service.update_batch_metadata(
            review_id, owner.id, batch_id, payload
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_prisma_s_checklist(review_id: str) -> list[dict[str, Any]]:
        return [
            item.model_dump()
            for item in service.get_prisma_s_checklist(review_id, owner.id)
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_update_prisma_s_checklist(
        review_id: str, items: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        return [
            item.model_dump()
            for item in service.update_prisma_s_checklist(
                review_id, owner.id, {"items": items}
            )
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_review_progress(review_id: str) -> dict[str, Any]:
        return service.get_review_progress(review_id, owner.id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_ai_config(review_id: str) -> dict[str, Any]:
        return service.get_ai_config(review_id, owner.id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_update_ai_config(review_id: str, config: dict[str, Any]) -> dict[str, Any]:
        return service.update_ai_config(review_id, owner.id, config).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_ai_runs(
        review_id: str,
        task_type: AiTaskType | None = None,
        article_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        return [
            r.model_dump()
            for r in service.list_ai_runs(
                review_id, owner.id, task_type=task_type, article_id=article_id, limit=limit
            )
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_run_ai_analyzer(
        review_id: str,
        article_id: str,
        stage: ScreeningStage = ScreeningStage.TIAB,
    ) -> dict[str, Any]:
        return service.run_ai_analyzer(
            review_id, owner.id, article_id, stage=stage
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_run_ai_reviewer(
        review_id: str,
        stage: ScreeningStage = ScreeningStage.TIAB,
        limit: int = 10,
    ) -> dict[str, Any]:
        return service.run_ai_reviewer(
            review_id, owner.id, stage=stage, limit=limit
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_run_ai_review_articles(
        review_id: str,
        question: str,
        article_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        return service.run_ai_review_articles(
            review_id, owner.id, question=question, article_ids=article_ids
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_run_ai_auto_extraction(review_id: str, article_id: str) -> dict[str, Any]:
        return service.run_ai_auto_extraction(review_id, owner.id, article_id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_ai_extraction_suggestions(
        review_id: str, article_id: str
    ) -> list[dict[str, Any]]:
        return [
            s.model_dump()
            for s in service.list_ai_extraction_suggestions(review_id, owner.id, article_id)
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_decide_ai_extraction_suggestion(
        review_id: str,
        suggestion_id: str,
        action: Literal["accept", "reject"],
        edited_value: Any = None,
    ) -> dict[str, Any]:
        return service.review_ai_extraction_suggestion(
            review_id,
            owner.id,
            suggestion_id,
            action=action,
            edited_value=edited_value,
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_run_ai_help(review_id: str, question: str) -> dict[str, Any]:
        return service.run_ai_help_center(
            review_id, owner.id, question=question
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_user_preferences() -> dict[str, Any]:
        return auth.get_user_preferences(owner.id)

    @mcp.tool(meta=APP_ONLY_META)
    def app_update_user_preferences(preferences: dict[str, Any]) -> dict[str, Any]:
        return auth.update_user_preferences(owner.id, preferences)

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_review_readiness(review_id: str) -> dict[str, Any]:
        return service.get_review_readiness(review_id, owner.id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_enqueue_job(
        review_id: str,
        job_type: BackgroundJobType,
        payload: dict[str, Any] | None = None,
        idempotency_key: str = "",
    ) -> dict[str, Any]:
        return service.enqueue_background_job(
            review_id,
            owner.id,
            {
                "job_type": job_type,
                "payload": payload or {},
                "idempotency_key": idempotency_key,
            },
        ).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_jobs(review_id: str, limit: int = 50) -> list[dict[str, Any]]:
        return [
            j.model_dump()
            for j in service.list_background_jobs(review_id, owner.id, limit=limit)
        ]

    @mcp.tool(meta=APP_ONLY_META)
    def app_get_job(review_id: str, job_id: str) -> dict[str, Any]:
        return service.get_background_job(review_id, owner.id, job_id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_cancel_job(review_id: str, job_id: str) -> dict[str, Any]:
        return service.cancel_background_job(review_id, owner.id, job_id).model_dump()

    @mcp.tool(meta=APP_ONLY_META)
    def app_retry_job(review_id: str, job_id: str) -> dict[str, Any]:
        return service.retry_background_job(review_id, owner.id, job_id).model_dump()

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Crivo SLR FastMCP stdio Server")
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--app-html", default=None)
    args = parser.parse_args()

    settings = CrivoSettings.from_env(data_dir=args.data_dir)
    app_html = Path(args.app_html) if args.app_html else None
    mcp = create_mcp_server(settings=settings, app_html_path=app_html)
    mcp.run()


if __name__ == "__main__":
    main()
