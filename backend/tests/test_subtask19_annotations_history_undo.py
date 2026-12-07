"""Subtask 19 (Issue #21): Independent annotations, append-only decision history, auditable undo & Blind Mode."""

from __future__ import annotations

import csv
import io
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from crivo.api import create_app
from crivo.auth import AuthService, ConflictError, NotFoundError
from crivo.config import CrivoSettings
from crivo.db import Database, new_id, utc_now_iso
from crivo.mcp_server import create_mcp_server
from crivo.models import (
    ArticleAnnotationInput,
    DecisionValue,
    ReviewCreateRequest,
    ReviewRole,
    ScreeningDecisionInput,
    ScreeningStage,
    UserRegisterRequest,
    WorkbenchFilterParams,
)
from crivo.service import CrivoService


def _setup_service(
    tmp_path: Path, *, blind_mode: bool = True
) -> tuple[Database, AuthService, CrivoService, str, str, str, str]:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "st19")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    owner, _agent = auth.bootstrap_defaults()
    reviewer_b = auth.register_user(
        UserRegisterRequest(
            username="reviewer_b",
            email="revb@lab.org",
            display_name="Reviewer B",
            password="StrongPassword!2026",
        )
    )
    service = CrivoService(db, settings, auth)
    review = service.create_review(
        owner.id,
        ReviewCreateRequest(
            title="Subtask 19 SLR",
            blind_mode=blind_mode,
            required_reviewers=2,
        ),
    )
    auth.add_review_member(review.id, owner.id, "reviewer_b", role=ReviewRole.REVIEWER)
    try:
        auth.add_review_member(review.id, owner.id, "agent:antigravity", role=ReviewRole.REVIEWER)
    except ConflictError:
        pass
    service.import_articles_direct(
        review.id,
        owner.id,
        source_name="Scopus",
        run_dedup=False,
        articles=[
            {
                "title": "AI Screening Randomized Trial",
                "abstract": "We evaluated ML screening precision and recall.",
                "doi": "10.1000/st19.1",
                "year": 2025,
            },
            {
                "title": "Manual Meta Analysis Baseline",
                "abstract": "Baseline manual dual screening without automation.",
                "doi": "10.1000/st19.2",
                "year": 2024,
            },
        ],
    )
    items = service.query_workbench_articles(review.id, owner.id, WorkbenchFilterParams())
    return db, auth, service, review.id, owner.id, reviewer_b.id, items[0].article.id


def test_independent_annotations_without_vote_and_reload(tmp_path: Path) -> None:
    """save_article_annotation persists notes/labels/evidence without inserting into screening_decisions."""
    db, _, service, review_id, owner_id, _, article_id = _setup_service(tmp_path)

    saved = service.save_article_annotation(
        review_id,
        owner_id,
        article_id,
        stage=ScreeningStage.TIAB,
        annotation=ArticleAnnotationInput(
            notes="Promising abstract, verify methodology in full-text.",
            labels=["Priority", "ML-Screening"],
            evidence_quote="evaluated ML screening precision",
            evidence_page=1,
        ),
    )
    assert saved.notes == "Promising abstract, verify methodology in full-text."
    assert saved.labels == ["Priority", "ML-Screening"]
    assert saved.evidence_quote == "evaluated ML screening precision"
    assert saved.evidence_page == 1

    # No row must exist in screening_decisions
    with db.connect() as conn:
        dec_count = conn.execute(
            "SELECT COUNT(*) AS c FROM screening_decisions WHERE article_id = ? AND user_id = ?",
            (article_id, owner_id),
        ).fetchone()["c"]
        assert dec_count == 0

    # Reload via single-article view & paginated workbench preserves my_annotation & visible_labels
    view = service.get_article_screening_view(article_id, owner_id, stage=ScreeningStage.TIAB)
    assert view.my_tiab_decision is None
    assert view.my_annotation is not None
    assert view.my_annotation.notes == "Promising abstract, verify methodology in full-text."
    assert set(view.visible_labels) == {"Priority", "ML-Screening"}

    page = service.query_workbench_paginated(review_id, owner_id, WorkbenchFilterParams())
    match = next(i for i in page.items if i.article.id == article_id)
    assert match.my_tiab_decision is None
    assert match.my_annotation is not None
    assert match.my_annotation.notes == "Promising abstract, verify methodology in full-text."
    assert set(match.visible_labels) == {"Priority", "ML-Screening"}


