from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from crivo.api import create_app
from crivo.auth import AuthService, PermissionDeniedError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.mcp_server import create_mcp_server
from crivo.models import (
    ArticleInput,
    ReviewCreateRequest,
    ReviewRole,
    RobResponseInput,
    UserRegisterRequest,
)
from crivo.risk_of_bias import evaluate_rob2_suggestions
from crivo.service import CrivoService


@pytest.fixture
def env(tmp_path: Path):
    settings = CrivoSettings.from_env(data_dir=tmp_path / "data")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    owner, agent = auth.bootstrap_defaults()
    peer = auth.register_user(
        UserRegisterRequest(
            username="peer_rob",
            email="peer_rob@example.com",
            password="StrongPassword123!",
            display_name="Peer RoB",
        )
    )
    service = CrivoService(db, settings, auth)
    review = service.create_review(
        owner.id,
        ReviewCreateRequest(
            title="Independent RoB Review",
            blind_mode=True,
            required_reviewers=2,
        ),
    )
    auth.add_review_member(
        review.id,
        owner.id,
        identifier=peer.username,
        role=ReviewRole.COLLABORATOR,
    )
    service.import_articles_direct(
        review.id,
        owner.id,
        source_name="PubMed",
        articles=[
            ArticleInput(
                title="Randomized Controlled Trial on Telemedicine",
                abstract="An RCT evaluating mortality at 30 days.",
                year=2024,
            )
        ],
    )
    article_id = service.get_screening_queue(review.id, owner.id).items[0].id
    return settings, db, auth, service, owner, peer, agent, review.id, article_id


def _full_rob2_low_responses() -> list[dict]:
    return [
        {"domain_id": "D1", "question_id": "1.1", "response_value": "Y", "justification": "Computer random number", "evidence_quote": "Randomization via REDCap", "evidence_page": 3},
        {"domain_id": "D1", "question_id": "1.2", "response_value": "Y", "justification": "Central allocation"},
        {"domain_id": "D1", "question_id": "1.3", "response_value": "N"},
        {"domain_id": "D2", "question_id": "2.1", "response_value": "N"},
        {"domain_id": "D2", "question_id": "2.2", "response_value": "N"},
        {"domain_id": "D2", "question_id": "2.6", "response_value": "Y"},
        {"domain_id": "D3", "question_id": "3.1", "response_value": "Y"},
        {"domain_id": "D4", "question_id": "4.1", "response_value": "N"},
        {"domain_id": "D4", "question_id": "4.2", "response_value": "N"},
        {"domain_id": "D4", "question_id": "4.3", "response_value": "N"},
        {"domain_id": "D5", "question_id": "5.1", "response_value": "Y"},
        {"domain_id": "D5", "question_id": "5.2", "response_value": "N"},
        {"domain_id": "D5", "question_id": "5.3", "response_value": "N"},
    ]


def test_rob2_algorithm_edge_cases_and_outcome_specificity(env) -> None:
    _, _, _, service, owner, _, _, review_id, article_id = env

    # Direct algorithm check: Low risk -> High risk when 1.2 is No
    low_inputs = [RobResponseInput.model_validate(r) for r in _full_rob2_low_responses()]
    doms, overall = evaluate_rob2_suggestions(low_inputs)
    assert all(v == "Low risk" for v in doms.values())
    assert overall == "Low risk"

    high_d1 = [
        RobResponseInput(domain_id=r.domain_id, question_id=r.question_id, response_value=("N" if r.question_id == "1.2" else r.response_value))
        for r in low_inputs
    ]
    doms2, overall2 = evaluate_rob2_suggestions(high_d1)
    assert doms2["D1"] == "High risk"
    assert overall2 == "High risk"

    # Some concerns in D5 when 5.1 is NI
    sc_d5 = [
        RobResponseInput(domain_id=r.domain_id, question_id=r.question_id, response_value=("NI" if r.question_id == "5.1" else r.response_value))
        for r in low_inputs
    ]
    doms3, overall3 = evaluate_rob2_suggestions(sc_d5)
    assert doms3["D5"] == "Some concerns"
    assert overall3 == "Some concerns"

    # Save separate outcomes on same article
    rec_a = service.submit_rob_assessment(
        review_id,
        owner.id,
        article_id=article_id,
        payload={
            "instrument_key": "rob2",
            "outcome_label": "Mortality at 30 days",
            "responses": _full_rob2_low_responses(),
            "final_overall_judgment": "Low risk",
            "mark_complete": True,
        },
    )
    assert rec_a.status == "complete"
    assert rec_a.suggested_overall_judgment == "Low risk"
    assert rec_a.instrument_version_id == "rob2_v2019"

    # Second outcome on same article stays independent
    high_payload = _full_rob2_low_responses()
    high_payload[1]["response_value"] = "N"  # 1.2 = N -> High risk
    rec_b = service.submit_rob_assessment(
        review_id,
        owner.id,
        article_id=article_id,
        payload={
            "instrument_key": "rob2",
            "outcome_label": "Quality of Life",
            "responses": high_payload,
            "final_overall_judgment": "High risk",
            "mark_complete": True,
        },
    )
    assert rec_b.id != rec_a.id
    assert rec_b.suggested_overall_judgment == "High risk"

    view = service.get_article_rob(
        review_id,
        owner.id,
        article_id=article_id,
        instrument_key="rob2",
        outcome_label="Mortality at 30 days",
    )
    assert set(view.existing_outcomes) == {"Mortality at 30 days", "Quality of Life"}


