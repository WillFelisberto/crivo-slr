export type Locale = 'pt-BR' | 'en';

export interface Dictionary {
  appName: string;
  tagline: string;
  surfaceWeb: string;
  surfaceMcp: string;
  logout: string;
  backToDashboard: string;
  themeLight: string;
  themeDark: string;
  loading: string;
  save: string;
  cancel: string;
  delete: string;
  add: string;
  confirm: string;
  close: string;
  // Auth
  authLoginTitle: string;
  authRegisterTitle: string;
  authIdentifier: string;
  authUsername: string;
  authEmail: string;
  authDisplayName: string;
  authPassword: string;
  authSignIn: string;
  authCreateAccount: string;
  authSwitchToRegister: string;
  authSwitchToLogin: string;
  // Dashboard
  dashTitle: string;
  dashSubtitle: string;
  dashNewReview: string;
  dashRestoreBackup: string;
  dashRestoreTitleOverride: string;
  dashEmpty: string;
  dashArticles: string;
  dashMembers: string;
  dashBlindOn: string;
  dashBlindOff: string;
  dashQuorum: string;
  dashBackupZip: string;
  dashBackupJson: string;
  dashOpenReview: string;
  dashDeleteConfirm: string;
  // Create Review Modal
  createTitle: string;
  createFieldTitle: string;
  createFieldDesc: string;
  createFieldFramework: string;
  createFieldQuorum: string;
  createFieldBlind: string;
  createFieldAgent: string;
  wizardTitle: string;
  wizardResumeDraft: string;
  wizardNext: string;
  wizardBack: string;
  wizardSkip: string;
  wizardFinish: string;
  wizardSaveExit: string;
  wizardReadinessTitle: string;
  // Navigation tabs inside a review
  tabProtocol: string;
  tabOverview: string;
  tabImport: string;
  tabWorkbench: string;
  tabExtraction: string;
  tabRiskOfBias: string;
  tabConflicts: string;
  tabPrisma: string;
  tabResearchPilot: string;
  tabAudit: string;
  // ResearchPilot
  rpTitle: string;
  rpSubtitle: string;
  rpTabAnalyzer: string;
  rpTabReviewer: string;
  rpTabCorpus: string;
  rpTabAutoExtract: string;
  rpTabHelp: string;
  rpSelectArticle: string;
  rpRunAnalyzer: string;
  rpRunQueue: string;
  rpAskCorpus: string;
  rpAskCorpusPlaceholder: string;
  rpRunAutoExtract: string;
  rpAccept: string;
  rpReject: string;
  rpSaveConfig: string;
  rpRunsTitle: string;
  // Protocol Tab
  protoFramework: string;
  protoDimensions: string;
  protoDimDesc: string;
  protoDimTerms: string;
  protoRqs: string;
  protoRqPlaceholder: string;
  protoInclusion: string;
  protoExclusion: string;
  protoCriterionPlaceholder: string;
  protoReasons: string;
  protoLabels: string;
  protoKwInclude: string;
  protoKwExclude: string;
  protoSaveSuccess: string;
  protoGovernanceTitle: string;
  protoBlindModeLabel: string;
  protoQuorumLabel: string;
  protoPilotTitle: string;
  protoPilotSize: string;
  protoPilotSeed: string;
  protoPilotDraw: string;
  protoPilotReset: string;
  protoPilotResult: string;
  protoTeamTitle: string;
  protoAddMemberPlaceholder: string;
  protoAddMemberBtn: string;
  protoRoleReviewAdmin: string;
  protoAdminHierarchyHint: string;
  protoNoTeamManageHint: string;
  // Import & Dedup Tab
  impTitle: string;
  impFileLabel: string;
  impModeFile: string;
  impModePaste: string;
  impModePath: string;
  impPastePlaceholder: string;
  impPathPlaceholder: string;
  impSourceLabel: string;
  impQueryLabel: string;
  impAutoResolveCheck: string;
  impUploadBtn: string;
  impSuccess: string;
  impBatchesTitle: string;
  impSnowballTitle: string;
  impSnowballDesc: string;
  impSnowballDir: string;
  impSnowballBoth: string;
  impSnowballBackward: string;
  impSnowballForward: string;
  impSnowballRun: string;
  impSnowballResult: string;
  impDedupTitle: string;
  impDedupScanBtn: string;
  impDedupAutoBtn: string;
  impDedupEmpty: string;
  impDupSurvivor: string;
  impDupCandidate: string;
  impDupKeepLeft: string;
  impDupKeepRight: string;
  impDupNotDup: string;
  // Audit Log Tab
  auditTitle: string;
  auditRefresh: string;
  auditEmpty: string;
  auditAction: string;
  auditTarget: string;
  auditTimestamp: string;
  auditDetails: string;
  // Coming soon placeholders for Subtask 9
  comingSoonTitle: string;
  comingSoonDesc: string;
  // Workbench (Subtask 8)
  wbSearchPlaceholder: string;
  wbSplitH: string;
  wbSplitV: string;
  wbHighlightsOn: string;
  wbHighlightsOff: string;
  wbComputeRatings: string;
  wbFetchOaPdfs: string;
  wbBulkPdfUpload: string;
  wbStageTiab: string;
  wbStageFulltext: string;
  wbInclude: string;
  wbMaybe: string;
  wbExclude: string;
  wbReasonPlaceholder: string;
  wbNotesPlaceholder: string;
  wbLabelsPlaceholder: string;
  wbQuotePlaceholder: string;
  wbPeerVotesTitle: string;
  wbClickToEvidence: string;
  wbPdfViewerTitle: string;
  wbUploadSinglePdf: string;
  wbNoPdf: string;
  wbBulkSelected: string;
  wbBulkClear: string;
  wbShortcutsTitle: string;
  wbShortcutsSave: string;
  wbShortcutsReset: string;
  wbShortcutsLabelsTitle: string;
  wbShortcutsReasonsTitle: string;
  wbShortcutsSaved: string;
  wbAskAgentScreen: string;
  wbFacetsTitle: string;
  wbClearFilters: string;
  wbNoArticles: string;
  // Extraction, Conflicts & PRISMA (Subtask 9)
  extTitle: string;
  extTemplatesTitle: string;
  extAppendCheck: string;
  extApplyTemplate: string;
  extNoSchema: string;
  extQualityScore: string;
  extSaveMine: string;
  extSaveConsensus: string;
  extPeersTitle: string;
  extExportCsv: string;
  extExportJson: string;
  extAskAgent: string;
  extNoStudies: string;
  confBlindWarning: string;
  confUnblindNow: string;
  confPilotOnly: string;
  confKappaTitle: string;
  confNoPairs: string;
  confOpenTitle: string;
  confEmpty: string;
  confTieBreak: string;
  confDiscussChat: string;
  confAskAgentTieBreak: string;
  prismaTitle: string;
  prismaDownloadSvg: string;
  prismaDownloadPng: string;
  prismaDownloadMd: string;
  prismaExportsTitle: string;
  prismaSTitle: string;
  // Account & Email Invitations
  accountTitle: string;
  accountProfileSection: string;
  accountEmailImmutableHint: string;
  accountVerifiedBadge: string;
  accountUnverifiedBadge: string;
  accountResendVerification: string;
  accountVerificationSent: string;
  accountVerificationSuccess: string;
  accountProfileSaved: string;
  accountPasswordSection: string;
  accountCurrentPassword: string;
  accountNewPassword: string;
  accountConfirmPassword: string;
  accountPasswordMismatch: string;
  accountChangePasswordBtn: string;
  accountPasswordChanged: string;
  protoPendingInvitations: string;
  protoInvitationSentNotice: string;
  protoMemberAddedNotice: string;
  protoRevokeInvite: string;
  inviteBannerTitle: string;
  // Facet titles
  facetMyDecisions: string;
  facetConsensus: string;
  facetPilot: string;
  facetPilotOnly: string;
  facetMinRating: string;
  facetHighlights: string;
  facetPdf: string;
  facetBatches: string;
  facetExclusionReasons: string;
  facetLabels: string;
  facetYears: string;
  facetJournals: string;
  facetLanguages: string;
  // Polish & i18n completions
  wbAutoAdvance: string;
  wbSaveNotes: string;
  wbTableOrder: string;
  wbTableRating: string;
  wbTableYear: string;
  wbTableTitleAsc: string;
  wbColTitle: string;
  wbColYear: string;
  wbColMyVote: string;
  wbUndecided: string;
  impColSource: string;
  impColMethod: string;
  impColFormat: string;
  impColRecords: string;
  impColQuery: string;
  confConfirmUnblind: string;
  confReasonLabel: string;
  confAgreementLabel: string;
  // Subtask 19: Annotations, Save status, History & Undo
  wbSaveSaving: string;
  wbSaveSaved: string;
  wbSaveError: string;
  wbRetry: string;
  wbUndo: string;
  wbUndoSuccess: string;
  wbHistoryTitle: string;
  wbHistoryEmpty: string;
  wbExportHistoryCsv: string;
  // Subtask 20: Lifecycle, Trash, Batch Impact & Cross-Review Copy
  dashFilterActive: string;
  dashFilterArchived: string;
  dashFilterDeleted: string;
  dashArchive: string;
  dashUnarchive: string;
  dashMoveToTrash: string;
  dashRestoreReview: string;
  dashPermanentDelete: string;
  dashPermanentDeletePrompt: string;
  dashPermanentDeleteMismatch: string;
  dashPermanentDeleteHint: string;
  dashBackupBeforeDelete: string;
  impShowDeletedBatches: string;
  impBatchDeleteBtn: string;
  impBatchRestoreBtn: string;
  impBatchImpactTitle: string;
  impBatchImpactExclusive: string;
  impBatchImpactShared: string;
  impBatchImpactDecisions: string;
  impBatchDeletedBadge: string;
  impDupHistoryTitle: string;
  impDupHistoryEmpty: string;
  impDupRestoreBtn: string;
  wbTrashView: string;
  wbActiveView: string;
  wbMoveToTrash: string;
  wbRestoreArticles: string;
  wbPurgeArticles: string;
  wbExportTrashCsv: string;
  wbCopyToReview: string;
  copyModalTitle: string;
  copyTargetReview: string;
  copyNoOtherReview: string;
  copyFieldsLabel: string;
  copyPdfsOption: string;
  copyLabelsOption: string;
  copySkipDupOption: string;
  copyDecisionsOption: string;
  copyDecisionsBlindNotice: string;
  copySubmitBtn: string;
  copyResultNotice: string;
  // Subtask 21: Personal My Library
  navMyLibrary: string;
  libTitle: string;
  libSubtitle: string;
  libUploadBtn: string;
  libSearchPlaceholder: string;
  libQuotaLabel: string;
  libFilesTitle: string;
  libFilesEmpty: string;
  libRenameBtn: string;
  libPreviewBtn: string;
  libAttachBtn: string;
  libDetachPdfBtn: string;
  libBulkAttachBtn: string;
  libDeleteWarning: string;
  libDeduplicatedNotice: string;
  libItemsTitle: string;
  libItemsEmpty: string;
  libAddItemTitle: string;
  libAttachModalTitle: string;
  libSelectReview: string;
  libSelectArticle: string;
  // Subtask 22: Advanced PDFs, Multi-attachments & OCR
  pdfRefTitle: string;
  pdfRefDesc: string;
  pdfRefSelectFile: string;
  pdfRefInspectBtn: string;
  pdfRefConfirmBtn: string;
  pdfRefCancelBtn: string;
  pdfRefStatusReady: string;
  pdfRefStatusMissingDoi: string;
  pdfRefStatusAmbiguousDoi: string;
  pdfRefStatusNotFound: string;
  pdfAttachmentsTitle: string;
  pdfAddAttachment: string;
  pdfSetPrimary: string;
  pdfPrimaryBadge: string;
  pdfReplaceBtn: string;
  pdfRemoveBtn: string;
  pdfRunOcrBtn: string;
  pdfOcrPendingBadge: string;
  pdfOcrLayerBadge: string;
  pdfRemoveConfirm: string;
  pdfBulkPreviewTitle: string;
  pdfBulkConfirmBtn: string;
  pdfBulkMatched: string;
  pdfBulkAmbiguous: string;
  pdfBulkUnmatched: string;
  pdfBulkFailed: string;
  pdfBulkSkipOption: string;
  // Subtasks 14-18 UI Sync
  protoConflictMethodLabel: string;
  protoConflictConsensus: string;
  protoConflictMajority: string;
  wbEnrollFulltext: string;
  wbPrevPage: string;
  wbNextPage: string;
  wbShowingRange: string;
  prismaReconciliationWarning: string;
  // Subtask 23: Data Extraction explicit enrollment, builder, status & progress
  extAddArticlesBtn: string;
  extEnrollTitle: string;
  extEnrollSourceStage: string;
  extEnrollSelection: string;
  extEnrollPreviewBtn: string;
  extEnrollConfirmBtn: string;
  extStatusAll: string;
  extStatusNotStarted: string;
  extStatusInProgress: string;
  extStatusCompleted: string;
  extSaveProgressBtn: string;
  extCompleteBtn: string;
  extSchemaBuilderBtn: string;
  extAddFieldBtn: string;
  extSaveSchemaBtn: string;
  extConsensusOnlyCheck: string;
  extProgressLabel: string;
  robTitle: string;
  robSubtitle: string;
  robInstrumentLabel: string;
  robOutcomeLabel: string;
  robOutcomePlaceholder: string;
  robCategoryLabel: string;
  robSavePartialBtn: string;
  robMarkCompleteBtn: string;
  robSuggestedLabel: string;
  robFinalJudgmentLabel: string;
  robNotesLabel: string;
  robJustificationPlaceholder: string;
  robEvidencePlaceholder: string;
  robPagePlaceholder: string;
  robBlindNotice: string;
  robUnmatchedTitle: string;
  robPeerAssessmentsTitle: string;
  robConsolidationTitle: string;
  robSaveConsensusBtn: string;
  robExportCsv: string;
  robExportJson: string;
  robNoArticles: string;
  robSelectArticle: string;
  robLicenseLabel: string;
  skipToContent: string;
  auditSearchPlaceholder: string;
  auditCategoryAll: string;
  auditEmptyFiltered: string;
  prismaSvgHeader: string;
  prismaSvgDatabases: string;
  prismaSvgDuplicates: string;
  prismaSvgOtherMethods: string;
  prismaSvgScreened: string;
  prismaSvgExcludedTiab: string;
  prismaSvgSought: string;
  prismaSvgNotRetrieved: string;
  prismaSvgAssessed: string;
  prismaSvgExcludedFt: string;
  prismaSvgIncluded: string;
  prismaSvgPending: string;
}