def test_labels_before_and_after_vote_facets_and_filter_parity(tmp_path: Path) -> None:
    """Labels work before and after voting, drive facets, and match workbench label filters."""
    _, _, service, review_id, owner_id, _, article_id = _setup_service(tmp_path)

    # 1. Add labels before any vote
    service.save_article_annotation(
        review_id,
        owner_id,
        article_id,
        annotation=ArticleAnnotationInput(labels=["RCT", "HighPriority"]),
    )
    facets = service.get_workbench_facets(review_id, owner_id)
    assert facets.labels["RCT"] == 1
    assert facets.labels["HighPriority"] == 1

    filtered = service.query_workbench_paginated(
        review_id, owner_id, WorkbenchFilterParams(label="HighPriority")
    )
    assert filtered.total_count == 1
    assert filtered.items[0].article.id == article_id

    # 2. Remove one label before voting
    service.save_article_annotation(
        review_id,
        owner_id,
        article_id,
        annotation=ArticleAnnotationInput(labels=["RCT"]),
    )
    facets_after_rm = service.get_workbench_facets(review_id, owner_id)
    assert facets_after_rm.labels.get("RCT") == 1
    assert "HighPriority" not in facets_after_rm.labels

    # 3. Vote Include WITHOUT passing labels -> existing annotation label & note stay intact
    service.save_article_annotation(
        review_id,
        owner_id,
        article_id,
        annotation=ArticleAnnotationInput(notes="Pre-vote note"),
    )
    decision = service.submit_screening_decisions(
        review_id,
        owner_id,
        decisions=[ScreeningDecisionInput(article_id=article_id, decision=DecisionValue.INCLUDE)],
    )[0]
    assert decision.decision == DecisionValue.INCLUDE
    assert decision.notes == "Pre-vote note"
    assert decision.labels == ["RCT"]

    # 4. Add a new label after voting via annotation endpoint
    service.save_article_annotation(
        review_id,
        owner_id,
        article_id,
        annotation=ArticleAnnotationInput(labels=["RCT", "PostVoteTag"]),
    )
    view = service.get_article_screening_view(article_id, owner_id)
    assert set(view.visible_labels) == {"RCT", "PostVoteTag"}
    assert (
        service.query_workbench_paginated(
            review_id, owner_id, WorkbenchFilterParams(label="PostVoteTag")
        ).total_count
        == 1
    )


def test_changing_vote_preserves_notes_and_evidence_and_bumps_version(tmp_path: Path) -> None:
    """Switching Include -> Exclude without notes/evidence preserves them and increments version."""
    _, _, service, review_id, owner_id, _, article_id = _setup_service(tmp_path)

    service.save_article_annotation(
        review_id,
        owner_id,
        article_id,
        annotation=ArticleAnnotationInput(
            notes="Keep this careful observation",
            evidence_quote="ML screening precision and recall",
            evidence_page=2,
            labels=["KeepTag"],
        ),
    )

    first = service.submit_screening_decisions(
        review_id,
        owner_id,
        decisions=[
            ScreeningDecisionInput(
                article_id=article_id,
                decision=DecisionValue.INCLUDE,
                criteria_checks={"CI-1": "met"},
            )
        ],
    )[0]
    assert first.version >= 1

    second = service.submit_screening_decisions(
        review_id,
        owner_id,
        decisions=[
            ScreeningDecisionInput(
                article_id=article_id,
                decision=DecisionValue.EXCLUDE,
                exclusion_reason="Population mismatch",
            )
        ],
    )[0]
    assert second.version == first.version + 1
    assert second.decision == DecisionValue.EXCLUDE
    assert second.notes == "Keep this careful observation"
    assert second.evidence_quote == "ML screening precision and recall"
    assert second.evidence_page == 2
    assert second.labels == ["KeepTag"]


