# Roadmap de Desenvolvimento Incremental — Crivo (`crivo-slr`)

O desenvolvimento do **Crivo** está estruturado em **Subtasks incrementais e testáveis** sincronizadas com as *Issues* do GitHub (`WillFelisberto/crivo-slr`):

- [x] **Subtask 0 — Setup do Repositório, Projeto Local & Roadmap**
  - Estrutura inicial, licença MIT, repositório GitHub, `AGENTS.md`, `docs/ARCHITECTURE.md` e skill `crivo-dev-workflow`.
- [x] **Subtask 1 (Issue #1) — Banco SQLite (WAL) + Autenticação JWT & Equipes**
  - Setup `uv` no `backend/`, schema relacional completo em modo `WAL`, autenticação `bcrypt` + `PyJWT`, bootstrap da conta `Owner` local, convites/papéis (`Owner`, `Collaborator`, `Reviewer`, `Viewer`, `agent:antigravity`) e testes `pytest`.
- [x] **Subtask 2 (Issue #2) — Revisões, Protocolo Multidisciplinar (PICO/PICOC/RQs) & Critérios**
  - CRUD de revisões, templates de protocolo (`PICO`, `PICOC`, `PECO`, `SPIDER`, `FREE`), Questões de Pesquisa (`RQ`), Critérios `CI`/`CE`, Motivos de Exclusão, Labels e listas de palavras-chave.
- [x] **Subtask 3 (Issue #3) — Importadores Multi-Formato & Desduplicação Inteligente**
  - Parsers `.ris`, `.bib`, `.enw`, `.nbib` e `.csv`/`.tsv` com lotes de busca (*Search Batches*), motor de desduplicação `DOI`/`PMID`/`arXiv` + `rapidfuzz`, *Auto-Resolver* com enriquecimento de metadados e resolução manual lado a lado.
- [x] **Subtask 4 (Issue #4) — Motor de Triagem (`Blind Mode`), `Compute Ratings` (1–5★) & Estatísticas**
  - Regras estritas de *True Blind Mode*, decisões de triagem com citação de evidência, modelo ML local (`TF-IDF + LogisticRegression`), resolução de conflitos, Kappa de Cohen ($\kappa$), 15+ facetas e contadores PRISMA 2020.
- [x] **Subtask 5 (Issue #5) — Texto Completo (PDF + Bulk Match), Extração de Dados & Qualidade (Kitchenham/RoB 2/NOS)**
  - Upload individual e em lote com *Auto-Pareamento* (`DOI`/`PMID`/título), extração paginada (`PyMuPDF`) + localizador de página de evidência, auto-busca *Open Access* (arXiv/Unpaywall/OpenAlex/EuropePMC), construtor de formulários + 4 templates (Matriz RSL, Kitchenham, RoB 2 e **Newcastle-Ottawa**), extração às cegas, consenso e exportação da Matriz (`.csv`/`.json`).
- [x] **Subtask 5B (Issue #11) — Parser XML, Snowballing (OpenAlex), Quórum/Piloto, PRISMA-S & Backup**
  - Importador `.xml` (PubMed/EndNote XML), *Snowballing* *backward/forward* via OpenAlex + ramo *Citation searching* no PRISMA 2020, quórum configurável (`required_reviewers` + 3º Revisor *Tie-Breaker*), sorteio de **Lote Piloto de Calibração**, Apêndice **PRISMA-S** e Backup/Restore completo (`.crivo.json`/`.zip`).
- [x] **Subtask 6 (Issue #6) — Servidores FastAPI (REST) + FastMCP & Plugin Antigravity**
  - Rotas HTTP REST completas para Web/Docker (incluindo *Bulk PDF*, *Snowballing*, PRISMA-S, Audit Log e Backup), servidor MCP com ferramentas auditáveis do agente + *app-only tools* e registro do plugin local `crivo-slr` no Antigravity.
- [x] **Subtask 7 (Issue #7) — Frontend Base (React + Tailwind + i18n PT/EN), Auth, Dashboard, Protocolo, Snowballing & Audit Log**
  - Setup Vite + TypeScript + Tailwind, adaptador híbrido (`REST` <-> `MCP App`), dicionários `PT-BR`/`EN`, telas de Login/Equipe, Dashboard com Backup/Restore, Protocolo (Quórum + Amostra Piloto), Importação (`.xml` + *Snowballing* + Duplicatas) e Visualizador de *Audit Log*.
- [x] **Subtask 8 (Issue #8) — Workbench Estilo Rayyan (15+ Facetas, Split H/V, Bulk Actions, Highlights, Teclado, PDF Click-to-Evidence & Gatilhos IA)**
  - Estação principal com 15+ facetas, alternância Horizontal/Vertical, *Bulk Select*, *Highlights ON/OFF* (Verde/Vermelho + PICO colorido), atalhos + modal `?` + *auto-scroll*, *Compute Ratings*, leitor PDF com *Click-to-Evidence* e botões `app.sendMessage` para o Antigravity.
- [x] **Subtask 9 (Issue #9) — Extração/Qualidade na UI, Central de Conflitos/Desempate, PRISMA 2020 SVG/PNG & PRISMA-S**
  - Formulários dinâmicos (incluindo NOS) lado a lado com PDF (*Click-to-Evidence*), Central de Conflitos com 3º revisor e *"Debater no Chat"* (`updateModelContext`), PRISMA 2020 em `.svg`/`.png` (com ramo *Snowballing*) e exportação completa (`.csv`, `.ris`, `.bib`, `.md`, Matriz e PRISMA-S).
- [x] **Subtask 10 (Issue #10) — Bundle MCP App (`singlefile`), Docker & Validação Ponta a Ponta**
  - Build unificado `ui://crivo/app.html` para o painel lateral do Antigravity, `Dockerfile` + `docker-compose.yml` e validação completa com revisão real de demonstração.
- [x] **Subtask 11 (Issue #12) — Pipeline CI/CD no GitHub Actions**
  - Workflow `.github/workflows/ci.yml` executando `uv run pytest`, `tsc -b`, `npm run build` e build `singlefile` automaticamente + badge no `README.md`.
- [x] **Subtask 12 (Issue #13) — Área do Usuário, Troca de Senha/Perfil, Convites & Templates HTML de E-mail**
  - Modal **Minha Conta** (edição de `display_name`/`username` com e-mail imutável, troca de senha via `bcrypt` e status/reenvio de confirmação), serviço `mailer.py` (SMTP opcional + fallback local `data/outbox/` com templates HTML responsivos bilíngues `PT-BR`/`EN`), verificação de e-mail (`verify_token`) e convites por e-mail para colegas sem conta (`invite_token` com auto-ingresso no cadastro).

- [x] **Subtask 13 (Issue #15) — Baseline de qualidade, contratos de domínio e sincronização do roadmap** (P0)
  - Fixtures reutilizáveis (revisões de 2/3/4 revisores, votos Include/Exclude/Maybe, artigos com PDF, duplicatas com decisões, caixas PRISMA), testes de migração idempotente, separação de testes (unitários / REST / MCP / contrato de payload), atualização de ROADMAP/AGENTS/SKILL para o fluxo 13–39.

- [x] **Subtask 14 (Issue #16) — Motor de decisão: Consensus, Majority, quórum e semântica de Maybe** (P0)
  - `conflict_resolution_method` (consensus/majority, default consensus) persistido por revisão; Maybe tratado como indeciso; quórum fixo (`required_reviewers` nunca cai); recálculo de consenso no service layer; audit log de troca de método; `find_stage_conflicts` ignora Maybe sozinho.

- [x] **Subtask 15 (Issue #17) — Pipeline explícito de Full Text Screening e transições entre etapas** (P0)
  - Tabela `article_stage_memberships` com inscrição explícita de artigos por etapa (tiab/fulltext); `enroll_articles_in_stage`, `remove_article_from_stage`, `get_active_stage_memberships`, `is_article_eligible_for_stage_vote`; validação de elegibilidade antes de voto Full Text; Blind Mode preservado; filtros de Workbench e fila paginada respeitam membros ativos da etapa.

- [x] **Subtask 16 (Issue #18) — PRISMA 2020 com estados reais de recuperação, avaliação e inclusão** (P0)
  - Estados explícitos `not_sought/sought/retrieved/not_retrieved/assessed/excluded/included`; sought=membership fulltext; retrieved=PDF ou confirmação; assessed=decisão Full Text registrada; `article_study_links` agrupa múltiplos reports por study; `fulltext_status` independente de `pdf_status`; validação de equações + `reconciliation_errors`; `mark_pdf_retrieval_status` sincroniza fulltext_status.

- [x] **Subtask 17 (Issue #19) — Desduplicação segura: preservar decisões, PDFs, extrações e permitir restauração** (P0)
  - `duplicate_resolution_history` append-only + `duplicate_group_id`; antes de auto-merge verifica customizações (decisões/notas/labels/extrações/PDF/membership); conflito de reconciliação (mesmo revisor divergente) → revisão humana; preserva votos originais; PDFs nunca apagados; `restore_duplicate`, `keep_both_articles`, `list_duplicate_resolution_history`; blocking para evitar O(n²).

- [x] **Subtask 18 (Issue #20) - Workbench paginado, filtros estáveis e otimização de consultas** (P0)
  - Paginação/cursor no Workbench, total de resultados, otimização de consultas N+1, filtros estáveis.

- [x] **Subtask 19 (Issue #21) — Anotações independentes de voto, histórico de decisões e Undo auditável** (P1)
  - Anotações separadas de votos, histórico de decisões, Undo com audit log append-only.

- [x] **Subtask 20 (Issue #22) — Gestão do ciclo de vida: arquivar revisões, lotes, referências e copiar entre revisões** (P1)
  - Arquivamento/restauração de revisão, cópia de referências entre revisões, fluxo de recuperação de duplicata pela UI.

- [x] **Subtask 21 (Issue #23) — My Library: biblioteca pessoal de referências e PDFs** (P1)
  - Biblioteca pessoal de referências e PDFs por usuário.

- [x] **Subtask 22 (Issue #24) — Gestão avançada de PDFs: upload como referência, auto-match, OCR e recuperação** (P1)
  - Upload de PDF como referência, auto-match DOI/PMID/título, OCR, jobs de recuperação.

- [x] **Subtask 23 (Issue #25) — Data Extraction: seleção explícita de artigos, formulários completos e progresso** (P1)
  - Seleção explícita de artigos para extração, formulários completos com validação de campos obrigatórios, progresso de extração.

- [ ] **Subtask 24 (Issue #26) — Risk of Bias independente, com instrumentos metodologicamente fiáveis** (P1)
  - Instrumentos RoB 2 com perguntas sinalizadoras e algoritmo oficial, separação de extração/qualidade, MMAT.

- [ ] **Subtask 25 (Issue #27) — Central de exportações científicas, Screening Report e fidelidade bibliográfica** (P1)
  - Relatório de triagem completo com votos/labels/notas por revisor, exportações por tipo bibliográfico correto (RIS/BibTeX/ENW com mapeamento round-trip — consolida Subtask 30/#32), proteção contra formula injection e audit package ZIP.

- [ ] **Subtask 26 (Issue #28) — PRISMA-S completo e reprodutibilidade da estratégia de busca** (P1)
  - Checklist de 16 itens PRISMA-S, data de busca real da execução, estratégia reproduzível.

- [ ] **Subtask 27 (Issue #29) — Overview e métricas de progresso por revisão, revisor e etapa** (P1)
  - Dashboard de overview com métricas de progresso por revisão, revisor e etapa.

- [ ] **Subtask 28 (Issue #30) — Papel Review Admin e matriz de permissões completa** (P2)
  - Papel Review Admin, matriz completa de permissões RBAC.

- [ ] **Subtask 29 (Issue #31) — ResearchPilot integrado ao produto: Analyzer, Reviewer, Review Articles e Auto Extraction** (P2)
  - Integração web do conjunto ResearchPilot (Analyzer, Reviewer, Review Articles, Auto Extraction).

- [x] **Subtask 30 (Issue #32) — Fidelidade de importação/exportação e mapeamento de metadados bibliográficos** *(Consolidada na Subtask 25 / Issue #27)*

- [ ] **Subtask 31 (Issue #33) — Atalhos configuráveis, produtividade e navegação acessível no Workbench** (P2)
  - Atalhos de teclado configuráveis, navegação acessível, melhorias de produtividade.

- [ ] **Subtask 32 (Issue #34) — Onboarding e assistente de configuração da revisão** (P2)
  - Assistente de configuração de revisão, onboarding de novos usuários.

- [ ] **Subtask 33 (Issue #35) — Segurança de conta, recuperação de senha e hardening de produção** (P1)
  - Fluxo de reset de senha (`password_reset`), rate limit, fail-closed em produção, configurações de segurança.

- [ ] **Subtask 34 (Issue #36) — Jobs assíncronos, progresso, retries e processamento resiliente** (P2)
  - Jobs assíncronos com progresso, retries, processamento resiliente para PDFs, OCR, importação.

- ~~**Subtask 35 (Issue #37) — Experiência móvel e modo offline (PWA primeiro)**~~ *(Adiada / fora do escopo atual — SQLite local já opera offline)*

- ~~**Subtask 36 (Issue #38) — Escala de hospedagem e opção PostgreSQL condicionada por métricas**~~ *(Adiada / fora do escopo atual — YAGNI)*

- [ ] **Subtask 37 (Issue #39) — Acessibilidade, responsividade, internacionalização e acabamento de produto** (P1)
  - Acessibilidade (WCAG), responsividade mobile, i18n PT-BR/EN completo, acabamento de produto.

- [x] **Subtask 38 (Issue #40) - E2E, segurança, carga e release gate metodológico** (P0)
  - Testes E2E, testes de segurança, testes de carga, release gate metodológico (subtasks 13–37 contínuas).

- [ ] **Subtask 39 (Issue #41) — Documentação operacional, metodologia e sincronização contínua do projeto** (P1)
  - Documentação operacional, metodologia, sincronização contínua de ROADMAP/AGENTS/SKILL.