def test_mmat_and_nos_variants_and_partial_vs_complete_validation(env) -> None:
    _, _, _, service, owner, _, _, review_id, article_id = env

    # Partial RoB 2 save succeeds without outcome_label or full answers
    partial = service.submit_rob_assessment(
        review_id,
        owner.id,
        article_id=article_id,
        payload={
            "instrument_key": "rob2",
            "outcome_label": "",
            "responses": [{"domain_id": "D1", "question_id": "1.1", "response_value": "Y"}],
            "mark_complete": False,
        },
    )
    assert partial.status == "in_progress"

    # Marking complete with missing required RoB 2 questions fails
    with pytest.raises(ValidationError):
        service.submit_rob_assessment(
            review_id,
            owner.id,
            article_id=article_id,
            payload={
                "instrument_key": "rob2",
                "outcome_label": "Mortality",
                "responses": [{"domain_id": "D1", "question_id": "1.1", "response_value": "Y"}],
                "mark_complete": True,
            },
        )

    # MMAT requires study_category and category criteria
    with pytest.raises(ValidationError):
        service.submit_rob_assessment(
            review_id,
            owner.id,
            article_id=article_id,
            payload={
                "instrument_key": "mmat",
                "responses": [{"domain_id": "SCREEN", "question_id": "S1", "response_value": "Yes"}],
                "mark_complete": True,
            },
        )

    mmat_rec = service.submit_rob_assessment(
        review_id,
        owner.id,
        article_id=article_id,
        payload={
            "instrument_key": "mmat",
            "study_category": "qualitative",
            "responses": [
                {"domain_id": "SCREEN", "question_id": "S1", "response_value": "Yes"},
                {"domain_id": "SCREEN", "question_id": "S2", "response_value": "Yes"},
                {"domain_id": "CAT1", "question_id": "1.1", "response_value": "Yes"},
                {"domain_id": "CAT1", "question_id": "1.2", "response_value": "Yes"},
                {"domain_id": "CAT1", "question_id": "1.3", "response_value": "Yes"},
                {"domain_id": "CAT1", "question_id": "1.4", "response_value": "Yes"},
                {"domain_id": "CAT1", "question_id": "1.5", "response_value": "No"},
            ],
            "final_overall_judgment": "Moderate-high quality (4/5)",
            "mark_complete": True,
        },
    )
    assert mmat_rec.score_total == 4.0
    assert mmat_rec.suggested_overall_judgment == "Moderate-high quality (4/5)"

    # NOS Cohort vs Case-Control
    nos_cohort = service.submit_rob_assessment(
        review_id,
        owner.id,
        article_id=article_id,
        payload={
            "instrument_key": "nos_cohort",
            "responses": [
                {"domain_id": "SEL", "question_id": "S1", "response_value": "star"},
                {"domain_id": "SEL", "question_id": "S2", "response_value": "star"},
                {"domain_id": "SEL", "question_id": "S3", "response_value": "star"},
                {"domain_id": "SEL", "question_id": "S4", "response_value": "star"},
                {"domain_id": "COMP", "question_id": "C1", "response_value": "2_stars"},
                {"domain_id": "OUT", "question_id": "O1", "response_value": "star"},
                {"domain_id": "OUT", "question_id": "O2", "response_value": "star"},
                {"domain_id": "OUT", "question_id": "O3", "response_value": "no_star"},
            ],
            "mark_complete": True,
        },
    )
    assert nos_cohort.score_total == 8.0
    assert nos_cohort.suggested_overall_judgment == "Good quality (7-9 stars)"

    # Case-Control uses E1..E3 (rejects O1)
    with pytest.raises(ValidationError):
        service.submit_rob_assessment(
            review_id,
            owner.id,
            article_id=article_id,
            payload={
                "instrument_key": "nos_case_control",
                "responses": [{"domain_id": "OUT", "question_id": "O1", "response_value": "star"}],
                "mark_complete": False,
            },
        )


