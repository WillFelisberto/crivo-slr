from __future__ import annotations

from pathlib import Path

import pytest

from crivo.auth import AuthService
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.models import (
    ArticleInput,
    DecisionValue,
    ReviewCreateRequest,
    ReviewRole,
    ScreeningDecisionInput,
    ScreeningStage,
    UserRegisterRequest,
)
from crivo.service import CrivoService


@pytest.fixture
def env(tmp_path: Path):
    settings = CrivoSettings.from_env(data_dir=tmp_path / "data")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    owner, _ = auth.bootstrap_defaults()
    collab = auth.register_user(
        UserRegisterRequest(
            username="collab_ov",
            email="collab_ov@example.com",
            password="StrongPassword123!",
            display_name="Collab OV",
        )
    )
    reviewer = auth.register_user(
        UserRegisterRequest(
            username="rev_ov",
            email="rev_ov@example.com",
            password="StrongPassword123!",
            display_name="Reviewer OV",
        )
    )
    service = CrivoService(db, settings, auth)
    review = service.create_review(
        owner.id,
        ReviewCreateRequest(
            title="Overview Metrics Review",
            blind_mode=True,
            required_reviewers=2,
        ),
    )
    auth.add_review_member(review.id, owner.id, identifier=collab.username, role=ReviewRole.COLLABORATOR)
    auth.add_review_member(review.id, owner.id, identifier=reviewer.username, role=ReviewRole.REVIEWER)
    return db, service, owner, collab, reviewer, review.id


def test_overview_aggregations_blind_mode_rbac_and_alerts(env) -> None:
    db, service, owner, collab, reviewer, review_id = env

    # Import 50 articles (corpus benchmark + exact counts)
    service.import_articles_direct(
        review_id,
        owner.id,
        source_name="PubMed",
        articles=[
            ArticleInput(title=f"Overview Study {i}", year=2024)
            for i in range(50)
        ],
    )
    arts = service.list_articles(review_id, owner.id, limit=100)
    assert len(arts) == 50

    # Owner and collab vote on first 2 articles (1 agreement INCLUDE, 1 conflict)
    service.submit_screening_decisions(
        review_id,
        owner.id,
        decisions=[
            ScreeningDecisionInput(article_id=arts[0].id, stage=ScreeningStage.TIAB, decision=DecisionValue.INCLUDE),
            ScreeningDecisionInput(article_id=arts[1].id, stage=ScreeningStage.TIAB, decision=DecisionValue.INCLUDE),
        ],
    )
    service.submit_screening_decisions(
        review_id,
        collab.id,
        decisions=[
            ScreeningDecisionInput(article_id=arts[0].id, stage=ScreeningStage.TIAB, decision=DecisionValue.INCLUDE),
            ScreeningDecisionInput(article_id=arts[1].id, stage=ScreeningStage.TIAB, decision=DecisionValue.EXCLUDE, exclusion_reason="Out of scope"),
        ],
    )

    # Enroll arts[0] in Extraction explicitly and submit an in-progress extraction + RoB draft
    service.enroll_extraction_articles(
        review_id,
        owner.id,
        {"selection": "explicit", "article_ids": [arts[0].id]},
    )
    service.submit_extraction(review_id, owner.id, article_id=arts[0].id, values={"study_design": "RCT"})
    service.submit_rob_assessment(
        review_id,
        owner.id,
        article_id=arts[0].id,
        payload={"instrument_key": "rob2", "outcome_label": "Mortality", "responses": [], "mark_complete": False},
    )

    # Under Blind Mode ON: owner sees ONLY own reviewer row and consensus is not revealed
    blind_rep = service.get_review_progress(review_id, owner.id)
    assert blind_rep.blind_mode is True
    assert blind_rep.total_active_articles == 50
    assert blind_rep.tiab.include == 0
    assert blind_rep.extraction.enrolled == 1
    assert blind_rep.extraction.in_progress == 1
    assert blind_rep.risk_of_bias.in_progress == 1
    assert len(blind_rep.reviewers) == 1
    assert blind_rep.reviewers[0].user_id == owner.id
    assert blind_rep.reviewers[0].estimated_active_minutes >= 2.0
    assert "30 min" in blind_rep.session_time_rule

    # Turn Blind Mode OFF and finalize arts[0] vote -> Owner & Collab see team rows & consensus; Reviewer still sees ONLY own row
    service.set_blind_mode(review_id, owner.id, blind_mode=False)
    service.submit_screening_decisions(
        review_id,
        reviewer.id,
        decisions=[
            ScreeningDecisionInput(article_id=arts[0].id, stage=ScreeningStage.TIAB, decision=DecisionValue.INCLUDE),
        ],
    )
    open_owner = service.get_review_progress(review_id, owner.id)
    assert open_owner.tiab.include == 1
    assert open_owner.tiab.conflicts == 1
    assert open_owner.fulltext_retrieval.missing_pdfs == 1
    assert len(open_owner.reviewers) >= 3
    alert_codes = {a.code for a in open_owner.alerts}
    assert "pending_conflicts" in alert_codes
    assert "missing_pdfs" in alert_codes
    assert "prisma_s_incomplete" in alert_codes

    open_rev = service.get_review_progress(review_id, reviewer.id)
    assert len(open_rev.reviewers) == 1
    assert open_rev.reviewers[0].user_id == reviewer.id
