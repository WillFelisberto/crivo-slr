"""Unit tests for Subtask 2: Reviews CRUD, Multidisciplinary Protocols (PICO/PICOC/PECO/SPIDER/FREE), RQs, Criteria, Keywords, and Blind Mode."""

from __future__ import annotations

from pathlib import Path

import pytest

from crivo.auth import AuthService, NotFoundError, PermissionDeniedError, ValidationError
from crivo.config import AGENT_USERNAME, CrivoSettings
from crivo.db import Database
from crivo.models import (
    DEFAULT_EXCLUSION_REASONS,
    ProtocolFramework,
    ProtocolUpdateRequest,
    ReviewCreateRequest,
    ReviewMetadataUpdateRequest,
    ReviewRole,
    UserRegisterRequest,
)
from crivo.service import CrivoService


@pytest.fixture
def service_env(tmp_path: Path) -> tuple[CrivoService, AuthService, Database]:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "crivo_subtask2")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    auth.bootstrap_defaults()
    service = CrivoService(db, settings, auth)
    return service, auth, db


def test_review_crud_visibility_and_delete_audit_tombstone(
    service_env: tuple[CrivoService, AuthService, Database],
) -> None:
    service, auth, db = service_env
    owner = auth.get_local_owner()
    agent = auth.get_system_agent()

    collab = auth.register_user(
        UserRegisterRequest(
            username="collab_se",
            email="collab@se.edu",
            display_name="Prof. Collaborator",
            password="Password!123",
        )
    )
    outsider = auth.register_user(
        UserRegisterRequest(
            username="outsider_se",
            email="outsider@se.edu",
            display_name="Dr. Outsider",
            password="Password!123",
        )
    )

    # System AI agent cannot be the primary creator of a review
    with pytest.raises(ValidationError):
        service.create_review(
            agent.id,
            ReviewCreateRequest(title="Invalid Agent Review"),
        )

    created = service.create_review(
        owner.id,
        ReviewCreateRequest(
            title="LLMs in Systematic Literature Reviews",
            description="Kitchenham + PRISMA hybrid SLR",
            framework=ProtocolFramework.PICOC,
        ),
    )
    assert created.blind_mode is True
    assert created.my_role == ReviewRole.OWNER
    assert created.protocol.framework == ProtocolFramework.PICOC
    assert created.protocol.exclusion_reasons == list(DEFAULT_EXCLUSION_REASONS)
    member_usernames = {m.user.username: m.role for m in created.members}
    assert member_usernames[owner.username] == ReviewRole.OWNER
    assert member_usernames[AGENT_USERNAME] == ReviewRole.REVIEWER

    # Visibility scoped to members only
    assert len(service.list_reviews(owner.id)) == 1
    assert len(service.list_reviews(agent.id)) == 1
    assert service.list_reviews(outsider.id) == []
    with pytest.raises(PermissionDeniedError):
        service.get_review(created.id, outsider.id)

    # Collaborator can update metadata; AI Reviewer cannot
    auth.add_review_member(created.id, owner.id, collab.username, ReviewRole.COLLABORATOR)
    updated_meta = service.update_review_metadata(
        created.id,
        collab.id,
        ReviewMetadataUpdateRequest(
            title="LLMs in Automated SLR Screening (2020-2026)",
            description="Updated scope description",
        ),
    )
    assert updated_meta.title == "LLMs in Automated SLR Screening (2020-2026)"
    assert updated_meta.my_role == ReviewRole.COLLABORATOR

    with pytest.raises(PermissionDeniedError):
        service.update_review_metadata(
            created.id,
            agent.id,
            ReviewMetadataUpdateRequest(title="Unauthorized Title"),
        )

    # Collaborator cannot delete review; Owner can
    with pytest.raises(PermissionDeniedError):
        service.delete_review(created.id, collab.id)

    service.delete_review(created.id, owner.id)
    with pytest.raises(NotFoundError):
        service.get_review(created.id, owner.id)

    # Tombstone audit log survives review CASCADE deletion
    global_logs = db.list_audit_logs(limit=20)
    deleted_entries = [e for e in global_logs if e.action == "review.deleted"]
    assert len(deleted_entries) == 1
    assert deleted_entries[0].details["deleted_review_id"] == created.id