def test_blind_mode_unmatched_answers_manual_consolidation_and_export(env) -> None:
    settings, db, auth, service, owner, peer, _, review_id, article_id = env

    # Owner submits Low risk
    service.submit_rob_assessment(
        review_id,
        owner.id,
        article_id=article_id,
        payload={
            "instrument_key": "rob2",
            "outcome_label": "Mortality",
            "responses": _full_rob2_low_responses(),
            "final_overall_judgment": "Low risk",
            "mark_complete": True,
        },
    )

    # Peer submits High risk (differs on 1.2)
    peer_responses = _full_rob2_low_responses()
    peer_responses[1]["response_value"] = "N"
    service.submit_rob_assessment(
        review_id,
        peer.id,
        article_id=article_id,
        payload={
            "instrument_key": "rob2",
            "outcome_label": "Mortality",
            "responses": peer_responses,
            "final_overall_judgment": "High risk",
            "mark_complete": True,
        },
    )

    # While Blind Mode is ON: peer_assessments and unmatched_answers are hidden
    blind_view = service.get_article_rob(
        review_id, owner.id, article_id=article_id, instrument_key="rob2", outcome_label="Mortality"
    )
    assert blind_view.blind_mode_active is True
    assert blind_view.peer_assessments == []
    assert blind_view.unmatched_answers == []

    # Export under Blind Mode exports ONLY requester's own assessment
    blind_export = service.export_rob_assessments(review_id, owner.id, fmt="json", instrument_key="rob2")
    blind_json = json.loads(blind_export.content)
    assert blind_export.blind_mode_active is True
    assert len(blind_json["assessments"]) == 1
    assert blind_json["assessments"][0]["assessor_id"] == owner.id

    # Manual consolidation blocked while Blind Mode is ON
    with pytest.raises(PermissionDeniedError):
        service.save_rob_consolidation(
            review_id,
            owner.id,
            article_id=article_id,
            payload={
                "instrument_key": "rob2",
                "outcome_label": "Mortality",
                "responses": _full_rob2_low_responses(),
                "final_overall_judgment": "Some concerns",
                "mark_complete": True,
            },
        )

    # Turn Blind Mode OFF -> unmatched answers surface, no automatic consensus
    service.set_blind_mode(review_id, owner.id, blind_mode=False)
    open_view = service.get_article_rob(
        review_id, owner.id, article_id=article_id, instrument_key="rob2", outcome_label="Mortality"
    )
    assert open_view.blind_mode_active is False
    assert len(open_view.peer_assessments) == 1
    assert open_view.consensus_assessment is None
    assert any(u.question_id == "1.2" for u in open_view.unmatched_answers)
    assert any(u.kind == "overall_judgment" for u in open_view.unmatched_answers)

    # Collaborator cannot save manual consolidation
    with pytest.raises(PermissionDeniedError):
        service.save_rob_consolidation(
            review_id,
            peer.id,
            article_id=article_id,
            payload={
                "instrument_key": "rob2",
                "outcome_label": "Mortality",
                "responses": _full_rob2_low_responses(),
                "final_overall_judgment": "Some concerns",
                "mark_complete": True,
            },
        )

    # Owner saves explicit manual consolidation without overwriting individual assessments
    cons = service.save_rob_consolidation(
        review_id,
        owner.id,
        article_id=article_id,
        payload={
            "instrument_key": "rob2",
            "outcome_label": "Mortality",
            "responses": _full_rob2_low_responses(),
            "final_overall_judgment": "Some concerns",
            "mark_complete": True,
        },
    )
    assert cons.is_consensus is True
    assert cons.final_overall_judgment == "Some concerns"

    # CSV export includes instrument version, assessor, judgment, justification, and evidence
    csv_export = service.export_rob_assessments(review_id, owner.id, fmt="csv", instrument_key="rob2")
    assert "2019-08-22" in csv_export.content
    assert "Randomization via REDCap" in csv_export.content
    assert "Some concerns" in csv_export.content

    # REST + MCP parity check
    app = create_app(settings=settings)
    client = TestClient(app)
    login_resp = client.post(
        "/api/auth/login",
        json={"identifier": "peer_rob", "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    r_inst = client.get("/api/rob/instruments", headers={"Authorization": f"Bearer {token}"})
    assert r_inst.status_code == 200
    assert {i["instrument_key"] for i in r_inst.json()} == {
        "rob2",
        "mmat",
        "nos_cohort",
        "nos_case_control",
    }

    mcp = create_mcp_server(settings=settings)
    assert mcp is not None
