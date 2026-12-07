export type ReviewRole =
  | 'owner'
  | 'review_admin'
  | 'collaborator'
  | 'reviewer'
  | 'viewer';

export type ReviewPermission =
  | 'view_review'
  | 'screen_and_extract'
  | 'import_and_curate'
  | 'edit_protocol'
  | 'toggle_blind_and_resolve'
  | 'manage_members'
  | 'manage_review_lifecycle'
  | 'delete_review'
  | 'manage_team_and_review';

export const ROLE_PERMISSIONS: Record<ReviewRole, ReadonlyArray<ReviewPermission>> = {
  owner: [
    'view_review',
    'screen_and_extract',
    'import_and_curate',
    'edit_protocol',
    'toggle_blind_and_resolve',
    'manage_members',
    'manage_review_lifecycle',
    'delete_review',
    'manage_team_and_review',
  ],
  review_admin: [
    'view_review',
    'screen_and_extract',
    'import_and_curate',
    'edit_protocol',
    'toggle_blind_and_resolve',
    'manage_members',
    'manage_review_lifecycle',
  ],
  collaborator: [
    'view_review',
    'screen_and_extract',
    'import_and_curate',
    'edit_protocol',
  ],
  reviewer: ['view_review', 'screen_and_extract'],
  viewer: ['view_review'],
};

export function hasReviewPermission(
  role: ReviewRole | undefined,
  permission: ReviewPermission,
): boolean {
  if (!role) return false;
  return ROLE_PERMISSIONS[role]?.includes(permission) ?? false;
}
export type ProtocolFramework = 'PICO' | 'PICOC' | 'PECO' | 'SPIDER' | 'FREE';
export type DedupStatus = 'unique' | 'pending_duplicate' | 'resolved_duplicate' | 'not_duplicate';
export type ArticleStage = 'screening' | 'fulltext' | 'included' | 'excluded';
export type ScreeningStage = 'tiab' | 'fulltext';
export type DecisionValue = 'include' | 'exclude' | 'maybe';
export type ConsensusValue = 'undecided' | 'include' | 'exclude' | 'maybe';
export type PdfStatus = 'none' | 'uploaded' | 'not_retrieved';
export type BatchSourceType = 'database' | 'citation_searching' | 'other';
export type SnowballDirection = 'backward' | 'forward' | 'both';

export interface UserPublic {
  id: string;
  username: string;
  email: string;
  display_name: string;
  is_system_agent: boolean;
  is_local_owner: boolean;
  email_verified: boolean;
  created_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserPublic;
}

export interface ReviewMemberInfo {
  review_id: string;
  user: UserPublic;
  role: ReviewRole;
  added_at: string;
}

export interface ReviewInvitationInfo {
  id: string;
  review_id: string;
  email: string;
  role: ReviewRole;
  status: string;
  invited_by: string;
  expires_at: string;
  created_at: string;
}

export interface InviteMemberResult {
  outcome: 'member_added' | 'invitation_sent';
  member: ReviewMemberInfo | null;
  invitation: ReviewInvitationInfo | null;
  email_dispatched: boolean;
}

export interface FrameworkDimension {
  label: string;
  description: string;
  terms: string[];
  color: string;
}

export interface ResearchQuestion {
  id: string;
  question: string;
  motivation: string;
}

export interface CriterionItem {
  code: string;
  text: string;
}

export interface ReviewProtocol {
  framework: ProtocolFramework;
  framework_data: Record<string, FrameworkDimension>;
  research_questions: ResearchQuestion[];
  inclusion_criteria: CriterionItem[];
  exclusion_criteria: CriterionItem[];
  exclusion_reasons: string[];
  labels_catalog: string[];
  keywords_include: string[];
  keywords_exclude: string[];
}

export type ReviewLifecycleFilter = 'active' | 'archived' | 'deleted' | 'all';

export type ConflictResolutionMethod = 'consensus' | 'majority';