def test_blind_mode_strict_owner_only_governance(
    service_env: tuple[CrivoService, AuthService, Database],
) -> None:
    service, auth, db = service_env
    owner = auth.get_local_owner()
    agent = auth.get_system_agent()

    collab = auth.register_user(
        UserRegisterRequest(
            username="collab_blind",
            email="cblind@med.org",
            display_name="Collab",
            password="Password!123",
        )
    )
    reviewer = auth.register_user(
        UserRegisterRequest(
            username="rev_blind",
            email="rblind@med.org",
            display_name="Reviewer",
            password="Password!123",
        )
    )

    review = service.create_review(
        owner.id, ReviewCreateRequest(title="Clinical RCT Meta-Analysis")
    )
    auth.add_review_member(review.id, owner.id, collab.username, ReviewRole.COLLABORATOR)
    auth.add_review_member(review.id, owner.id, reviewer.username, ReviewRole.REVIEWER)

    assert review.blind_mode is True

    # Neither Collaborator, Reviewer, nor Antigravity can unblind the review
    for non_owner_id in (collab.id, reviewer.id, agent.id):
        with pytest.raises(PermissionDeniedError):
            service.set_blind_mode(review.id, non_owner_id, False)

    unblinded = service.set_blind_mode(review.id, owner.id, False)
    assert unblinded.blind_mode is False

    reblinded = service.set_blind_mode(review.id, owner.id, True)
    assert reblinded.blind_mode is True

    logs = db.list_audit_logs(review_id=review.id)
    blind_logs = [entry for entry in logs if entry.action == "review.blind_mode_toggled"]
    assert len(blind_logs) == 2


def test_multidisciplinary_frameworks_rqs_and_criteria_validation(
    service_env: tuple[CrivoService, AuthService, Database],
) -> None:
    service, auth, _ = service_env
    owner = auth.get_local_owner()

    # 1. Start as Health PICO review (shorthand string + structured dict input)
    review = service.create_review(
        owner.id,
        ReviewCreateRequest(
            title="GLP-1 Agonists in Type 2 Diabetes",
            framework=ProtocolFramework.PICO,
            framework_data={
                "population": {
                    "description": "Adults with Type 2 Diabetes Mellitus",
                    "terms": ["Type 2 Diabetes", "T2DM", "t2dm"],
                },
                "intervention": "Semaglutide or Tirzepatide",
                "comparison": "Placebo or standard insulin",
                "outcome": {"description": "HbA1c reduction", "terms": ["HbA1c", "glycemic"]},
            },
            research_questions=[
                {"question": "What is the glycemic efficacy at 52 weeks?", "motivation": "Primary endpoint"},
                {"id": "rq-2", "question": "What is the rate of GI adverse events?"},
            ],
            inclusion_criteria=[
                {"text": "Randomized controlled trials (RCTs)"},
                {"code": "ci-2", "text": "Follow-up >= 24 weeks"},
            ],
            exclusion_criteria=[
                {"text": "Animal or in-vitro studies"},
                {"text": "Case reports or editorials"},
            ],
        ),
    )

    proto = review.protocol
    assert list(proto.framework_data.keys()) == [
        "population",
        "intervention",
        "comparison",
        "outcome",
    ]
    assert proto.framework_data["population"].terms == ["Type 2 Diabetes", "T2DM"]
    assert proto.framework_data["intervention"].description == "Semaglutide or Tirzepatide"
    assert [rq.id for rq in proto.research_questions] == ["RQ-1", "RQ-2"]
    assert [ci.code for ci in proto.inclusion_criteria] == ["CI-1", "CI-2"]
    assert [ce.code for ce in proto.exclusion_criteria] == ["CE-1", "CE-2"]

    # 2. Switch PICO -> PICOC: carries over P/I/C/O and adds 'context'
    picoc = service.update_protocol(
        review.id,
        owner.id,
        ProtocolUpdateRequest(framework=ProtocolFramework.PICOC),
    ).protocol
    assert list(picoc.framework_data.keys()) == [
        "population",
        "intervention",
        "comparison",
        "outcome",
        "context",
    ]
    assert picoc.framework_data["population"].terms == ["Type 2 Diabetes", "T2DM"]

    # 3. Verify PECO, SPIDER, and FREE frameworks
    peco_review = service.create_review(
        owner.id,
        ReviewCreateRequest(title="Air Pollution Cohort", framework=ProtocolFramework.PECO),
    )
    assert "exposure" in peco_review.protocol.framework_data

    spider_review = service.create_review(
        owner.id,
        ReviewCreateRequest(title="Qualitative Nurse Burnout", framework=ProtocolFramework.SPIDER),
    )
    assert list(spider_review.protocol.framework_data.keys()) == [
        "sample",
        "phenomenon_of_interest",
        "design",
        "evaluation",
        "research_type",
    ]

    free_review = service.create_review(
        owner.id,
        ReviewCreateRequest(
            title="Scoping Review on Edge AI",
            framework=ProtocolFramework.FREE,
            framework_data={
                "concept": {"description": "On-device quantized inference", "terms": ["quantization", "tinyml"]},
            },
        ),
    )
    assert free_review.protocol.framework_data["concept"].terms == ["quantization", "tinyml"]

    # 4. Duplicate RQ IDs or overlapping CI/CE codes are rejected cleanly
    with pytest.raises(ValidationError):
        service.update_protocol(
            review.id,
            owner.id,
            ProtocolUpdateRequest(
                research_questions=[
                    {"id": "RQ-1", "question": "First?"},
                    {"id": "rq-1", "question": "Duplicate?"},
                ]
            ),
        )

    with pytest.raises(ValidationError):
        service.update_protocol(
            review.id,
            owner.id,
            ProtocolUpdateRequest(
                inclusion_criteria=[{"code": "C-1", "text": "Include X"}],
                exclusion_criteria=[{"code": "c-1", "text": "Exclude X"}],
            ),
        )


