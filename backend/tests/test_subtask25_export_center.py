from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from crivo.api import create_app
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
from crivo.parsers import (
    export_bibtex,
    export_csv,
    export_enw,
    export_ris,
    parse_bibtex,
    parse_enw,
    parse_ris,
)
from crivo.service import CrivoService


@pytest.fixture
def env(tmp_path: Path):
    settings = CrivoSettings.from_env(data_dir=tmp_path / "data")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    owner, _ = auth.bootstrap_defaults()
    peer = auth.register_user(
        UserRegisterRequest(
            username="peer_export",
            email="peer_export@example.com",
            password="StrongPassword123!",
            display_name="Peer Export",
        )
    )
    service = CrivoService(db, settings, auth)
    review = service.create_review(
        owner.id,
        ReviewCreateRequest(
            title="Export Center Review",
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
    return settings, db, auth, service, owner, peer, review.id


def test_ris_bibtex_enw_publication_type_roundtrip(env) -> None:
    _, _, _, service, owner, _, review_id = env

    service.import_articles_direct(
        review_id,
        owner.id,
        source_name="Manual",
        articles=[
            ArticleInput(
                title="Conference Paper on SLR Automation",
                authors=["Silva, Maria"],
                year=2024,
                journal="ICSE 2024",
                publication_type="Conference Paper",
                doi="10.1145/12345.67890",
            ),
            ArticleInput(
                title="Foundations of Evidence Synthesis",
                authors=["Santos, Joao"],
                year=2023,
                journal="Academic Press",
                publication_type="Book",
            ),
            ArticleInput(
                title="Doctoral Thesis on ML Screening",
                authors=["Lima, Ana"],
                year=2022,
                publication_type="Thesis",
            ),
        ],
    )
    records = service.list_articles(review_id, owner.id, limit=50)

    ris_text = export_ris(records)
    assert "TY  - CONF" in ris_text
    assert "TY  - BOOK" in ris_text
    assert "TY  - THES" in ris_text
    ris_parsed, skipped_ris = parse_ris(ris_text)
    assert skipped_ris == 0
    assert {a.publication_type for a in ris_parsed} == {"Conference Paper", "Book", "Thesis"}

    bib_text = export_bibtex(records)
    assert "@inproceedings{" in bib_text
    assert "@book{" in bib_text
    assert "@phdthesis{" in bib_text
    bib_parsed, skipped_bib = parse_bibtex(bib_text)
    assert skipped_bib == 0
    assert {a.publication_type for a in bib_parsed} == {"Conference Paper", "Book", "Thesis"}

    enw_text = export_enw(records)
    assert "%0 Conference Paper" in enw_text
    assert "%0 Book" in enw_text
    enw_parsed, skipped_enw = parse_enw(enw_text)
    assert skipped_enw == 0
    assert {a.publication_type for a in enw_parsed} == {"Conference Paper", "Book", "Thesis"}


def test_csv_formula_injection_and_blind_screening_report_and_zip(env) -> None:
    settings, db, auth, service, owner, peer, review_id = env

    service.import_articles_direct(
        review_id,
        owner.id,
        source_name="PubMed",
        articles=[
            ArticleInput(
                title="=CMD('calc') Unsafe Title",
                abstract="+SUM(A1:A2) abstract",
                authors=["@Attacker, Bob"],
                year=2024,
                doi="10.1000/formula-test",
            ),
            ArticleInput(
                title="Clean Study on Clinical Trials",
                authors=["Doe, Jane"],
                year=2024,
                doi="10.1000/clean-dup",
            ),
            ArticleInput(
                title="Clean Study on Clinical Trials",
                authors=["Doe, Jane"],
                year=2024,
                doi="10.1000/clean-dup",  # exact duplicate DOI + title for dedup test
            ),
        ],
    )

    articles = service.list_articles(review_id, owner.id, limit=50)
    assert len(articles) == 3
    unsafe_art = next(a for a in articles if a.title.startswith("=CMD"))
    first_id = unsafe_art.id

    # CSV formula injection sanitized in export_csv, untouched in DB
    csv_out = export_csv(articles)
    assert "'=CMD('calc')" in csv_out
    assert "'+SUM(A1:A2)" in csv_out
    assert "'@Attacker, Bob" in csv_out
    assert unsafe_art.title == "=CMD('calc') Unsafe Title"

    # Both owner and peer submit screening decisions while Blind Mode is ON
    service.submit_screening_decisions(
        review_id,
        owner.id,
        decisions=[
            ScreeningDecisionInput(
                article_id=first_id,
                stage=ScreeningStage.TIAB,
                decision=DecisionValue.INCLUDE,
                labels=["RCT"],
                notes="-malicious-note",
                evidence_quote="=quote",
                evidence_page=2,
            )
        ],
    )
    service.submit_screening_decisions(
        review_id,
        peer.id,
        decisions=[
            ScreeningDecisionInput(
                article_id=first_id,
                stage=ScreeningStage.TIAB,
                decision=DecisionValue.EXCLUDE,
                exclusion_reason="Wrong population",
                notes="Peer private note",
            )
        ],
    )

    # Under Blind Mode: owner's Screening Report only has owner's row
    blind_report = service.export_screening_report(review_id, owner.id)
    assert "owner" in blind_report
    assert "peer_export" not in blind_report
    assert "Peer private note" not in blind_report
    assert "'-malicious-note" in blind_report
    assert "'=quote" in blind_report

    # Run deduplication + auto-resolve so deleted_duplicates has 1 record
    service.run_deduplication(review_id, owner.id, auto_resolve=True)
    dup_csv = service.export_deleted_duplicates(review_id, owner.id)
    assert "10.1000/clean-dup" in dup_csv
    assert "exact_doi" in dup_csv

    # Turn Blind Mode OFF -> Screening Report shows both reviewers
    service.set_blind_mode(review_id, owner.id, blind_mode=False)
    open_report = service.export_screening_report(review_id, owner.id)
    assert "peer_export" in open_report
    assert "Peer private note" in open_report

    # Full Audit Log has no 100-entry cap
    with db.connect() as conn:
        for i in range(110):
            db.record_audit(
                conn,
                review_id=review_id,
                user_id=owner.id,
                action="test.bulk.event",
                target_type="review",
                target_id=review_id,
                details={"seq": i},
            )
    audit_json = json.loads(service.export_full_audit_log(review_id, owner.id, fmt="json"))
    assert len(audit_json["audit_entries"]) >= 110

    # Scientific ZIP contains all required files
    zip_bytes = service.export_scientific_zip(review_id, owner.id)
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = set(zf.namelist())
        assert {
            "references.ris",
            "references.bib",
            "references.enw",
            "references.csv",
            "screening_report.csv",
            "deleted_duplicates.csv",
            "extraction_matrix.csv",
            "risk_of_bias.csv",
            "audit_log.json",
            "audit_log.csv",
            "manifest.json",
            "README.md",
        }.issubset(names)

    # Background export job endpoint works end-to-end
    app = create_app(settings=settings)
    client = TestClient(app)
    login_resp = client.post(
        "/api/auth/login",
        json={"identifier": "peer_export", "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    job_resp = client.post(
        f"/api/reviews/{review_id}/export-center/jobs",
        json={"scope": "all", "decision_mode": "individual"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert job_resp.status_code == 202
    job_id = job_resp.json()["job_id"]
    status_resp = client.get(
        f"/api/reviews/{review_id}/export-center/jobs/{job_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "completed"
    dl_resp = client.get(
        f"/api/reviews/{review_id}/export-center/jobs/{job_id}/download",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert dl_resp.status_code == 200
    assert len(dl_resp.content) > 100