export interface ReviewSummary {
  id: string;
  title: string;
  description: string;
  framework: ProtocolFramework;
  blind_mode: boolean;
  required_reviewers: number;
  conflict_resolution_method?: ConflictResolutionMethod;
  my_role: ReviewRole;
  member_count: number;
  total_articles: number;
  lifecycle_status?: 'active' | 'archived' | 'deleted';
  archived_at?: string | null;
  archived_by?: string | null;
  deleted_at?: string | null;
  deleted_by?: string | null;
  retention_days?: number;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface ReviewDetail {
  id: string;
  title: string;
  description: string;
  blind_mode: boolean;
  required_reviewers: number;
  conflict_resolution_method?: ConflictResolutionMethod;
  my_role: ReviewRole;
  protocol: ReviewProtocol;
  members: ReviewMemberInfo[];
  total_articles: number;
  lifecycle_status?: 'active' | 'archived' | 'deleted';
  archived_at?: string | null;
  archived_by?: string | null;
  deleted_at?: string | null;
  deleted_by?: string | null;
  retention_days?: number;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface SearchBatchInfo {
  id: string;
  review_id: string;
  source_name: string;
  source_type: BatchSourceType;
  search_query: string;
  filename: string;
  file_format: string;
  records_imported: number;
  status?: 'active' | 'deleted';
  deleted_at?: string | null;
  deleted_by?: string | null;
  active_articles_count?: number;
  created_by: string;
  created_at: string;
}

export interface BatchDeletionImpact {
  batch_id: string;
  source_name: string;
  total_linked_articles: number;
  exclusive_articles_count: number;
  shared_preserved_count: number;
  exclusive_with_decisions_count: number;
  exclusive_article_ids: string[];
  shared_article_ids: string[];
}

export interface BatchLifecycleResult {
  batch: SearchBatchInfo;
  affected_articles_count: number;
  shared_preserved_count: number;
}

export interface ArticleRecord {
  id: string;
  review_id: string;
  batch_id: string | null;
  title: string;
  normalized_title: string;
  abstract: string;
  authors: string[];
  year: number | null;
  journal: string;
  volume: string;
  issue: string;
  pages: string;
  doi: string | null;
  pmid: string | null;
  arxiv_id: string | null;
  url: string;
  language: string;
  publication_type: string;
  keywords: string[];
  dedup_status: DedupStatus;
  duplicate_of_id: string | null;
  duplicate_similarity: number | null;
  ai_rating: number | null;
  stage: ArticleStage;
  consensus_tiab: ConsensusValue;
  consensus_fulltext: ConsensusValue;
  consensus_exclusion_reason: string | null;
  labels: string[];
  pdf_status: PdfStatus;
  is_pilot: boolean;
  record_status?: 'active' | 'deleted';
  deleted_at?: string | null;
  deleted_by?: string | null;
  copied_from_review_id?: string | null;
  copied_from_article_id?: string | null;
  created_at: string;
}

export interface ArticleLifecycleResult {
  review_id: string;
  action: 'soft_delete' | 'restore' | 'purge';
  affected_count: number;
  article_ids: string[];
}

export interface CopyArticlesRequest {
  target_review_id: string;
  article_ids: string[];
  fields?: string[] | null;
  copy_pdfs?: boolean;
  copy_labels?: boolean;
  copy_decisions?: boolean;
  skip_duplicates?: boolean;
}

export interface CopyArticlesResult {
  source_review_id: string;
  target_review_id: string;
  target_batch_id: string;
  copied_count: number;
  skipped_duplicate_count: number;
  pdfs_copied_count: number;
  copied_article_ids: string[];
  skipped_article_ids: string[];
}

export interface DuplicateResolutionHistoryItem {
  id: string;
  review_id: string;
  survivor_id: string;
  discarded_id: string;
  involved_ids_json: string;
  similarity: number | null;
  match_reason: string;
  user_id: string | null;
  timestamp: string;
  snapshot_json: string;
  action: string;
}

export interface DeduplicationReport {
  review_id: string;
  total_scanned: number;
  auto_resolved_count: number;
  pending_duplicates_count: number;
  unique_remaining_count: number;
  resolved_total_in_review: number;
}

export interface ImportBatchResult {
  batch: SearchBatchInfo;
  imported_count: number;
  skipped_empty_count: number;
  deduplication: DeduplicationReport | null;
}

export interface DuplicatePairItem {
  duplicate: ArticleRecord;
  survivor: ArticleRecord;
  similarity: number;
  similarity_pct: number;
  match_reason: string;
}

export interface SnowballReport {
  review_id: string;
  direction: SnowballDirection;
  seed_articles_count: number;
  seeds_resolved_in_openalex: number;
  candidates_fetched: number;
  batch_id: string | null;
  imported_count: number;
  duplicates_flagged_or_resolved: number;
}

export interface CalibrationSampleReport {
  review_id: string;
  seed: number;
  sample_size_requested: number;
  pilot_articles_count: number;
  pilot_article_ids: string[];
}

export interface ReviewBackupSummary {
  review_id: string;
  title: string;
  batches_restored: number;
  articles_restored: number;
  decisions_restored: number;
  extractions_restored: number;
  pdfs_restored: number;
}

export interface AuditLogEntry {
  id: string;
  review_id: string | null;
  user_id: string | null;
  action: string;
  target_type: string;
  target_id: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface ReviewCreatePayload {
  title: string;
  description?: string;
  framework?: ProtocolFramework;
  blind_mode?: boolean;
  required_reviewers?: number;
  conflict_resolution_method?: 'consensus' | 'majority';
  attach_agent?: boolean;
}

export interface ScreeningDecisionRecord {
  id: string;
  article_id: string;
  review_id: string;
  user_id: string;
  username: string;
  display_name: string;
  is_system_agent: boolean;
  stage: ScreeningStage;
  decision: DecisionValue;
  exclusion_reason: string | null;
  criteria_checks: Record<string, string>;
  labels: string[];
  notes: string;
  evidence_quote: string;
  evidence_page: number | null;
  version?: number;
  updated_at: string;
}

export interface ArticleAnnotationRecord {
  id: string;
  review_id: string;
  article_id: string;
  user_id: string;
  username: string;
  display_name: string;
  stage: ScreeningStage;
  notes: string;
  labels: string[];
  criteria_checks: Record<string, string>;
  evidence_quote: string;
  evidence_page: number | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface ScreeningHistoryEntry {
  id: string;
  review_id: string;
  article_id: string;
  user_id: string;
  username: string;
  display_name: string;
  stage: ScreeningStage;
  action_type: 'decision' | 'annotation' | 'undo';
  prev_decision: DecisionValue | null;
  new_decision: DecisionValue | null;
  prev_reason: string | null;
  new_reason: string | null;
  prev_labels: string[];
  new_labels: string[];
  prev_notes: string;
  new_notes: string;
  prev_evidence_quote: string;
  new_evidence_quote: string;
  prev_evidence_page: number | null;
  new_evidence_page: number | null;
  actor_id: string;
  source: 'web' | 'mcp' | 'ai';
  correlation_id: string;
  target_version: number;
  undoes_history_id: string | null;
  created_at: string;
}

export interface UndoActionResult {
  undone_history_id: string;
  new_history_id: string;
  article_id: string;
  stage: ScreeningStage;
  restored_decision: DecisionValue | null;
  restored_annotation: ArticleAnnotationRecord | null;
  current_version: number;
}

export interface ArticleScreeningView {
  article: ArticleRecord;
  blind_mode: boolean;
  my_tiab_decision: ScreeningDecisionRecord | null;
  my_fulltext_decision: ScreeningDecisionRecord | null;
  my_annotation?: ArticleAnnotationRecord | null;
  visible_labels: string[];
  peer_decisions: ScreeningDecisionRecord[];
  peer_annotations?: ArticleAnnotationRecord[];
  has_conflict: boolean | null;
}

export interface WorkbenchFilterParams {
  stage?: ArticleStage | null;
  screening_stage?: ScreeningStage;
  record_status?: 'active' | 'deleted' | 'all';
  my_decision?: 'undecided' | 'include' | 'exclude' | 'maybe' | null;
  consensus_filter?: 'undecided' | 'include' | 'exclude' | 'maybe' | 'conflict' | null;
  reviewer_id?: string | null;
  reviewer_decision?: DecisionValue | null;
  min_rating?: number | null;
  unrated_only?: boolean;
  dedup_status?: DedupStatus | null;
  exclusion_reason?: string | null;
  label?: string | null;
  pdf_status?: PdfStatus | null;
  batch_id?: string | null;
  pilot_only?: boolean | null;
  year?: number | null;
  journal?: string | null;
  author?: string | null;
  language?: string | null;
  publication_type?: string | null;
  highlight_term?: string | null;
  search?: string;
  sort_by?:
    | 'rating_desc'
    | 'rating_asc'
    | 'year_desc'
    | 'year_asc'
    | 'title_asc'
    | 'created_asc'
    | 'created_desc';
  limit?: number;
  offset?: number;
}

export interface ReviewerProgressFacet {
  user_id: string;
  username: string;
  display_name: string;
  is_system_agent: boolean;
  decided: number;
  undecided: number;
  include: number;
  exclude: number;
  maybe: number;
}

export interface BatchFacetCount {
  batch_id: string;
  source_name: string;
  count: number;
}

export interface WorkbenchFacets {
  review_id: string;
  blind_mode: boolean;
  total_active_articles: number;
  decisions: Record<string, number | null>;
  my_decisions: Record<string, number>;
  reviewer_progress: ReviewerProgressFacet[];
  stages: Record<string, number>;
  minimum_rating: Record<string, number>;
  highlights: {
    include: Record<string, number>;
    exclude: Record<string, number>;
    dimensions: Record<string, number>;
  };
  duplicates: Record<string, number>;
  exclusion_reasons: Record<string, number>;
  labels: Record<string, number>;
  pdf_status: Record<string, number>;
  batches: BatchFacetCount[];
  years: Record<string, number>;
  journals: Record<string, number>;
  authors: Record<string, number>;
  languages: Record<string, number>;
  publication_types: Record<string, number>;
  pilot: Record<string, number>;
  deleted_articles_count?: number;
}

export interface ComputeRatingsReport {
  review_id: string;
  trained_on_count: number;
  include_train_count: number;
  exclude_train_count: number;
  articles_rated_count: number;
  rating_distribution: Record<string, number>;
  top_positive_terms: string[];
  top_negative_terms: string[];
}

export interface PdfPageText {
  page: number;
  text: string;
}

export interface ArticleFullTextResponse {
  article_id: string;
  title: string;
  original_filename: string;
  source: string;
  page_count: number;
  pages: PdfPageText[];
  attachment_id?: string | null;
  sha256?: string;
  pipeline_status?: string;
  ocr_applied?: boolean;
  ocr_provider?: string;
  text_source?: 'native' | 'ocr' | 'empty';
}

export type AttachmentType =
  | 'published'
  | 'preprint'
  | 'supplement'
  | 'correction'
  | 'other';

export type PdfPipelineStatus =
  | 'uploaded'
  | 'validating'
  | 'extracting'
  | 'ocr_pending'
  | 'ready'
  | 'failed';

export interface ArticleAttachmentInfo {
  id: string;
  review_id: string;
  article_id: string;
  attachment_type: AttachmentType;
  original_filename: string;
  sha256: string;
  size_bytes: number;
  source: string;
  version: number;
  is_primary: boolean;
  pipeline_status: PdfPipelineStatus;
  pipeline_error: string;
  page_count: number;
  ocr_applied: boolean;
  ocr_provider: string;
  ocr_error: string;
  library_file_id: string | null;
  uploaded_by: string | null;
  replaced_by_id: string | null;
  status: 'active' | 'replaced' | 'removed';
  removed_at: string | null;
  removed_by: string | null;
  created_at: string;
}

export interface BulkPdfCandidateMatch {
  article_id: string;
  article_title: string;
  year: number | null;
  doi: string | null;
  match_method: string;
  confidence: number;
  reason: string;
}

export interface BulkPdfPreviewItem {
  staging_id: string | null;
  filename: string;
  sha256: string;
  size_bytes: number;
  page_count: number;
  pipeline_status: PdfPipelineStatus;
  pipeline_error: string;
  match_status: 'matched' | 'ambiguous' | 'unmatched' | 'failed';
  suggested_article_id: string | null;
  suggested_article_title: string | null;
  match_method: string | null;
  confidence: number;
  reason: string;
  candidates: BulkPdfCandidateMatch[];
}

export interface BulkPdfPreviewReport {
  review_id: string;
  total_files: number;
  matched_count: number;
  ambiguous_count: number;
  unmatched_count: number;
  failed_count: number;
  items: BulkPdfPreviewItem[];
}

export interface BulkPdfConfirmAssignment {
  staging_id: string;
  article_id: string;
  attachment_type: AttachmentType;
  is_primary: boolean;
}

export interface PdfReferenceArticleDraft {
  title: string;
  abstract: string;
  authors: string[];
  year: number | null;
  journal: string;
  volume?: string;
  issue?: string;
  pages?: string;
  doi: string | null;
  pmid: string | null;
  arxiv_id: string | null;
  url: string;
  language?: string;
  publication_type?: string;
  keywords: string[];
}

export interface PdfReferenceSuggestion {
  staging_id: string;
  filename: string;
  sha256: string;
  size_bytes: number;
  page_count: number;
  pipeline_status: PdfPipelineStatus;
  status:
    | 'ready_for_confirmation'
    | 'missing_doi'
    | 'ambiguous_doi'
    | 'metadata_not_found';
  requires_confirmation: boolean;
  detected_doi: string | null;
  candidate_dois: string[];
  detected_pmid: string | null;
  detected_arxiv_id: string | null;
  metadata_source: string;
  suggested_article: PdfReferenceArticleDraft;
  duplicate_article_id: string | null;
  duplicate_article_title: string | null;
  warnings: string[];
}

export interface ConfirmPdfReferenceResult {
  article: ArticleRecord;
  attachment: ArticleAttachmentInfo;
  batch_id: string;
}

export interface OcrRunResult {
  attachment: ArticleAttachmentInfo;
  success: boolean;
  ocr_provider: string;
  chars_extracted: number;
  error: string;
  sha256_preserved: boolean;
  original_readable: boolean;
}

export interface EvidenceLocationMatch {
  found: boolean;
  page: number | null;
  matched_snippet: string;
}

export interface BulkPdfUploadReport {
  review_id: string;
  total_files: number;
  matched_count: number;
  matched: Array<{
    filename: string;
    article_id: string;
    article_title: string;
    match_method: string;
    confidence: number;
  }>;
  unmatched: Array<{ filename: string; reason: string }>;
}

export interface OpenAccessFetchReport {
  review_id: string;
  attempted_count: number;
  downloaded_count: number;
  already_uploaded_count: number;
  not_found_count: number;
}

export type ExtractionFieldType =
  | 'text'
  | 'textarea'
  | 'number'
  | 'select'
  | 'multi_select'
  | 'boolean';

export type ExtractionSectionType = 'extraction' | 'quality';
export type ExtractionTemplateId =
  | 'slr_matrix'
  | 'kitchenham_qa'
  | 'cochrane_rob2'
  | 'newcastle_ottawa';

export type ExtractionStatus = 'not_started' | 'in_progress' | 'completed';

export interface ExtractionFieldDef {
  id: string;
  label: string;
  section: ExtractionSectionType;
  field_type: ExtractionFieldType;
  description: string;
  group?: string;
  order?: number;
  active?: boolean;
  required: boolean;
  evidence_required?: boolean;
  options: string[];
  option_scores: Record<string, number>;
}

export interface ExtractionSchemaRecord {
  id: string;
  review_id: string;
  version: number;
  fields: ExtractionFieldDef[];
  max_quality_score: number;
  updated_at: string;
}

export interface ExtractionFieldValue {
  value: unknown;
  evidence_quote: string;
  evidence_page: number | null;
  notes: string;
}

export interface ExtractionRecord {
  id: string;
  article_id: string;
  review_id: string;
  user_id: string;
  username: string;
  display_name: string;
  is_system_agent: boolean;
  is_consensus: boolean;
  schema_version?: number;
  status?: ExtractionStatus;
  completed_at?: string | null;
  values: Record<string, ExtractionFieldValue>;
  quality_total_score: number | null;
  updated_at: string;
}

export interface ArticleExtractionsView {
  article_id: string;
  review_id: string;
  blind_mode: boolean;
  schema_def: ExtractionSchemaRecord | null;
  saved_schema_def?: ExtractionSchemaRecord | null;
  my_extraction: ExtractionRecord | null;
  peer_extractions: ExtractionRecord[];
  consensus_extraction: ExtractionRecord | null;
}

export interface ExtractionEnrollmentItem {
  id: string;
  review_id: string;
  article_id: string;
  source_stage: string;
  source_filter: string;
  source_label: string;
  added_by: string;
  added_by_username: string;
  added_at: string;
  status: 'active' | 'removed';
}

export interface ExtractionEnrollResult {
  review_id: string;
  eligible_count: number;
  already_enrolled_count: number;
  enrolled_count: number;
  preview_only: boolean;
  eligible_articles: ArticleRecord[];
  enrollments: ExtractionEnrollmentItem[];
}

export interface ExtractionQueueItem {
  article: ArticleRecord;
  enrollment: ExtractionEnrollmentItem;
  my_status: ExtractionStatus;
  my_schema_version: number | null;
  completed_reviewers_count: number;
  has_consensus: boolean;
}

export interface PaginatedExtractionQueue {
  items: ExtractionQueueItem[];
  total_count: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface ReviewerExtractionProgress {
  user_id: string;
  username: string;
  display_name: string;
  in_progress_count: number;
  completed_count: number;
}

export interface ExtractionProgressReport {
  review_id: string;
  blind_mode: boolean;
  total_enrolled: number;
  my_not_started: number;
  my_in_progress: number;
  my_completed: number;
  consensus_completed: number;
  by_reviewer: ReviewerExtractionProgress[];
}

export interface ConflictItem {
  article: ArticleRecord;
  stage: ScreeningStage;
  conflict_type: 'hard_conflict' | 'maybe_conflict';
  decisions: ScreeningDecisionRecord[];
}

export interface ReviewerPairAgreement {
  reviewer_a_id: string;
  reviewer_a_name: string;
  reviewer_b_id: string;
  reviewer_b_name: string;
  stage: ScreeningStage;
  overlapping_articles: number;
  agreements_count: number;
  conflicts_count: number;
  percent_agreement: number;
  cohens_kappa: number;
  binary_kappa: number | null;
  landis_koch_interpretation: string;
  confusion_matrix: Record<string, Record<string, number>>;
}

export interface InterRaterStatsResponse {
  review_id: string;
  stage: ScreeningStage;
  total_conflicts_open: number;
  pairs: ReviewerPairAgreement[];
}

export interface PrismaSourceCount {
  source_name: string;
  source_type: BatchSourceType;
  batches_count: number;
  records_identified: number;
}

export interface PrismaFlowReport {
  review_id: string;
  review_title: string;
  records_by_source: PrismaSourceCount[];
  total_identified: number;
  database_identified: number;
  other_methods_identified: number;
  duplicates_removed: number;
  records_screened: number;
  records_excluded_tiab: number;
  records_pending_tiab: number;
  reports_sought_for_retrieval: number;
  reports_not_retrieved: number;
  reports_assessed_for_eligibility: number;
  reports_excluded_fulltext_total: number;
  reports_excluded_fulltext_by_reason: Record<string, number>;
  studies_included: number;
  reports_included?: number;
  reports_retrieved?: number;
  records_removed_administratively?: number;
  reconciliation_errors?: string[];
  markdown: string;
}

export interface PaginatedWorkbench {
  items: ArticleScreeningView[];
  total_count: number;
  limit: number;
  offset: number;
  next_offset: number | null;
  has_more: boolean;
}

export interface ArticleStageMembership {
  id: string;
  review_id: string;
  article_id: string;
  stage: ScreeningStage;
  added_at: string;
  added_by: string;
  added_by_username: string;
  source_stage: string;
  source_rule: string;
  status: 'active' | 'removed';
}

export interface BatchStageMembershipResult {
  review_id: string;
  stage: ScreeningStage;
  enrolled_count: number;
  already_enrolled_count: number;
  memberships: ArticleStageMembership[];
}

export type PrismaSChecklistStatus = 'missing' | 'complete' | 'not_applicable';

export interface PrismaSChecklistItem {
  item_number: number;
  section: string;
  title: string;
  title_pt: string;
  status: PrismaSChecklistStatus;
  comment: string;
  updated_at?: string | null;
}

export interface PrismaSRow {
  batch_id: string;
  source_name: string;
  source_type: BatchSourceType;
  search_query: string;
  file_format: string;
  filename: string;
  records_imported: number;
  records_skipped?: number;
  database_total_reported?: number | null;
  search_date?: string | null;
  searched_at?: string | null;
  imported_at?: string;
  search_timezone?: string;
  platform_interface?: string;
  collection_index?: string;
  limits_filters?: string;
  snowball_direction?: string | null;
  snowball_seed_count?: number | null;
  snowball_provider?: string | null;
}

export interface PrismaSAppendix {
  review_id: string;
  review_title: string;
  total_searches: number;
  total_records_retrieved: number;
  rows: PrismaSRow[];
  checklist?: PrismaSChecklistItem[];
  markdown: string;
  csv_text: string;
}

export interface ArticlePdfInfo {
  id: string;
  article_id: string;
  original_filename: string;
  source: string;
  page_count: number;
  created_at: string;
}

export interface LibraryReviewLinkInfo {
  id: string;
  library_file_id: string;
  review_id: string;
  review_title: string;
  article_id: string;
  article_title: string;
  created_at: string;
}

export interface LibraryQuotaInfo {
  used_bytes: number;
  unique_disk_bytes: number;
  quota_bytes: number;
  max_file_bytes: number;
  file_count: number;
  percent_used: number;
}

export interface LibraryFileRecord {
  id: string;
  user_id: string;
  sha256: string;
  size_bytes: number;
  mime_type: string;
  original_filename: string;
  display_name: string;
  page_count: number;
  extraction_status: 'pending' | 'ready' | 'failed';
  metadata_title: string;
  detected_doi: string | null;
  detected_pmid: string | null;
  detected_arxiv_id: string | null;
  links: LibraryReviewLinkInfo[];
  created_at: string;
  updated_at: string;
}

export interface LibraryUploadResult {
  file: LibraryFileRecord;
  deduplicated: boolean;
  quota: LibraryQuotaInfo;
}

export interface LibraryDeletePreview {
  file_id: string;
  display_name: string;
  affected_links_count: number;
  affected_links: LibraryReviewLinkInfo[];
}

export interface LibraryItemCreatePayload {
  title: string;
  abstract?: string;
  authors?: string[];
  year?: number | null;
  journal?: string;
  doi?: string | null;
  pmid?: string | null;
  arxiv_id?: string | null;
  url?: string;
  tags?: string[];
  notes?: string;
  library_file_id?: string | null;
}

export interface LibraryItemRecord {
  id: string;
  user_id: string;
  library_file_id: string | null;
  title: string;
  abstract: string;
  authors: string[];
  year: number | null;
  journal: string;
  doi: string | null;
  pmid: string | null;
  arxiv_id: string | null;
  url: string;
  tags: string[];
  notes: string;
  created_at: string;
  updated_at: string;
}

export interface BulkLibraryAttachReport {
  review_id: string;
  total_files_checked: number;
  matched_count: number;
  unmatched_count: number;
  matched: Array<{
    file_id: string;
    filename: string;
    article_id: string;
    article_title: string;
    match_method: string;
    confidence: number;
  }>;
  unmatched: Array<{
    file_id: string;
    filename: string;
    reason: string;
  }>;
}

export type RobInstrumentKey = 'rob2' | 'mmat' | 'nos_cohort' | 'nos_case_control';
export type RobAssessmentStatus = 'not_started' | 'in_progress' | 'complete';

export interface RobOptionDef {
  value: string;
  label: string;
  label_pt: string;
  score: number | null;
}

export interface RobQuestionDef {
  id: string;
  domain_id: string;
  prompt: string;
  prompt_pt: string;
  options: RobOptionDef[];
  required: boolean;
  conditional_note?: string | null;
  conditional_note_pt?: string | null;
}

export interface RobDomainDef {
  id: string;
  title: string;
  title_pt: string;
  questions: RobQuestionDef[];
  max_stars?: number | null;
}

export interface RobCategoryDef {
  key: string;
  label: string;
  label_pt: string;
  domains: RobDomainDef[];
}

export interface RobInstrumentSpec {
  id: string;
  instrument_key: RobInstrumentKey;
  name: string;
  version: string;
  reference_citation: string;
  license_note: string;
  adopted_at: string;
  algorithm_disclaimer: string;
  algorithm_disclaimer_pt: string;
  requires_outcome: boolean;
  requires_study_category: boolean;
  domains: RobDomainDef[];
  categories: RobCategoryDef[];
  overall_options: string[];
}

export interface RobResponseInput {
  domain_id: string;
  question_id: string;
  response_value: string;
  justification?: string;
  evidence_quote?: string;
  evidence_page?: number | null;
}

export interface RobDomainJudgment {
  domain_id: string;
  suggested_judgment?: string | null;
  final_judgment?: string | null;
  justification: string;
  evidence_quote: string;
  evidence_page?: number | null;
}

export interface RobSubmitRequest {
  instrument_key: RobInstrumentKey;
  outcome_label?: string;
  study_category?: string | null;
  responses: RobResponseInput[];
  domain_judgments?: Record<string, RobDomainJudgment>;
  final_overall_judgment?: string | null;
  notes?: string;
  mark_complete?: boolean;
}

export interface RobResponseRecord {
  id: string;
  assessment_id: string;
  domain_id: string;
  question_id: string;
  response_value: string;
  justification: string;
  evidence_quote: string;
  evidence_page?: number | null;
  updated_at: string;
}

export interface RobAssessmentRecord {
  id: string;
  review_id: string;
  article_id: string;
  assessor_id: string;
  assessor_username?: string | null;
  assessor_display_name?: string | null;
  instrument_key: RobInstrumentKey;
  instrument_version_id: string;
  outcome_label: string;
  study_category?: string | null;
  status: RobAssessmentStatus;
  is_consensus: boolean;
  suggested_overall_judgment?: string | null;
  final_overall_judgment?: string | null;
  domain_judgments: Record<string, RobDomainJudgment>;
  score_total?: number | null;
  score_max?: number | null;
  notes: string;
  responses: RobResponseRecord[];
  created_at: string;
  updated_at: string;
  completed_at?: string | null;
}

export interface RobUnmatchedAnswer {
  domain_id: string;
  question_id?: string | null;
  kind: 'question' | 'domain_judgment' | 'overall_judgment';
  assessor_values: Record<string, string>;
}

export interface ArticleRobView {
  review_id: string;
  article_id: string;
  instrument_key: RobInstrumentKey;
  outcome_label: string;
  blind_mode_active: boolean;
  my_assessment?: RobAssessmentRecord | null;
  peer_assessments: RobAssessmentRecord[];
  consensus_assessment?: RobAssessmentRecord | null;
  unmatched_answers: RobUnmatchedAnswer[];
  existing_outcomes: string[];
}

export interface RobSummaryItem {
  article_id: string;
  title: string;
  outcome_label: string;
  instrument_key: RobInstrumentKey;
  my_status: RobAssessmentStatus;
  my_suggested_judgment?: string | null;
  my_final_judgment?: string | null;
  consensus_status?: RobAssessmentStatus | null;
  consensus_judgment?: string | null;
  has_unmatched_answers: boolean;
  peer_count: number;
}

export interface RobExportResult {
  format: 'csv' | 'json';
  filename: string;
  content: string;
  record_count: number;
  blind_mode_active: boolean;
}

export type ExportScope = 'all' | 'filtered' | 'selected' | 'duplicates_removed' | 'stage';
export type ExportDecisionMode = 'consensus_only' | 'individual';

export interface ExportCenterRequest {
  scope: ExportScope;
  stage?: string | null;
  article_ids?: string[] | null;
  search?: string;
  decision_mode?: ExportDecisionMode;
  fields?: string[];
}

export interface ExportScopePreview {
  review_id: string;
  scope: ExportScope;
  blind_mode_active: boolean;
  total_articles: number;
  deleted_duplicates_count: number;
  screening_rows_count: number;
  extraction_count: number;
  rob_count: number;
  audit_count: number;
}

export interface StageProgressCounts {
  total_articles: number;
  pending: number;
  include: number;
  exclude: number;
  maybe: number;
  conflicts: number;
}

export interface FullTextRetrievalSummary {
  sought: number;
  retrieved: number;
  not_retrieved: number;
  assessed: number;
  missing_pdfs: number;
}

export interface ExtractionOverviewSummary {
  enrolled: number;
  not_started: number;
  in_progress: number;
  completed: number;
  consensus_completed: number;
}

export interface RobOverviewSummary {
  total_assessments: number;
  in_progress: number;
  completed: number;
  consensus_completed: number;
}

export interface ReviewerOverviewProgress {
  user_id: string;
  username: string;
  display_name: string;
  role: ReviewRole;
  tiab_voted: number;
  tiab_remaining: number;
  fulltext_voted: number;
  fulltext_remaining: number;
  extraction_completed: number;
  rob_completed: number;
  estimated_active_minutes: number;
  is_self: boolean;
}

export interface OverviewAlert {
  code: string;
  severity: 'warning' | 'info';
  target_tab: 'import' | 'workbench' | 'conflicts' | 'extraction' | 'rob' | 'prisma';
  count: number;
  message: string;
  message_pt: string;
}

export interface ReviewProgressReport {
  review_id: string;
  blind_mode: boolean;
  total_active_articles: number;
  pending_duplicates: number;
  included_count: number;
  excluded_count: number;
  tiab: StageProgressCounts;
  fulltext: StageProgressCounts;
  fulltext_retrieval: FullTextRetrievalSummary;
  extraction: ExtractionOverviewSummary;
  risk_of_bias: RobOverviewSummary;
  prisma_s_missing_count: number;
  reviewers: ReviewerOverviewProgress[];
  alerts: OverviewAlert[];
  session_time_rule: string;
}

export type AiProviderType = 'local_heuristic' | 'openai_compatible' | 'mcp_agent';
export type AiTaskType = 'analyzer' | 'reviewer' | 'review_articles' | 'auto_extraction' | 'help_center';
export type AiRunStatus = 'completed' | 'failed' | 'timeout';
export type AiSuggestionStatus = 'suggested' | 'accepted' | 'rejected';

export interface AiProviderConfig {
  provider: AiProviderType;
  model_name: string;
  base_url?: string | null;
  api_key_env: string;
  timeout_seconds: number;
  max_retries: number;
  max_tokens: number;
  temperature: number;
}

export interface AiCriterionEvaluation {
  code: string;
  kind: 'inclusion' | 'exclusion';
  text: string;
  status: 'pass' | 'fail' | 'uncertain';
  rationale: string;
  evidence_quote?: string | null;
  evidence_page?: number | null;
}

export interface AiEvidenceQuote {
  criterion: string;
  quote: string;
  page?: number | null;
}

export interface AiAnalyzerResult {
  ai_run_id: string;
  review_id: string;
  article_id: string;
  stage: ScreeningStage;
  suggested_decision: DecisionValue;
  confidence: number;
  exclusion_reason?: string | null;
  summary: string;
  criteria_evaluations: AiCriterionEvaluation[];
  evidence_quotes: AiEvidenceQuote[];
  provider_name: string;
  model_name: string;
}

export interface AiReviewerQueueItemResult {
  article_id: string;
  decision?: DecisionValue | null;
  exclusion_reason?: string | null;
  evidence_quote?: string | null;
  evidence_page?: number | null;
  blind_redacted?: boolean;
}

export interface AiReviewerBatchResult {
  ai_run_id: string;
  review_id: string;
  stage: ScreeningStage;
  reviewer_username: string;
  processed_count: number;
  items: AiReviewerQueueItemResult[];
}

export interface AiCorpusCitation {
  article_id: string;
  article_title: string;
  quote: string;
  page?: number | null;
}

export interface AiCorpusAnswerResult {
  ai_run_id: string;
  review_id: string;
  question: string;
  answer: string;
  insufficient_evidence: boolean;
  citations: AiCorpusCitation[];
}

export interface AiExtractionSuggestionRecord {
  id: string;
  review_id: string;
  article_id: string;
  ai_run_id: string;
  field_id: string;
  suggested_value: unknown;
  evidence_quote: string;
  evidence_page?: number | null;
  confidence: number;
  status: AiSuggestionStatus;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  created_at: string;
}

export interface AiAutoExtractionResult {
  ai_run_id: string;
  review_id: string;
  article_id: string;
  suggestions: AiExtractionSuggestionRecord[];
}

export interface AiRunRecord {
  id: string;
  review_id: string;
  task_type: AiTaskType;
  provider_name: string;
  model_name: string;
  prompt_template: string;
  params_json: Record<string, unknown>;
  article_id?: string | null;
  requested_by: string;
  status: AiRunStatus;
  output_json: Record<string, unknown>;
  error_message: string;
  duration_ms: number;
  created_at: string;
}

export interface AiHelpResponse {
  ai_run_id: string;
  review_id: string;
  question: string;
  answer: string;
  sources: string[];
}

export interface ReviewReadinessChecklist {
  review_id: string;
  has_criteria: boolean;
  inclusion_criteria_count: number;
  exclusion_criteria_count: number;
  decision_method_configured: boolean;
  conflict_resolution_method: 'consensus' | 'majority';
  required_reviewers: number;
  has_multiple_reviewers: boolean;
  member_count: number;
  blind_mode_enabled: boolean;
  has_imported_batches: boolean;
  total_articles: number;
  pending_duplicates: number;
  dedup_completed: boolean;
  warnings: string[];
}

export type BackgroundJobType =
  | 'deduplication'
  | 'compute_ratings'
  | 'fetch_open_access_pdfs'
  | 'snowballing'
  | 'export_zip';

export type BackgroundJobStatus =
  | 'queued'
  | 'running'
  | 'completed'
  | 'failed'
  | 'cancelled';

export interface BackgroundJobRecord {
  id: string;
  review_id: string;
  requested_by: string;
  job_type: BackgroundJobType;
  payload_json: Record<string, unknown>;
  status: BackgroundJobStatus;
  progress: number;
  progress_message: string;
  attempts: number;
  max_attempts: number;
  next_retry_at?: string | null;
  idempotency_key: string;
  result_json: Record<string, unknown>;
  error: string;
  error_kind: string;
  cancel_requested: boolean;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  updated_at: string;
}