def test_append_only_history_and_multi_step_undo_with_consensus_recalc(tmp_path: Path) -> None:
    """3 edits -> 3 history rows; sequential undos restore state, append undo events & recalculate consensus."""
    db, _, service, review_id, owner_id, reviewer_b_id, article_id = _setup_service(
        tmp_path, blind_mode=False
    )

    # Reviewer B votes Include so consensus depends on Owner's vote
    service.submit_screening_decisions(
        review_id,
        reviewer_b_id,
        decisions=[ScreeningDecisionInput(article_id=article_id, decision=DecisionValue.INCLUDE)],
    )

    # Owner Edit 1: Annotation note + label
    service.save_article_annotation(
        review_id,
        owner_id,
        article_id,
        annotation=ArticleAnnotationInput(notes="Step 1 note", labels=["Step1Tag"]),
    )
    # Owner Edit 2: Vote Include (agrees with B -> consensus INCLUDE)
    d1 = service.submit_screening_decisions(
        review_id,
        owner_id,
        decisions=[ScreeningDecisionInput(article_id=article_id, decision=DecisionValue.INCLUDE)],
    )[0]
    assert d1.version >= 1
    assert service.get_article_screening_view(article_id, owner_id).article.consensus_tiab == "include"

    # Owner Edit 3: Change vote to Exclude (conflicts with B -> undecided)
    d2 = service.submit_screening_decisions(
        review_id,
        owner_id,
        decisions=[
            ScreeningDecisionInput(
                article_id=article_id,
                decision=DecisionValue.EXCLUDE,
                exclusion_reason="Wrong outcome",
            )
        ],
    )[0]
    assert d2.version == d1.version + 1
    assert service.get_article_screening_view(article_id, owner_id).article.consensus_tiab == "undecided"

    owner_history = service.get_screening_history(
        review_id, owner_id, article_id=article_id, target_user_id=owner_id
    )
    assert len(owner_history) == 3
    assert [h.action_type for h in owner_history] == ["decision", "decision", "annotation"]

    # Undo #1: reverts Exclude -> Include, appends 'undo' row linking to edit 3, restores consensus INCLUDE
    undo1 = service.undo_last_action(
        review_id, owner_id, article_id, stage=ScreeningStage.TIAB, expected_version=d2.version
    )
    assert undo1.undone_history_id == owner_history[0].id
    assert undo1.restored_decision == DecisionValue.INCLUDE
    assert undo1.current_version == d2.version + 1
    view_after_u1 = service.get_article_screening_view(article_id, owner_id)
    assert view_after_u1.my_tiab_decision is not None
    assert view_after_u1.my_tiab_decision.decision == DecisionValue.INCLUDE
    assert view_after_u1.article.consensus_tiab == "include"

    # History is append-only (now 4 entries: 1 undo + 3 edits)
    history_after_u1 = service.get_screening_history(
        review_id, owner_id, article_id=article_id, target_user_id=owner_id
    )
    assert len(history_after_u1) == 4
    assert history_after_u1[0].action_type == "undo"
    assert history_after_u1[0].undoes_history_id == owner_history[0].id

    # Undo #2: reverts Include -> no decision (back to pre-vote state after Edit 1)
    undo2 = service.undo_last_action(
        review_id, owner_id, article_id, stage=ScreeningStage.TIAB, expected_version=undo1.current_version
    )
    assert undo2.undone_history_id == owner_history[1].id
    assert undo2.restored_decision is None
    view_after_u2 = service.get_article_screening_view(article_id, owner_id)
    assert view_after_u2.my_tiab_decision is None
    assert view_after_u2.article.consensus_tiab == "undecided"
    assert view_after_u2.my_annotation is not None
    assert view_after_u2.my_annotation.notes == "Step 1 note"

    # Undo #3: reverts annotation back to empty annotation
    undo3 = service.undo_last_action(review_id, owner_id, article_id, stage=ScreeningStage.TIAB)
    assert undo3.undone_history_id == owner_history[2].id
    assert undo3.restored_annotation is not None
    assert undo3.restored_annotation.notes == ""
    assert undo3.restored_annotation.labels == []

    # Verify DB retained every append-only row
    with db.connect() as conn:
        total_rows = conn.execute(
            "SELECT COUNT(*) AS c FROM screening_decision_history WHERE article_id = ? AND user_id = ?",
            (article_id, owner_id),
        ).fetchone()["c"]
        assert total_rows == 6  # 3 actions + 3 undo events


def test_optimistic_concurrency_and_reviewer_isolation(tmp_path: Path) -> None:
    """Stale expected_version raises ConflictError; reviewer B cannot undo reviewer A's actions."""
    _, _, service, review_id, owner_id, reviewer_b_id, article_id = _setup_service(
        tmp_path, blind_mode=False
    )

    dec = service.submit_screening_decisions(
        review_id,
        owner_id,
        decisions=[ScreeningDecisionInput(article_id=article_id, decision=DecisionValue.INCLUDE)],
    )[0]
    assert dec.version == 1

    # Stale version check
    with pytest.raises(ConflictError):
        service.undo_last_action(review_id, owner_id, article_id, expected_version=99)

    # Reviewer B has no actions to undo on this article -> isolated from Owner's history
    with pytest.raises(NotFoundError):
        service.undo_last_action(review_id, reviewer_b_id, article_id)

    # Owner's decision remains untouched
    view = service.get_article_screening_view(article_id, owner_id)
    assert view.my_tiab_decision is not None
    assert view.my_tiab_decision.decision == DecisionValue.INCLUDE


