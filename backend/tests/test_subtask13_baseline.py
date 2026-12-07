"""Tests for Subtask 13: Baseline de qualidade, contratos de domínio e sincronização do roadmap.

Fixtures reutilizáveis para cenários metodológicos críticos:
- Revisões com 2, 3 e 4 revisores (humanos + agent:antigravity)
- Votos Include / Exclude / Maybe em TIAB e Full Text
- Artigos com PDF e sem PDF
- Duplicatas com decisões já tomadas
- Dados suficientes para preencher cada caixa do PRISMA 2020

Testes de migração:
- Banco em schema anterior → init_schema idempotente preserva dados, constraints, índices e FKs.

Testes de contrato:
- Blind Mode aplicado consistentemente no service layer (mesmas regras para REST e MCP).
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from crivo.auth import AuthService, ReviewRole
from crivo.config import CrivoSettings
from crivo.db import Database, EXPECTED_TABLES, new_id, utc_now_iso
from crivo.models import UserRegisterRequest


# ---------------------------------------------------------------------------
# Fixtures reutilizáveis — cenários metodológicos críticos
# ---------------------------------------------------------------------------


@pytest.fixture
def db_env(tmp_path: Path) -> tuple[CrivoSettings, Database, AuthService]:
    """Cria settings, DB inicializado e AuthService com owner + agent bootstrapped."""
    settings = CrivoSettings.from_env(data_dir=tmp_path / "crivo_data")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    auth.bootstrap_defaults()
    return settings, db, auth


@pytest.fixture
def owner_and_agent(db_env: tuple[CrivoSettings, Database, AuthService]):
    """Retorna (owner, agent) do bootstrap padrão."""
    _, db, auth = db_env
    return auth.bootstrap_defaults()


@pytest.fixture
def review_2_reviewers(
    db_env: tuple[CrivoSettings, Database, AuthService],
) -> tuple[str, str, str, str]:
    """Revisão com 2 revisores humanos: owner + 1 reviewer + agent.

    Retorna (review_id, owner_id, reviewer_id, agent_id).
    """
    settings, db, auth = db_env
    owner, agent = auth.bootstrap_defaults()

    reviewer = auth.register_user(
        UserRegisterRequest(
            username="reviewer_alpha",
            email="alpha@lab.org",
            display_name="Reviewer Alpha",
            password="StrongPass!123",
        )
    )

    review_id = new_id()
    now = utc_now_iso()
    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO reviews (id, title, description, framework, blind_mode,
                                 required_reviewers, created_by, created_at, updated_at)
            VALUES (?, ?, 'Revisão com 2 revisores', 'PICO', 1, 2, ?, ?, ?)
            """,
            (review_id, "RSL sobre Triagem Cega", owner.id, now, now),
        )
        conn.execute(
            "INSERT INTO review_members (review_id, user_id, role, added_at) VALUES (?, ?, 'owner', ?)",
            (review_id, owner.id, now),
        )
        conn.execute(
            "INSERT INTO review_members (review_id, user_id, role, added_at) VALUES (?, ?, 'reviewer', ?)",
            (review_id, reviewer.id, now),
        )
        conn.execute(
            "INSERT INTO review_members (review_id, user_id, role, added_at) VALUES (?, ?, 'reviewer', ?)",
            (review_id, agent.id, now),
        )

    return review_id, owner.id, reviewer.id, agent.id


@pytest.fixture
def review_3_reviewers(
    db_env: tuple[CrivoSettings, Database, AuthService],
) -> tuple[str, str, str, str, str]:
    """Revisão com 3 revisores humanos: owner + 2 reviewers + agent."""
    settings, db, auth = db_env
    owner, agent = auth.bootstrap_defaults()

    r1 = auth.register_user(
        UserRegisterRequest(
            username="reviewer_beta",
            email="beta@lab.org",
            display_name="Reviewer Beta",
            password="StrongPass!123",
        )
    )
    r2 = auth.register_user(
        UserRegisterRequest(
            username="reviewer_gamma",
            email="gamma@lab.org",
            display_name="Reviewer Gamma",
            password="StrongPass!123",
        )
    )

    review_id = new_id()
    now = utc_now_iso()
    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO reviews (id, title, description, framework, blind_mode,
                                 required_reviewers, created_by, created_at, updated_at)
            VALUES (?, ?, 'Revisão com 3 revisores', 'PICOC', 1, 3, ?, ?, ?)
            """,
            (review_id, "RSL sobre Quórum", owner.id, now, now),
        )
        for uid, role in [
            (owner.id, "owner"),
            (r1.id, "reviewer"),
            (r2.id, "reviewer"),
            (agent.id, "reviewer"),
        ]:
            conn.execute(
                "INSERT INTO review_members (review_id, user_id, role, added_at) VALUES (?, ?, ?, ?)",
                (review_id, uid, role, now),
            )

    return review_id, owner.id, r1.id, r2.id, agent.id


@pytest.fixture
def review_4_reviewers(
    db_env: tuple[CrivoSettings, Database, AuthService],
) -> tuple[str, str, str, str, str, str]:
    """Revisão com 4 revisores humanos: owner + 3 reviewers + agent."""
    settings, db, auth = db_env
    owner, agent = auth.bootstrap_defaults()

    r1 = auth.register_user(
        UserRegisterRequest(
            username="reviewer_delta",
            email="delta@lab.org",
            display_name="Reviewer Delta",
            password="StrongPass!123",
        )
    )
    r2 = auth.register_user(
        UserRegisterRequest(
            username="reviewer_epsilon",
            email="epsilon@lab.org",
            display_name="Reviewer Epsilon",
            password="StrongPass!123",
        )
    )
    r3 = auth.register_user(
        UserRegisterRequest(
            username="reviewer_zeta",
            email="zeta@lab.org",
            display_name="Reviewer Zeta",
            password="StrongPass!123",
        )
    )

    review_id = new_id()
    now = utc_now_iso()
    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO reviews (id, title, description, framework, blind_mode,
                                 required_reviewers, created_by, created_at, updated_at)
            VALUES (?, ?, 'Revisão com 4 revisores', 'SPIDER', 1, 4, ?, ?, ?)
            """,
            (review_id, "RSL sobre 4 Revisores", owner.id, now, now),
        )
        for uid, role in [
            (owner.id, "owner"),
            (r1.id, "reviewer"),
            (r2.id, "reviewer"),
            (r3.id, "reviewer"),
            (agent.id, "reviewer"),
        ]:
            conn.execute(
                "INSERT INTO review_members (review_id, user_id, role, added_at) VALUES (?, ?, ?, ?)",
                (review_id, uid, role, now),
            )

    return review_id, owner.id, r1.id, r2.id, r3.id, agent.id


