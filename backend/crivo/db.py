"""SQLite WAL connection manager, full 10-table relational schema, and audit logging."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from crivo.models import AuditLogEntry

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    is_system_agent INTEGER NOT NULL DEFAULT 0 CHECK (is_system_agent IN (0, 1)),
    is_local_owner INTEGER NOT NULL DEFAULT 0 CHECK (is_local_owner IN (0, 1)),
    email_verified INTEGER NOT NULL DEFAULT 0 CHECK (email_verified IN (0, 1)),
    token_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reviews (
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
    required_reviewers INTEGER NOT NULL DEFAULT 2 CHECK (required_reviewers >= 1),
    conflict_resolution_method TEXT NOT NULL DEFAULT 'consensus'
        CHECK (conflict_resolution_method IN ('consensus', 'majority')),
    archived_at TEXT,
    archived_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    deleted_at TEXT,
    deleted_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    retention_days INTEGER NOT NULL DEFAULT 30 CHECK (retention_days >= 1),
    created_by TEXT NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_members (
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('owner', 'review_admin', 'collaborator', 'reviewer', 'viewer')),
    added_at TEXT NOT NULL,
    PRIMARY KEY (review_id, user_id)
);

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
    records_skipped INTEGER NOT NULL DEFAULT 0 CHECK (records_skipped >= 0),
    database_total_reported INTEGER,
    searched_at TEXT,
    imported_at TEXT,
    search_timezone TEXT NOT NULL DEFAULT '',
    platform_interface TEXT NOT NULL DEFAULT '',
    collection_index TEXT NOT NULL DEFAULT '',
    date_coverage_start TEXT NOT NULL DEFAULT '',
    date_coverage_end TEXT NOT NULL DEFAULT '',
    language_filters TEXT NOT NULL DEFAULT '',
    limits_filters TEXT NOT NULL DEFAULT '',
    peer_reviewed_by TEXT NOT NULL DEFAULT '',
    peer_review_notes TEXT NOT NULL DEFAULT '',
    is_update_search INTEGER NOT NULL DEFAULT 0 CHECK (is_update_search IN (0, 1)),
    prior_work_reuse TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    snowball_direction TEXT,
    snowball_seed_count INTEGER,
    snowball_provider TEXT,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'deleted')),
    deleted_at TEXT,
    deleted_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_by TEXT NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS prisma_s_checklist (
    id TEXT PRIMARY KEY,
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    item_number INTEGER NOT NULL CHECK (item_number >= 1 AND item_number <= 16),
    status TEXT NOT NULL DEFAULT 'missing' CHECK (status IN ('missing', 'complete', 'not_applicable')),
    comment TEXT NOT NULL DEFAULT '',
    updated_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (review_id, item_number)
);

CREATE TABLE IF NOT EXISTS articles (
    id TEXT PRIMARY KEY,
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    batch_id TEXT REFERENCES search_batches(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    normalized_title TEXT NOT NULL DEFAULT '',
    abstract TEXT NOT NULL DEFAULT '',
    authors TEXT NOT NULL DEFAULT '[]',
    year INTEGER,
    journal TEXT NOT NULL DEFAULT '',
    volume TEXT NOT NULL DEFAULT '',
    issue TEXT NOT NULL DEFAULT '',
    pages TEXT NOT NULL DEFAULT '',
    doi TEXT,
    pmid TEXT,
    arxiv_id TEXT,
    url TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT '',
    publication_type TEXT NOT NULL DEFAULT '',
    keywords TEXT NOT NULL DEFAULT '[]',
    raw_payload TEXT NOT NULL DEFAULT '{}',
    dedup_status TEXT NOT NULL DEFAULT 'unique'
        CHECK (dedup_status IN ('unique', 'pending_duplicate', 'resolved_duplicate', 'not_duplicate')),
    duplicate_of_id TEXT REFERENCES articles(id) ON DELETE SET NULL,
    duplicate_similarity REAL,
    duplicate_group_id TEXT,
    ai_rating REAL CHECK (ai_rating IS NULL OR (ai_rating >= 0.5 AND ai_rating <= 5.0)),
    stage TEXT NOT NULL DEFAULT 'screening'
        CHECK (stage IN ('screening', 'fulltext', 'included', 'excluded')),
    consensus_tiab TEXT NOT NULL DEFAULT 'undecided'
        CHECK (consensus_tiab IN ('undecided', 'include', 'exclude', 'maybe')),
    consensus_fulltext TEXT NOT NULL DEFAULT 'undecided'
        CHECK (consensus_fulltext IN ('undecided', 'include', 'exclude')),
    consensus_exclusion_reason TEXT,
    labels TEXT NOT NULL DEFAULT '[]',
    pdf_status TEXT NOT NULL DEFAULT 'none'
        CHECK (pdf_status IN ('none', 'uploaded', 'not_retrieved')),
    is_pilot INTEGER NOT NULL DEFAULT 0 CHECK (is_pilot IN (0, 1)),
    record_status TEXT NOT NULL DEFAULT 'active' CHECK (record_status IN ('active', 'deleted')),
    deleted_at TEXT,
    deleted_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    copied_from_review_id TEXT,
    copied_from_article_id TEXT,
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
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    updated_at TEXT NOT NULL,
    UNIQUE (article_id, user_id, stage)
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
    extraction_status TEXT NOT NULL DEFAULT 'ready'
        CHECK (extraction_status IN ('pending', 'ready', 'failed')),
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

CREATE TABLE IF NOT EXISTS article_pdfs (
    id TEXT PRIMARY KEY,
    article_id TEXT NOT NULL UNIQUE REFERENCES articles(id) ON DELETE CASCADE,
    file_path TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    source TEXT NOT NULL
        CHECK (source IN ('upload', 'unpaywall', 'openalex', 'europepmc', 'arxiv')),
    page_count INTEGER NOT NULL DEFAULT 0 CHECK (page_count >= 0),
    extracted_pages_json TEXT NOT NULL DEFAULT '[]',
    library_file_id TEXT REFERENCES library_files(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS article_attachments (
    id TEXT PRIMARY KEY,
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    attachment_type TEXT NOT NULL DEFAULT 'published'
        CHECK (attachment_type IN ('published', 'preprint', 'supplement', 'correction', 'other')),
    file_path TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    source TEXT NOT NULL DEFAULT 'upload'
        CHECK (source IN ('upload', 'library', 'unpaywall', 'openalex', 'europepmc', 'arxiv', 'pdf_import')),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0, 1)),
    pipeline_status TEXT NOT NULL DEFAULT 'ready'
        CHECK (pipeline_status IN ('uploaded', 'validating', 'extracting', 'ocr_pending', 'ready', 'failed')),
    pipeline_error TEXT NOT NULL DEFAULT '',
    page_count INTEGER NOT NULL DEFAULT 0 CHECK (page_count >= 0),
    extracted_pages_json TEXT NOT NULL DEFAULT '[]',
    ocr_pages_json TEXT NOT NULL DEFAULT '[]',
    ocr_applied INTEGER NOT NULL DEFAULT 0 CHECK (ocr_applied IN (0, 1)),
    ocr_provider TEXT NOT NULL DEFAULT '',
    ocr_error TEXT NOT NULL DEFAULT '',
    library_file_id TEXT REFERENCES library_files(id) ON DELETE SET NULL,
    uploaded_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    replaced_by_id TEXT REFERENCES article_attachments(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'replaced', 'removed')),
    removed_at TEXT,
    removed_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS extraction_schemas (
    id TEXT PRIMARY KEY,
    review_id TEXT NOT NULL UNIQUE REFERENCES reviews(id) ON DELETE CASCADE,
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    fields_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS extraction_schema_snapshots (
    id TEXT PRIMARY KEY,
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    version INTEGER NOT NULL CHECK (version >= 1),
    fields_json TEXT NOT NULL DEFAULT '[]',
    created_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    UNIQUE (review_id, version)
);

CREATE TABLE IF NOT EXISTS extraction_article_enrollments (
    id TEXT PRIMARY KEY,
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    source_stage TEXT NOT NULL DEFAULT 'tiab'
        CHECK (source_stage IN ('tiab', 'fulltext', 'manual')),
    source_filter TEXT NOT NULL DEFAULT 'included'
        CHECK (source_filter IN ('included', 'maybe', 'label', 'manual')),
    source_label TEXT NOT NULL DEFAULT '',
    added_by TEXT NOT NULL REFERENCES users(id),
    added_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'removed')),
    removed_at TEXT,
    removed_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    UNIQUE (review_id, article_id)
);

CREATE TABLE IF NOT EXISTS extractions (
    id TEXT PRIMARY KEY,
    article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    is_consensus INTEGER NOT NULL DEFAULT 0 CHECK (is_consensus IN (0, 1)),
    schema_version INTEGER NOT NULL DEFAULT 1 CHECK (schema_version >= 1),
    status TEXT NOT NULL DEFAULT 'in_progress'
        CHECK (status IN ('not_started', 'in_progress', 'completed')),
    completed_at TEXT,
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
    role TEXT NOT NULL CHECK (role IN ('owner', 'review_admin', 'collaborator', 'reviewer', 'viewer')),
    token_hash TEXT NOT NULL UNIQUE,
    invited_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'revoked')),
    expires_at TEXT NOT NULL,
    accepted_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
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

CREATE INDEX IF NOT EXISTS idx_article_stage_memberships_review_stage ON article_stage_memberships(review_id, stage);
CREATE INDEX IF NOT EXISTS idx_article_stage_memberships_article ON article_stage_memberships(article_id);
CREATE INDEX IF NOT EXISTS idx_article_stage_memberships_status ON article_stage_memberships(review_id, article_id, stage, status);
CREATE INDEX IF NOT EXISTS idx_articles_review_dedup_created ON articles(review_id, dedup_status, created_at, id);
CREATE INDEX IF NOT EXISTS idx_articles_review_batch ON articles(review_id, batch_id);
CREATE INDEX IF NOT EXISTS idx_articles_review_year ON articles(review_id, year);
CREATE INDEX IF NOT EXISTS idx_articles_review_pdf ON articles(review_id, pdf_status);

CREATE TABLE IF NOT EXISTS article_study_links (
    id TEXT PRIMARY KEY,
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    study_id TEXT NOT NULL,
    article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL REFERENCES users(id),
    UNIQUE (review_id, study_id, article_id)
);

CREATE INDEX IF NOT EXISTS idx_article_study_links_review_study ON article_study_links(review_id, study_id);
CREATE INDEX IF NOT EXISTS idx_article_study_links_article ON article_study_links(article_id);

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

CREATE TABLE IF NOT EXISTS rob_instrument_versions (
    id TEXT PRIMARY KEY,
    instrument_key TEXT NOT NULL CHECK (instrument_key IN ('rob2', 'mmat', 'nos_cohort', 'nos_case_control')),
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
    instrument_key TEXT NOT NULL CHECK (instrument_key IN ('rob2', 'mmat', 'nos_cohort', 'nos_case_control')),
    instrument_version_id TEXT NOT NULL REFERENCES rob_instrument_versions(id),
    outcome_label TEXT NOT NULL DEFAULT '',
    study_category TEXT,
    status TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('not_started', 'in_progress', 'complete')),
    is_consensus INTEGER NOT NULL DEFAULT 0 CHECK (is_consensus IN (0, 1)),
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

CREATE INDEX IF NOT EXISTS idx_dup_history_review ON duplicate_resolution_history(review_id);
CREATE INDEX IF NOT EXISTS idx_dup_history_discarded ON duplicate_resolution_history(discarded_id);
CREATE INDEX IF NOT EXISTS idx_annotations_review_article_user ON article_user_annotations(review_id, article_id, user_id, stage);
CREATE INDEX IF NOT EXISTS idx_decision_history_review_article ON screening_decision_history(review_id, article_id, stage, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_decision_history_user ON screening_decision_history(review_id, user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_article_source_records_article ON article_source_records(review_id, article_id);
CREATE INDEX IF NOT EXISTS idx_article_source_records_batch ON article_source_records(review_id, batch_id);
CREATE INDEX IF NOT EXISTS idx_articles_review_record_status ON articles(review_id, record_status);
CREATE INDEX IF NOT EXISTS idx_reviews_lifecycle ON reviews(archived_at, deleted_at);
CREATE INDEX IF NOT EXISTS idx_library_files_user_sha ON library_files(user_id, sha256);
CREATE INDEX IF NOT EXISTS idx_library_items_user ON library_items(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_library_review_links_file ON library_review_links(library_file_id);
CREATE INDEX IF NOT EXISTS idx_library_review_links_review ON library_review_links(review_id, article_id);
CREATE INDEX IF NOT EXISTS idx_article_attachments_article ON article_attachments(article_id, status);
CREATE INDEX IF NOT EXISTS idx_article_attachments_review ON article_attachments(review_id, status);
CREATE INDEX IF NOT EXISTS idx_article_attachments_sha ON article_attachments(article_id, sha256);
CREATE INDEX IF NOT EXISTS idx_extraction_enrollments_review ON extraction_article_enrollments(review_id, status, added_at);
CREATE INDEX IF NOT EXISTS idx_extraction_snapshots_review ON extraction_schema_snapshots(review_id, version);
CREATE INDEX IF NOT EXISTS idx_rob_assessments_review_article ON rob_assessments(review_id, article_id, instrument_key);
CREATE TABLE IF NOT EXISTS ai_runs (
    id TEXT PRIMARY KEY,
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    task_type TEXT NOT NULL CHECK (task_type IN ('analyzer', 'reviewer', 'review_articles', 'auto_extraction', 'help_center')),
    provider_name TEXT NOT NULL,
    model_name TEXT NOT NULL,
    prompt_template TEXT NOT NULL,
    params_json TEXT NOT NULL DEFAULT '{}',
    article_id TEXT REFERENCES articles(id) ON DELETE SET NULL,
    requested_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('completed', 'failed', 'timeout')),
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
    status TEXT NOT NULL DEFAULT 'suggested' CHECK (status IN ('suggested', 'accepted', 'rejected')),
    reviewed_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rob_assessments_assessor ON rob_assessments(review_id, assessor_id, status);
CREATE INDEX IF NOT EXISTS idx_rob_responses_assessment ON rob_responses(assessment_id, domain_id);
CREATE TABLE IF NOT EXISTS background_jobs (
    id TEXT PRIMARY KEY,
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    requested_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    job_type TEXT NOT NULL CHECK (job_type IN ('deduplication', 'compute_ratings', 'fetch_open_access_pdfs', 'snowballing', 'export_zip')),
    payload_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'completed', 'failed', 'cancelled')),
    progress INTEGER NOT NULL DEFAULT 0 CHECK (progress >= 0 AND progress <= 100),
    progress_message TEXT NOT NULL DEFAULT '',
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts >= 1),
    next_retry_at TEXT,
    idempotency_key TEXT NOT NULL DEFAULT '',
    result_json TEXT NOT NULL DEFAULT '{}',
    error TEXT NOT NULL DEFAULT '',
    error_kind TEXT NOT NULL DEFAULT '',
    cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK (cancel_requested IN (0, 1)),
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_runs_review_created ON ai_runs(review_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ai_extraction_suggestions_article ON ai_extraction_suggestions(review_id, article_id, status);
CREATE INDEX IF NOT EXISTS idx_background_jobs_review_status ON background_jobs(review_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_background_jobs_idempotency ON background_jobs(review_id, idempotency_key);
"""

