import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from '@modelcontextprotocol/ext-apps';
import type {
  AiAnalyzerResult,
  AiAutoExtractionResult,
  AiCorpusAnswerResult,
  AiExtractionSuggestionRecord,
  AiHelpResponse,
  AiProviderConfig,
  AiReviewerBatchResult,
  AiRunRecord,
  AiTaskType,
  ArticleAnnotationRecord,
  ArticleAttachmentInfo,
  ArticleExtractionsView,
  ArticleFullTextResponse,
  ArticleRobView,
  ArticleLifecycleResult,
  ArticlePdfInfo,
  ArticleRecord,
  ArticleScreeningView,
  BackgroundJobRecord,
  BackgroundJobType,
  ArticleStageMembership,
  AttachmentType,
  AuditLogEntry,
  AuthTokenResponse,
  BatchDeletionImpact,
  BatchLifecycleResult,
  BatchStageMembershipResult,
  BulkLibraryAttachReport,
  BulkPdfConfirmAssignment,
  BulkPdfPreviewReport,
  BulkPdfUploadReport,
  CalibrationSampleReport,
  ComputeRatingsReport,
  ConflictItem,
  ConflictResolutionMethod,
  ConfirmPdfReferenceResult,
  CopyArticlesRequest,
  CopyArticlesResult,
  DecisionValue,
  DeduplicationReport,
  DuplicatePairItem,
  DuplicateResolutionHistoryItem,
  EvidenceLocationMatch,
  ExportCenterRequest,
  ExportScopePreview,
  ExtractionEnrollResult,
  ExtractionFieldDef,
  ExtractionProgressReport,
  ExtractionRecord,
  ExtractionSchemaRecord,
  ExtractionTemplateId,
  PaginatedExtractionQueue,
  ImportBatchResult,
  InterRaterStatsResponse,
  InviteMemberResult,
  LibraryDeletePreview,
  LibraryFileRecord,
  LibraryItemCreatePayload,
  LibraryItemRecord,
  LibraryQuotaInfo,
  LibraryUploadResult,
  OcrRunResult,
  OpenAccessFetchReport,
  PaginatedWorkbench,
  PdfReferenceArticleDraft,
  PdfReferenceSuggestion,
  PrismaFlowReport,
  PrismaSAppendix,
  PrismaSChecklistItem,
  PrismaSChecklistStatus,
  ProtocolFramework,
  ReviewBackupSummary,
  ReviewCreatePayload,
  ReviewDetail,
  ReviewReadinessChecklist,
  ReviewInvitationInfo,
  ReviewLifecycleFilter,
  ReviewMemberInfo,
  ReviewProgressReport,
  ReviewRole,
  ReviewSummary,
  RobAssessmentRecord,
  RobExportResult,
  RobInstrumentKey,
  RobInstrumentSpec,
  RobSubmitRequest,
  RobSummaryItem,
  ScreeningDecisionRecord,
  ScreeningHistoryEntry,
  ScreeningStage,
  SearchBatchInfo,
  SnowballDirection,
  SnowballReport,
  UndoActionResult,
  UserPublic,
  WorkbenchFacets,
  WorkbenchFilterParams,
} from '../types/crivo';

const TOKEN_STORAGE_KEY = 'crivo_jwt_token';

export type SurfaceMode = 'web' | 'mcp';

export interface HostCapabilitiesSummary {
  message: boolean;
  updateModelContext: boolean;
}

class TransportClient {
  private mode: SurfaceMode = 'web';
  private mcpApp: App | null = null;
  private initPromise: Promise<SurfaceMode> | null = null;
  private hostThemeListeners: Array<(theme: 'light' | 'dark') => void> = [];
  private activeReviewListeners: Array<(reviewId: string) => void> = [];

  public getMode(): SurfaceMode {
    return this.mode;
  }

  public getHostCapabilities(): HostCapabilitiesSummary {
    if (this.mode !== 'mcp' || !this.mcpApp) {
      return { message: false, updateModelContext: false };
    }
    const caps = this.mcpApp.getHostCapabilities();
    return {
      message: Boolean(caps?.message),
      updateModelContext: Boolean(caps?.updateModelContext),
    };
  }

  public onHostThemeChange(cb: (theme: 'light' | 'dark') => void): () => void {
    this.hostThemeListeners.push(cb);
    return () => {
      this.hostThemeListeners = this.hostThemeListeners.filter((fn) => fn !== cb);
    };
  }

  public onActiveReviewHint(cb: (reviewId: string) => void): () => void {
    this.activeReviewListeners.push(cb);
    return () => {
      this.activeReviewListeners = this.activeReviewListeners.filter((fn) => fn !== cb);
    };
  }

  public async initialize(): Promise<SurfaceMode> {
    if (this.initPromise) {
      return this.initPromise;
    }
    this.initPromise = this._detectAndConnect();
    return this.initPromise;
  }

  private async _detectAndConnect(): Promise<SurfaceMode> {
    const isMcpBuild = import.meta.env.VITE_CRIVO_MCP_BUILD === '1';
    const isIframe = typeof window !== 'undefined' && window.parent !== window;
    if (!isIframe && !isMcpBuild) {
      this.mode = 'web';
      return 'web';
    }

    const app = new App({ name: 'Crivo SLR', version: '0.1.0' }, {});

    // Register all handlers BEFORE connect() per Antigravity MCP Apps invariant
    app.ontoolinput = () => {};
    app.ontoolresult = (result) => {
      const sc = result?.structuredContent as Record<string, unknown> | undefined;
      const active = sc?.active_review as { id?: string } | undefined;
      if (active?.id) {
        for (const cb of this.activeReviewListeners) cb(active.id);
      }
    };
    app.onhostcontextchanged = (ctx) => {
      if (ctx.theme) {
        applyDocumentTheme(ctx.theme);
        if (ctx.theme === 'dark' || ctx.theme === 'light') {
          for (const cb of this.hostThemeListeners) cb(ctx.theme);
        }
      }
      if (ctx.styles?.variables) {
        applyHostStyleVariables(ctx.styles.variables);
      }
    };

    try {
      await Promise.race([
        app.connect(),
        new Promise((_, reject) =>
          setTimeout(() => reject(new Error('MCP host connect timeout (15s)')), 15000)
        ),
      ]);
      this.mcpApp = app;
      this.mode = 'mcp';
      const ctx = app.getHostContext();
      if (ctx?.theme) {
        applyDocumentTheme(ctx.theme);
        if (ctx.theme === 'dark' || ctx.theme === 'light') {
          for (const cb of this.hostThemeListeners) cb(ctx.theme);
        }
      }
      if (ctx?.styles?.variables) {
        applyHostStyleVariables(ctx.styles.variables);
      }
      return 'mcp';
    } catch (err) {
      this.mcpApp = null;
      if (isMcpBuild) {
        this.initPromise = null;
        throw err instanceof Error ? err : new Error(String(err));
      }
      this.mode = 'web';
      return 'web';
    }
  }

  // ---------------------------------------------------------------------------
  // JWT Storage (Web Surface)
  // ---------------------------------------------------------------------------

  public getToken(): string | null {
    try {
      return window.localStorage.getItem(TOKEN_STORAGE_KEY);
    } catch {
      return null;
    }
  }

  public setToken(token: string | null): void {
    try {
      if (token) {
        window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
      } else {
        window.localStorage.removeItem(TOKEN_STORAGE_KEY);
      }
    } catch {
      // Ignore storage errors inside isolated iframes
    }
  }

  // ---------------------------------------------------------------------------
  // Low-level REST & MCP Callers
  // ---------------------------------------------------------------------------

  private async http<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    const token = this.getToken();
    if (token) {
      headers.set('Authorization', `Bearer ${token}`);
    }
    if (!(init.body instanceof FormData) && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json');
    }