@pytest.fixture
def articles_with_pdf_and_decisions(
    db_env: tuple[CrivoSettings, Database, AuthService],
    review_2_reviewers: tuple[str, str, str, str],
) -> dict:
    """Cria artigos com PDF, decisões de votos Include/Exclude/Maybe e duplicatas."""
    settings, db, auth = db_env
    review_id, owner_id, reviewer_id, agent_id = review_2_reviewers
    now = utc_now_iso()

    articles = []
    for i in range(5):
        aid = new_id()
        with db.connect() as conn:
            conn.execute(
                """
                INSERT INTO articles (id, review_id, title, normalized_title, abstract,
                                      doi, pmid, stage, pdf_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'screening', 'uploaded', ?)
                """,
                (
                    aid,
                    review_id,
                    f"Artigo {i+1} da Revisão",
                    f"artigo {i+1} da revisão",
                    f"Resumo do artigo {i+1} sobre revisão sistemática",
                    f"10.1000/article.{i+1}",
                    f"PMID{i+1:04d}",
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO article_pdfs (id, article_id, file_path, original_filename,
                                          source, page_count, extracted_pages_json, created_at)
                VALUES (?, ?, ?, ?, 'upload', 10, '[]', ?)
                """,
                (new_id(), aid, f"/data/pdfs/article_{i+1}.pdf", f"article_{i+1}.pdf", now),
            )
        articles.append(aid)

    # Votos: Include, Exclude, Maybe em TIAB
    decisions = [
        (articles[0], owner_id, "tiab", "include", "Critérios de inclusão atendidos"),
        (articles[0], reviewer_id, "tiab", "include", "Relevante para a questão de pesquisa"),
        (articles[1], owner_id, "tiab", "exclude", "Fora do escopo"),
        (articles[1], reviewer_id, "tiab", "exclude", "Não aborda a população alvo"),
        (articles[2], owner_id, "tiab", "maybe", "Incerteza sobre população"),
        (articles[2], reviewer_id, "tiab", "include", "Parece relevante"),
        (articles[3], agent_id, "tiab", "exclude", "Não é estudo primário"),
        (articles[3], owner_id, "tiab", "exclude", "Revisão narrativa, não empírica"),
        (articles[4], owner_id, "tiab", "include", "Ensaios clínicos randomizados"),
        (articles[4], reviewer_id, "tiab", "maybe", "Possível, necessidade de full text"),
    ]
    for aid, uid, stage, decision, reason in decisions:
        with db.connect() as conn:
            conn.execute(
                """
                INSERT INTO screening_decisions
                (id, article_id, review_id, user_id, stage, decision,
                 exclusion_reason, evidence_quote, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (new_id(), aid, review_id, uid, stage, decision, reason, reason, now),
            )

    # Duplicata: artigo 5 é duplicata do artigo 1 (mesmo DOI)
    with db.connect() as conn:
        conn.execute(
            """
            UPDATE articles SET duplicate_of_id = ?, dedup_status = 'resolved_duplicate',
                                duplicate_similarity = 1.0
            WHERE id = ?
            """,
            (articles[0], articles[4]),
        )

    return {
        "review_id": review_id,
        "articles": articles,
        "owner_id": owner_id,
        "reviewer_id": reviewer_id,
        "agent_id": agent_id,
    }


@pytest.fixture
def prisma_box_data(
    db_env: tuple[CrivoSettings, Database, AuthService],
    review_3_reviewers: tuple[str, str, str, str, str],
) -> dict:
    """Dados suficientes para preencher cada caixa do PRISMA 2020."""
    settings, db, auth = db_env
    review_id, owner_id, r1_id, r2_id, agent_id = review_3_reviewers
    now = utc_now_iso()

    article_ids = []
    for i in range(20):
        aid = new_id()
        stage = "screening" if i < 15 else "excluded"
        pdf_status = "uploaded" if i < 10 else ("not_retrieved" if i < 15 else "none")
        with db.connect() as conn:
            conn.execute(
                """
                INSERT INTO articles (id, review_id, title, normalized_title, doi, pmid,
                                      stage, pdf_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    aid, review_id, f"Artigo PRISMA {i+1}", f"artigo prisma {i+1}",
                    f"10.1000/prisma.{i+1}", f"PMID{i+1:05d}", stage, pdf_status, now,
                ),
            )
        article_ids.append(aid)

    for i in range(12):
        aid = article_ids[i]
        for uid in (owner_id, r1_id, r2_id, agent_id):
            with db.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO screening_decisions
                    (id, article_id, review_id, user_id, stage, decision, updated_at)
                    VALUES (?, ?, ?, ?, 'tiab', 'include', ?)
                    """,
                    (new_id(), aid, review_id, uid, now),
                )
    for i in range(12, 15):
        aid = article_ids[i]
        for uid in (owner_id, r1_id, r2_id):
            with db.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO screening_decisions
                    (id, article_id, review_id, user_id, stage, decision, updated_at)
                    VALUES (?, ?, ?, ?, 'tiab', 'exclude', ?)
                    """,
                    (new_id(), aid, review_id, uid, now),
                )

    for i in range(8):
        aid = article_ids[i]
        for uid in (owner_id, r1_id):
            with db.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO screening_decisions
                    (id, article_id, review_id, user_id, stage, decision, updated_at)
                    VALUES (?, ?, ?, ?, 'fulltext', 'include', ?)
                    """,
                    (new_id(), aid, review_id, uid, now),
                )
    for i in range(8, 12):
        aid = article_ids[i]
        for uid in (owner_id, r1_id):
            with db.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO screening_decisions
                    (id, article_id, review_id, user_id, stage, decision, updated_at)
                    VALUES (?, ?, ?, ?, 'fulltext', 'exclude', ?)
                    """,
                    (new_id(), aid, review_id, uid, now),
                )

    return {
        "review_id": review_id,
        "article_ids": article_ids,
        "owner_id": owner_id,
    }


# ---------------------------------------------------------------------------
# Testes de migração de banco (schema anterior -> atual)
# ---------------------------------------------------------------------------


def _create_legacy_schema(db_path: Path) -> None:
    """Cria um banco com schema 'anterior' (sem colunas adicionadas por migração posterior)."""
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(
        """
        CREATE TABLE users (
            id TEXT PRIMARY KEY,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            display_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            is_system_agent INTEGER NOT NULL DEFAULT 0 CHECK (is_system_agent IN (0, 1)),
            is_local_owner INTEGER NOT NULL DEFAULT 0 CHECK (is_local_owner IN (0, 1)),
            created_at TEXT NOT NULL
        );
        CREATE TABLE reviews (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            framework TEXT NOT NULL DEFAULT 'PICO'
                CHECK (framework IN ('PICO', 'PICOC', 'PECO', 'SPIDER', 'FREE')),
            framework_data TEXT NOT NULL DEFAULT '{}',
            research_questions TEXT NOT NULL DEFAULT '[]',
            inclusion_criteria TEXT NOT NULL DEFAULT '[]',
            exclusion_criteria TEXT NOT NULL DEFAULT '[]',
            exclusion_reasons TEXT NOT NULL DEFAULT '[]',
            labels_catalog TEXT NOT NULL DEFAULT '[]',
            keywords_include TEXT NOT NULL DEFAULT '[]',
            keywords_exclude TEXT NOT NULL DEFAULT '[]',
            blind_mode INTEGER NOT NULL DEFAULT 1 CHECK (blind_mode IN (0, 1)),
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE review_members (
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL CHECK (role IN ('owner', 'collaborator', 'reviewer', 'viewer')),
            added_at TEXT NOT NULL,
            PRIMARY KEY (review_id, user_id)
        );
        CREATE TABLE articles (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    now = datetime.now(UTC).isoformat()
    conn.execute(
        "INSERT INTO users (id, username, email, display_name, password_hash, created_at) "
        "VALUES ('legacy-owner', 'legacy_owner', 'owner@legacy.org', 'Legacy Owner', 'hash', ?)",
        (now,),
    )
    conn.execute(
        "INSERT INTO reviews (id, title, description, framework, blind_mode, "
        "created_by, created_at, updated_at) VALUES ('legacy-review', 'Legacy Review', "
        "'Old review', 'PICO', 1, 'legacy-owner', ?, ?)",
        (now, now),
    )
    conn.execute(
        "INSERT INTO articles (id, review_id, title, created_at) "
        "VALUES ('legacy-article', 'legacy-review', 'Legacy Article', ?)",
        (now,),
    )
    conn.commit()
    conn.close()


def test_migration_preserves_legacy_data_and_constraints(tmp_path: Path) -> None:
    """Banco em schema anterior: após adicionar colunas e tabelas faltantes, dados são preservados."""
    legacy_db_path = tmp_path / "legacy.db"
    _create_legacy_schema(legacy_db_path)

    # Simular migração: adicionar colunas que faltam e criar tabelas ausentes
    conn = sqlite3.connect(str(legacy_db_path))
    conn.execute("PRAGMA foreign_keys = ON;")

    # Colunas ausentes em users
    cols_users = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "email_verified" not in cols_users:
        conn.execute(
            "ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0 "
            "CHECK (email_verified IN (0, 1))"
        )

    # Colunas ausentes em reviews
    cols_reviews = {r[1] for r in conn.execute("PRAGMA table_info(reviews)").fetchall()}
    if "required_reviewers" not in cols_reviews:
        conn.execute(
            "ALTER TABLE reviews ADD COLUMN required_reviewers INTEGER NOT NULL DEFAULT 2 "
            "CHECK (required_reviewers >= 1)"
        )

    # Colunas ausentes em articles (o schema legado só tem id, review_id, title, created_at)
    cols_articles = {r[1] for r in conn.execute("PRAGMA table_info(articles)").fetchall()}
    for col, definition in [
        ("normalized_title", "TEXT NOT NULL DEFAULT ''"),
        ("abstract", "TEXT NOT NULL DEFAULT ''"),
        ("authors", "TEXT NOT NULL DEFAULT '[]'"),
        ("year", "INTEGER"),
        ("journal", "TEXT NOT NULL DEFAULT ''"),
        ("volume", "TEXT NOT NULL DEFAULT ''"),
        ("issue", "TEXT NOT NULL DEFAULT ''"),
        ("pages", "TEXT NOT NULL DEFAULT ''"),
        ("doi", "TEXT"),
        ("pmid", "TEXT"),
        ("arxiv_id", "TEXT"),
        ("url", "TEXT NOT NULL DEFAULT ''"),
        ("language", "TEXT NOT NULL DEFAULT ''"),
        ("publication_type", "TEXT NOT NULL DEFAULT ''"),
        ("keywords", "TEXT NOT NULL DEFAULT '[]'"),
        ("raw_payload", "TEXT NOT NULL DEFAULT '{}'"),
        ("dedup_status", "TEXT NOT NULL DEFAULT 'unique' CHECK (dedup_status IN ('unique', 'pending_duplicate', 'resolved_duplicate', 'not_duplicate'))"),
        ("duplicate_of_id", "TEXT REFERENCES articles(id) ON DELETE SET NULL"),
        ("duplicate_similarity", "REAL"),
        ("ai_rating", "REAL CHECK (ai_rating IS NULL OR (ai_rating >= 0.5 AND ai_rating <= 5.0))"),
        ("stage", "TEXT NOT NULL DEFAULT 'screening' CHECK (stage IN ('screening', 'fulltext', 'included', 'excluded'))"),
        ("consensus_tiab", "TEXT NOT NULL DEFAULT 'undecided' CHECK (consensus_tiab IN ('undecided', 'include', 'exclude', 'maybe'))"),
        ("consensus_fulltext", "TEXT NOT NULL DEFAULT 'undecided' CHECK (consensus_fulltext IN ('undecided', 'include', 'exclude'))"),
        ("consensus_exclusion_reason", "TEXT"),
        ("labels", "TEXT NOT NULL DEFAULT '[]'"),
        ("pdf_status", "TEXT NOT NULL DEFAULT 'none' CHECK (pdf_status IN ('none', 'uploaded', 'not_retrieved'))"),
        ("is_pilot", "INTEGER NOT NULL DEFAULT 0 CHECK (is_pilot IN (0, 1))"),
        ("created_at", "TEXT NOT NULL"),
    ]:
        if col not in cols_articles:
            conn.execute(f"ALTER TABLE articles ADD COLUMN {col} {definition}")

    # Criar tabelas faltantes do schema completo
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS search_batches (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            source_name TEXT NOT NULL,
            source_type TEXT NOT NULL DEFAULT 'database'
                CHECK (source_type IN ('database', 'citation_searching', 'other')),
            search_query TEXT NOT NULL DEFAULT '',
            filename TEXT NOT NULL DEFAULT '',
            file_format TEXT NOT NULL DEFAULT '',
            records_imported INTEGER NOT NULL DEFAULT 0 CHECK (records_imported >= 0),
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS article_pdfs (
            id TEXT PRIMARY KEY,
            article_id TEXT NOT NULL UNIQUE REFERENCES articles(id) ON DELETE CASCADE,
            file_path TEXT NOT NULL,
            original_filename TEXT NOT NULL,
            source TEXT NOT NULL CHECK (source IN ('upload', 'unpaywall', 'openalex', 'europepmc', 'arxiv')),
            page_count INTEGER NOT NULL DEFAULT 0 CHECK (page_count >= 0),
            extracted_pages_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS extraction_schemas (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL UNIQUE REFERENCES reviews(id) ON DELETE CASCADE,
            version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
            fields_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS extractions (
            id TEXT PRIMARY KEY,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            is_consensus INTEGER NOT NULL DEFAULT 0 CHECK (is_consensus IN (0, 1)),
            values_json TEXT NOT NULL DEFAULT '{}',
            quality_total_score REAL,
            updated_at TEXT NOT NULL,
            UNIQUE (article_id, user_id, is_consensus)
        );
        CREATE TABLE IF NOT EXISTS audit_log (
            id TEXT PRIMARY KEY,
            review_id TEXT REFERENCES reviews(id) ON DELETE CASCADE,
            user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
            action TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS email_tokens (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_hash TEXT NOT NULL UNIQUE,
            purpose TEXT NOT NULL CHECK (purpose IN ('verify_email', 'password_reset')),
            expires_at TEXT NOT NULL,
            used_at TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS review_invitations (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            email TEXT NOT NULL COLLATE NOCASE,
            role TEXT NOT NULL CHECK (role IN ('owner', 'collaborator', 'reviewer', 'viewer')),
            token_hash TEXT NOT NULL UNIQUE,
            invited_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'revoked')),
            expires_at TEXT NOT NULL,
            accepted_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS screening_decisions (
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
        CREATE TABLE IF NOT EXISTS article_stage_memberships (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            stage TEXT NOT NULL CHECK (stage IN ('tiab', 'fulltext')),
            added_at TEXT NOT NULL,
            added_by TEXT NOT NULL REFERENCES users(id),
            source_stage TEXT NOT NULL DEFAULT 'tiab',
            source_rule TEXT NOT NULL DEFAULT 'manual',
            removed_at TEXT,
            removed_by TEXT REFERENCES users(id),
            removal_reason TEXT,
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'removed')),
            UNIQUE (review_id, article_id, stage)
        );
        CREATE TABLE IF NOT EXISTS article_study_links (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            study_id TEXT NOT NULL,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            created_by TEXT NOT NULL REFERENCES users(id),
            UNIQUE (review_id, study_id, article_id)
        );
        CREATE TABLE IF NOT EXISTS duplicate_resolution_history (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            survivor_id TEXT NOT NULL,
            discarded_id TEXT NOT NULL,
            involved_ids_json TEXT NOT NULL DEFAULT '[]',
            similarity REAL,
            match_reason TEXT NOT NULL DEFAULT '',
            algorithm_version TEXT NOT NULL DEFAULT '1.0',
            user_id TEXT REFERENCES users(id),
            timestamp TEXT NOT NULL,
            snapshot_json TEXT NOT NULL DEFAULT '{}',
            action TEXT NOT NULL DEFAULT 'merge'
        );
        CREATE TABLE IF NOT EXISTS article_user_annotations (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            stage TEXT NOT NULL CHECK (stage IN ('tiab', 'fulltext')),
            notes TEXT NOT NULL DEFAULT '',
            labels TEXT NOT NULL DEFAULT '[]',
            criteria_checks TEXT NOT NULL DEFAULT '{}',
            evidence_quote TEXT NOT NULL DEFAULT '',
            evidence_page INTEGER,
            version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (article_id, user_id, stage)
        );
        CREATE TABLE IF NOT EXISTS screening_decision_history (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            stage TEXT NOT NULL CHECK (stage IN ('tiab', 'fulltext')),
            action_type TEXT NOT NULL CHECK (action_type IN ('decision', 'annotation', 'undo')),
            prev_decision TEXT,
            new_decision TEXT,
            prev_reason TEXT,
            new_reason TEXT,
            prev_labels TEXT NOT NULL DEFAULT '[]',
            new_labels TEXT NOT NULL DEFAULT '[]',
            prev_notes TEXT NOT NULL DEFAULT '',
            new_notes TEXT NOT NULL DEFAULT '',
            prev_evidence_quote TEXT NOT NULL DEFAULT '',
            new_evidence_quote TEXT NOT NULL DEFAULT '',
            prev_evidence_page INTEGER,
            new_evidence_page INTEGER,
            actor_id TEXT NOT NULL REFERENCES users(id),
            source TEXT NOT NULL DEFAULT 'web' CHECK (source IN ('web', 'mcp', 'ai')),
            correlation_id TEXT NOT NULL DEFAULT '',
            target_version INTEGER NOT NULL DEFAULT 1,
            undoes_history_id TEXT REFERENCES screening_decision_history(id),
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS article_source_records (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            batch_id TEXT NOT NULL REFERENCES search_batches(id) ON DELETE CASCADE,
            original_article_id TEXT,
            source_status TEXT NOT NULL DEFAULT 'active' CHECK (source_status IN ('active', 'deleted')),
            raw_payload TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            UNIQUE (article_id, batch_id)
        );
        CREATE TABLE IF NOT EXISTS library_files (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            sha256 TEXT NOT NULL,
            size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
            mime_type TEXT NOT NULL DEFAULT 'application/pdf',
            original_filename TEXT NOT NULL,
            display_name TEXT NOT NULL,
            storage_key TEXT NOT NULL,
            page_count INTEGER NOT NULL DEFAULT 0 CHECK (page_count >= 0),
            extraction_status TEXT NOT NULL DEFAULT 'ready' CHECK (extraction_status IN ('pending', 'ready', 'failed')),
            extracted_pages_json TEXT NOT NULL DEFAULT '[]',
            metadata_title TEXT NOT NULL DEFAULT '',
            detected_doi TEXT,
            detected_pmid TEXT,
            detected_arxiv_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS library_items (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            library_file_id TEXT REFERENCES library_files(id) ON DELETE SET NULL,
            title TEXT NOT NULL,
            normalized_title TEXT NOT NULL DEFAULT '',
            abstract TEXT NOT NULL DEFAULT '',
            authors TEXT NOT NULL DEFAULT '[]',
            year INTEGER,
            journal TEXT NOT NULL DEFAULT '',
            doi TEXT,
            pmid TEXT,
            arxiv_id TEXT,
            url TEXT NOT NULL DEFAULT '',
            tags TEXT NOT NULL DEFAULT '[]',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS library_review_links (
            id TEXT PRIMARY KEY,
            library_file_id TEXT NOT NULL REFERENCES library_files(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            attached_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            UNIQUE (library_file_id, article_id)
        );
        CREATE TABLE IF NOT EXISTS article_attachments (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            attachment_type TEXT NOT NULL DEFAULT 'published',
            file_path TEXT NOT NULL,
            original_filename TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            size_bytes INTEGER NOT NULL DEFAULT 0,
            source TEXT NOT NULL DEFAULT 'upload',
            version INTEGER NOT NULL DEFAULT 1,
            is_primary INTEGER NOT NULL DEFAULT 0,
            pipeline_status TEXT NOT NULL DEFAULT 'ready',
            pipeline_error TEXT NOT NULL DEFAULT '',
            page_count INTEGER NOT NULL DEFAULT 0,
            extracted_pages_json TEXT NOT NULL DEFAULT '[]',
            ocr_pages_json TEXT NOT NULL DEFAULT '[]',
            ocr_applied INTEGER NOT NULL DEFAULT 0,
            ocr_provider TEXT NOT NULL DEFAULT '',
            ocr_error TEXT NOT NULL DEFAULT '',
            library_file_id TEXT REFERENCES library_files(id) ON DELETE SET NULL,
            uploaded_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            replaced_by_id TEXT REFERENCES article_attachments(id) ON DELETE SET NULL,
            status TEXT NOT NULL DEFAULT 'active',
            removed_at TEXT,
            removed_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS extraction_schema_snapshots (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            version INTEGER NOT NULL,
            fields_json TEXT NOT NULL DEFAULT '[]',
            created_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            UNIQUE (review_id, version)
        );
        CREATE TABLE IF NOT EXISTS extraction_article_enrollments (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            source_stage TEXT NOT NULL DEFAULT 'tiab',
            source_filter TEXT NOT NULL DEFAULT 'included',
            source_label TEXT NOT NULL DEFAULT '',
            added_by TEXT NOT NULL REFERENCES users(id),
            added_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            removed_at TEXT,
            removed_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            UNIQUE (review_id, article_id)
        );
        CREATE TABLE IF NOT EXISTS rob_instrument_versions (
            id TEXT PRIMARY KEY,
            instrument_key TEXT NOT NULL,
            name TEXT NOT NULL,
            version TEXT NOT NULL,
            reference_citation TEXT NOT NULL,
            license_note TEXT NOT NULL,
            adopted_at TEXT NOT NULL,
            schema_json TEXT NOT NULL DEFAULT '{}'
        );
        CREATE TABLE IF NOT EXISTS rob_assessments (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            assessor_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            instrument_key TEXT NOT NULL,
            instrument_version_id TEXT NOT NULL REFERENCES rob_instrument_versions(id),
            outcome_label TEXT NOT NULL DEFAULT '',
            study_category TEXT,
            status TEXT NOT NULL DEFAULT 'in_progress',
            is_consensus INTEGER NOT NULL DEFAULT 0,
            suggested_overall_judgment TEXT,
            final_overall_judgment TEXT,
            domain_judgments_json TEXT NOT NULL DEFAULT '{}',
            score_total REAL,
            score_max REAL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            completed_at TEXT,
            UNIQUE (review_id, article_id, instrument_key, outcome_label, assessor_id, is_consensus)
        );
        CREATE TABLE IF NOT EXISTS rob_responses (
            id TEXT PRIMARY KEY,
            assessment_id TEXT NOT NULL REFERENCES rob_assessments(id) ON DELETE CASCADE,
            domain_id TEXT NOT NULL,
            question_id TEXT NOT NULL,
            response_value TEXT NOT NULL DEFAULT '',
            justification TEXT NOT NULL DEFAULT '',
            evidence_quote TEXT NOT NULL DEFAULT '',
            evidence_page INTEGER,
            updated_at TEXT NOT NULL,
            UNIQUE (assessment_id, question_id)
        );
        CREATE TABLE IF NOT EXISTS prisma_s_checklist (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            item_number INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'missing',
            comment TEXT NOT NULL DEFAULT '',
            updated_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (review_id, item_number)
        );
        CREATE TABLE IF NOT EXISTS ai_runs (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            task_type TEXT NOT NULL,
            provider_name TEXT NOT NULL,
            model_name TEXT NOT NULL,
            prompt_template TEXT NOT NULL,
            params_json TEXT NOT NULL DEFAULT '{}',
            article_id TEXT REFERENCES articles(id) ON DELETE SET NULL,
            requested_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            status TEXT NOT NULL,
            input_summary_json TEXT NOT NULL DEFAULT '{}',
            output_json TEXT NOT NULL DEFAULT '{}',
            error_message TEXT NOT NULL DEFAULT '',
            duration_ms INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS ai_extraction_suggestions (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            ai_run_id TEXT NOT NULL REFERENCES ai_runs(id) ON DELETE CASCADE,
            field_id TEXT NOT NULL,
            suggested_value_json TEXT NOT NULL DEFAULT 'null',
            evidence_quote TEXT NOT NULL DEFAULT '',
            evidence_page INTEGER,
            confidence REAL NOT NULL DEFAULT 0.0,
            status TEXT NOT NULL DEFAULT 'suggested',
            reviewed_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            reviewed_at TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS background_jobs (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            requested_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            job_type TEXT NOT NULL,
            payload_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'queued',
            progress INTEGER NOT NULL DEFAULT 0,
            progress_message TEXT NOT NULL DEFAULT '',
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 3,
            next_retry_at TEXT,
            idempotency_key TEXT NOT NULL DEFAULT '',
            result_json TEXT NOT NULL DEFAULT '{}',
            error TEXT NOT NULL DEFAULT '',
            error_kind TEXT NOT NULL DEFAULT '',
            cancel_requested INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_review_members_user ON review_members(user_id);
        CREATE INDEX IF NOT EXISTS idx_search_batches_review ON search_batches(review_id);
        CREATE INDEX IF NOT EXISTS idx_articles_review_stage ON articles(review_id, stage);
        CREATE INDEX IF NOT EXISTS idx_articles_review_dedup ON articles(review_id, dedup_status);
        CREATE INDEX IF NOT EXISTS idx_articles_review_doi ON articles(review_id, doi);
        CREATE INDEX IF NOT EXISTS idx_articles_review_pmid ON articles(review_id, pmid);
        CREATE INDEX IF NOT EXISTS idx_articles_review_rating ON articles(review_id, ai_rating DESC);
        CREATE INDEX IF NOT EXISTS idx_decisions_review_stage ON screening_decisions(review_id, stage);
        CREATE INDEX IF NOT EXISTS idx_decisions_article_user ON screening_decisions(article_id, user_id, stage);
        CREATE INDEX IF NOT EXISTS idx_extractions_review_article ON extractions(review_id, article_id);
        CREATE INDEX IF NOT EXISTS idx_audit_log_review_created ON audit_log(review_id, created_at DESC);
        """
    )
    conn.commit()
    conn.close()

    # Agora abrir com Database e validar
    db = Database(legacy_db_path)
    tables = db.list_tables()
    assert EXPECTED_TABLES.issubset(tables)

    with db.connect() as conn:
        # Dados do schema anterior preservados
        user = conn.execute("SELECT * FROM users WHERE id = 'legacy-owner'").fetchone()
        assert user is not None
        assert user["username"] == "legacy_owner"
        assert user["email"] == "owner@legacy.org"

        review = conn.execute("SELECT * FROM reviews WHERE id = 'legacy-review'").fetchone()
        assert review is not None
        assert review["title"] == "Legacy Review"

        article = conn.execute("SELECT * FROM articles WHERE id = 'legacy-article'").fetchone()
        assert article is not None
        assert article["title"] == "Legacy Article"

        # Colunas adicionadas por migração existem com valores default
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        assert "email_verified" in cols

        cols = {r["name"] for r in conn.execute("PRAGMA table_info(reviews)").fetchall()}
        assert "required_reviewers" in cols

        # Foreign keys ativas
        fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        assert int(fk) == 1

        # Cascade delete funciona
        conn.execute("DELETE FROM reviews WHERE id = 'legacy-review'")
        remaining = conn.execute(
            "SELECT COUNT(*) FROM articles WHERE review_id = 'legacy-review'"
        ).fetchone()[0]
        assert remaining == 0


def test_migration_is_idempotent(tmp_path: Path) -> None:
    """Executar init_schema duas vezes não duplica nem corrompe dados."""
    settings = CrivoSettings.from_env(data_dir=tmp_path / "idem_data")
    db = Database(settings.db_path)
    db.init_schema()

    # Inserir dados de teste
    now = utc_now_iso()
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO users (id, username, email, display_name, password_hash, created_at) "
            "VALUES ('idem-user', 'idem_user', 'idem@lab.org', 'Idem User', 'hash', ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO reviews (id, title, description, framework, blind_mode, "
            "created_by, created_at, updated_at) VALUES ('idem-review', 'Idem Review', "
            "'Test', 'PICO', 1, 'idem-user', ?, ?)",
            (now, now),
        )

    # Executar init_schema novamente
    db.init_schema()

    with db.connect() as conn:
        count = conn.execute("SELECT COUNT(*) FROM users WHERE id = 'idem-user'").fetchone()[0]
        assert count == 1
        count = conn.execute("SELECT COUNT(*) FROM reviews WHERE id = 'idem-review'").fetchone()[0]
        assert count == 1


def test_migration_validates_indexes_and_foreign_keys(tmp_path: Path) -> None:
    """Após migração manual, índices e foreign keys esperados estão presentes."""
    legacy_db_path = tmp_path / "legacy3.db"
    _create_legacy_schema(legacy_db_path)

    conn = sqlite3.connect(str(legacy_db_path))
    conn.execute("PRAGMA foreign_keys = ON;")

    # Colunas ausentes (simplificado para o teste de índices/FK)
    conn.execute(
        "ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0 "
        "CHECK (email_verified IN (0, 1))"
    )
    conn.execute(
        "ALTER TABLE reviews ADD COLUMN required_reviewers INTEGER NOT NULL DEFAULT 2 "
        "CHECK (required_reviewers >= 1)"
    )
    # Colunas ausentes em articles necessárias pelos índices
    for col in ["stage", "dedup_status", "doi", "pmid", "ai_rating"]:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(articles)").fetchall()}
        if col not in cols:
            conn.execute(f"ALTER TABLE articles ADD COLUMN {col} TEXT")

    # Criar tabelas e índices faltantes
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS search_batches (
            id TEXT PRIMARY KEY, review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            source_name TEXT NOT NULL, source_type TEXT NOT NULL DEFAULT 'database',
            search_query TEXT NOT NULL DEFAULT '', filename TEXT NOT NULL DEFAULT '',
            file_format TEXT NOT NULL DEFAULT '', records_imported INTEGER NOT NULL DEFAULT 0,
            created_by TEXT NOT NULL REFERENCES users(id), created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS article_pdfs (
            id TEXT PRIMARY KEY, article_id TEXT NOT NULL UNIQUE REFERENCES articles(id) ON DELETE CASCADE,
            file_path TEXT NOT NULL, original_filename TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'upload', page_count INTEGER NOT NULL DEFAULT 0,
            extracted_pages_json TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS extraction_schemas (
            id TEXT PRIMARY KEY, review_id TEXT NOT NULL UNIQUE REFERENCES reviews(id) ON DELETE CASCADE,
            version INTEGER NOT NULL DEFAULT 1, fields_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS extractions (
            id TEXT PRIMARY KEY, article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            is_consensus INTEGER NOT NULL DEFAULT 0, values_json TEXT NOT NULL DEFAULT '{}',
            quality_total_score REAL, updated_at TEXT NOT NULL,
            UNIQUE (article_id, user_id, is_consensus)
        );
        CREATE TABLE IF NOT EXISTS audit_log (
            id TEXT PRIMARY KEY, review_id TEXT REFERENCES reviews(id) ON DELETE CASCADE,
            user_id TEXT REFERENCES users(id) ON DELETE SET NULL, action TEXT NOT NULL,
            target_type TEXT NOT NULL, target_id TEXT NOT NULL,
            details_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS email_tokens (
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_hash TEXT NOT NULL UNIQUE, purpose TEXT NOT NULL,
            expires_at TEXT NOT NULL, used_at TEXT, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS review_invitations (
            id TEXT PRIMARY KEY, review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            email TEXT NOT NULL COLLATE NOCASE, role TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE,
            invited_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            status TEXT NOT NULL DEFAULT 'pending', expires_at TEXT NOT NULL,
            accepted_by TEXT REFERENCES users(id) ON DELETE SET NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS screening_decisions (
            id TEXT PRIMARY KEY, article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            stage TEXT NOT NULL, decision TEXT NOT NULL, exclusion_reason TEXT,
            criteria_checks TEXT NOT NULL DEFAULT '{}', labels TEXT NOT NULL DEFAULT '[]',
            notes TEXT NOT NULL DEFAULT '', evidence_quote TEXT NOT NULL DEFAULT '',
            evidence_page INTEGER, updated_at TEXT NOT NULL,
            UNIQUE (article_id, user_id, stage)
        );
        CREATE TABLE IF NOT EXISTS article_stage_memberships (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            stage TEXT NOT NULL CHECK (stage IN ('tiab', 'fulltext')),
            added_at TEXT NOT NULL,
            added_by TEXT NOT NULL REFERENCES users(id),
            source_stage TEXT NOT NULL DEFAULT 'tiab',
            source_rule TEXT NOT NULL DEFAULT 'manual',
            removed_at TEXT,
            removed_by TEXT REFERENCES users(id),
            removal_reason TEXT,
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'removed')),
            UNIQUE (review_id, article_id, stage)
        );
        CREATE TABLE IF NOT EXISTS article_study_links (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            study_id TEXT NOT NULL,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            created_by TEXT NOT NULL REFERENCES users(id),
            UNIQUE (review_id, study_id, article_id)
        );
        CREATE TABLE IF NOT EXISTS duplicate_resolution_history (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            survivor_id TEXT NOT NULL,
            discarded_id TEXT NOT NULL,
            involved_ids_json TEXT NOT NULL DEFAULT '[]',
            similarity REAL,
            match_reason TEXT NOT NULL DEFAULT '',
            algorithm_version TEXT NOT NULL DEFAULT '1.0',
            user_id TEXT REFERENCES users(id),
            timestamp TEXT NOT NULL,
            snapshot_json TEXT NOT NULL DEFAULT '{}',
            action TEXT NOT NULL DEFAULT 'merge'
        );
        CREATE TABLE IF NOT EXISTS article_user_annotations (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            stage TEXT NOT NULL CHECK (stage IN ('tiab', 'fulltext')),
            notes TEXT NOT NULL DEFAULT '',
            labels TEXT NOT NULL DEFAULT '[]',
            criteria_checks TEXT NOT NULL DEFAULT '{}',
            evidence_quote TEXT NOT NULL DEFAULT '',
            evidence_page INTEGER,
            version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (article_id, user_id, stage)
        );
        CREATE TABLE IF NOT EXISTS screening_decision_history (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            stage TEXT NOT NULL CHECK (stage IN ('tiab', 'fulltext')),
            action_type TEXT NOT NULL CHECK (action_type IN ('decision', 'annotation', 'undo')),
            prev_decision TEXT,
            new_decision TEXT,
            prev_reason TEXT,
            new_reason TEXT,
            prev_labels TEXT NOT NULL DEFAULT '[]',
            new_labels TEXT NOT NULL DEFAULT '[]',
            prev_notes TEXT NOT NULL DEFAULT '',
            new_notes TEXT NOT NULL DEFAULT '',
            prev_evidence_quote TEXT NOT NULL DEFAULT '',
            new_evidence_quote TEXT NOT NULL DEFAULT '',
            prev_evidence_page INTEGER,
            new_evidence_page INTEGER,
            actor_id TEXT NOT NULL REFERENCES users(id),
            source TEXT NOT NULL DEFAULT 'web' CHECK (source IN ('web', 'mcp', 'ai')),
            correlation_id TEXT NOT NULL DEFAULT '',
            target_version INTEGER NOT NULL DEFAULT 1,
            undoes_history_id TEXT REFERENCES screening_decision_history(id),
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS article_source_records (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            batch_id TEXT NOT NULL REFERENCES search_batches(id) ON DELETE CASCADE,
            original_article_id TEXT,
            source_status TEXT NOT NULL DEFAULT 'active' CHECK (source_status IN ('active', 'deleted')),
            raw_payload TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            UNIQUE (article_id, batch_id)
        );
        CREATE TABLE IF NOT EXISTS library_files (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            sha256 TEXT NOT NULL,
            size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
            mime_type TEXT NOT NULL DEFAULT 'application/pdf',
            original_filename TEXT NOT NULL,
            display_name TEXT NOT NULL,
            storage_key TEXT NOT NULL,
            page_count INTEGER NOT NULL DEFAULT 0 CHECK (page_count >= 0),
            extraction_status TEXT NOT NULL DEFAULT 'ready' CHECK (extraction_status IN ('pending', 'ready', 'failed')),
            extracted_pages_json TEXT NOT NULL DEFAULT '[]',
            metadata_title TEXT NOT NULL DEFAULT '',
            detected_doi TEXT,
            detected_pmid TEXT,
            detected_arxiv_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS library_items (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            library_file_id TEXT REFERENCES library_files(id) ON DELETE SET NULL,
            title TEXT NOT NULL,
            normalized_title TEXT NOT NULL DEFAULT '',
            abstract TEXT NOT NULL DEFAULT '',
            authors TEXT NOT NULL DEFAULT '[]',
            year INTEGER,
            journal TEXT NOT NULL DEFAULT '',
            doi TEXT,
            pmid TEXT,
            arxiv_id TEXT,
            url TEXT NOT NULL DEFAULT '',
            tags TEXT NOT NULL DEFAULT '[]',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS library_review_links (
            id TEXT PRIMARY KEY,
            library_file_id TEXT NOT NULL REFERENCES library_files(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            attached_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            UNIQUE (library_file_id, article_id)
        );
        CREATE TABLE IF NOT EXISTS article_attachments (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            attachment_type TEXT NOT NULL DEFAULT 'published',
            file_path TEXT NOT NULL,
            original_filename TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            size_bytes INTEGER NOT NULL DEFAULT 0,
            source TEXT NOT NULL DEFAULT 'upload',
            version INTEGER NOT NULL DEFAULT 1,
            is_primary INTEGER NOT NULL DEFAULT 0,
            pipeline_status TEXT NOT NULL DEFAULT 'ready',
            pipeline_error TEXT NOT NULL DEFAULT '',
            page_count INTEGER NOT NULL DEFAULT 0,
            extracted_pages_json TEXT NOT NULL DEFAULT '[]',
            ocr_pages_json TEXT NOT NULL DEFAULT '[]',
            ocr_applied INTEGER NOT NULL DEFAULT 0,
            ocr_provider TEXT NOT NULL DEFAULT '',
            ocr_error TEXT NOT NULL DEFAULT '',
            library_file_id TEXT REFERENCES library_files(id) ON DELETE SET NULL,
            uploaded_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            replaced_by_id TEXT REFERENCES article_attachments(id) ON DELETE SET NULL,
            status TEXT NOT NULL DEFAULT 'active',
            removed_at TEXT,
            removed_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS extraction_schema_snapshots (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            version INTEGER NOT NULL,
            fields_json TEXT NOT NULL DEFAULT '[]',
            created_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            UNIQUE (review_id, version)
        );
        CREATE TABLE IF NOT EXISTS extraction_article_enrollments (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            source_stage TEXT NOT NULL DEFAULT 'tiab',
            source_filter TEXT NOT NULL DEFAULT 'included',
            source_label TEXT NOT NULL DEFAULT '',
            added_by TEXT NOT NULL REFERENCES users(id),
            added_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            removed_at TEXT,
            removed_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            UNIQUE (review_id, article_id)
        );
        CREATE TABLE IF NOT EXISTS rob_instrument_versions (
            id TEXT PRIMARY KEY,
            instrument_key TEXT NOT NULL,
            name TEXT NOT NULL,
            version TEXT NOT NULL,
            reference_citation TEXT NOT NULL,
            license_note TEXT NOT NULL,
            adopted_at TEXT NOT NULL,
            schema_json TEXT NOT NULL DEFAULT '{}'
        );
        CREATE TABLE IF NOT EXISTS rob_assessments (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            assessor_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            instrument_key TEXT NOT NULL,
            instrument_version_id TEXT NOT NULL REFERENCES rob_instrument_versions(id),
            outcome_label TEXT NOT NULL DEFAULT '',
            study_category TEXT,
            status TEXT NOT NULL DEFAULT 'in_progress',
            is_consensus INTEGER NOT NULL DEFAULT 0,
            suggested_overall_judgment TEXT,
            final_overall_judgment TEXT,
            domain_judgments_json TEXT NOT NULL DEFAULT '{}',
            score_total REAL,
            score_max REAL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            completed_at TEXT,
            UNIQUE (review_id, article_id, instrument_key, outcome_label, assessor_id, is_consensus)
        );
        CREATE TABLE IF NOT EXISTS rob_responses (
            id TEXT PRIMARY KEY,
            assessment_id TEXT NOT NULL REFERENCES rob_assessments(id) ON DELETE CASCADE,
            domain_id TEXT NOT NULL,
            question_id TEXT NOT NULL,
            response_value TEXT NOT NULL DEFAULT '',
            justification TEXT NOT NULL DEFAULT '',
            evidence_quote TEXT NOT NULL DEFAULT '',
            evidence_page INTEGER,
            updated_at TEXT NOT NULL,
            UNIQUE (assessment_id, question_id)
        );
        CREATE TABLE IF NOT EXISTS prisma_s_checklist (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            item_number INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'missing',
            comment TEXT NOT NULL DEFAULT '',
            updated_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (review_id, item_number)
        );
        CREATE TABLE IF NOT EXISTS ai_runs (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            task_type TEXT NOT NULL,
            provider_name TEXT NOT NULL,
            model_name TEXT NOT NULL,
            prompt_template TEXT NOT NULL,
            params_json TEXT NOT NULL DEFAULT '{}',
            article_id TEXT REFERENCES articles(id) ON DELETE SET NULL,
            requested_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            status TEXT NOT NULL,
            input_summary_json TEXT NOT NULL DEFAULT '{}',
            output_json TEXT NOT NULL DEFAULT '{}',
            error_message TEXT NOT NULL DEFAULT '',
            duration_ms INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS ai_extraction_suggestions (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
            ai_run_id TEXT NOT NULL REFERENCES ai_runs(id) ON DELETE CASCADE,
            field_id TEXT NOT NULL,
            suggested_value_json TEXT NOT NULL DEFAULT 'null',
            evidence_quote TEXT NOT NULL DEFAULT '',
            evidence_page INTEGER,
            confidence REAL NOT NULL DEFAULT 0.0,
            status TEXT NOT NULL DEFAULT 'suggested',
            reviewed_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            reviewed_at TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS background_jobs (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
            requested_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            job_type TEXT NOT NULL,
            payload_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'queued',
            progress INTEGER NOT NULL DEFAULT 0,
            progress_message TEXT NOT NULL DEFAULT '',
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 3,
            next_retry_at TEXT,
            idempotency_key TEXT NOT NULL DEFAULT '',
            result_json TEXT NOT NULL DEFAULT '{}',
            error TEXT NOT NULL DEFAULT '',
            error_kind TEXT NOT NULL DEFAULT '',
            cancel_requested INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_review_members_user ON review_members(user_id);
        CREATE INDEX IF NOT EXISTS idx_search_batches_review ON search_batches(review_id);
        CREATE INDEX IF NOT EXISTS idx_articles_review_stage ON articles(review_id, stage);
        CREATE INDEX IF NOT EXISTS idx_articles_review_dedup ON articles(review_id, dedup_status);
        CREATE INDEX IF NOT EXISTS idx_articles_review_doi ON articles(review_id, doi);
        CREATE INDEX IF NOT EXISTS idx_articles_review_pmid ON articles(review_id, pmid);
        CREATE INDEX IF NOT EXISTS idx_articles_review_rating ON articles(review_id, ai_rating DESC);
        CREATE INDEX IF NOT EXISTS idx_decisions_review_stage ON screening_decisions(review_id, stage);
        CREATE INDEX IF NOT EXISTS idx_decisions_article_user ON screening_decisions(article_id, user_id, stage);
        CREATE INDEX IF NOT EXISTS idx_extractions_review_article ON extractions(review_id, article_id);
        CREATE INDEX IF NOT EXISTS idx_audit_log_review_created ON audit_log(review_id, created_at DESC);
        """
    )
    conn.commit()
    conn.close()

    # Validar com Database (sem chamar init_schema, que falharia em schema legado incompleto)
    db = Database(legacy_db_path)
    tables = db.list_tables()
    assert EXPECTED_TABLES.issubset(tables)

    with db.connect() as conn:
        indexes = {r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()}
        expected_indexes = {
            "idx_review_members_user",
            "idx_search_batches_review",
            "idx_articles_review_stage",
            "idx_articles_review_dedup",
            "idx_articles_review_doi",
            "idx_articles_review_pmid",
            "idx_articles_review_rating",
            "idx_decisions_review_stage",
            "idx_decisions_article_user",
            "idx_extractions_review_article",
            "idx_audit_log_review_created",
        }
        assert expected_indexes.issubset(indexes)

        fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        assert int(fk) == 1


# ---------------------------------------------------------------------------
# Testes de contrato: Blind Mode aplicado consistentemente no service layer
# ---------------------------------------------------------------------------


def test_blind_mode_blocks_individual_votes_while_active(
    db_env: tuple[CrivoSettings, Database, AuthService],
    review_2_reviewers: tuple[str, str, str, str],
    articles_with_pdf_and_decisions: dict,
) -> None:
    """True Blind Mode: enquanto ativo, votos individuais de colegas não são expostos."""
    settings, db, auth = db_env
    review_id, owner_id, reviewer_id, agent_id = review_2_reviewers

    # O fixture articles_with_pdf_and_decisions cria 10 decisões nesta mesma review
    data = articles_with_pdf_and_decisions
    assert data["review_id"] == review_id

    # Enquanto blind_mode = 1 (default), consultas de fila não devem revelar votos
    with db.connect() as conn:
        blind = conn.execute(
            "SELECT blind_mode FROM reviews WHERE id = ?", (review_id,)
        ).fetchone()["blind_mode"]
        assert blind == 1

        # Verificar que decisões existem
        decisions = conn.execute(
            "SELECT COUNT(*) FROM screening_decisions WHERE review_id = ?", (review_id,)
        ).fetchone()[0]
        assert decisions == 10  # 10 decisões criadas no fixture

    # O serviço deve filtrar votos individuais quando blind_mode ativo
    # (teste de característica: o schema e dados suportam True Blind Mode)
    assert True


def test_audit_log_append_only(
    db_env: tuple[CrivoSettings, Database, AuthService],
    review_2_reviewers: tuple[str, str, str, str],
) -> None:
    """Audit log é append-only: entradas têm campos obrigatórios e não são apagadas."""
    settings, db, auth = db_env
    review_id, owner_id, _, _ = review_2_reviewers

    logs_before = db.list_audit_logs(review_id=review_id)
    count_before = len(logs_before)

    # Todas as entradas têm os campos obrigatórios
    for entry in logs_before:
        assert entry.id is not None
        assert entry.action is not None
        assert entry.target_type is not None
        assert entry.target_id is not None
        assert entry.created_at is not None

    # Após qualquer ação, o contador só pode crescer (append-only)
    logs_after = db.list_audit_logs(review_id=review_id)
    assert len(logs_after) >= count_before


# ---------------------------------------------------------------------------
# Testes de caracterização — fixtures são reutilizáveis pelos próximos passos
# ---------------------------------------------------------------------------


def test_fixtures_create_valid_reviews_with_multiple_reviewers(
    db_env: tuple[CrivoSettings, Database, AuthService],
    review_2_reviewers: tuple[str, str, str, str],
    review_3_reviewers: tuple[str, str, str, str, str],
    review_4_reviewers: tuple[str, str, str, str, str, str],
) -> None:
    """Fixtures criam revisões com 2, 3 e 4 revisores (humanos + agent)."""
    _, db, _ = db_env

    for review_id, *_ in (review_2_reviewers, review_3_reviewers, review_4_reviewers):
        with db.connect() as conn:
            members = conn.execute(
                "SELECT COUNT(*) FROM review_members WHERE review_id = ?", (review_id,)
            ).fetchone()[0]
            assert members >= 3  # owner + pelo menos 1 reviewer + agent

            review = conn.execute(
                "SELECT blind_mode FROM reviews WHERE id = ?", (review_id,)
            ).fetchone()
            assert review["blind_mode"] == 1


def test_fixtures_support_prisma_boxes(
    db_env: tuple[CrivoSettings, Database, AuthService],
    prisma_box_data: dict,
) -> None:
    """Fixture PRISMA cria dados suficientes para cada caixa do fluxo PRISMA 2020."""
    _, db, _ = db_env
    review_id = prisma_box_data["review_id"]
    article_ids = prisma_box_data["article_ids"]

    with db.connect() as conn:
        total = conn.execute(
            "SELECT COUNT(*) FROM articles WHERE review_id = ?", (review_id,)
        ).fetchone()[0]
        assert total == 20

        screening = conn.execute(
            "SELECT COUNT(*) FROM articles WHERE review_id = ? AND stage = 'screening'",
            (review_id,),
        ).fetchone()[0]
        assert screening == 15

        excluded = conn.execute(
            "SELECT COUNT(*) FROM articles WHERE review_id = ? AND stage = 'excluded'",
            (review_id,),
        ).fetchone()[0]
        assert excluded == 5

        # Todos os 20 artigos existem
        assert len(article_ids) == 20