EXPECTED_TABLES: frozenset[str] = frozenset(
    {
        "users",
        "reviews",
        "review_members",
        "search_batches",
        "articles",
        "screening_decisions",
        "article_user_annotations",
        "screening_decision_history",
        "article_pdfs",
        "article_attachments",
        "extraction_schemas",
        "extraction_schema_snapshots",
        "extraction_article_enrollments",
        "extractions",
        "audit_log",
        "article_stage_memberships",
        "article_study_links",
        "duplicate_resolution_history",
        "article_source_records",
        "library_files",
        "library_items",
        "library_review_links",
        "rob_instrument_versions",
        "rob_assessments",
        "rob_responses",
        "prisma_s_checklist",
        "ai_runs",
        "ai_extraction_suggestions",
        "background_jobs",
    }
)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat()


def new_id() -> str:
    """Generate a random UUIDv4 string identifier."""
    return str(uuid.uuid4())


def json_dumps(value: Any) -> str:
    """Serialize Python structures to compact UTF-8 JSON."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def json_loads(raw: str | None, default: Any = None) -> Any:
    """Parse JSON column safely, returning default when empty."""
    if not raw:
        return default
    return json.loads(raw)


class Database:
    """Concurrent-safe SQLite database manager configured in WAL mode."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def _open_raw_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=5.0,
            isolation_level="DEFERRED",
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        return conn

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a WAL-enabled connection that commits on exit, rolls back on error, and closes."""
        conn = self._open_raw_connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _migrate_review_role_checks(conn: sqlite3.Connection) -> None:
        """Idempotently rebuild review_members / review_invitations if CHECK lacks 'review_admin'."""
        members_sql_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='review_members'"
        ).fetchone()
        inv_sql_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='review_invitations'"
        ).fetchone()
        needs_members = members_sql_row is not None and "'review_admin'" not in (members_sql_row["sql"] or "")
        needs_inv = inv_sql_row is not None and "'review_admin'" not in (inv_sql_row["sql"] or "")
        if not needs_members and not needs_inv:
            return
        conn.execute("PRAGMA foreign_keys = OFF;")
        try:
            if needs_members:
                conn.executescript(
                    """
                    CREATE TABLE review_members_new (
                        review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
                        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        role TEXT NOT NULL CHECK (role IN ('owner', 'review_admin', 'collaborator', 'reviewer', 'viewer')),
                        added_at TEXT NOT NULL,
                        PRIMARY KEY (review_id, user_id)
                    );
                    INSERT INTO review_members_new (review_id, user_id, role, added_at)
                    SELECT review_id, user_id, role, added_at FROM review_members;
                    DROP TABLE review_members;
                    ALTER TABLE review_members_new RENAME TO review_members;
                    CREATE INDEX IF NOT EXISTS idx_review_members_user ON review_members(user_id);
                    """
                )
            if needs_inv:
                conn.executescript(
                    """
                    CREATE TABLE review_invitations_new (
                        id TEXT PRIMARY KEY,
                        review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
                        email TEXT NOT NULL COLLATE NOCASE,
                        role TEXT NOT NULL CHECK (role IN ('owner', 'review_admin', 'collaborator', 'reviewer', 'viewer')),
                        token_hash TEXT NOT NULL UNIQUE,
                        invited_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'revoked')),
                        expires_at TEXT NOT NULL,
                        accepted_by TEXT REFERENCES users(id) ON DELETE SET NULL,
                        created_at TEXT NOT NULL
                    );
                    INSERT INTO review_invitations_new (
                        id, review_id, email, role, token_hash, invited_by, status, expires_at, accepted_by, created_at
                    )
                    SELECT id, review_id, email, role, token_hash, invited_by, status, expires_at, accepted_by, created_at
                    FROM review_invitations;
                    DROP TABLE review_invitations;
                    ALTER TABLE review_invitations_new RENAME TO review_invitations;
                    """
                )
        finally:
            conn.execute("PRAGMA foreign_keys = ON;")

    def init_schema(self) -> None:
        """Create all tables and indexes idempotently with WAL mode active."""
        with self.connect() as conn:
            # Ensure lifecycle columns exist on legacy tables BEFORE SCHEMA_SQL runs indexes referencing them
            pre_migrations = [
                ("users", "token_version", "INTEGER NOT NULL DEFAULT 1"),
                ("reviews", "archived_at", "TEXT"),
                ("reviews", "archived_by", "TEXT REFERENCES users(id) ON DELETE SET NULL"),
                ("reviews", "deleted_at", "TEXT"),
                ("reviews", "deleted_by", "TEXT REFERENCES users(id) ON DELETE SET NULL"),
                ("reviews", "retention_days", "INTEGER NOT NULL DEFAULT 30 CHECK (retention_days >= 1)"),
                ("reviews", "ai_config_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("search_batches", "status", "TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'deleted'))"),
                ("search_batches", "deleted_at", "TEXT"),
                ("search_batches", "deleted_by", "TEXT REFERENCES users(id) ON DELETE SET NULL"),
                ("search_batches", "records_skipped", "INTEGER NOT NULL DEFAULT 0 CHECK (records_skipped >= 0)"),
                ("search_batches", "database_total_reported", "INTEGER"),
                ("search_batches", "searched_at", "TEXT"),
                ("search_batches", "imported_at", "TEXT"),
                ("search_batches", "search_timezone", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "platform_interface", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "collection_index", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "date_coverage_start", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "date_coverage_end", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "language_filters", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "limits_filters", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "peer_reviewed_by", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "peer_review_notes", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "is_update_search", "INTEGER NOT NULL DEFAULT 0 CHECK (is_update_search IN (0, 1))"),
                ("search_batches", "prior_work_reuse", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "notes", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "snowball_direction", "TEXT"),
                ("search_batches", "snowball_seed_count", "INTEGER"),
                ("search_batches", "snowball_provider", "TEXT"),
                ("articles", "record_status", "TEXT NOT NULL DEFAULT 'active' CHECK (record_status IN ('active', 'deleted'))"),
                ("articles", "deleted_at", "TEXT"),
                ("articles", "deleted_by", "TEXT REFERENCES users(id) ON DELETE SET NULL"),
                ("articles", "copied_from_review_id", "TEXT"),
                ("articles", "copied_from_article_id", "TEXT"),
            ]
            existing_tables = {
                str(r["name"])
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            for table_name, col_name, col_def in pre_migrations:
                if table_name not in existing_tables:
                    continue
                cols = {
                    str(r["name"])
                    for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
                }
                if col_name not in cols:
                    conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")

            conn.executescript(SCHEMA_SQL)
            # Re-assert foreign_keys after executescript (SQLite resets transaction state in scripts)
            conn.execute("PRAGMA foreign_keys = ON;")
            self._migrate_review_role_checks(conn)
            # Idempotent lightweight column migrations for existing databases
            migrations = [
                ("users", "email_verified", "INTEGER NOT NULL DEFAULT 0 CHECK (email_verified IN (0, 1))"),
                ("users", "preferences_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("reviews", "required_reviewers", "INTEGER NOT NULL DEFAULT 2 CHECK (required_reviewers >= 1)"),
                ("reviews", "conflict_resolution_method", "TEXT NOT NULL DEFAULT 'consensus' CHECK (conflict_resolution_method IN ('consensus', 'majority'))"),
                ("reviews", "archived_at", "TEXT"),
                ("reviews", "archived_by", "TEXT REFERENCES users(id) ON DELETE SET NULL"),
                ("reviews", "deleted_at", "TEXT"),
                ("reviews", "deleted_by", "TEXT REFERENCES users(id) ON DELETE SET NULL"),
                ("reviews", "retention_days", "INTEGER NOT NULL DEFAULT 30 CHECK (retention_days >= 1)"),
                ("reviews", "ai_config_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("search_batches", "source_type", "TEXT NOT NULL DEFAULT 'database'"),
                ("search_batches", "status", "TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'deleted'))"),
                ("search_batches", "deleted_at", "TEXT"),
                ("search_batches", "deleted_by", "TEXT REFERENCES users(id) ON DELETE SET NULL"),
                ("search_batches", "records_skipped", "INTEGER NOT NULL DEFAULT 0 CHECK (records_skipped >= 0)"),
                ("search_batches", "database_total_reported", "INTEGER"),
                ("search_batches", "searched_at", "TEXT"),
                ("search_batches", "imported_at", "TEXT"),
                ("search_batches", "search_timezone", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "platform_interface", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "collection_index", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "date_coverage_start", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "date_coverage_end", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "language_filters", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "limits_filters", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "peer_reviewed_by", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "peer_review_notes", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "is_update_search", "INTEGER NOT NULL DEFAULT 0 CHECK (is_update_search IN (0, 1))"),
                ("search_batches", "prior_work_reuse", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "notes", "TEXT NOT NULL DEFAULT ''"),
                ("search_batches", "snowball_direction", "TEXT"),
                ("search_batches", "snowball_seed_count", "INTEGER"),
                ("search_batches", "snowball_provider", "TEXT"),
                ("articles", "is_pilot", "INTEGER NOT NULL DEFAULT 0 CHECK (is_pilot IN (0, 1))"),
                ("articles", "fulltext_status", "TEXT NOT NULL DEFAULT 'not_sought' CHECK (fulltext_status IN ('not_sought', 'sought', 'retrieved', 'not_retrieved', 'assessed', 'excluded', 'included'))"),
                ("articles", "duplicate_group_id", "TEXT"),
                ("articles", "record_status", "TEXT NOT NULL DEFAULT 'active' CHECK (record_status IN ('active', 'deleted'))"),
                ("articles", "deleted_at", "TEXT"),
                ("articles", "deleted_by", "TEXT REFERENCES users(id) ON DELETE SET NULL"),
                ("articles", "copied_from_review_id", "TEXT"),
                ("articles", "copied_from_article_id", "TEXT"),
                ("article_pdfs", "library_file_id", "TEXT REFERENCES library_files(id) ON DELETE SET NULL"),
                ("screening_decisions", "version", "INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1)"),
                ("extractions", "schema_version", "INTEGER NOT NULL DEFAULT 1 CHECK (schema_version >= 1)"),
                ("extractions", "status", "TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('not_started', 'in_progress', 'completed'))"),
                ("extractions", "completed_at", "TEXT"),
            ]
            for table_name, col_name, col_def in migrations:
                cols = {
                    str(r["name"])
                    for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
                }
                if col_name not in cols:
                    conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")

            # Idempotent backfill from screening_decisions -> article_user_annotations
            dec_rows = conn.execute(
                """
                SELECT sd.review_id, sd.article_id, sd.user_id, sd.stage,
                       sd.notes, sd.labels, sd.criteria_checks,
                       sd.evidence_quote, sd.evidence_page,
                       COALESCE(sd.version, 1) AS version, sd.updated_at
                FROM screening_decisions sd
                WHERE (
                    trim(sd.notes) != ''
                    OR sd.labels != '[]'
                    OR trim(sd.evidence_quote) != ''
                    OR sd.evidence_page IS NOT NULL
                    OR sd.criteria_checks != '{}'
                )
                  AND NOT EXISTS (
                    SELECT 1 FROM article_user_annotations aua
                    WHERE aua.article_id = sd.article_id
                      AND aua.user_id = sd.user_id
                      AND aua.stage = sd.stage
                )
                """
            ).fetchall()
            for r in dec_rows:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO article_user_annotations (
                        id, review_id, article_id, user_id, stage,
                        notes, labels, criteria_checks, evidence_quote, evidence_page,
                        version, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_id(),
                        r["review_id"],
                        r["article_id"],
                        r["user_id"],
                        r["stage"],
                        r["notes"],
                        r["labels"],
                        r["criteria_checks"],
                        r["evidence_quote"],
                        r["evidence_page"],
                        r["version"],
                        r["updated_at"],
                        r["updated_at"],
                    ),
                )

            # Idempotent backfill for article_source_records (own batch + merged duplicates' batches)
            conn.execute(
                """
                INSERT OR IGNORE INTO article_source_records (
                    id, review_id, article_id, batch_id, original_article_id,
                    source_status, raw_payload, created_at
                )
                SELECT lower(hex(randomblob(16))), a.review_id, a.id, a.batch_id, a.id,
                       CASE WHEN COALESCE(sb.status, 'active') = 'deleted' THEN 'deleted' ELSE 'active' END,
                       a.raw_payload, a.created_at
                FROM articles a
                JOIN search_batches sb ON sb.id = a.batch_id
                WHERE a.batch_id IS NOT NULL
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO article_source_records (
                    id, review_id, article_id, batch_id, original_article_id,
                    source_status, raw_payload, created_at
                )
                SELECT lower(hex(randomblob(16))), a.review_id, a.duplicate_of_id, a.batch_id, a.id,
                       CASE WHEN COALESCE(sb.status, 'active') = 'deleted' THEN 'deleted' ELSE 'active' END,
                       a.raw_payload, a.created_at
                FROM articles a
                JOIN articles surv ON surv.id = a.duplicate_of_id
                JOIN search_batches sb ON sb.id = a.batch_id
                WHERE a.dedup_status = 'resolved_duplicate'
                  AND a.duplicate_of_id IS NOT NULL
                  AND a.batch_id IS NOT NULL
                """
            )

            # Idempotent backfill from legacy article_pdfs -> article_attachments
            legacy_pdf_rows = conn.execute(
                """
                SELECT ap.*, a.review_id
                FROM article_pdfs ap
                JOIN articles a ON a.id = ap.article_id
                WHERE NOT EXISTS (
                    SELECT 1 FROM article_attachments aa
                    WHERE aa.article_id = ap.article_id
                      AND aa.status = 'active'
                )
                """
            ).fetchall()
            for row in legacy_pdf_rows:
                fpath = Path(str(row["file_path"]))
                size_bytes = 0
                sha256_val = ""
                if fpath.is_file():
                    try:
                        raw = fpath.read_bytes()
                        size_bytes = len(raw)
                        sha256_val = hashlib.sha256(raw).hexdigest()
                    except OSError:
                        sha256_val = ""
                if not sha256_val:
                    sha256_val = hashlib.sha256(str(row["file_path"]).encode("utf-8")).hexdigest()
                source_val = "library" if row["library_file_id"] else str(row["source"])
                conn.execute(
                    """
                    INSERT OR IGNORE INTO article_attachments (
                        id, review_id, article_id, attachment_type, file_path,
                        original_filename, sha256, size_bytes, source,
                        version, is_primary, pipeline_status, pipeline_error,
                        page_count, extracted_pages_json, ocr_pages_json,
                        ocr_applied, ocr_provider, ocr_error, library_file_id,
                        status, created_at
                    ) VALUES (?, ?, ?, 'published', ?, ?, ?, ?, ?, 1, 1, 'ready', '', ?, ?, '[]', 0, '', '', ?, 'active', ?)
                    """,
                    (
                        str(row["id"]),
                        str(row["review_id"]),
                        str(row["article_id"]),
                        str(row["file_path"]),
                        str(row["original_filename"]),
                        sha256_val,
                        size_bytes,
                        source_val,
                        int(row["page_count"] or 0),
                        str(row["extracted_pages_json"] or "[]"),
                        row["library_file_id"],
                        str(row["created_at"]),
                    ),
                )

            # Idempotent backfill for extraction_schema_snapshots
            conn.execute(
                """
                INSERT OR IGNORE INTO extraction_schema_snapshots (
                    id, review_id, version, fields_json, created_at
                )
                SELECT lower(hex(randomblob(16))), es.review_id, es.version, es.fields_json, es.updated_at
                FROM extraction_schemas es
                """
            )

    def get_pragmas(self) -> dict[str, Any]:
        """Inspect active SQLite connection pragmas (used in health checks and tests)."""
        with self.connect() as conn:
            journal_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
            foreign_keys = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
            busy_timeout = conn.execute("PRAGMA busy_timeout;").fetchone()[0]
            return {
                "journal_mode": str(journal_mode).lower(),
                "foreign_keys": int(foreign_keys),
                "busy_timeout": int(busy_timeout),
            }

    def list_tables(self) -> set[str]:
        """Return user-defined table names present in the SQLite catalog."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%';"
            ).fetchall()
            return {str(row["name"]) for row in rows}

    @staticmethod
    def record_audit(
        conn: sqlite3.Connection,
        *,
        action: str,
        target_type: str,
        target_id: str,
        user_id: str | None = None,
        review_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditLogEntry:
        """Append an immutable audit log record inside an active DB transaction."""
        entry_id = new_id()
        created_at = utc_now_iso()
        payload = details or {}
        conn.execute(
            """
            INSERT INTO audit_log (
                id, review_id, user_id, action, target_type, target_id, details_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_id,
                review_id,
                user_id,
                action,
                target_type,
                target_id,
                json_dumps(payload),
                created_at,
            ),
        )
        return AuditLogEntry(
            id=entry_id,
            review_id=review_id,
            user_id=user_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=payload,
            created_at=created_at,
        )

    def list_audit_logs(
        self, *, review_id: str | None = None, limit: int = 100
    ) -> list[AuditLogEntry]:
        """Retrieve recent audit log entries (optionally scoped to a single review)."""
        with self.connect() as conn:
            if review_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM audit_log
                    WHERE review_id = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                    """,
                    (review_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM audit_log
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [
            AuditLogEntry(
                id=row["id"],
                review_id=row["review_id"],
                user_id=row["user_id"],
                action=row["action"],
                target_type=row["target_type"],
                target_id=row["target_id"],
                details=json_loads(row["details_json"], default={}),
                created_at=row["created_at"],
            )
            for row in rows
        ]