export const DICTIONARIES: Record<Locale, Dictionary> = {
  'pt-BR': {
    appName: 'Crivo',
    tagline: 'Revisão Sistemática da Literatura (RSL) & Escopo — Humano + IA',
    surfaceWeb: 'Web / Docker (JWT)',
    surfaceMcp: 'Painel Antigravity (MCP App)',
    logout: 'Sair',
    backToDashboard: 'Minhas Revisões',
    themeLight: 'Tema Claro',
    themeDark: 'Tema Escuro',
    loading: 'Carregando...',
    save: 'Salvar',
    cancel: 'Cancelar',
    delete: 'Excluir',
    add: 'Adicionar',
    confirm: 'Confirmar',
    close: 'Fechar',
    authLoginTitle: 'Entrar no Crivo SLR',
    authRegisterTitle: 'Criar conta de pesquisador',
    authIdentifier: 'Usuário ou e-mail',
    authUsername: 'Nome de usuário',
    authEmail: 'E-mail institucional',
    authDisplayName: 'Nome de exibição',
    authPassword: 'Senha (mín. 8 caracteres)',
    authSignIn: 'Entrar',
    authCreateAccount: 'Criar Conta',
    authSwitchToRegister: 'Não tem conta? Cadastre-se',
    authSwitchToLogin: 'Já possui conta? Entrar',
    dashTitle: 'Revisões Sistemáticas',
    dashSubtitle: 'Gerencie protocolos, equipes, triagens às cegas e exportações PRISMA 2020.',
    dashNewReview: 'Nova Revisão',
    dashRestoreBackup: 'Restaurar Backup (.zip / .crivo.json)',
    dashRestoreTitleOverride: 'Título opcional para a cópia restaurada',
    dashEmpty: 'Nenhuma revisão encontrada. Crie sua primeira RSL ou restaure um backup.',
    dashArticles: 'artigos',
    dashMembers: 'membros',
    dashBlindOn: 'Blind ON',
    dashBlindOff: 'Blind OFF',
    dashQuorum: 'Quórum',
    dashBackupZip: 'Backup .ZIP (com PDFs)',
    dashBackupJson: 'Backup .JSON',
    dashOpenReview: 'Abrir Revisão',
    dashDeleteConfirm: 'Tem certeza que deseja excluir permanentemente esta revisão?',
    createTitle: 'Nova Revisão Sistemática / Escopo',
    createFieldTitle: 'Título da revisão',
    createFieldDesc: 'Descrição / objetivo',
    createFieldFramework: 'Framework metodológico',
    createFieldQuorum: 'Quórum de revisores para consenso',
    createFieldBlind: 'Iniciar com Modo Cego (True Blind Mode) ativado',
    createFieldAgent: 'Vincular agente Antigravity como 2º Revisor Cego',
    wizardTitle: 'Assistente de Configuração da Revisão',
    wizardResumeDraft: 'Retomar Rascunho',
    wizardNext: 'Avançar',
    wizardBack: 'Voltar',
    wizardSkip: 'Pular etapa',
    wizardFinish: 'Criar e Abrir Revisão',
    wizardSaveExit: 'Salvar rascunho e fechar',
    wizardReadinessTitle: 'Checklist de Preparação da Revisão',
    tabProtocol: 'Protocolo & Equipe',
    tabOverview: 'Visão Geral',
    tabImport: 'Importação, Snowballing & Duplicatas',
    tabWorkbench: 'Workbench (Triagem)',
    tabExtraction: 'Extração & Qualidade',
    tabRiskOfBias: 'Risco de Viés',
    tabConflicts: 'Conflitos & Kappa',
    tabPrisma: 'PRISMA 2020 & Exportar',
    tabResearchPilot: 'ResearchPilot (IA)',
    tabAudit: 'Trilha de Auditoria',
    rpTitle: 'ResearchPilot — Suíte de IA Auditável',
    rpSubtitle: 'IA sugere com citações literais; o pesquisador decide. Nenhum voto humano é sobrescrito.',
    rpTabAnalyzer: 'AI Analyzer',
    rpTabReviewer: 'AI Reviewer (Fila Cega)',
    rpTabCorpus: 'Review Articles (Corpus)',
    rpTabAutoExtract: 'Auto Extraction',
    rpTabHelp: 'Help Center & Auditoria IA',
    rpSelectArticle: 'Selecione um artigo',
    rpRunAnalyzer: 'Analisar Artigo contra CI/CE',
    rpRunQueue: 'Executar Triagem Cega (agent:antigravity)',
    rpAskCorpus: 'Consultar Artigos Selecionados',
    rpAskCorpusPlaceholder: 'Pergunte sobre métodos, população, métricas ou achados nos artigos…',
    rpRunAutoExtract: 'Gerar Sugestões de Extração',
    rpAccept: 'Aceitar',
    rpReject: 'Rejeitar',
    rpSaveConfig: 'Salvar Configuração do Provedor',
    rpRunsTitle: 'Histórico Auditável de Execuções (ai_runs)',
    protoFramework: 'Framework Estruturado',
    protoDimensions: 'Dimensões & Termos para Highlight Colorido',
    protoDimDesc: 'Descrição da dimensão',
    protoDimTerms: 'Termos separados por vírgula (ex.: diabetes, T2DM)',
    protoRqs: 'Questões de Pesquisa (RQ-1..n)',
    protoRqPlaceholder: 'Descreva a questão de pesquisa...',
    protoInclusion: 'Critérios de Inclusão (CI)',
    protoExclusion: 'Critérios de Exclusão (CE)',
    protoCriterionPlaceholder: 'Texto do critério...',
    protoReasons: 'Motivos de Exclusão Rápida',
    protoLabels: 'Catálogo de Etiquetas (Labels)',
    protoKwInclude: 'Palavras-chave de Inclusão (Verde)',
    protoKwExclude: 'Palavras-chave de Exclusão (Vermelho)',
    protoSaveSuccess: 'Protocolo salvo com sucesso!',
    protoGovernanceTitle: 'Governança, Quórum & Amostra Piloto',
    protoBlindModeLabel: 'Modo Cego Estrito (Blind Mode)',
    protoQuorumLabel: 'Votos concordantes para consenso (Quórum)',
    protoPilotTitle: 'Lote Piloto de Calibração (Calibration Sample)',
    protoPilotSize: 'Tamanho da amostra',
    protoPilotSeed: 'Seed reprodutível',
    protoPilotDraw: 'Sortear Amostra Piloto',
    protoPilotReset: 'Ressortear',
    protoPilotResult: 'artigos marcados como Amostra Piloto.',
    protoTeamTitle: 'Equipe & Papéis (RBAC)',
    protoAddMemberPlaceholder: 'username ou e-mail do colega',
    protoAddMemberBtn: 'Convidar',
    protoRoleReviewAdmin: 'Review Admin',
    protoAdminHierarchyHint: 'Review Admins não podem alterar Owners nem outros Review Admins.',
    protoNoTeamManageHint: 'Apenas Owner ou Review Admin podem gerenciar membros da revisão.',
    impTitle: 'Importar Referências Bibliográficas',
    impFileLabel: 'Arquivo (.ris, .bib, .enw, .nbib, .csv, .tsv, .xml)',
    impModeFile: 'Arquivo',
    impModePaste: 'Colar Texto',
    impModePath: 'Caminho Local',
    impPastePlaceholder: 'Cole aqui o conteúdo .ris, .bib, .csv, .enw, .nbib ou .xml…',
    impPathPlaceholder: 'C:\\Users\\...\\referencias.ris',
    impSourceLabel: 'Base / Fonte (ex.: PubMed, Scopus, IEEE)',
    impQueryLabel: 'String de Busca Exata (para Apêndice PRISMA-S)',
    impAutoResolveCheck: 'Auto-resolver duplicatas exatas (>= 98% ou mesmo DOI) na importação',
    impUploadBtn: 'Importar Lote de Busca',
    impSuccess: 'Lote importado com sucesso!',
    impBatchesTitle: 'Lotes de Busca Importados (Search Batches)',
    impSnowballTitle: 'Snowballing via OpenAlex (PRISMA Other Methods)',
    impSnowballDesc: 'Busca referências citadas (backward) e citações recebidas (forward) dos estudos incluídos.',
    impSnowballDir: 'Direção',
    impSnowballBoth: 'Ambos (Backward + Forward)',
    impSnowballBackward: 'Backward (Referências citadas)',
    impSnowballForward: 'Forward (Citações recebidas)',
    impSnowballRun: 'Executar Snowballing',
    impSnowballResult: 'candidatos encontrados e importados.',
    impDedupTitle: 'Desduplicação Inteligente (RapidFuzz)',
    impDedupScanBtn: 'Escanear Duplicatas',
    impDedupAutoBtn: 'Auto-Resolver (>= 98% / DOI)',
    impDedupEmpty: 'Nenhuma duplicata pendente para revisão manual.',
    impDupSurvivor: 'Registro Sobrevivente',
    impDupCandidate: 'Possível Duplicata',
    impDupKeepLeft: 'Confirmar Duplicata (Manter Esq.)',
    impDupKeepRight: 'Confirmar Duplicata (Manter Dir.)',
    impDupNotDup: 'Não é Duplicata',
    auditTitle: 'Trilha de Auditoria Imutável (Audit Log)',
    auditRefresh: 'Atualizar',
    auditEmpty: 'Nenhum evento registrado nesta revisão.',
    auditAction: 'Ação',
    auditTarget: 'Alvo',
    auditTimestamp: 'Data/Hora (UTC)',
    auditDetails: 'Detalhes',
    comingSoonTitle: 'Módulo em construção na próxima etapa do Roadmap',
    comingSoonDesc: 'O motor de backend já está 100% ativo; esta interface será entregue na Subtask 9.',
    wbSearchPlaceholder: 'Buscar título, resumo, autor ou DOI...',
    wbSplitH: 'Split Horizontal',
    wbSplitV: 'Split Vertical',
    wbHighlightsOn: 'Highlights ON',
    wbHighlightsOff: 'Highlights OFF',
    wbComputeRatings: 'Compute Ratings (1–5★)',
    wbFetchOaPdfs: 'Buscar PDFs Open Access',
    wbBulkPdfUpload: 'Upload PDFs em Lote',
    wbStageTiab: 'Título & Resumo',
    wbStageFulltext: 'Texto Completo (PDF)',
    wbInclude: 'Incluir (I)',
    wbMaybe: 'Talvez (M)',
    wbExclude: 'Excluir (E)',
    wbReasonPlaceholder: 'Motivo de exclusão (1–9)...',
    wbNotesPlaceholder: 'Notas da triagem (N)...',
    wbLabelsPlaceholder: 'Adicionar label e Enter (L)...',
    wbQuotePlaceholder: 'Trecho literal de evidência...',
    wbPeerVotesTitle: 'Decisões dos Colegas & IA (Blind OFF)',
    wbClickToEvidence: 'Ir para página no PDF',
    wbPdfViewerTitle: 'Leitor PDF Lado a Lado',
    wbUploadSinglePdf: 'Anexar PDF',
    wbNoPdf: 'Nenhum PDF anexado a este artigo.',
    wbBulkSelected: 'selecionados',
    wbBulkClear: 'Limpar seleção',
    wbShortcutsTitle: 'Atalhos de Teclado da Workbench',
    wbShortcutsSave: 'Salvar Atalhos',
    wbShortcutsReset: 'Restaurar Padrões',
    wbShortcutsLabelsTitle: 'Hotkeys para Labels',
    wbShortcutsReasonsTitle: 'Hotkeys para Motivos de Exclusão',
    wbShortcutsSaved: 'Preferências de atalhos salvas.',
    wbAskAgentScreen: 'Pedir Triagem Cega ao Antigravity',
    wbFacetsTitle: 'Facetas (15+)',
    wbClearFilters: 'Limpar Filtros',
    wbNoArticles: 'Nenhum artigo corresponde aos filtros selecionados.',
    extTitle: 'Extração de Dados & Avaliação de Qualidade',
    extTemplatesTitle: 'Templates Prontos (1 Clique)',
    extAppendCheck: 'Mesclar aos campos atuais',
    extApplyTemplate: 'Aplicar Template',
    extNoSchema: 'Nenhum formulário definido ainda. Escolha um template acima para começar.',
    extQualityScore: 'Pontuação de Qualidade',
    extSaveMine: 'Salvar Minha Extração',
    extSaveConsensus: 'Consolidar Consenso',
    extPeersTitle: 'Extrações dos Colegas & IA (Blind OFF)',
    extExportCsv: 'Exportar Matriz (.CSV)',
    extExportJson: 'Exportar Matriz (.JSON)',
    extAskAgent: 'Pedir Extração ao Antigravity',
    extNoStudies: 'Nenhum artigo em etapa Full-Text ou Incluído ainda.',
    confBlindWarning: 'O Modo Cego (Blind Mode) está ATIVADO. Desative o Modo Cego para visualizar conflitos e calcular o Kappa de Cohen.',
    confUnblindNow: 'Desligar Modo Cego Agora',
    confPilotOnly: 'Apenas Amostra Piloto',
    confKappaTitle: 'Concordância Inter-Revisores (Kappa de Cohen)',
    confNoPairs: 'Ainda não há artigos avaliados por 2+ revisores nesta etapa.',
    confOpenTitle: 'Conflitos Abertos para Resolução',
    confEmpty: 'Nenhum conflito aberto nesta etapa!',
    confTieBreak: 'Desempate por Maioria (3º Revisor)',
    confDiscussChat: 'Debater no Chat',
    confAskAgentTieBreak: 'Pedir Análise ao Antigravity',
    prismaTitle: 'Diagrama PRISMA 2020 Vivo (Databases + Citation Searching)',
    prismaDownloadSvg: 'Baixar .SVG',
    prismaDownloadPng: 'Baixar .PNG (Alta Res.)',
    prismaDownloadMd: 'Baixar PRISMA .MD',
    prismaExportsTitle: 'Central de Exportações Científicas',
    prismaSTitle: 'Apêndice PRISMA-S (Estratégias de Busca)',
    accountTitle: 'Minha Conta',
    accountProfileSection: 'Perfil do Pesquisador',
    accountEmailImmutableHint: 'O e-mail é usado como identificador único e não pode ser alterado aqui.',
    accountVerifiedBadge: 'E-mail verificado',
    accountUnverifiedBadge: 'Aguardando confirmação',
    accountResendVerification: 'Reenviar e-mail de confirmação',
    accountVerificationSent: 'E-mail de confirmação enviado! (Em dev local sem SMTP, veja data/outbox/)',
    accountVerificationSuccess: 'E-mail confirmado com sucesso!',
    accountProfileSaved: 'Dados do perfil atualizados!',
    accountPasswordSection: 'Alterar Senha',
    accountCurrentPassword: 'Senha atual',
    accountNewPassword: 'Nova senha (mín. 8 caracteres)',
    accountConfirmPassword: 'Confirmar nova senha',
    accountPasswordMismatch: 'A nova senha e a confirmação não coincidem.',
    accountChangePasswordBtn: 'Atualizar Senha',
    accountPasswordChanged: 'Senha alterada com sucesso!',
    protoPendingInvitations: 'Convites por E-mail Pendentes',
    protoInvitationSentNotice: 'Convite enviado por e-mail! O colega será adicionado automaticamente ao criar conta.',
    protoMemberAddedNotice: 'Membro adicionado à equipe da revisão!',
    protoRevokeInvite: 'Revogar',
    inviteBannerTitle: 'Você recebeu um convite para colaborar em uma revisão no Crivo SLR. Entre ou crie sua conta com o e-mail convidado.',
    facetMyDecisions: 'Minhas Decisões',
    facetConsensus: 'Consenso & Conflitos',
    facetPilot: 'Amostra Piloto',
    facetPilotOnly: 'Apenas Piloto',
    facetMinRating: 'Nota IA Mínima',
    facetHighlights: 'Destaques (Highlights)',
    facetPdf: 'PDF Texto Completo',
    facetBatches: 'Lotes de Busca',
    facetExclusionReasons: 'Motivos de Exclusão',
    facetLabels: 'Rótulos (Labels)',
    facetYears: 'Ano',
    facetJournals: 'Periódicos / Venues',
    facetLanguages: 'Idiomas',
    wbAutoAdvance: 'Auto-avançar',
    wbSaveNotes: 'Salvar notas',
    wbTableOrder: 'Ordem ↑',
    wbTableRating: 'Nota IA ★ ↓',
    wbTableYear: 'Ano ↓',
    wbTableTitleAsc: 'Título A–Z',
    wbColTitle: 'Título',
    wbColYear: 'Ano',
    wbColMyVote: 'Meu Voto',
    wbUndecided: 'pendente',
    impColSource: 'Fonte / Base',
    impColMethod: 'Método',
    impColFormat: 'Formato',
    impColRecords: 'Registros',
    impColQuery: 'String de Busca',
    confConfirmUnblind: 'Confirmar desativação do Modo Cego?',
    confReasonLabel: 'Motivo',
    confAgreementLabel: 'Concordância',
    wbSaveSaving: 'Salvando...',
    wbSaveSaved: 'Salvo',
    wbSaveError: 'Erro ao salvar',
    wbRetry: 'Tentar novamente',
    wbUndo: 'Desfazer último',
    wbUndoSuccess: 'Última ação desfeita e registrada no histórico.',
    wbHistoryTitle: 'Histórico de Decisões & Anotações',
    wbHistoryEmpty: 'Nenhum evento registrado para este artigo.',
    wbExportHistoryCsv: 'Exportar Histórico (.CSV)',
    dashFilterActive: 'Ativas',
    dashFilterArchived: 'Arquivadas',
    dashFilterDeleted: 'Lixeira',
    dashArchive: 'Arquivar',
    dashUnarchive: 'Desarquivar',
    dashMoveToTrash: 'Mover para Lixeira',
    dashRestoreReview: 'Restaurar',
    dashPermanentDelete: 'Excluir Permanentemente',
    dashPermanentDeletePrompt: 'Digite o título exato da revisão para confirmar a exclusão permanente:',
    dashPermanentDeleteMismatch: 'O título digitado não confere.',
    dashPermanentDeleteHint: 'Esta ação remove definitivamente revisão, artigos, PDFs e decisões. Baixe um backup antes de prosseguir.',
    dashBackupBeforeDelete: 'Baixar Backup (.ZIP) antes',
    impShowDeletedBatches: 'Mostrar lotes excluídos',
    impBatchDeleteBtn: 'Excluir Lote',
    impBatchRestoreBtn: 'Restaurar Lote',
    impBatchImpactTitle: 'Prévia de Impacto da Exclusão do Lote',
    impBatchImpactExclusive: 'Exclusivos deste lote (serão movidos para Lixeira)',
    impBatchImpactShared: 'Compartilhados com outros lotes (serão preservados)',
    impBatchImpactDecisions: 'Exclusivos que já possuem decisões de triagem',
    impBatchDeletedBadge: 'Excluído',
    impDupHistoryTitle: 'Histórico & Recuperação de Duplicatas Resolvidas',
    impDupHistoryEmpty: 'Nenhuma mesclagem/restauração registrada.',
    impDupRestoreBtn: 'Restaurar como independente',
    wbTrashView: 'Lixeira',
    wbActiveView: 'Corpus Ativo',
    wbMoveToTrash: 'Mover para Lixeira',
    wbRestoreArticles: 'Restaurar',
    wbPurgeArticles: 'Purgar definitivamente',
    wbExportTrashCsv: 'Exportar Lixeira (.CSV)',
    wbCopyToReview: 'Copiar para Revisão...',
    copyModalTitle: 'Copiar Referências para Outra Revisão',
    copyTargetReview: 'Revisão de destino',
    copyNoOtherReview: 'Nenhuma outra revisão ativa disponível.',
    copyFieldsLabel: 'Campos de metadados a copiar',
    copyPdfsOption: 'Copiar PDFs anexados também',
    copyLabelsOption: 'Copiar labels visíveis',
    copySkipDupOption: 'Prevenir duplicatas no destino (DOI/PMID/arXiv/título)',
    copyDecisionsOption: 'Copiar votos/decisões de triagem (desmarcado por padrão)',
    copyDecisionsBlindNotice: 'Indisponível enquanto o Modo Cego estiver ativo na revisão de origem.',
    copySubmitBtn: 'Copiar Referências',
    copyResultNotice: 'Cópia concluída',
    navMyLibrary: 'Minha Biblioteca',
    libTitle: 'Minha Biblioteca Pessoal',
    libSubtitle: 'Seus PDFs e referências privadas com deduplicação por hash SHA-256 e reutilização entre revisões.',
    libUploadBtn: 'Enviar PDF para Biblioteca',
    libSearchPlaceholder: 'Buscar arquivos, DOI ou referências...',
    libQuotaLabel: 'Uso de cota',
    libFilesTitle: 'Meus PDFs Privados',
    libFilesEmpty: 'Nenhum PDF armazenado ainda. Faça upload uma vez e anexe em qualquer revisão.',
    libRenameBtn: 'Renomear',
    libPreviewBtn: 'Visualizar',
    libAttachBtn: 'Anexar da Biblioteca',
    libDetachPdfBtn: 'Desvincular PDF',
    libBulkAttachBtn: 'Auto-Anexar da Biblioteca',
    libDeleteWarning: 'Vínculos ativos em revisões que perderão este PDF:',
    libDeduplicatedNotice: 'PDF já existente (deduplicado por SHA-256, zero bytes duplicados).',
    libItemsTitle: 'Registros Bibliográficos Pessoais',
    libItemsEmpty: 'Nenhuma referência pessoal cadastrada.',
    libAddItemTitle: 'Salvar referência pessoal',
    libAttachModalTitle: 'Anexar PDF da Minha Biblioteca',
    libSelectReview: 'Selecionar revisão',
    libSelectArticle: 'Selecionar artigo',
    pdfRefTitle: 'Importar PDF como Nova Referência',
    pdfRefDesc: 'Envie um PDF para extrair DOI/metadados via CrossRef/OpenAlex e revisar antes de inserir.',
    pdfRefSelectFile: 'Selecionar arquivo PDF',
    pdfRefInspectBtn: 'Analisar PDF',
    pdfRefConfirmBtn: 'Confirmar & Inserir Referência',
    pdfRefCancelBtn: 'Cancelar',
    pdfRefStatusReady: 'Metadados obtidos — confirme antes de inserir',
    pdfRefStatusMissingDoi: 'DOI ausente — revise os campos manualmente',
    pdfRefStatusAmbiguousDoi: 'Múltiplos DOIs detectados — selecione ou corrija antes de inserir',
    pdfRefStatusNotFound: 'Metadados não encontrados online — revise os campos heurísticos',
    pdfAttachmentsTitle: 'Anexos PDF',
    pdfAddAttachment: '+ Anexo',
    pdfSetPrimary: 'Definir principal',
    pdfPrimaryBadge: 'Principal',
    pdfReplaceBtn: 'Substituir',
    pdfRemoveBtn: 'Remover',
    pdfRunOcrBtn: 'Executar OCR',
    pdfOcrPendingBadge: 'OCR pendente',
    pdfOcrLayerBadge: 'Camada OCR',
    pdfRemoveConfirm: 'Remover este anexo PDF? Suas decisões de triagem e extrações serão preservadas.',
    pdfBulkPreviewTitle: 'Pré-visualização do Pareamento de PDFs em Lote',
    pdfBulkConfirmBtn: 'Confirmar & Anexar Selecionados',
    pdfBulkMatched: 'Pareado',
    pdfBulkAmbiguous: 'Ambíguo',
    pdfBulkUnmatched: 'Não pareado',
    pdfBulkFailed: 'Falhou',
    pdfBulkSkipOption: '-- Ignorar arquivo --',
    protoConflictMethodLabel: 'Resolução de Conflitos',
    protoConflictConsensus: 'Consenso (unanimidade / 3º revisor)',
    protoConflictMajority: 'Maioria simples (voto majoritário)',
    wbEnrollFulltext: 'Promover para Full-Text',
    wbPrevPage: 'Anterior',
    wbNextPage: 'Próxima',
    wbShowingRange: 'Mostrando',
    prismaReconciliationWarning: 'Alertas de reconciliação PRISMA 2020:',
    extAddArticlesBtn: 'Adicionar artigos',
    extEnrollTitle: 'Selecionar artigos para Extração de Dados',
    extEnrollSourceStage: 'Etapa de origem',
    extEnrollSelection: 'Critério de seleção',
    extEnrollPreviewBtn: 'Pré-visualizar elegíveis',
    extEnrollConfirmBtn: 'Confirmar inclusão na Extração',
    extStatusAll: 'Todos',
    extStatusNotStarted: 'Não iniciado',
    extStatusInProgress: 'Em progresso',
    extStatusCompleted: 'Concluído',
    extSaveProgressBtn: 'Salvar Progresso',
    extCompleteBtn: 'Concluir Extração',
    extSchemaBuilderBtn: 'Configurar Campos da Matriz',
    extAddFieldBtn: '+ Novo Campo',
    extSaveSchemaBtn: 'Salvar Nova Versão do Formulário',
    extConsensusOnlyCheck: 'Apenas Consenso',
    extProgressLabel: 'Progresso da Extração',
    robTitle: 'Avaliação Independente de Risco de Viés (RoB)',
    robSubtitle: 'Instrumentos metodologicamente fiéis (RoB 2, MMAT 2018 e Newcastle-Ottawa), separados da extração de dados.',
    robInstrumentLabel: 'Instrumento',
    robOutcomeLabel: 'Desfecho avaliado (RoB 2)',
    robOutcomePlaceholder: 'Ex.: Mortalidade em 30 dias',
    robCategoryLabel: 'Categoria do desenho (MMAT)',
    robSavePartialBtn: 'Salvar Rascunho',
    robMarkCompleteBtn: 'Concluir Avaliação',
    robSuggestedLabel: 'Sugestão do algoritmo',
    robFinalJudgmentLabel: 'Julgamento final do pesquisador',
    robNotesLabel: 'Notas gerais da avaliação',
    robJustificationPlaceholder: 'Justificativa metodológica...',
    robEvidencePlaceholder: 'Trecho literal de evidência do PDF...',
    robPagePlaceholder: 'Pág.',
    robBlindNotice: 'Modo Cego ativo: respostas e julgamentos de outros revisores estão ocultos.',
    robUnmatchedTitle: 'Diferenças entre avaliadores (Unmatched Answers)',
    robPeerAssessmentsTitle: 'Avaliações dos pares',
    robConsolidationTitle: 'Consolidação Manual (Owner / Review Admin)',
    robSaveConsensusBtn: 'Salvar Consolidação Manual',
    robExportCsv: 'Exportar RoB (CSV)',
    robExportJson: 'Exportar RoB (JSON)',
    robNoArticles: 'Nenhum artigo ativo encontrado nesta revisão.',
    robSelectArticle: 'Selecione um artigo na lista para iniciar ou revisar a avaliação de risco de viés.',
    robLicenseLabel: 'Referência & Licença',
    skipToContent: 'Pular para o conteúdo principal',
    auditSearchPlaceholder: 'Filtrar por ação, alvo ou detalhe...',
    auditCategoryAll: 'Todas as categorias',
    auditEmptyFiltered: 'Nenhum evento corresponde aos filtros aplicados.',
    prismaSvgHeader: 'Identificação de estudos via bases de dados, registros e outros métodos',
    prismaSvgDatabases: 'Bases & Registros',
    prismaSvgDuplicates: 'Duplicatas Removidas',
    prismaSvgOtherMethods: 'Outros Métodos (Citações)',
    prismaSvgScreened: 'Registros Triados (Título & Resumo)',
    prismaSvgExcludedTiab: 'Excluídos na Triagem (TIAB)',
    prismaSvgSought: 'Relatos Buscados para Recuperação',
    prismaSvgNotRetrieved: 'Relatos Não Recuperados',
    prismaSvgAssessed: 'Relatos Avaliados para Elegibilidade',
    prismaSvgExcludedFt: 'Excluídos no Texto Completo',
    prismaSvgIncluded: 'Estudos Incluídos na Revisão',
    prismaSvgPending: 'pendentes',
  },
  en: {
    appName: 'Crivo',
    tagline: 'Systematic Literature Review (SLR) & Scoping — Human + AI',
    surfaceWeb: 'Web / Docker (JWT)',
    surfaceMcp: 'Antigravity Pane (MCP App)',
    logout: 'Sign Out',
    backToDashboard: 'All Reviews',
    themeLight: 'Light Theme',
    themeDark: 'Dark Theme',
    loading: 'Loading...',
    save: 'Save',
    cancel: 'Cancel',
    delete: 'Delete',
    add: 'Add',
    confirm: 'Confirm',
    close: 'Close',
    authLoginTitle: 'Sign in to Crivo SLR',
    authRegisterTitle: 'Create Researcher Account',
    authIdentifier: 'Username or email',
    authUsername: 'Username',
    authEmail: 'Institutional email',
    authDisplayName: 'Display name',
    authPassword: 'Password (min. 8 characters)',
    authSignIn: 'Sign In',
    authCreateAccount: 'Create Account',
    authSwitchToRegister: "Don't have an account? Register",
    authSwitchToLogin: 'Already have an account? Sign in',
    dashTitle: 'Systematic Reviews',
    dashSubtitle: 'Manage protocols, teams, blind screening, and PRISMA 2020 exports.',
    dashNewReview: 'New Review',
    dashRestoreBackup: 'Restore Backup (.zip / .crivo.json)',
    dashRestoreTitleOverride: 'Optional title for restored copy',
    dashEmpty: 'No reviews yet. Create your first SLR or restore a backup.',
    dashArticles: 'articles',
    dashMembers: 'members',
    dashBlindOn: 'Blind ON',
    dashBlindOff: 'Blind OFF',
    dashQuorum: 'Quorum',
    dashBackupZip: 'Backup .ZIP (with PDFs)',
    dashBackupJson: 'Backup .JSON',
    dashOpenReview: 'Open Review',
    dashDeleteConfirm: 'Are you sure you want to permanently delete this review?',
    createTitle: 'New Systematic / Scoping Review',
    createFieldTitle: 'Review title',
    createFieldDesc: 'Description / objective',
    createFieldFramework: 'Methodological framework',
    createFieldQuorum: 'Consensus reviewer quorum',
    createFieldBlind: 'Start with True Blind Mode enabled',
    createFieldAgent: 'Attach Antigravity agent as Blind 2nd Reviewer',
    wizardTitle: 'Review Setup Wizard',
    wizardResumeDraft: 'Resume Setup Draft',
    wizardNext: 'Next',
    wizardBack: 'Back',
    wizardSkip: 'Skip step',
    wizardFinish: 'Create & Open Review',
    wizardSaveExit: 'Save draft & close',
    wizardReadinessTitle: 'Review Readiness Checklist',
    tabProtocol: 'Protocol & Team',
    tabOverview: 'Overview',
    tabImport: 'Import, Snowballing & Duplicates',
    tabWorkbench: 'Workbench (Screening)',
    tabExtraction: 'Extraction & Quality',
    tabRiskOfBias: 'Risk of Bias',
    tabConflicts: 'Conflicts & Kappa',
    tabPrisma: 'PRISMA 2020 & Export',
    tabResearchPilot: 'ResearchPilot (AI)',
    tabAudit: 'Audit Log',
    rpTitle: 'ResearchPilot — Auditable AI Suite',
    rpSubtitle: 'AI suggests with verbatim quotes; researcher decides. Human votes are never overwritten.',
    rpTabAnalyzer: 'AI Analyzer',
    rpTabReviewer: 'AI Reviewer (Blind Queue)',
    rpTabCorpus: 'Review Articles (Corpus)',
    rpTabAutoExtract: 'Auto Extraction',
    rpTabHelp: 'Help Center & AI Audit',
    rpSelectArticle: 'Select an article',
    rpRunAnalyzer: 'Analyze Article vs CI/CE',
    rpRunQueue: 'Run Blind Screening (agent:antigravity)',
    rpAskCorpus: 'Query Selected Articles',
    rpAskCorpusPlaceholder: 'Ask about methods, population, metrics, or findings across articles…',
    rpRunAutoExtract: 'Generate Extraction Suggestions',
    rpAccept: 'Accept',
    rpReject: 'Reject',
    rpSaveConfig: 'Save Provider Config',
    rpRunsTitle: 'Auditable AI Runs History (ai_runs)',
    protoFramework: 'Structured Framework',
    protoDimensions: 'Dimensions & Colored Highlight Terms',
    protoDimDesc: 'Dimension description',
    protoDimTerms: 'Comma-separated terms (e.g., diabetes, T2DM)',
    protoRqs: 'Research Questions (RQ-1..n)',
    protoRqPlaceholder: 'Describe the research question...',
    protoInclusion: 'Inclusion Criteria (CI)',
    protoExclusion: 'Exclusion Criteria (CE)',
    protoCriterionPlaceholder: 'Criterion text...',
    protoReasons: 'Quick Exclusion Reasons',
    protoLabels: 'Labels Catalog',
    protoKwInclude: 'Include Keywords (Green)',
    protoKwExclude: 'Exclude Keywords (Red)',
    protoSaveSuccess: 'Protocol saved successfully!',
    protoGovernanceTitle: 'Governance, Quorum & Calibration Pilot',
    protoBlindModeLabel: 'True Blind Mode',
    protoQuorumLabel: 'Agreeing votes for consensus (Quorum)',
    protoPilotTitle: 'Calibration Pilot Sample',
    protoPilotSize: 'Sample size',
    protoPilotSeed: 'Reproducible seed',
    protoPilotDraw: 'Draw Pilot Sample',
    protoPilotReset: 'Re-draw',
    protoPilotResult: 'articles marked as Pilot Sample.',
    protoTeamTitle: 'Team & Roles (RBAC)',
    protoAddMemberPlaceholder: 'colleague username or email',
    protoAddMemberBtn: 'Invite',
    protoRoleReviewAdmin: 'Review Admin',
    protoAdminHierarchyHint: 'Review Admins cannot modify Owners or other Review Admins.',
    protoNoTeamManageHint: 'Only an Owner or Review Admin can manage review members.',
    impTitle: 'Import Bibliographic References',
    impFileLabel: 'File (.ris, .bib, .enw, .nbib, .csv, .tsv, .xml)',
    impModeFile: 'File',
    impModePaste: 'Paste Content',
    impModePath: 'Local Path',
    impPastePlaceholder: 'Paste .ris, .bib, .csv, .enw, .nbib, or .xml content here…',
    impPathPlaceholder: 'C:\\Users\\...\\references.ris',
    impSourceLabel: 'Database / Source (e.g., PubMed, Scopus, IEEE)',
    impQueryLabel: 'Exact Search String (for PRISMA-S Appendix)',
    impAutoResolveCheck: 'Auto-resolve exact duplicates (>= 98% or same DOI) on import',
    impUploadBtn: 'Import Search Batch',
    impSuccess: 'Batch imported successfully!',
    impBatchesTitle: 'Imported Search Batches',
    impSnowballTitle: 'OpenAlex Snowballing (PRISMA Other Methods)',
    impSnowballDesc: 'Fetches backward references and forward citations from included studies.',
    impSnowballDir: 'Direction',
    impSnowballBoth: 'Both (Backward + Forward)',
    impSnowballBackward: 'Backward (Cited references)',
    impSnowballForward: 'Forward (Citing works)',
    impSnowballRun: 'Run Snowballing',
    impSnowballResult: 'candidates fetched and imported.',
    impDedupTitle: 'Smart Deduplication (RapidFuzz)',
    impDedupScanBtn: 'Scan Duplicates',
    impDedupAutoBtn: 'Auto-Resolve (>= 98% / DOI)',
    impDedupEmpty: 'No pending duplicates requiring manual review.',
    impDupSurvivor: 'Surviving Record',
    impDupCandidate: 'Duplicate Candidate',
    impDupKeepLeft: 'Confirm Duplicate (Keep Left)',
    impDupKeepRight: 'Confirm Duplicate (Keep Right)',
    impDupNotDup: 'Not a Duplicate',
    auditTitle: 'Immutable Audit Log',
    auditRefresh: 'Refresh',
    auditEmpty: 'No audit events recorded for this review.',
    auditAction: 'Action',
    auditTarget: 'Target',
    auditTimestamp: 'Timestamp (UTC)',
    auditDetails: 'Details',
    comingSoonTitle: 'UI module scheduled for the next Roadmap step',
    comingSoonDesc: 'The backend engine is already 100% live; this view arrives in Subtask 9.',
    wbSearchPlaceholder: 'Search title, abstract, author, or DOI...',
    wbSplitH: 'Horizontal Split',
    wbSplitV: 'Vertical Split',
    wbHighlightsOn: 'Highlights ON',
    wbHighlightsOff: 'Highlights OFF',
    wbComputeRatings: 'Compute Ratings (1–5★)',
    wbFetchOaPdfs: 'Fetch Open Access PDFs',
    wbBulkPdfUpload: 'Bulk PDF Upload',
    wbStageTiab: 'Title & Abstract',
    wbStageFulltext: 'Full-Text (PDF)',
    wbInclude: 'Include (I)',
    wbMaybe: 'Maybe (M)',
    wbExclude: 'Exclude (E)',
    wbReasonPlaceholder: 'Exclusion reason (1–9)...',
    wbNotesPlaceholder: 'Screening notes (N)...',
    wbLabelsPlaceholder: 'Add label & Enter (L)...',
    wbQuotePlaceholder: 'Verbatim evidence quote...',
    wbPeerVotesTitle: 'Peer & AI Decisions (Blind OFF)',
    wbClickToEvidence: 'Jump to PDF page',
    wbPdfViewerTitle: 'Side-by-Side PDF Reader',
    wbUploadSinglePdf: 'Attach PDF',
    wbNoPdf: 'No PDF attached to this article yet.',
    wbBulkSelected: 'selected',
    wbBulkClear: 'Clear selection',
    wbShortcutsTitle: 'Workbench Keyboard Shortcuts',
    wbShortcutsSave: 'Save Shortcuts',
    wbShortcutsReset: 'Reset Defaults',
    wbShortcutsLabelsTitle: 'Label Hotkeys',
    wbShortcutsReasonsTitle: 'Exclusion Reason Hotkeys',
    wbShortcutsSaved: 'Shortcut preferences saved.',
    wbAskAgentScreen: 'Ask Antigravity for Blind Screening',
    wbFacetsTitle: 'Facets (15+)',
    wbClearFilters: 'Clear Filters',
    wbNoArticles: 'No articles match the active filters.',
    extTitle: 'Data Extraction & Quality Assessment',
    extTemplatesTitle: '1-Click Built-in Templates',
    extAppendCheck: 'Merge with existing fields',
    extApplyTemplate: 'Apply Template',
    extNoSchema: 'No extraction form configured yet. Pick a template above to start.',
    extQualityScore: 'Quality Score',
    extSaveMine: 'Save My Extraction',
    extSaveConsensus: 'Save Consensus',
    extPeersTitle: 'Peer & AI Extractions (Blind OFF)',
    extExportCsv: 'Export Matrix (.CSV)',
    extExportJson: 'Export Matrix (.JSON)',
    extAskAgent: 'Ask Antigravity to Extract',
    extNoStudies: 'No studies in Full-Text or Included stage yet.',
    confBlindWarning: 'True Blind Mode is ON. Turn Blind Mode OFF to inspect conflicts and compute Cohen\'s Kappa.',
    confUnblindNow: 'Turn Blind Mode OFF',
    confPilotOnly: 'Pilot Sample Only',
    confKappaTitle: 'Inter-Rater Agreement (Cohen\'s Kappa)',
    confNoPairs: 'No articles jointly screened by 2+ reviewers in this stage yet.',
    confOpenTitle: 'Open Disagreements',
    confEmpty: 'No open conflicts in this stage!',
    confTieBreak: 'Resolve by Majority (3rd Reviewer)',
    confDiscussChat: 'Discuss in Chat',
    confAskAgentTieBreak: 'Ask Antigravity to Analyze',
    prismaTitle: 'Live PRISMA 2020 Flow Diagram (Databases + Citation Searching)',
    prismaDownloadSvg: 'Download .SVG',
    prismaDownloadPng: 'Download .PNG (Hi-Res)',
    prismaDownloadMd: 'Download PRISMA .MD',
    prismaExportsTitle: 'Scientific Exports Hub',
    prismaSTitle: 'PRISMA-S Search Strategy Appendix',
    accountTitle: 'My Account',
    accountProfileSection: 'Researcher Profile',
    accountEmailImmutableHint: 'Your email is your unique identifier and cannot be changed here.',
    accountVerifiedBadge: 'Email verified',
    accountUnverifiedBadge: 'Verification pending',
    accountResendVerification: 'Resend verification email',
    accountVerificationSent: 'Verification email sent! (In local dev without SMTP, check data/outbox/)',
    accountVerificationSuccess: 'Email verified successfully!',
    accountProfileSaved: 'Profile details updated!',
    accountPasswordSection: 'Change Password',
    accountCurrentPassword: 'Current password',
    accountNewPassword: 'New password (min. 8 chars)',
    accountConfirmPassword: 'Confirm new password',
    accountPasswordMismatch: 'New password and confirmation do not match.',
    accountChangePasswordBtn: 'Update Password',
    accountPasswordChanged: 'Password updated successfully!',
    protoPendingInvitations: 'Pending Email Invitations',
    protoInvitationSentNotice: 'Email invitation sent! Your colleague will join automatically upon registering.',
    protoMemberAddedNotice: 'Member added to the review team!',
    protoRevokeInvite: 'Revoke',
    inviteBannerTitle: 'You were invited to collaborate on a Crivo SLR review. Sign in or create an account with the invited email.',
    facetMyDecisions: 'My Decisions',
    facetConsensus: 'Consensus & Conflicts',
    facetPilot: 'Pilot Sample',
    facetPilotOnly: 'Pilot Only',
    facetMinRating: 'Minimum AI Rating',
    facetHighlights: 'Highlights',
    facetPdf: 'Full-Text PDF',
    facetBatches: 'Search Batches',
    facetExclusionReasons: 'Exclusion Reasons',
    facetLabels: 'Labels',
    facetYears: 'Year',
    facetJournals: 'Journals / Venues',
    facetLanguages: 'Languages',
    wbAutoAdvance: 'Auto-advance',
    wbSaveNotes: 'Save notes',
    wbTableOrder: 'Order ↑',
    wbTableRating: 'AI Rating ★ ↓',
    wbTableYear: 'Year ↓',
    wbTableTitleAsc: 'Title A–Z',
    wbColTitle: 'Title',
    wbColYear: 'Year',
    wbColMyVote: 'My Vote',
    wbUndecided: 'undecided',
    impColSource: 'Source',
    impColMethod: 'Method',
    impColFormat: 'Format',
    impColRecords: 'Records',
    impColQuery: 'Search Query',
    confConfirmUnblind: 'Confirm turning Blind Mode OFF?',
    confReasonLabel: 'Reason',
    confAgreementLabel: 'Agreement',
    wbSaveSaving: 'Saving...',
    wbSaveSaved: 'Saved',
    wbSaveError: 'Save failed',
    wbRetry: 'Retry',
    wbUndo: 'Undo last',
    wbUndoSuccess: 'Last action undone and recorded in history.',
    wbHistoryTitle: 'Decision & Annotation History',
    wbHistoryEmpty: 'No history events recorded for this article yet.',
    wbExportHistoryCsv: 'Export History (.CSV)',
    dashFilterActive: 'Active',
    dashFilterArchived: 'Archived',
    dashFilterDeleted: 'Deleted',
    dashArchive: 'Archive',
    dashUnarchive: 'Unarchive',
    dashMoveToTrash: 'Move to Trash',
    dashRestoreReview: 'Restore',
    dashPermanentDelete: 'Delete Permanently',
    dashPermanentDeletePrompt: 'Type the exact review title to confirm permanent deletion:',
    dashPermanentDeleteMismatch: 'Title does not match.',
    dashPermanentDeleteHint: 'This permanently erases the review, articles, PDFs, and decisions. Download a backup first.',
    dashBackupBeforeDelete: 'Download Backup (.ZIP) first',
    impShowDeletedBatches: 'Show deleted batches',
    impBatchDeleteBtn: 'Delete Batch',
    impBatchRestoreBtn: 'Restore Batch',
    impBatchImpactTitle: 'Batch Deletion Impact Preview',
    impBatchImpactExclusive: 'Exclusive to this batch (moved to Trash)',
    impBatchImpactShared: 'Shared with other active batches (preserved)',
    impBatchImpactDecisions: 'Exclusive references already with screening decisions',
    impBatchDeletedBadge: 'Deleted',
    impDupHistoryTitle: 'Resolved Duplicates History & Recovery',
    impDupHistoryEmpty: 'No duplicate merge or restore events recorded yet.',
    impDupRestoreBtn: 'Restore independent',
    wbTrashView: 'Trash',
    wbActiveView: 'Active Corpus',
    wbMoveToTrash: 'Move to Trash',
    wbRestoreArticles: 'Restore',
    wbPurgeArticles: 'Purge Permanently',
    wbExportTrashCsv: 'Export Trash (.CSV)',
    wbCopyToReview: 'Copy to Review...',
    copyModalTitle: 'Copy References to Another Review',
    copyTargetReview: 'Target review',
    copyNoOtherReview: 'No other active review available.',
    copyFieldsLabel: 'Metadata fields to copy',
    copyPdfsOption: 'Copy attached PDFs as well',
    copyLabelsOption: 'Copy visible labels',
    copySkipDupOption: 'Prevent duplicates in target (DOI/PMID/arXiv/title)',
    copyDecisionsOption: 'Copy screening votes/decisions (unchecked by default)',
    copyDecisionsBlindNotice: 'Unavailable while Blind Mode is active in the source review.',
    copySubmitBtn: 'Copy References',
    copyResultNotice: 'Copy complete',
    navMyLibrary: 'My Library',
    libTitle: 'My Personal Library',
    libSubtitle: 'Private PDFs and personal references with SHA-256 hash deduplication and multi-review reuse.',
    libUploadBtn: 'Upload PDF to Library',
    libSearchPlaceholder: 'Search files, DOI, or references...',
    libQuotaLabel: 'Quota usage',
    libFilesTitle: 'My Private PDFs',
    libFilesEmpty: 'No PDFs stored yet. Upload once and attach across your reviews.',
    libRenameBtn: 'Rename',
    libPreviewBtn: 'Preview',
    libAttachBtn: 'Attach from Library',
    libDetachPdfBtn: 'Detach PDF',
    libBulkAttachBtn: 'Bulk Attach from Library',
    libDeleteWarning: 'Active review links that will be detached:',
    libDeduplicatedNotice: 'Identical PDF already in library (SHA-256 deduplicated, zero bytes duplicated).',
    libItemsTitle: 'Personal Bibliographic References',
    libItemsEmpty: 'No personal references saved yet.',
    libAddItemTitle: 'Save personal reference',
    libAttachModalTitle: 'Attach PDF from My Library',
    libSelectReview: 'Select review',
    libSelectArticle: 'Select article',
    pdfRefTitle: 'Import PDF as New Reference',
    pdfRefDesc: 'Upload a PDF to extract DOI/metadata via CrossRef/OpenAlex and review before inserting.',
    pdfRefSelectFile: 'Select PDF file',
    pdfRefInspectBtn: 'Inspect PDF',
    pdfRefConfirmBtn: 'Confirm & Insert Reference',
    pdfRefCancelBtn: 'Cancel',
    pdfRefStatusReady: 'Metadata resolved — confirm before inserting',
    pdfRefStatusMissingDoi: 'Missing DOI — review bibliographic fields manually',
    pdfRefStatusAmbiguousDoi: 'Multiple DOIs detected — select or edit the exact DOI before inserting',
    pdfRefStatusNotFound: 'Online metadata not found — review heuristic fields',
    pdfAttachmentsTitle: 'PDF Attachments',
    pdfAddAttachment: '+ Attachment',
    pdfSetPrimary: 'Set primary',
    pdfPrimaryBadge: 'Primary',
    pdfReplaceBtn: 'Replace',
    pdfRemoveBtn: 'Remove',
    pdfRunOcrBtn: 'Run OCR',
    pdfOcrPendingBadge: 'OCR pending',
    pdfOcrLayerBadge: 'OCR layer',
    pdfRemoveConfirm: 'Remove this PDF attachment? Screening decisions and extractions will be preserved.',
    pdfBulkPreviewTitle: 'Bulk PDF Auto-Match Preview',
    pdfBulkConfirmBtn: 'Confirm & Attach Selected',
    pdfBulkMatched: 'Matched',
    pdfBulkAmbiguous: 'Ambiguous',
    pdfBulkUnmatched: 'Unmatched',
    pdfBulkFailed: 'Failed',
    pdfBulkSkipOption: '-- Skip file --',
    protoConflictMethodLabel: 'Conflict Resolution',
    protoConflictConsensus: 'Consensus (unanimous / tie-breaker)',
    protoConflictMajority: 'Majority vote',
    wbEnrollFulltext: 'Promote to Full-Text',
    wbPrevPage: 'Previous',
    wbNextPage: 'Next',
    wbShowingRange: 'Showing',
    prismaReconciliationWarning: 'PRISMA 2020 reconciliation alerts:',
    extAddArticlesBtn: 'Add articles',
    extEnrollTitle: 'Select articles for Data Extraction',
    extEnrollSourceStage: 'Source stage',
    extEnrollSelection: 'Selection rule',
    extEnrollPreviewBtn: 'Preview eligible',
    extEnrollConfirmBtn: 'Confirm enrollment',
    extStatusAll: 'All',
    extStatusNotStarted: 'Not started',
    extStatusInProgress: 'In progress',
    extStatusCompleted: 'Completed',
    extSaveProgressBtn: 'Save Progress',
    extCompleteBtn: 'Complete Extraction',
    extSchemaBuilderBtn: 'Configure Matrix Fields',
    extAddFieldBtn: '+ New Field',
    extSaveSchemaBtn: 'Save New Form Version',
    extConsensusOnlyCheck: 'Consensus only',
    extProgressLabel: 'Extraction Progress',
    robTitle: 'Independent Risk of Bias Assessment (RoB)',
    robSubtitle: 'Methodologically faithful instruments (RoB 2, MMAT 2018, Newcastle-Ottawa), separated from data extraction.',
    robInstrumentLabel: 'Instrument',
    robOutcomeLabel: 'Outcome assessed (RoB 2)',
    robOutcomePlaceholder: 'e.g. 30-day mortality',
    robCategoryLabel: 'Study category (MMAT)',
    robSavePartialBtn: 'Save Draft',
    robMarkCompleteBtn: 'Mark Complete',
    robSuggestedLabel: 'Algorithm suggestion',
    robFinalJudgmentLabel: 'Researcher final judgment',
    robNotesLabel: 'Overall assessment notes',
    robJustificationPlaceholder: 'Methodological justification...',
    robEvidencePlaceholder: 'Literal evidence quote from PDF...',
    robPagePlaceholder: 'Page',
    robBlindNotice: 'Blind Mode active: peer responses and judgments are hidden.',
    robUnmatchedTitle: 'Reviewer Disagreements (Unmatched Answers)',
    robPeerAssessmentsTitle: 'Peer Assessments',
    robConsolidationTitle: 'Manual Consolidation (Owner / Review Admin)',
    robSaveConsensusBtn: 'Save Manual Consolidation',
    robExportCsv: 'Export RoB (CSV)',
    robExportJson: 'Export RoB (JSON)',
    robNoArticles: 'No active articles found in this review.',
    robSelectArticle: 'Select an article from the list to start or review its Risk of Bias assessment.',
    robLicenseLabel: 'Reference & License',
    skipToContent: 'Skip to main content',
    auditSearchPlaceholder: 'Filter by action, target, or detail...',
    auditCategoryAll: 'All categories',
    auditEmptyFiltered: 'No audit events match the active filters.',
    prismaSvgHeader: 'Identification of studies via databases, registers & other methods',
    prismaSvgDatabases: 'Databases & Registers',
    prismaSvgDuplicates: 'Duplicates Removed',
    prismaSvgOtherMethods: 'Other Methods (Citation Searching)',
    prismaSvgScreened: 'Records Screened (Title & Abstract)',
    prismaSvgExcludedTiab: 'Records Excluded (TIAB)',
    prismaSvgSought: 'Reports Sought for Retrieval',
    prismaSvgNotRetrieved: 'Reports Not Retrieved',
    prismaSvgAssessed: 'Reports Assessed for Eligibility',
    prismaSvgExcludedFt: 'Full-Text Excluded',
    prismaSvgIncluded: 'Studies Included in Review',
    prismaSvgPending: 'pending',
  },
};