    const resp = await fetch(path, { ...init, headers });
    if (resp.status === 204) {
      return undefined as T;
    }
    if (!resp.ok) {
      let msg = `HTTP ${resp.status}`;
      try {
        const errJson = await resp.json();
        if (errJson?.detail) msg = String(errJson.detail);
      } catch {
        // fallback to status text
      }
      throw new Error(msg);
    }
    return (await resp.json()) as T;
  }

  private async mcpCall<T>(name: string, args: Record<string, unknown> = {}): Promise<T> {
    if (!this.mcpApp) {
      throw new Error('MCP App host is not connected.');
    }
    const res = await this.mcpApp.callServerTool({ name, arguments: args });
    if (res.isError) {
      const textBlock = res.content?.find((c) => c.type === 'text') as
        | { text?: string }
        | undefined;
      throw new Error(textBlock?.text || `Tool '${name}' failed.`);
    }
    if (res.structuredContent !== undefined) {
      const sc = res.structuredContent as Record<string, unknown>;
      if (
        sc !== null &&
        typeof sc === 'object' &&
        !Array.isArray(sc) &&
        'result' in sc &&
        Object.keys(sc).length === 1
      ) {
        return sc.result as T;
      }
      return res.structuredContent as T;
    }
    const textBlock = res.content?.find((c) => c.type === 'text') as
      | { text?: string }
      | undefined;
    if (textBlock?.text) {
      try {
        return JSON.parse(textBlock.text) as T;
      } catch {
        return textBlock.text as unknown as T;
      }
    }
    return undefined as T;
  }

  public async sendAgentMessage(text: string): Promise<void> {
    if (!this.mcpApp) return;
    await this.mcpApp.sendMessage({
      role: 'user',
      content: [{ type: 'text', text }],
    });
  }

  public async updateChatContext(text: string): Promise<void> {
    if (!this.mcpApp) return;
    await this.mcpApp.updateModelContext({
      content: [{ type: 'text', text }],
    });
  }

  // ---------------------------------------------------------------------------
  // Auth & Session
  // ---------------------------------------------------------------------------

  public async getSessionUser(): Promise<UserPublic | null> {
    const mode = await this.initialize();
    if (mode === 'mcp') {
      const data = await this.mcpCall<{ user: UserPublic }>('app_get_session');
      return data.user;
    }
    if (!this.getToken()) return null;
    try {
      return await this.http<UserPublic>('/api/auth/me');
    } catch {
      this.setToken(null);
      return null;
    }
  }

  public async login(identifier: string, password: string): Promise<AuthTokenResponse> {
    const res = await this.http<AuthTokenResponse>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ identifier, password }),
    });
    this.setToken(res.access_token);
    return res;
  }

  public async forgotPassword(
    email: string,
    locale: string = 'pt-BR'
  ): Promise<{ accepted: boolean; message: string }> {
    return this.http('/api/auth/forgot-password', {
      method: 'POST',
      body: JSON.stringify({ email, locale }),
    });
  }

  public async resetPassword(
    token: string,
    newPassword: string
  ): Promise<{ reset: boolean }> {
    return this.http('/api/auth/reset-password', {
      method: 'POST',
      body: JSON.stringify({ token, new_password: newPassword }),
    });
  }

  public async register(
    payload: {
      username: string;
      email: string;
      display_name: string;
      password: string;
    },
    opts?: { inviteToken?: string; locale?: string }
  ): Promise<AuthTokenResponse> {
    const qs = new URLSearchParams();
    if (opts?.inviteToken) qs.set('invite_token', opts.inviteToken);
    if (opts?.locale) qs.set('locale', opts.locale);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    const res = await this.http<AuthTokenResponse>(`/api/auth/register${suffix}`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    this.setToken(res.access_token);
    return res;
  }

  public async updateProfile(payload: {
    display_name?: string;
    username?: string;
  }): Promise<UserPublic> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_update_profile', { payload });
    }
    return this.http<UserPublic>('/api/auth/me', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  }

  public async changePassword(
    currentPassword: string,
    newPassword: string
  ): Promise<{ changed: boolean }> {
    const payload = { current_password: currentPassword, new_password: newPassword };
    if (this.mode === 'mcp') {
      return this.mcpCall('app_change_password', { payload });
    }
    return this.http<{ changed: boolean }>('/api/auth/change-password', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  public async resendVerification(locale: 'pt-BR' | 'en' = 'pt-BR'): Promise<{ sent: boolean }> {
    return this.http<{ sent: boolean }>(
      `/api/auth/resend-verification?locale=${encodeURIComponent(locale)}`,
      { method: 'POST' }
    );
  }

  public async verifyEmail(token: string): Promise<UserPublic> {
    return this.http<UserPublic>(
      `/api/auth/verify-email?token=${encodeURIComponent(token)}`
    );
  }

  public logout(): void {
    this.setToken(null);
  }

  // ---------------------------------------------------------------------------
  // Reviews, Governance, Team & Backup
  // ---------------------------------------------------------------------------

  public async listReviews(status: ReviewLifecycleFilter = 'active'): Promise<ReviewSummary[]> {
    if (this.mode === 'mcp') return this.mcpCall('app_list_reviews', { status });
    return this.http(`/api/reviews?status=${encodeURIComponent(status)}`);
  }

  public async createReview(payload: ReviewCreatePayload): Promise<ReviewDetail> {
    if (this.mode === 'mcp') return this.mcpCall('app_create_review', { payload });
    return this.http('/api/reviews', { method: 'POST', body: JSON.stringify(payload) });
  }

  public async getReview(reviewId: string): Promise<ReviewDetail> {
    if (this.mode === 'mcp') return this.mcpCall('app_get_review', { review_id: reviewId });
    return this.http(`/api/reviews/${reviewId}`);
  }

  public async archiveReview(reviewId: string): Promise<ReviewDetail> {
    if (this.mode === 'mcp') return this.mcpCall('app_archive_review', { review_id: reviewId });
    return this.http(`/api/reviews/${reviewId}/archive`, { method: 'POST' });
  }

  public async unarchiveReview(reviewId: string): Promise<ReviewDetail> {
    if (this.mode === 'mcp') return this.mcpCall('app_unarchive_review', { review_id: reviewId });
    return this.http(`/api/reviews/${reviewId}/unarchive`, { method: 'POST' });
  }

  public async softDeleteReview(reviewId: string): Promise<ReviewDetail> {
    if (this.mode === 'mcp') return this.mcpCall('app_soft_delete_review', { review_id: reviewId });
    return this.http(`/api/reviews/${reviewId}/soft-delete`, { method: 'POST' });
  }

  public async restoreReview(reviewId: string): Promise<ReviewDetail> {
    if (this.mode === 'mcp') return this.mcpCall('app_restore_review', { review_id: reviewId });
    return this.http(`/api/reviews/${reviewId}/restore`, { method: 'POST' });
  }

  public async updateReviewRetention(
    reviewId: string,
    retentionDays: number
  ): Promise<ReviewDetail> {
    if (this.mode === 'mcp') {
      throw new Error('Retention configuration via MCP not configured; use REST/Web.');
    }
    return this.http(`/api/reviews/${reviewId}/retention`, {
      method: 'PATCH',
      body: JSON.stringify({ retention_days: retentionDays }),
    });
  }

  public async deleteReview(reviewId: string, confirmTitle?: string): Promise<void> {
    if (this.mode === 'mcp') {
      await this.mcpCall('app_delete_review', {
        review_id: reviewId,
        confirm_title: confirmTitle ?? null,
      });
      return;
    }
    const qs =
      confirmTitle !== undefined
        ? `?confirm_title=${encodeURIComponent(confirmTitle)}`
        : '';
    await this.http<void>(`/api/reviews/${reviewId}${qs}`, { method: 'DELETE' });
  }

  public async setBlindMode(reviewId: string, blindMode: boolean): Promise<ReviewDetail> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_set_blind_mode', { review_id: reviewId, blind_mode: blindMode });
    }
    return this.http(`/api/reviews/${reviewId}/blind`, {
      method: 'POST',
      body: JSON.stringify({ blind_mode: blindMode }),
    });
  }

  public async updateQuorum(reviewId: string, requiredReviewers: number): Promise<ReviewDetail> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_update_quorum', {
        review_id: reviewId,
        required_reviewers: requiredReviewers,
      });
    }
    return this.http(`/api/reviews/${reviewId}/quorum`, {
      method: 'POST',
      body: JSON.stringify({ required_reviewers: requiredReviewers }),
    });
  }

  public async updateReviewMetadata(
    reviewId: string,
    payload: {
      title?: string;
      description?: string;
      conflict_resolution_method?: ConflictResolutionMethod;
    }
  ): Promise<ReviewDetail> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_update_review_metadata', {
        review_id: reviewId,
        payload,
      });
    }
    return this.http(`/api/reviews/${reviewId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  }

  public async drawPilotSample(
    reviewId: string,
    sampleSize: number,
    seed: number,
    reset: boolean
  ): Promise<CalibrationSampleReport> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_draw_pilot', {
        review_id: reviewId,
        sample_size: sampleSize,
        seed,
        reset,
      });
    }
    return this.http(`/api/reviews/${reviewId}/pilot`, {
      method: 'POST',
      body: JSON.stringify({ sample_size: sampleSize, seed, reset }),
    });
  }

  public async updateProtocol(
    reviewId: string,
    payload: {
      framework?: ProtocolFramework;
      framework_data?: Record<string, unknown>;
      research_questions?: Array<{ id?: string; question: string; motivation?: string }>;
      inclusion_criteria?: Array<{ code?: string; text: string }>;
      exclusion_criteria?: Array<{ code?: string; text: string }>;
      exclusion_reasons?: string[];
      labels_catalog?: string[];
      keywords_include?: string[];
      keywords_exclude?: string[];
    }
  ): Promise<ReviewDetail> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_update_protocol', { review_id: reviewId, payload });
    }
    return this.http(`/api/reviews/${reviewId}/protocol`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  }

  public async addMember(
    reviewId: string,
    identifier: string,
    role: ReviewRole
  ): Promise<ReviewMemberInfo> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_add_member', { review_id: reviewId, identifier, role });
    }
    return this.http(`/api/reviews/${reviewId}/members`, {
      method: 'POST',
      body: JSON.stringify({ identifier, role }),
    });
  }

  public async inviteMember(
    reviewId: string,
    identifier: string,
    role: ReviewRole,
    locale: 'pt-BR' | 'en' = 'pt-BR'
  ): Promise<InviteMemberResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_invite_member', {
        review_id: reviewId,
        identifier,
        role,
        locale,
      });
    }
    return this.http(
      `/api/reviews/${reviewId}/invitations?locale=${encodeURIComponent(locale)}`,
      {
        method: 'POST',
        body: JSON.stringify({ identifier, role }),
      }
    );
  }

  public async listInvitations(reviewId: string): Promise<ReviewInvitationInfo[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_invitations', { review_id: reviewId });
    }
    return this.http(`/api/reviews/${reviewId}/invitations`);
  }

  public async revokeInvitation(reviewId: string, invitationId: string): Promise<void> {
    if (this.mode === 'mcp') {
      await this.mcpCall('app_revoke_invitation', {
        review_id: reviewId,
        invitation_id: invitationId,
      });
      return;
    }
    await this.http<void>(`/api/reviews/${reviewId}/invitations/${invitationId}`, {
      method: 'DELETE',
    });
  }

  public async acceptInvitation(token: string): Promise<ReviewMemberInfo> {
    return this.http('/api/invitations/accept', {
      method: 'POST',
      body: JSON.stringify({ token }),
    });
  }

  public async updateMemberRole(
    reviewId: string,
    targetUserId: string,
    role: ReviewRole
  ): Promise<ReviewMemberInfo> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_update_member_role', {
        review_id: reviewId,
        target_user_id: targetUserId,
        role,
      });
    }
    return this.http(`/api/reviews/${reviewId}/members/${targetUserId}`, {
      method: 'PATCH',
      body: JSON.stringify({ role }),
    });
  }

  public async removeMember(reviewId: string, targetUserId: string): Promise<void> {
    if (this.mode === 'mcp') {
      await this.mcpCall('app_remove_member', {
        review_id: reviewId,
        target_user_id: targetUserId,
      });
      return;
    }
    await this.http<void>(`/api/reviews/${reviewId}/members/${targetUserId}`, {
      method: 'DELETE',
    });
  }

  // ---------------------------------------------------------------------------
  // Import, Snowballing, Deduplication & Audit Log
  // ---------------------------------------------------------------------------

  public async listBatches(
    reviewId: string,
    includeDeleted = false
  ): Promise<SearchBatchInfo[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_batches', {
        review_id: reviewId,
        include_deleted: includeDeleted,
      });
    }
    return this.http(
      `/api/reviews/${reviewId}/batches?include_deleted=${String(includeDeleted)}`
    );
  }

  public async previewBatchDeletion(
    reviewId: string,
    batchId: string
  ): Promise<BatchDeletionImpact> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_preview_batch_deletion', {
        review_id: reviewId,
        batch_id: batchId,
      });
    }
    return this.http(`/api/reviews/${reviewId}/batches/${batchId}/delete-preview`);
  }

  public async deleteBatch(
    reviewId: string,
    batchId: string
  ): Promise<BatchLifecycleResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_delete_batch', {
        review_id: reviewId,
        batch_id: batchId,
      });
    }
    return this.http(`/api/reviews/${reviewId}/batches/${batchId}`, {
      method: 'DELETE',
    });
  }

  public async restoreBatch(
    reviewId: string,
    batchId: string
  ): Promise<BatchLifecycleResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_restore_batch', {
        review_id: reviewId,
        batch_id: batchId,
      });
    }
    return this.http(`/api/reviews/${reviewId}/batches/${batchId}/restore`, {
      method: 'POST',
    });
  }

  public async listDuplicateHistory(
    reviewId: string,
    limit = 100
  ): Promise<DuplicateResolutionHistoryItem[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_duplicate_history', {
        review_id: reviewId,
        limit,
      });
    }
    return this.http(`/api/reviews/${reviewId}/dedup/history?limit=${limit}`);
  }

  public async restoreDuplicate(
    reviewId: string,
    discardedArticleId: string,
    restoreAs: 'independent' | 'not_duplicate' = 'independent'
  ): Promise<ArticleRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_restore_duplicate', {
        review_id: reviewId,
        discarded_article_id: discardedArticleId,
        restore_as: restoreAs,
      });
    }
    return this.http(`/api/reviews/${reviewId}/dedup/restore`, {
      method: 'POST',
      body: JSON.stringify({
        discarded_article_id: discardedArticleId,
        restore_as: restoreAs,
      }),
    });
  }

  public async softDeleteArticles(
    reviewId: string,
    articleIds: string[],
    reason = ''
  ): Promise<ArticleLifecycleResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_soft_delete_articles', {
        review_id: reviewId,
        article_ids: articleIds,
        reason,
      });
    }
    return this.http(`/api/reviews/${reviewId}/articles/soft-delete`, {
      method: 'POST',
      body: JSON.stringify({ article_ids: articleIds, reason }),
    });
  }

  public async restoreArticles(
    reviewId: string,
    articleIds: string[]
  ): Promise<ArticleLifecycleResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_restore_articles', {
        review_id: reviewId,
        article_ids: articleIds,
      });
    }
    return this.http(`/api/reviews/${reviewId}/articles/restore`, {
      method: 'POST',
      body: JSON.stringify({ article_ids: articleIds }),
    });
  }

  public async purgeDeletedArticles(
    reviewId: string,
    articleIds: string[],
    confirm = true
  ): Promise<ArticleLifecycleResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_purge_deleted_articles', {
        review_id: reviewId,
        article_ids: articleIds,
        confirm,
      });
    }
    return this.http(`/api/reviews/${reviewId}/articles/purge`, {
      method: 'POST',
      body: JSON.stringify({ article_ids: articleIds, confirm }),
    });
  }

  public async copyArticlesBetweenReviews(
    sourceReviewId: string,
    payload: CopyArticlesRequest
  ): Promise<CopyArticlesResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_copy_articles', {
        review_id: sourceReviewId,
        payload,
      });
    }
    return this.http(`/api/reviews/${sourceReviewId}/articles/copy`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  public async importReferenceFile(
    reviewId: string,
    file: File,
    sourceName: string,
    searchQuery: string,
    autoResolveDuplicates: boolean
  ): Promise<ImportBatchResult> {
    if (this.mode === 'mcp') {
      const content = await file.text();
      return this.mcpCall('app_import_reference_content', {
        review_id: reviewId,
        content,
        source_name: sourceName,
        filename: file.name,
        search_query: searchQuery,
        run_dedup: true,
        auto_resolve_duplicates: autoResolveDuplicates,
      });
    }
    const fd = new FormData();
    fd.append('file', file);
    fd.append('source_name', sourceName);
    fd.append('search_query', searchQuery);
    fd.append('run_dedup', 'true');
    fd.append('auto_resolve_duplicates', String(autoResolveDuplicates));
    return this.http(`/api/reviews/${reviewId}/import/file`, {
      method: 'POST',
      body: fd,
    });
  }

  public async importReferenceContent(
    reviewId: string,
    content: string,
    filename: string,
    sourceName: string,
    searchQuery: string,
    autoResolveDuplicates: boolean
  ): Promise<ImportBatchResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_import_reference_content', {
        review_id: reviewId,
        content,
        source_name: sourceName,
        filename,
        search_query: searchQuery,
        run_dedup: true,
        auto_resolve_duplicates: autoResolveDuplicates,
      });
    }
    const blobFile = new File([content], filename, { type: 'text/plain;charset=utf-8' });
    return this.importReferenceFile(
      reviewId,
      blobFile,
      sourceName,
      searchQuery,
      autoResolveDuplicates
    );
  }

  public async importReferencePath(
    reviewId: string,
    filePath: string,
    sourceName: string,
    searchQuery: string,
    autoResolveDuplicates: boolean
  ): Promise<ImportBatchResult> {
    if (this.mode !== 'mcp') {
      throw new Error('Local path import is only available in the Antigravity MCP App.');
    }
    return this.mcpCall('app_import_reference_path', {
      review_id: reviewId,
      file_path: filePath,
      source_name: sourceName,
      search_query: searchQuery,
      run_dedup: true,
      auto_resolve_duplicates: autoResolveDuplicates,
    });
  }

  public async runSnowballing(
    reviewId: string,
    direction: SnowballDirection
  ): Promise<SnowballReport> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_run_snowballing', { review_id: reviewId, direction });
    }
    return this.http(`/api/reviews/${reviewId}/snowball`, {
      method: 'POST',
      body: JSON.stringify({ direction }),
    });
  }

  public async runDeduplication(
    reviewId: string,
    autoResolve: boolean
  ): Promise<DeduplicationReport> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_run_dedup', {
        review_id: reviewId,
        auto_resolve: autoResolve,
      });
    }
    return this.http(`/api/reviews/${reviewId}/dedup/run`, {
      method: 'POST',
      body: JSON.stringify({ auto_resolve: autoResolve }),
    });
  }

  public async listDuplicateCandidates(reviewId: string): Promise<DuplicatePairItem[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_duplicate_candidates', { review_id: reviewId });
    }
    return this.http(`/api/reviews/${reviewId}/dedup/candidates`);
  }

  public async resolveDuplicatePair(
    reviewId: string,
    duplicateArticleId: string,
    action: 'confirm_duplicate' | 'not_duplicate',
    keepArticleId?: string
  ): Promise<void> {
    if (this.mode === 'mcp') {
      await this.mcpCall('app_resolve_duplicate', {
        review_id: reviewId,
        duplicate_article_id: duplicateArticleId,
        action,
        keep_article_id: keepArticleId ?? null,
      });
      return;
    }
    await this.http(`/api/reviews/${reviewId}/dedup/resolve`, {
      method: 'POST',
      body: JSON.stringify({
        duplicate_article_id: duplicateArticleId,
        action,
        keep_article_id: keepArticleId ?? null,
      }),
    });
  }

  public async listAuditLogs(reviewId: string, limit = 100): Promise<AuditLogEntry[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_audit_logs', { review_id: reviewId, limit });
    }
    return this.http(`/api/reviews/${reviewId}/audit-log?limit=${limit}`);
  }

  public async downloadBackupBlob(
    reviewId: string,
    archiveFormat: 'zip' | 'json'
  ): Promise<Blob> {
    if (this.mode === 'mcp') {
      throw new Error('Binary backup download is available via the Web/Docker interface.');
    }
    const headers = new Headers();
    const token = this.getToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const resp = await fetch(
      `/api/reviews/${reviewId}/backup?archive_format=${archiveFormat}`,
      { headers }
    );
    if (!resp.ok) {
      throw new Error(`Backup download failed (HTTP ${resp.status}).`);
    }
    return await resp.blob();
  }

  public async restoreBackupFile(
    file: File,
    titleOverride?: string
  ): Promise<ReviewBackupSummary> {
    if (this.mode === 'mcp') {
      const content = await file.text();
      return this.mcpCall('app_restore_backup_content', {
        content,
        title_override: titleOverride?.trim() || null,
      });
    }
    const fd = new FormData();
    fd.append('file', file);
    if (titleOverride?.trim()) {
      fd.append('title_override', titleOverride.trim());
    }
    return this.http('/api/reviews/restore', { method: 'POST', body: fd });
  }

  public async restoreBackupFromPath(
    filePath: string,
    titleOverride?: string
  ): Promise<ReviewBackupSummary> {
    if (this.mode !== 'mcp') {
      throw new Error('Local path restore is only available in the Antigravity MCP App.');
    }
    return this.mcpCall('app_restore_backup_path', {
      file_path: filePath,
      title_override: titleOverride?.trim() || null,
    });
  }

  public async restoreBackupFromContent(
    content: string,
    titleOverride?: string
  ): Promise<ReviewBackupSummary> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_restore_backup_content', {
        content,
        title_override: titleOverride?.trim() || null,
      });
    }
    const f = new File([content], 'backup.crivo.json', { type: 'application/json' });
    return this.restoreBackupFile(f, titleOverride);
  }

  // ---------------------------------------------------------------------------
  // Workbench, Screening, Compute Ratings & PDFs (Subtask 8)
  // ---------------------------------------------------------------------------

  public async getFacets(
    reviewId: string,
    screeningStage: ScreeningStage = 'tiab'
  ): Promise<WorkbenchFacets> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_facets', {
        review_id: reviewId,
        screening_stage: screeningStage,
      });
    }
    return this.http(`/api/reviews/${reviewId}/facets?screening_stage=${screeningStage}`);
  }

  public async queryWorkbench(
    reviewId: string,
    filters: WorkbenchFilterParams
  ): Promise<ArticleScreeningView[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_query_workbench', { review_id: reviewId, filters });
    }
    return this.http(`/api/reviews/${reviewId}/workbench/query`, {
      method: 'POST',
      body: JSON.stringify(filters),
    });
  }

  public async queryWorkbenchPaginated(
    reviewId: string,
    filters: WorkbenchFilterParams
  ): Promise<PaginatedWorkbench> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_query_workbench_paginated', {
        review_id: reviewId,
        filters,
      });
    }
    return this.http(`/api/reviews/${reviewId}/workbench/paginated`, {
      method: 'POST',
      body: JSON.stringify(filters),
    });
  }

  public async listStageMemberships(
    reviewId: string,
    stage: ScreeningStage = 'fulltext'
  ): Promise<ArticleStageMembership[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_stage_memberships', {
        review_id: reviewId,
        stage,
      });
    }
    return this.http(`/api/reviews/${reviewId}/stages/${stage}/members`);
  }

  public async enrollArticlesInStage(
    reviewId: string,
    articleIds: string[],
    stage: ScreeningStage = 'fulltext',
    sourceStage = 'tiab',
    sourceRule = 'manual_promotion'
  ): Promise<BatchStageMembershipResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_enroll_stage', {
        review_id: reviewId,
        article_ids: articleIds,
        stage,
        source_stage: sourceStage,
        source_rule: sourceRule,
      });
    }
    return this.http(`/api/reviews/${reviewId}/stages/${stage}/enroll`, {
      method: 'POST',
      body: JSON.stringify({
        article_ids: articleIds,
        source_stage: sourceStage,
        source_rule: sourceRule,
      }),
    });
  }

  public async removeArticleFromStage(
    reviewId: string,
    articleId: string,
    stage: ScreeningStage = 'fulltext',
    reason = 'manual_removal'
  ): Promise<ArticleStageMembership> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_remove_stage_member', {
        review_id: reviewId,
        article_id: articleId,
        stage,
        reason,
      });
    }
    return this.http(
      `/api/reviews/${reviewId}/stages/${stage}/members/${articleId}?reason=${encodeURIComponent(reason)}`,
      { method: 'DELETE' }
    );
  }

  public async getArticleView(
    articleId: string,
    stage?: ScreeningStage
  ): Promise<ArticleScreeningView> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_article_view', {
        article_id: articleId,
        stage: stage ?? null,
      });
    }
    const qs = stage ? `?stage=${encodeURIComponent(stage)}` : '';
    return this.http(`/api/articles/${articleId}${qs}`);
  }

  public async saveAnnotation(
    reviewId: string,
    articleId: string,
    stage: ScreeningStage,
    payload: {
      notes?: string;
      labels?: string[];
      criteria_checks?: Record<string, string>;
      evidence_quote?: string;
      evidence_page?: number | null;
      expected_version?: number;
    }
  ): Promise<ArticleAnnotationRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_save_annotation', {
        review_id: reviewId,
        article_id: articleId,
        stage,
        payload,
      });
    }
    return this.http(
      `/api/reviews/${reviewId}/articles/${articleId}/annotation?stage=${encodeURIComponent(stage)}`,
      {
        method: 'PUT',
        body: JSON.stringify(payload),
      }
    );
  }

  public async getScreeningHistory(
    reviewId: string,
    opts?: {
      articleId?: string;
      userId?: string;
      stage?: ScreeningStage;
      limit?: number;
    }
  ): Promise<ScreeningHistoryEntry[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_history', {
        review_id: reviewId,
        article_id: opts?.articleId ?? null,
        stage: opts?.stage ?? null,
        user_id: opts?.userId ?? null,
        limit: opts?.limit ?? 100,
      });
    }
    const qs = new URLSearchParams();
    if (opts?.articleId) qs.set('article_id', opts.articleId);
    if (opts?.userId) qs.set('user_id', opts.userId);
    if (opts?.stage) qs.set('stage', opts.stage);
    if (opts?.limit) qs.set('limit', String(opts.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return this.http(`/api/reviews/${reviewId}/history${suffix}`);
  }

  public async undoLastAction(
    reviewId: string,
    articleId: string,
    stage: ScreeningStage,
    expectedVersion?: number
  ): Promise<UndoActionResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_undo_action', {
        review_id: reviewId,
        article_id: articleId,
        stage,
        expected_version: expectedVersion ?? null,
      });
    }
    return this.http(`/api/reviews/${reviewId}/undo`, {
      method: 'POST',
      body: JSON.stringify({
        article_id: articleId,
        stage,
        expected_version: expectedVersion ?? null,
      }),
    });
  }

  public async submitDecisions(
    reviewId: string,
    stage: ScreeningStage,
    decisions: Array<{
      article_id: string;
      decision: DecisionValue;
      exclusion_reason?: string | null;
      labels?: string[];
      notes?: string;
      evidence_quote?: string;
      evidence_page?: number | null;
    }>
  ): Promise<ScreeningDecisionRecord[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_submit_decisions', {
        review_id: reviewId,
        stage,
        decisions,
      });
    }
    return this.http(`/api/reviews/${reviewId}/screening/decisions`, {
      method: 'POST',
      body: JSON.stringify({ stage, decisions }),
    });
  }

  public async computeRatings(reviewId: string): Promise<ComputeRatingsReport> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_compute_ratings', { review_id: reviewId });
    }
    return this.http(`/api/reviews/${reviewId}/ratings/compute`, {
      method: 'POST',
    });
  }

  public async uploadArticlePdf(
    reviewId: string,
    articleId: string,
    file: File
  ): Promise<void> {
    if (this.mode === 'mcp') {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let binary = '';
      for (let i = 0; i < bytes.byteLength; i++) {
        binary += String.fromCharCode(bytes[i]);
      }
      await this.mcpCall('app_upload_pdf_base64', {
        review_id: reviewId,
        article_id: articleId,
        filename: file.name,
        content_base64: btoa(binary),
      });
      return;
    }
    const fd = new FormData();
    fd.append('file', file);
    await this.http(`/api/reviews/${reviewId}/articles/${articleId}/pdf`, {
      method: 'POST',
      body: fd,
    });
  }

  public async bulkUploadPdfs(
    reviewId: string,
    files: File[]
  ): Promise<BulkPdfUploadReport> {
    if (this.mode === 'mcp') {
      throw new Error('Bulk multi-PDF upload is available via the Web/Docker interface.');
    }
    const fd = new FormData();
    for (const f of files) {
      fd.append('files', f);
    }
    return this.http(`/api/reviews/${reviewId}/pdfs/bulk`, {
      method: 'POST',
      body: fd,
    });
  }

  public async fetchOpenAccessPdfs(
    reviewId: string,
    articleIds?: string[]
  ): Promise<OpenAccessFetchReport> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_fetch_open_access_pdfs', {
        review_id: reviewId,
        article_ids: articleIds ?? null,
      });
    }
    return this.http(`/api/reviews/${reviewId}/pdfs/fetch-open-access`, {
      method: 'POST',
      body: JSON.stringify({ article_ids: articleIds ?? null }),
    });
  }

  public async getArticleFulltext(
    articleId: string,
    pages?: number[],
    attachmentId?: string | null,
    preferOcr = true
  ): Promise<ArticleFullTextResponse> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_article_fulltext', {
        article_id: articleId,
        pages: pages ?? null,
        attachment_id: attachmentId ?? null,
        prefer_ocr: preferOcr,
      });
    }
    const qs = new URLSearchParams();
    if (pages && pages.length) qs.set('pages', pages.join(','));
    if (attachmentId) qs.set('attachment_id', attachmentId);
    qs.set('prefer_ocr', String(preferOcr));
    const qStr = qs.toString();
    return this.http(`/api/articles/${articleId}/fulltext${qStr ? `?${qStr}` : ''}`);
  }

  public async locateEvidence(
    articleId: string,
    quote: string
  ): Promise<EvidenceLocationMatch> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_locate_evidence', { article_id: articleId, quote });
    }
    return this.http(`/api/articles/${articleId}/locate-evidence`, {
      method: 'POST',
      body: JSON.stringify({ quote }),
    });
  }

  public async fetchPdfBlobUrl(
    articleId: string,
    attachmentId?: string | null
  ): Promise<string | null> {
    if (this.mode === 'mcp') return null;
    const headers = new Headers();
    const token = this.getToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const qs = attachmentId ? `?attachment_id=${encodeURIComponent(attachmentId)}` : '';
    const resp = await fetch(`/api/articles/${articleId}/pdf${qs}`, { headers });
    if (!resp.ok) return null;
    const blob = await resp.blob();
    return URL.createObjectURL(blob);
  }

  private async fileToBase64(file: File): Promise<string> {
    const buf = await file.arrayBuffer();
    const bytes = new Uint8Array(buf);
    let binary = '';
    for (let i = 0; i < bytes.byteLength; i++) {
      binary += String.fromCharCode(bytes[i]);
    }
    return btoa(binary);
  }

  public async inspectPdfAsReference(
    reviewId: string,
    file: File
  ): Promise<PdfReferenceSuggestion> {
    if (this.mode === 'mcp') {
      const contentBase64 = await this.fileToBase64(file);
      return this.mcpCall('app_inspect_pdf_reference_base64', {
        review_id: reviewId,
        filename: file.name,
        content_base64: contentBase64,
      });
    }
    const fd = new FormData();
    fd.append('file', file);
    return this.http(`/api/reviews/${reviewId}/pdfs/inspect-reference`, {
      method: 'POST',
      body: fd,
    });
  }

  public async confirmPdfAsReference(
    reviewId: string,
    payload: {
      staging_id: string;
      confirm: boolean;
      article: PdfReferenceArticleDraft;
      attachment_type: AttachmentType;
      source_name?: string;
    }
  ): Promise<ConfirmPdfReferenceResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_confirm_pdf_reference', {
        review_id: reviewId,
        staging_id: payload.staging_id,
        article: payload.article,
        confirm: payload.confirm,
        attachment_type: payload.attachment_type,
        source_name: payload.source_name ?? 'PDF Import',
      });
    }
    return this.http(`/api/reviews/${reviewId}/pdfs/confirm-reference`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  public async previewBulkPdfMatches(
    reviewId: string,
    files: File[]
  ): Promise<BulkPdfPreviewReport> {
    if (this.mode === 'mcp') {
      const encoded = await Promise.all(
        files.map(async (f) => ({
          filename: f.name,
          content_base64: await this.fileToBase64(f),
        }))
      );
      return this.mcpCall('app_preview_bulk_pdfs_base64', {
        review_id: reviewId,
        files: encoded,
      });
    }
    const fd = new FormData();
    for (const f of files) {
      fd.append('files', f);
    }
    return this.http(`/api/reviews/${reviewId}/pdfs/bulk/preview`, {
      method: 'POST',
      body: fd,
    });
  }

  public async confirmBulkPdfMatches(
    reviewId: string,
    assignments: BulkPdfConfirmAssignment[]
  ): Promise<ArticleAttachmentInfo[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_confirm_bulk_pdf_matches', {
        review_id: reviewId,
        assignments,
      });
    }
    return this.http(`/api/reviews/${reviewId}/pdfs/bulk/confirm`, {
      method: 'POST',
      body: JSON.stringify({ assignments }),
    });
  }

  public async listArticleAttachments(
    reviewId: string,
    articleId: string,
    includeInactive = false
  ): Promise<ArticleAttachmentInfo[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_article_attachments', {
        review_id: reviewId,
        article_id: articleId,
        include_inactive: includeInactive,
      });
    }
    return this.http(
      `/api/reviews/${reviewId}/articles/${articleId}/attachments?include_inactive=${String(includeInactive)}`
    );
  }

  public async addArticleAttachment(
    reviewId: string,
    articleId: string,
    file: File,
    attachmentType: AttachmentType = 'published',
    isPrimary?: boolean
  ): Promise<ArticleAttachmentInfo> {
    if (this.mode === 'mcp') {
      const contentBase64 = await this.fileToBase64(file);
      return this.mcpCall('app_add_attachment_base64', {
        review_id: reviewId,
        article_id: articleId,
        filename: file.name,
        content_base64: contentBase64,
        attachment_type: attachmentType,
        is_primary: isPrimary ?? null,
      });
    }
    const fd = new FormData();
    fd.append('file', file);
    fd.append('attachment_type', attachmentType);
    if (isPrimary !== undefined) {
      fd.append('is_primary', String(isPrimary));
    }
    return this.http(`/api/reviews/${reviewId}/articles/${articleId}/attachments`, {
      method: 'POST',
      body: fd,
    });
  }

  public async setPrimaryAttachment(
    reviewId: string,
    articleId: string,
    attachmentId: string
  ): Promise<ArticleAttachmentInfo> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_set_primary_attachment', {
        review_id: reviewId,
        article_id: articleId,
        attachment_id: attachmentId,
      });
    }
    return this.http(
      `/api/reviews/${reviewId}/articles/${articleId}/attachments/${attachmentId}/primary`,
      { method: 'PATCH' }
    );
  }

  public async replaceArticleAttachment(
    reviewId: string,
    articleId: string,
    attachmentId: string,
    file: File
  ): Promise<ArticleAttachmentInfo> {
    if (this.mode === 'mcp') {
      const contentBase64 = await this.fileToBase64(file);
      return this.mcpCall('app_replace_attachment_base64', {
        review_id: reviewId,
        article_id: articleId,
        attachment_id: attachmentId,
        filename: file.name,
        content_base64: contentBase64,
      });
    }
    const fd = new FormData();
    fd.append('file', file);
    return this.http(
      `/api/reviews/${reviewId}/articles/${articleId}/attachments/${attachmentId}/replace`,
      { method: 'POST', body: fd }
    );
  }

  public async removeArticleAttachment(
    reviewId: string,
    articleId: string,
    attachmentId: string,
    reason = ''
  ): Promise<ArticleAttachmentInfo> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_remove_article_attachment', {
        review_id: reviewId,
        article_id: articleId,
        attachment_id: attachmentId,
        reason,
      });
    }
    const qs = reason ? `?reason=${encodeURIComponent(reason)}` : '';
    return this.http(
      `/api/reviews/${reviewId}/articles/${articleId}/attachments/${attachmentId}${qs}`,
      { method: 'DELETE' }
    );
  }

  public async runAttachmentOcr(
    reviewId: string,
    articleId: string,
    attachmentId: string
  ): Promise<OcrRunResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_run_attachment_ocr', {
        review_id: reviewId,
        article_id: articleId,
        attachment_id: attachmentId,
      });
    }
    return this.http(
      `/api/reviews/${reviewId}/articles/${articleId}/attachments/${attachmentId}/ocr`,
      { method: 'POST' }
    );
  }

  // ---------------------------------------------------------------------------
  // Extraction, Conflicts, Kappa, PRISMA 2020 & PRISMA-S (Subtask 9)
  // ---------------------------------------------------------------------------

  public async getExtractionSchema(
    reviewId: string
  ): Promise<ExtractionSchemaRecord | null> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_extraction_schema', { review_id: reviewId });
    }
    return this.http(`/api/reviews/${reviewId}/extraction/schema`);
  }

  public async applyExtractionTemplates(
    reviewId: string,
    templates: ExtractionTemplateId[],
    appendToExisting = false
  ): Promise<ExtractionSchemaRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_apply_extraction_templates', {
        review_id: reviewId,
        templates,
        append_to_existing: appendToExisting,
      });
    }
    return this.http(`/api/reviews/${reviewId}/extraction/templates`, {
      method: 'POST',
      body: JSON.stringify({ templates, append_to_existing: appendToExisting }),
    });
  }

  public async saveExtractionSchema(
    reviewId: string,
    fields: ExtractionFieldDef[],
    allowBreakingRemoval = false
  ): Promise<ExtractionSchemaRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_save_extraction_schema', {
        review_id: reviewId,
        fields,
        allow_breaking_removal: allowBreakingRemoval,
      });
    }
    return this.http(`/api/reviews/${reviewId}/extraction/schema`, {
      method: 'PUT',
      body: JSON.stringify({
        fields,
        allow_breaking_removal: allowBreakingRemoval,
      }),
    });
  }

  public async enrollExtractionArticles(
    reviewId: string,
    payload: {
      source_stage: 'tiab' | 'fulltext';
      selection: 'included' | 'maybe' | 'label' | 'explicit';
      label?: string | null;
      article_ids?: string[] | null;
      preview_only?: boolean;
    }
  ): Promise<ExtractionEnrollResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_enroll_extraction_articles', {
        review_id: reviewId,
        payload,
      });
    }
    return this.http(`/api/reviews/${reviewId}/extraction/enroll`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  public async removeExtractionEnrollment(
    reviewId: string,
    articleId: string
  ): Promise<void> {
    if (this.mode === 'mcp') {
      await this.mcpCall('app_remove_extraction_enrollment', {
        review_id: reviewId,
        article_id: articleId,
      });
      return;
    }
    await this.http(`/api/reviews/${reviewId}/extraction/enroll/${articleId}`, {
      method: 'DELETE',
    });
  }

  public async listExtractionQueue(
    reviewId: string,
    params: {
      status?: 'all' | 'not_started' | 'in_progress' | 'completed';
      search?: string;
      limit?: number;
      offset?: number;
    } = {}
  ): Promise<PaginatedExtractionQueue> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_extraction_queue', {
        review_id: reviewId,
        status_filter: params.status ?? 'all',
        search: params.search ?? '',
        limit: params.limit ?? 50,
        offset: params.offset ?? 0,
      });
    }
    const qs = new URLSearchParams({
      status: params.status ?? 'all',
      search: params.search ?? '',
      limit: String(params.limit ?? 50),
      offset: String(params.offset ?? 0),
    }).toString();
    return this.http(`/api/reviews/${reviewId}/extraction/queue?${qs}`);
  }

  public async getExtractionProgress(
    reviewId: string
  ): Promise<ExtractionProgressReport> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_extraction_progress', { review_id: reviewId });
    }
    return this.http(`/api/reviews/${reviewId}/extraction/progress`);
  }

  public async getArticleExtractions(
    reviewId: string,
    articleId: string
  ): Promise<ArticleExtractionsView> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_article_extractions', {
        review_id: reviewId,
        article_id: articleId,
      });
    }
    return this.http(
      `/api/reviews/${reviewId}/articles/${articleId}/extractions`
    );
  }

  public async submitExtraction(
    reviewId: string,
    articleId: string,
    values: Record<string, unknown>,
    markCompleted = false
  ): Promise<ExtractionRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_submit_extraction', {
        review_id: reviewId,
        article_id: articleId,
        values,
        mark_completed: markCompleted,
      });
    }
    return this.http(
      `/api/reviews/${reviewId}/articles/${articleId}/extractions`,
      {
        method: 'POST',
        body: JSON.stringify({ values, mark_completed: markCompleted }),
      }
    );
  }

  public async saveConsensusExtraction(
    reviewId: string,
    articleId: string,
    values: Record<string, unknown>,
    markCompleted = true
  ): Promise<ExtractionRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_save_consensus_extraction', {
        review_id: reviewId,
        article_id: articleId,
        values,
        mark_completed: markCompleted,
      });
    }
    return this.http(
      `/api/reviews/${reviewId}/articles/${articleId}/extractions/consensus`,
      {
        method: 'POST',
        body: JSON.stringify({ values, mark_completed: markCompleted }),
      }
    );
  }

  public async exportExtractionMatrixText(
    reviewId: string,
    exportFormat: 'csv' | 'json',
    consensusOnly = false
  ): Promise<string> {
    if (this.mode === 'mcp') {
      const res = await this.mcpCall<{ content: string }>(
        'app_export_extraction_matrix',
        {
          review_id: reviewId,
          export_format: exportFormat,
          consensus_only: consensusOnly,
        }
      );
      return res.content;
    }
    const headers = new Headers();
    const token = this.getToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const resp = await fetch(
      `/api/reviews/${reviewId}/extraction/export?export_format=${exportFormat}&consensus_only=${consensusOnly}`,
      { headers }
    );
    if (!resp.ok) throw new Error(`Export failed (HTTP ${resp.status}).`);
    return await resp.text();
  }

  public async getConflicts(
    reviewId: string,
    stage: ScreeningStage = 'tiab'
  ): Promise<ConflictItem[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_conflicts', { review_id: reviewId, stage });
    }
    return this.http(`/api/reviews/${reviewId}/conflicts?stage=${stage}`);
  }

  public async getInterRaterStats(
    reviewId: string,
    stage: ScreeningStage = 'tiab',
    pilotOnly = false
  ): Promise<InterRaterStatsResponse> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_inter_rater_stats', {
        review_id: reviewId,
        stage,
        pilot_only: pilotOnly,
      });
    }
    return this.http(
      `/api/reviews/${reviewId}/stats/inter-rater?stage=${stage}&pilot_only=${pilotOnly}`
    );
  }

  public async resolveConflict(
    reviewId: string,
    articleId: string,
    stage: ScreeningStage,
    decision: 'include' | 'exclude' | 'maybe',
    exclusionReason?: string | null
  ): Promise<ArticleRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_resolve_conflict', {
        review_id: reviewId,
        article_id: articleId,
        stage,
        decision,
        exclusion_reason: exclusionReason ?? null,
      });
    }
    return this.http(`/api/reviews/${reviewId}/conflicts/resolve`, {
      method: 'POST',
      body: JSON.stringify({
        article_id: articleId,
        stage,
        decision,
        exclusion_reason: exclusionReason ?? null,
      }),
    });
  }

  public async tieBreakConflict(
    reviewId: string,
    articleId: string,
    stage: ScreeningStage,
    exclusionReason?: string | null
  ): Promise<ArticleRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_tie_break_conflict', {
        review_id: reviewId,
        article_id: articleId,
        stage,
        exclusion_reason: exclusionReason ?? null,
      });
    }
    return this.http(`/api/reviews/${reviewId}/conflicts/tie-break`, {
      method: 'POST',
      body: JSON.stringify({
        article_id: articleId,
        stage,
        exclusion_reason: exclusionReason ?? null,
      }),
    });
  }

  public async getPrismaReport(reviewId: string): Promise<PrismaFlowReport> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_prisma', { review_id: reviewId });
    }
    return this.http(`/api/reviews/${reviewId}/prisma`);
  }

  public async getPrismaSAppendix(reviewId: string): Promise<PrismaSAppendix> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_prisma_s', { review_id: reviewId });
    }
    return this.http(`/api/reviews/${reviewId}/prisma-s`);
  }

  public async exportArticlesText(
    reviewId: string,
    exportFormat: 'ris' | 'bib' | 'csv',
    recordStatus: 'active' | 'deleted' | 'all' = 'active'
  ): Promise<string> {
    if (this.mode === 'mcp') {
      const res = await this.mcpCall<{ content: string }>('app_export_articles', {
        review_id: reviewId,
        export_format: exportFormat,
        record_status: recordStatus,
      });
      return res.content;
    }
    const headers = new Headers();
    const token = this.getToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const resp = await fetch(
      `/api/reviews/${reviewId}/export/${exportFormat}?record_status=${encodeURIComponent(recordStatus)}`,
      { headers }
    );
    if (!resp.ok) throw new Error(`Export failed (HTTP ${resp.status}).`);
    return await resp.text();
  }

  // ---------------------------------------------------------------------------
  // Personal My Library (Subtask 21)
  // ---------------------------------------------------------------------------

  public async getLibraryQuota(): Promise<LibraryQuotaInfo> {
    if (this.mode === 'mcp') return this.mcpCall('app_get_library_quota');
    return this.http('/api/library/quota');
  }

  public async listLibraryFiles(
    search = '',
    limit = 200,
    offset = 0
  ): Promise<LibraryFileRecord[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_library_files', { search, limit, offset });
    }
    const qs = new URLSearchParams({
      search,
      limit: String(limit),
      offset: String(offset),
    }).toString();
    return this.http(`/api/library/files?${qs}`);
  }

  public async uploadLibraryFile(
    file: File,
    displayName?: string,
    allowDuplicate = false
  ): Promise<LibraryUploadResult> {
    if (this.mode === 'mcp') {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let binary = '';
      for (let i = 0; i < bytes.byteLength; i++) {
        binary += String.fromCharCode(bytes[i]);
      }
      return this.mcpCall('app_upload_library_file_base64', {
        filename: file.name,
        pdf_base64: btoa(binary),
        display_name: displayName ?? null,
        allow_duplicate: allowDuplicate,
      });
    }
    const fd = new FormData();
    fd.append('file', file);
    if (displayName) fd.append('display_name', displayName);
    fd.append('allow_duplicate', String(allowDuplicate));
    return this.http('/api/library/files/upload', {
      method: 'POST',
      body: fd,
    });
  }

  public async fetchLibraryFileBlobUrl(fileId: string): Promise<string | null> {
    if (this.mode === 'mcp') return null;
    const headers = new Headers();
    const token = this.getToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const resp = await fetch(`/api/library/files/${fileId}/download`, { headers });
    if (!resp.ok) return null;
    const blob = await resp.blob();
    return URL.createObjectURL(blob);
  }

  public async renameLibraryFile(
    fileId: string,
    displayName: string
  ): Promise<LibraryFileRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_rename_library_file', {
        file_id: fileId,
        display_name: displayName,
      });
    }
    return this.http(`/api/library/files/${fileId}`, {
      method: 'PATCH',
      body: JSON.stringify({ display_name: displayName }),
    });
  }

  public async previewLibraryFileDeletion(
    fileId: string
  ): Promise<LibraryDeletePreview> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_preview_library_file_deletion', { file_id: fileId });
    }
    return this.http(`/api/library/files/${fileId}/delete-preview`);
  }

  public async deleteLibraryFile(
    fileId: string,
    force = false
  ): Promise<{ deleted: boolean; file_id: string; detached_articles_count: number }> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_delete_library_file', { file_id: fileId, force });
    }
    return this.http(`/api/library/files/${fileId}?force=${String(force)}`, {
      method: 'DELETE',
    });
  }

  public async attachLibraryFile(
    fileId: string,
    reviewId: string,
    articleId: string
  ): Promise<ArticlePdfInfo> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_attach_library_file', {
        file_id: fileId,
        review_id: reviewId,
        article_id: articleId,
      });
    }
    return this.http(`/api/library/files/${fileId}/attach`, {
      method: 'POST',
      body: JSON.stringify({ review_id: reviewId, article_id: articleId }),
    });
  }

  public async bulkAttachLibraryFiles(
    reviewId: string,
    fileIds?: string[]
  ): Promise<BulkLibraryAttachReport> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_bulk_attach_library_files', {
        review_id: reviewId,
        file_ids: fileIds ?? null,
      });
    }
    return this.http(`/api/reviews/${reviewId}/library/bulk-attach`, {
      method: 'POST',
      body: JSON.stringify({ file_ids: fileIds ?? null }),
    });
  }

  public async detachArticlePdf(
    reviewId: string,
    articleId: string
  ): Promise<{ detached: boolean; article_id: string; preserved_in_library: boolean }> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_detach_article_pdf', {
        review_id: reviewId,
        article_id: articleId,
      });
    }
    return this.http(`/api/reviews/${reviewId}/articles/${articleId}/pdf`, {
      method: 'DELETE',
    });
  }

  public async listLibraryItems(
    search = '',
    limit = 200,
    offset = 0
  ): Promise<LibraryItemRecord[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_library_items', { search, limit, offset });
    }
    const qs = new URLSearchParams({
      search,
      limit: String(limit),
      offset: String(offset),
    }).toString();
    return this.http(`/api/library/items?${qs}`);
  }

  public async createLibraryItem(
    payload: LibraryItemCreatePayload
  ): Promise<LibraryItemRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_create_library_item', { payload });
    }
    return this.http('/api/library/items', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  public async deleteLibraryItem(
    itemId: string
  ): Promise<{ deleted: boolean; item_id: string }> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_delete_library_item', { item_id: itemId });
    }
    return this.http(`/api/library/items/${itemId}`, { method: 'DELETE' });
  }

  // ---------------------------------------------------------------------------
  // Independent Risk of Bias (Subtask 24)
  // ---------------------------------------------------------------------------

  public async listRobInstruments(): Promise<RobInstrumentSpec[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_rob_instruments', {});
    }
    return this.http('/api/rob/instruments');
  }

  public async listReviewRobSummary(
    reviewId: string,
    instrumentKey?: RobInstrumentKey
  ): Promise<RobSummaryItem[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_review_rob_summary', {
        review_id: reviewId,
        instrument_key: instrumentKey ?? null,
      });
    }
    const qs = instrumentKey ? `?instrument_key=${encodeURIComponent(instrumentKey)}` : '';
    return this.http(`/api/reviews/${reviewId}/rob/summary${qs}`);
  }

  public async getArticleRob(
    reviewId: string,
    articleId: string,
    instrumentKey: RobInstrumentKey,
    outcomeLabel = ''
  ): Promise<ArticleRobView> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_article_rob', {
        review_id: reviewId,
        article_id: articleId,
        instrument_key: instrumentKey,
        outcome_label: outcomeLabel,
      });
    }
    const qs = new URLSearchParams({
      instrument_key: instrumentKey,
      outcome_label: outcomeLabel,
    }).toString();
    return this.http(`/api/reviews/${reviewId}/articles/${articleId}/rob?${qs}`);
  }

  public async submitRobAssessment(
    reviewId: string,
    articleId: string,
    payload: RobSubmitRequest
  ): Promise<RobAssessmentRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_submit_rob_assessment', {
        review_id: reviewId,
        article_id: articleId,
        payload,
      });
    }
    return this.http(`/api/reviews/${reviewId}/articles/${articleId}/rob`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  }

  public async saveRobConsolidation(
    reviewId: string,
    articleId: string,
    payload: RobSubmitRequest
  ): Promise<RobAssessmentRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_save_rob_consolidation', {
        review_id: reviewId,
        article_id: articleId,
        payload,
      });
    }
    return this.http(`/api/reviews/${reviewId}/articles/${articleId}/rob/consensus`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  }

  public async exportRobAssessments(
    reviewId: string,
    exportFormat: 'csv' | 'json' = 'csv',
    instrumentKey?: RobInstrumentKey,
    consensusOnly = false
  ): Promise<string> {
    if (this.mode === 'mcp') {
      const res = await this.mcpCall<RobExportResult>('app_export_rob_assessments', {
        review_id: reviewId,
        export_format: exportFormat,
        instrument_key: instrumentKey ?? null,
        consensus_only: consensusOnly,
      });
      return res.content;
    }
    const qs = new URLSearchParams({
      export_format: exportFormat,
      consensus_only: String(consensusOnly),
      ...(instrumentKey ? { instrument_key: instrumentKey } : {}),
    }).toString();
    const headers = new Headers();
    const token = this.getToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const resp = await fetch(`/api/reviews/${reviewId}/rob/export?${qs}`, { headers });
    if (!resp.ok) throw new Error(`RoB export failed (HTTP ${resp.status}).`);
    return await resp.text();
  }

  // ---------------------------------------------------------------------------
  // Scientific Export Center (Subtask 25)
  // ---------------------------------------------------------------------------

  public async previewExportScope(
    reviewId: string,
    payload: ExportCenterRequest
  ): Promise<ExportScopePreview> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_preview_export_scope', {
        review_id: reviewId,
        payload,
      });
    }
    return this.http(`/api/reviews/${reviewId}/export-center/preview`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  public async exportScopedReferences(
    reviewId: string,
    exportFormat: 'ris' | 'bib' | 'enw' | 'csv',
    payload: ExportCenterRequest
  ): Promise<string> {
    if (this.mode === 'mcp') {
      const res = await this.mcpCall<{ content: string }>(
        'app_export_scoped_references',
        { review_id: reviewId, export_format: exportFormat, payload }
      );
      return res.content;
    }
    const headers = new Headers({ 'Content-Type': 'application/json' });
    const token = this.getToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const resp = await fetch(
      `/api/reviews/${reviewId}/export-center/references/${exportFormat}`,
      { method: 'POST', headers, body: JSON.stringify(payload) }
    );
    if (!resp.ok) throw new Error(`Reference export failed (HTTP ${resp.status}).`);
    return await resp.text();
  }

  public async exportScreeningReport(
    reviewId: string,
    payload: ExportCenterRequest
  ): Promise<string> {
    if (this.mode === 'mcp') {
      const res = await this.mcpCall<{ content: string }>(
        'app_export_screening_report',
        { review_id: reviewId, payload }
      );
      return res.content;
    }
    const headers = new Headers({ 'Content-Type': 'application/json' });
    const token = this.getToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const resp = await fetch(
      `/api/reviews/${reviewId}/export-center/screening-report`,
      { method: 'POST', headers, body: JSON.stringify(payload) }
    );
    if (!resp.ok) throw new Error(`Screening report failed (HTTP ${resp.status}).`);
    return await resp.text();
  }

  public async exportDeletedDuplicates(reviewId: string): Promise<string> {
    if (this.mode === 'mcp') {
      const res = await this.mcpCall<{ content: string }>(
        'app_export_deleted_duplicates',
        { review_id: reviewId }
      );
      return res.content;
    }
    const headers = new Headers();
    const token = this.getToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const resp = await fetch(
      `/api/reviews/${reviewId}/export-center/deleted-duplicates`,
      { headers }
    );
    if (!resp.ok) throw new Error(`Deleted duplicates export failed (HTTP ${resp.status}).`);
    return await resp.text();
  }

  public async exportFullAuditLog(
    reviewId: string,
    exportFormat: 'json' | 'csv' = 'json'
  ): Promise<string> {
    if (this.mode === 'mcp') {
      const res = await this.mcpCall<{ content: string }>(
        'app_export_full_audit_log',
        { review_id: reviewId, export_format: exportFormat }
      );
      return res.content;
    }
    const headers = new Headers();
    const token = this.getToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const resp = await fetch(
      `/api/reviews/${reviewId}/export-center/audit-log?export_format=${exportFormat}`,
      { headers }
    );
    if (!resp.ok) throw new Error(`Audit log export failed (HTTP ${resp.status}).`);
    return await resp.text();
  }

  public async getPrismaSChecklist(reviewId: string): Promise<PrismaSChecklistItem[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_prisma_s_checklist', { review_id: reviewId });
    }
    return this.http(`/api/reviews/${reviewId}/prisma-s/checklist`);
  }

  public async updatePrismaSChecklist(
    reviewId: string,
    items: Array<{ item_number: number; status: PrismaSChecklistStatus; comment: string }>
  ): Promise<PrismaSChecklistItem[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_update_prisma_s_checklist', {
        review_id: reviewId,
        items,
      });
    }
    return this.http(`/api/reviews/${reviewId}/prisma-s/checklist`, {
      method: 'PUT',
      body: JSON.stringify({ items }),
    });
  }

  public async getReviewProgress(reviewId: string): Promise<ReviewProgressReport> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_review_progress', { review_id: reviewId });
    }
    return this.http(`/api/reviews/${reviewId}/overview`);
  }

  public async exportScientificZipBlob(
    reviewId: string,
    payload: ExportCenterRequest
  ): Promise<Blob> {
    if (this.mode === 'mcp') {
      const res = await this.mcpCall<{ content_base64: string }>(
        'app_export_scientific_zip_base64',
        { review_id: reviewId, payload }
      );
      const bin = atob(res.content_base64);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      return new Blob([bytes], { type: 'application/zip' });
    }
    const headers = new Headers({ 'Content-Type': 'application/json' });
    const token = this.getToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const resp = await fetch(
      `/api/reviews/${reviewId}/export-center/package.zip`,
      { method: 'POST', headers, body: JSON.stringify(payload) }
    );
    if (!resp.ok) throw new Error(`ZIP package export failed (HTTP ${resp.status}).`);
    return await resp.blob();
  }

  // ---------------------------------------------------------------------------
  // ResearchPilot Integrated AI Suite (Subtask 29 / Issue #31)
  // ---------------------------------------------------------------------------

  public async getAiConfig(reviewId: string): Promise<AiProviderConfig> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_ai_config', { review_id: reviewId });
    }
    return this.http(`/api/reviews/${reviewId}/ai/config`);
  }

  public async updateAiConfig(
    reviewId: string,
    config: AiProviderConfig
  ): Promise<AiProviderConfig> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_update_ai_config', { review_id: reviewId, config });
    }
    return this.http(`/api/reviews/${reviewId}/ai/config`, {
      method: 'PUT',
      body: JSON.stringify(config),
    });
  }

  public async listAiRuns(
    reviewId: string,
    taskType?: AiTaskType
  ): Promise<AiRunRecord[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_ai_runs', {
        review_id: reviewId,
        task_type: taskType ?? null,
      });
    }
    const q = taskType ? `?task_type=${encodeURIComponent(taskType)}` : '';
    return this.http(`/api/reviews/${reviewId}/ai/runs${q}`);
  }

  public async runAiAnalyzer(
    reviewId: string,
    articleId: string,
    stage: ScreeningStage = 'tiab'
  ): Promise<AiAnalyzerResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_run_ai_analyzer', {
        review_id: reviewId,
        article_id: articleId,
        stage,
      });
    }
    return this.http(`/api/reviews/${reviewId}/ai/analyze`, {
      method: 'POST',
      body: JSON.stringify({ article_id: articleId, stage }),
    });
  }

  public async runAiReviewer(
    reviewId: string,
    stage: ScreeningStage = 'tiab',
    limit = 10
  ): Promise<AiReviewerBatchResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_run_ai_reviewer', {
        review_id: reviewId,
        stage,
        limit,
      });
    }
    return this.http(`/api/reviews/${reviewId}/ai/review-queue`, {
      method: 'POST',
      body: JSON.stringify({ stage, limit }),
    });
  }

  public async runAiReviewArticles(
    reviewId: string,
    question: string,
    articleIds: string[] = []
  ): Promise<AiCorpusAnswerResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_run_ai_review_articles', {
        review_id: reviewId,
        question,
        article_ids: articleIds,
      });
    }
    return this.http(`/api/reviews/${reviewId}/ai/review-articles`, {
      method: 'POST',
      body: JSON.stringify({ question, article_ids: articleIds }),
    });
  }

  public async runAiAutoExtraction(
    reviewId: string,
    articleId: string
  ): Promise<AiAutoExtractionResult> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_run_ai_auto_extraction', {
        review_id: reviewId,
        article_id: articleId,
      });
    }
    return this.http(`/api/reviews/${reviewId}/ai/auto-extract`, {
      method: 'POST',
      body: JSON.stringify({ article_id: articleId }),
    });
  }

  public async listAiExtractionSuggestions(
    reviewId: string,
    articleId: string
  ): Promise<AiExtractionSuggestionRecord[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_ai_extraction_suggestions', {
        review_id: reviewId,
        article_id: articleId,
      });
    }
    return this.http(
      `/api/reviews/${reviewId}/ai/extraction-suggestions?article_id=${encodeURIComponent(articleId)}`
    );
  }

  public async decideAiExtractionSuggestion(
    reviewId: string,
    suggestionId: string,
    action: 'accept' | 'reject',
    editedValue?: unknown
  ): Promise<AiExtractionSuggestionRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_decide_ai_extraction_suggestion', {
        review_id: reviewId,
        suggestion_id: suggestionId,
        action,
        edited_value: editedValue ?? null,
      });
    }
    return this.http(
      `/api/reviews/${reviewId}/ai/extraction-suggestions/${suggestionId}/decide`,
      {
        method: 'POST',
        body: JSON.stringify({ action, edited_value: editedValue ?? null }),
      }
    );
  }

  public async runAiHelp(
    reviewId: string,
    question: string
  ): Promise<AiHelpResponse> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_run_ai_help', {
        review_id: reviewId,
        question,
      });
    }
    return this.http(`/api/reviews/${reviewId}/ai/help`, {
      method: 'POST',
      body: JSON.stringify({ question }),
    });
  }

  public async getUserPreferences(): Promise<Record<string, unknown>> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_user_preferences', {});
    }
    return this.http('/api/auth/me/preferences');
  }

  public async updateUserPreferences(
    preferences: Record<string, unknown>
  ): Promise<Record<string, unknown>> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_update_user_preferences', { preferences });
    }
    return this.http('/api/auth/me/preferences', {
      method: 'PUT',
      body: JSON.stringify(preferences),
    });
  }

  public async getReviewReadiness(
    reviewId: string
  ): Promise<ReviewReadinessChecklist> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_get_review_readiness', { review_id: reviewId });
    }
    return this.http(`/api/reviews/${reviewId}/readiness`);
  }

  public async enqueueJob(
    reviewId: string,
    jobType: BackgroundJobType,
    payload: Record<string, unknown> = {},
    idempotencyKey = ''
  ): Promise<BackgroundJobRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_enqueue_job', {
        review_id: reviewId,
        job_type: jobType,
        payload,
        idempotency_key: idempotencyKey,
      });
    }
    return this.http(`/api/reviews/${reviewId}/jobs`, {
      method: 'POST',
      body: JSON.stringify({
        job_type: jobType,
        payload,
        idempotency_key: idempotencyKey,
      }),
    });
  }

  public async listJobs(reviewId: string, limit = 20): Promise<BackgroundJobRecord[]> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_list_jobs', { review_id: reviewId, limit });
    }
    return this.http(`/api/reviews/${reviewId}/jobs?limit=${limit}`);
  }

  public async cancelJob(reviewId: string, jobId: string): Promise<BackgroundJobRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_cancel_job', { review_id: reviewId, job_id: jobId });
    }
    return this.http(`/api/reviews/${reviewId}/jobs/${jobId}/cancel`, {
      method: 'POST',
    });
  }

  public async retryJob(reviewId: string, jobId: string): Promise<BackgroundJobRecord> {
    if (this.mode === 'mcp') {
      return this.mcpCall('app_retry_job', { review_id: reviewId, job_id: jobId });
    }
    return this.http(`/api/reviews/${reviewId}/jobs/${jobId}/retry`, {
      method: 'POST',
    });
  }
}

export const transport = new TransportClient();