def test_catalog_helpers_and_workbench_highlight_config(
    service_env: tuple[CrivoService, AuthService, Database],
) -> None:
    service, auth, _ = service_env
    owner = auth.get_local_owner()

    review = service.create_review(
        owner.id,
        ReviewCreateRequest(
            title="Workbench Highlight Spec Test",
            framework=ProtocolFramework.PICOC,
            framework_data={
                "population": {"description": "Software engineers", "terms": ["developer", "programmer"]},
                "intervention": {"description": "Coding agents", "terms": ["LLM", "autonomous agent"]},
                "context": {"description": "Industrial repos", "terms": []},
            },
            exclusion_reasons=["Out of scope"],
        ),
    )

    reasons = service.add_exclusion_reason(review.id, owner.id, "Preprint without peer review")
    # Case-insensitive deduplication
    reasons = service.add_exclusion_reason(review.id, owner.id, "out of scope")
    assert reasons == ["Out of scope", "Preprint without peer review"]
    reasons = service.remove_exclusion_reason(review.id, owner.id, "OUT OF SCOPE")
    assert reasons == ["Preprint without peer review"]

    labels = service.add_label_to_catalog(review.id, owner.id, "Empirical RCT")
    labels = service.add_label_to_catalog(review.id, owner.id, "Benchmark")
    assert labels == ["Empirical RCT", "Benchmark"]
    labels = service.remove_label_from_catalog(review.id, owner.id, "empirical rct")
    assert labels == ["Benchmark"]

    inc_kw = service.add_highlight_keyword(
        review.id, owner.id, polarity="include", keyword="systematic review"
    )
    inc_kw = service.add_highlight_keyword(
        review.id, owner.id, polarity="include", keyword="PRISMA"
    )
    exc_kw = service.add_highlight_keyword(
        review.id, owner.id, polarity="exclude", keyword="editorial"
    )
    assert inc_kw == ["systematic review", "PRISMA"]
    assert exc_kw == ["editorial"]

    exc_kw = service.remove_highlight_keyword(
        review.id, owner.id, polarity="exclude", keyword="EDITORIAL"
    )
    assert exc_kw == []

    highlights = service.get_highlight_config(review.id, owner.id)
    assert highlights.framework == ProtocolFramework.PICOC
    assert highlights.include_keywords == ["systematic review", "PRISMA"]
    assert highlights.exclude_keywords == []
    # Only dimensions with non-empty terms appear in highlight dimension groups
    assert [d.key for d in highlights.dimensions] == ["population", "intervention"]
    assert highlights.dimensions[0].color == "purple"
    assert highlights.dimensions[1].color == "blue"
