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
  // Navigation tabs inside a review
  tabProtocol: string;
  tabImport: string;
  tabWorkbench: string;
  tabExtraction: string;
  tabConflicts: string;
  tabPrisma: string;
  tabAudit: string;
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
  // Import & Dedup Tab
  impTitle: string;
  impFileLabel: string;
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
  // Coming soon placeholders for Subtasks 8-9
  comingSoonTitle: string;
  comingSoonDesc: string;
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
    tabProtocol: 'Protocolo & Equipe',
    tabImport: 'Importação, Snowballing & Duplicatas',
    tabWorkbench: 'Workbench (Triagem)',
    tabExtraction: 'Extração & Qualidade',
    tabConflicts: 'Conflitos & Kappa',
    tabPrisma: 'PRISMA 2020 & Exportar',
    tabAudit: 'Trilha de Auditoria',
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
    impTitle: 'Importar Referências Bibliográficas',
    impFileLabel: 'Arquivo (.ris, .bib, .enw, .nbib, .csv, .tsv, .xml)',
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
    comingSoonDesc: 'O motor de backend já está 100% ativo; esta interface será entregue nas Subtasks 8 e 9.',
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
    tabProtocol: 'Protocol & Team',
    tabImport: 'Import, Snowballing & Duplicates',
    tabWorkbench: 'Workbench (Screening)',
    tabExtraction: 'Extraction & Quality',
    tabConflicts: 'Conflicts & Kappa',
    tabPrisma: 'PRISMA 2020 & Export',
    tabAudit: 'Audit Log',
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
    impTitle: 'Import Bibliographic References',
    impFileLabel: 'File (.ris, .bib, .enw, .nbib, .csv, .tsv, .xml)',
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
    comingSoonDesc: 'The backend engine is already 100% live; this view arrives in Subtasks 8 & 9.',
  },
};
