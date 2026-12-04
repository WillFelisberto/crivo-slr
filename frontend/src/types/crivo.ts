export type ReviewRole = 'owner' | 'collaborator' | 'reviewer' | 'viewer';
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

export interface ReviewSummary {
  id: string;
  title: string;
  description: string;
  framework: ProtocolFramework;
  blind_mode: boolean;
  required_reviewers: number;
  my_role: ReviewRole;
  member_count: number;
  total_articles: number;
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
  my_role: ReviewRole;
  protocol: ReviewProtocol;
  members: ReviewMemberInfo[];
  total_articles: number;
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
  created_by: string;
  created_at: string;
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
  created_at: string;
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
  attach_agent?: boolean;
}