async def test_true_blind_mode_rest_and_mcp_enforcement(tmp_path: Path) -> None:
    """With blind_mode=True, neither REST nor MCP leaks peer annotations, votes or history until opened."""
    settings = CrivoSettings.from_env(data_dir=tmp_path / "blind_st19")
    app = create_app(settings=settings)
    client = TestClient(app)

    # Register Owner (user 1) & Reviewer B (user 2)
    reg_a = client.post(
        "/api/auth/register",
        json={
            "username": "alice_owner",
            "email": "alice@lab.org",
            "display_name": "Alice",
            "password": "StrongPassword!2026",
        },
    )
    assert reg_a.status_code == 201
    token_a = reg_a.json()["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}
    user_a_id = reg_a.json()["user"]["id"]

    reg_b = client.post(
        "/api/auth/register",
        json={
            "username": "bob_reviewer",
            "email": "bob@lab.org",
            "display_name": "Bob",
            "password": "StrongPassword!2026",
        },
    )
    assert reg_b.status_code == 201
    token_b = reg_b.json()["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Create review with blind_mode=True and invite Bob
    rev = client.post(
        "/api/reviews",
        headers=headers_a,
        json={"title": "Strict Blind ST19", "blind_mode": True, "required_reviewers": 2},
    )
    assert rev.status_code == 201
    review_id = rev.json()["id"]

    mem_res = client.post(
        f"/api/reviews/{review_id}/members",
        headers=headers_a,
        json={"identifier": "bob_reviewer", "role": "reviewer"},
    )
    assert mem_res.status_code == 201

    imp = client.post(
        f"/api/reviews/{review_id}/import/articles",
        headers=headers_a,
        json={
            "source_name": "OpenAlex",
            "articles": [{"title": "Blind Mode Paper", "doi": "10.1000/bm.1", "abstract": "Text."}],
        },
    )
    assert imp.status_code == 201

    wb_a = client.post(f"/api/reviews/{review_id}/workbench/query", headers=headers_a, json={})
    article_id = wb_a.json()[0]["article"]["id"]

    # Alice saves secret note + label + Exclude vote
    ann_a = client.put(
        f"/api/reviews/{review_id}/articles/{article_id}/annotation",
        headers=headers_a,
        json={"notes": "Alice secret clinical note", "labels": ["AliceSecretLabel"]},
    )
    assert ann_a.status_code == 200
    dec_a = client.post(
        f"/api/reviews/{review_id}/screening/decisions",
        headers=headers_a,
        json={
            "stage": "tiab",
            "decisions": [{"article_id": article_id, "decision": "exclude", "exclusion_reason": "Out of scope"}],
        },
    )
    assert dec_a.status_code == 200

    # REST checks as Bob while blind_mode=True -> ZERO leakage of Alice!
    art_b = client.get(f"/api/articles/{article_id}", headers=headers_b)
    assert art_b.status_code == 200
    art_b_json = art_b.json()
    assert art_b_json["peer_decisions"] == []
    assert art_b_json["peer_annotations"] == []
    assert "AliceSecretLabel" not in art_b_json["visible_labels"]

    wb_b = client.post(f"/api/reviews/{review_id}/workbench/query", headers=headers_b, json={})
    assert wb_b.status_code == 200
    assert wb_b.json()[0]["peer_decisions"] == []
    assert wb_b.json()[0]["peer_annotations"] == []
    assert "AliceSecretLabel" not in wb_b.json()[0]["visible_labels"]

    hist_b = client.get(f"/api/reviews/{review_id}/history", headers=headers_b)
    assert hist_b.status_code == 200
    assert hist_b.json() == []

    # Requesting Alice's history explicitly under Blind Mode must fail (403)
    hist_b_for_a = client.get(
        f"/api/reviews/{review_id}/history",
        headers=headers_b,
        params={"user_id": user_a_id},
    )
    assert hist_b_for_a.status_code == 403

    hist_b_csv = client.get(
        f"/api/reviews/{review_id}/history",
        headers=headers_b,
        params={"export_format": "csv"},
    )
    assert hist_b_csv.status_code == 200
    rows = list(csv.reader(io.StringIO(hist_b_csv.text)))
    assert len(rows) == 1  # header row only, zero peer rows leaked

    # MCP checks: add agent:antigravity if not already added, then run save_article_annotation
    mem_agent = client.post(
        f"/api/reviews/{review_id}/members",
        headers=headers_a,
        json={"identifier": "agent:antigravity", "role": "reviewer"},
    )
    assert mem_agent.status_code in (201, 409)

    mcp = create_mcp_server(settings=settings)
    async with Client(mcp) as mcp_client:
        agent_ann = await mcp_client.call_tool(
            "save_article_annotation",
            {
                "review_id": review_id,
                "article_id": article_id,
                "stage": "tiab",
                "notes": "Agent independent observation",
                "labels": ["AgentTag"],
                "evidence_quote": "Text.",
                "evidence_page": 1,
            },
        )
        assert agent_ann.data["notes"] == "Agent independent observation"

    # Turn Blind Mode OFF -> Bob now sees Alice's and Agent's history, peer annotation, and peer decision
    unblind = client.post(
        f"/api/reviews/{review_id}/blind",
        headers=headers_a,
        json={"blind_mode": False},
    )
    assert unblind.status_code == 200

    art_b_open = client.get(f"/api/articles/{article_id}", headers=headers_b).json()
    assert len(art_b_open["peer_decisions"]) >= 1
    assert any(pa["notes"] == "Alice secret clinical note" for pa in art_b_open["peer_annotations"])
    assert "AliceSecretLabel" in art_b_open["visible_labels"]
    assert "AgentTag" in art_b_open["visible_labels"]

    hist_b_open = client.get(f"/api/reviews/{review_id}/history", headers=headers_b).json()
    assert any(h["user_id"] == user_a_id for h in hist_b_open)
    assert len(hist_b_open) >= 3


async def test_mcp_app_get_history_and_undo_blind_mode(tmp_path: Path) -> None:
    """MCP app_get_history and app_undo_action respect Blind Mode when local Owner runs MCP App."""
    settings = CrivoSettings.from_env(data_dir=tmp_path / "mcp_hist")
    mcp = create_mcp_server(settings=settings)
    auth = AuthService(Database(settings.db_path), settings)
    owner, _ = auth.bootstrap_defaults()

    async with Client(mcp) as mcp_client:
        rev_res = await mcp_client.call_tool(
            "app_create_review",
            {"payload": {"title": "MCP Undo Review", "blind_mode": True}},
        )
        review_id = rev_res.data["id"]
        imp_res = await mcp_client.call_tool(
            "import_articles",
            {
                "review_id": review_id,
                "source_name": "PubMed",
                "articles": [{"title": "MCP Paper", "doi": "10.1000/mcp.1", "abstract": "Evidence snippet."}],
            },
        )
        assert imp_res.data["imported_count"] == 1
        wb_res = await mcp_client.call_tool("app_query_workbench", {"review_id": review_id, "filters": {}})
        article_id = wb_res.data[0]["article"]["id"]

        # Agent annotates and votes (under Blind Mode)
        await mcp_client.call_tool(
            "save_article_annotation",
            {"review_id": review_id, "article_id": article_id, "notes": "Agent private note", "labels": ["AgentHidden"]},
        )
        await mcp_client.call_tool(
            "submit_screening_decisions",
            {
                "review_id": review_id,
                "stage": "tiab",
                "decisions": [{"article_id": article_id, "decision": "include"}],
            },
        )

        # Owner saves annotation & votes via MCP App
        await mcp_client.call_tool(
            "app_save_annotation",
            {
                "review_id": review_id,
                "article_id": article_id,
                "payload": {"notes": "Owner note", "labels": ["OwnerTag"]},
            },
        )
        await mcp_client.call_tool(
            "app_submit_decisions",
            {
                "review_id": review_id,
                "stage": "tiab",
                "decisions": [{"article_id": article_id, "decision": "exclude", "exclusion_reason": "Out of scope"}],
            },
        )

        # While Blind Mode is ON, Owner only sees Owner's history via app_get_history
        hist_blind = await mcp_client.call_tool(
            "app_get_history",
            {"review_id": review_id, "article_id": article_id},
        )
        assert all(entry["user_id"] == owner.id for entry in hist_blind.data)
        assert len(hist_blind.data) == 2

        # Owner undoes via app_undo_action -> only Owner's decision is undone
        undo_res = await mcp_client.call_tool(
            "app_undo_action",
            {"review_id": review_id, "article_id": article_id, "stage": "tiab"},
        )
        assert undo_res.data["restored_decision"] is None
        view_owner = await mcp_client.call_tool("app_get_article_view", {"article_id": article_id})
        assert view_owner.data["my_tiab_decision"] is None

        # When Blind Mode is disabled, Owner sees both Owner and Agent history
        service = CrivoService(Database(settings.db_path), settings, auth)
        service.set_blind_mode(review_id, owner.id, False)
        hist_open = await mcp_client.call_tool(
            "app_get_history",
            {"review_id": review_id, "article_id": article_id},
        )
        user_ids = {entry["user_id"] for entry in hist_open.data}
        assert len(user_ids) == 2


def test_legacy_migration_backfill_and_idempotency(tmp_path: Path) -> None:
    """Migrating a pre-Subtask-19 DB adds version column, backfills article_user_annotations, and is idempotent."""
    db_path = tmp_path / "legacy.db"
    db = Database(db_path)
    db.init_schema()

    auth = AuthService(db, CrivoSettings.from_env(data_dir=tmp_path / "legacy_cfg"))
    owner, _ = auth.bootstrap_defaults()
    service = CrivoService(db, CrivoSettings.from_env(data_dir=tmp_path / "legacy_cfg"), auth)
    review = service.create_review(owner.id, ReviewCreateRequest(title="Legacy Review", blind_mode=False))
    service.import_articles_direct(
        review.id,
        owner.id,
        source_name="PubMed",
        run_dedup=False,
        articles=[{"title": "Old Paper", "doi": "10.1000/old.1", "abstract": "Exact legacy quote"}],
    )
    article_id = service.query_workbench_articles(review.id, owner.id, WorkbenchFilterParams())[0].article.id

    # Downgrade DB to exact pre-Subtask-19 shape: drop new tables and strip version from screening_decisions
    now = utc_now_iso()
    dec_id = new_id()
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = OFF;")
    conn.executescript(
        """
        DROP TABLE IF EXISTS screening_decision_history;
        DROP TABLE IF EXISTS article_user_annotations;
        DROP TABLE IF EXISTS screening_decisions;
        CREATE TABLE screening_decisions (
            id TEXT PRIMARY KEY,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            stage TEXT NOT NULL CHECK (stage IN ('tiab', 'fulltext')),
            decision TEXT NOT NULL CHECK (decision IN ('include', 'exclude', 'maybe')),
            exclusion_reason TEXT,
            criteria_checks TEXT NOT NULL DEFAULT '{}',
            labels TEXT NOT NULL DEFAULT '[]',
            notes TEXT NOT NULL DEFAULT '',
            evidence_quote TEXT NOT NULL DEFAULT '',
            evidence_page INTEGER,
            updated_at TEXT NOT NULL,
            UNIQUE (article_id, user_id, stage)
        );
        """
    )
    conn.execute(
        """
        INSERT INTO screening_decisions (
            id, article_id, review_id, user_id, stage, decision, notes, labels, evidence_quote, evidence_page, updated_at
        ) VALUES (?, ?, ?, ?, 'tiab', 'include', 'Legacy clinical note', '["LegacyTag"]', 'Exact legacy quote', 4, ?)
        """,
        (dec_id, article_id, review.id, owner.id, now),
    )
    conn.commit()
    conn.close()

    # Run init_schema twice -> migrates version column, creates new tables, backfills idempotently
    db.init_schema()
    db.init_schema()

    with db.connect() as c2:
        cols = {row["name"] for row in c2.execute("PRAGMA table_info(screening_decisions)").fetchall()}
        assert "version" in cols
        dec_row = c2.execute("SELECT version FROM screening_decisions WHERE id = ?", (dec_id,)).fetchone()
        assert dec_row["version"] == 1

        ann_rows = c2.execute(
            "SELECT notes, labels, evidence_quote, evidence_page FROM article_user_annotations WHERE article_id = ? AND user_id = ? AND stage = 'tiab'",
            (article_id, owner.id),
        ).fetchall()
        assert len(ann_rows) == 1
        assert ann_rows[0]["notes"] == "Legacy clinical note"
        assert ann_rows[0]["labels"] == '["LegacyTag"]'
        assert ann_rows[0]["evidence_quote"] == "Exact legacy quote"
        assert ann_rows[0]["evidence_page"] == 4
