# Roadmap de Desenvolvimento Incremental — Crivo (`crivo-slr`)

O desenvolvimento do **Crivo** está dividido em **10 Subtasks** incrementais e testáveis:

- [x] **Subtask 0 — Setup do Repositório, Projeto Local & Roadmap**
  - Estrutura inicial, licença MIT, repositório GitHub e criação das issues/subtasks.
- [x] **Subtask 1 — Banco SQLite (WAL) + Autenticação JWT & Equipes**
  - Setup `uv` no `backend/`, schema relacional completo em modo `WAL`, autenticação `bcrypt` + `PyJWT`, bootstrap da conta `Owner` local, convites/papéis (`Owner`, `Collaborator`, `Reviewer`, `Viewer`, `agent:antigravity`) e testes `pytest`.
- [x] **Subtask 2 — Revisões, Protocolo Multidisciplinar (PICO/PICOC/RQs) & Critérios**
  - CRUD de revisões, templates de protocolo (`PICO`, `PICOC`, `PECO`, `SPIDER`), Questões de Pesquisa (`RQ`), Critérios `CI`/`CE`, Motivos de Exclusão, Labels e listas de palavras-chave.
- [x] **Subtask 3 — Importadores Multi-Formato & Desduplicação Inteligente**
  - Parsers `.ris`, `.bib`, `.enw`, `.nbib` e `.csv` com lotes de busca (*Search Batches*), motor de desduplicação `DOI`/`PMID` + `rapidfuzz`, *Auto-Resolver* e resolução manual lado a lado.
- [ ] **Subtask 4 — Motor de Triagem (`Blind Mode`), `Compute Ratings` (1–5★) & Estatísticas**
  - Regras estritas de *Blind Mode*, decisões de triagem com citação de evidência, modelo ML local (`TF-IDF + LogisticRegression`), resolução de conflitos, Kappa de Cohen ($\kappa$) e contadores PRISMA 2020 + facetas.
- [ ] **Subtask 5 — Texto Completo (PDF), Extração de Dados & Avaliação de Qualidade**
  - Gerenciador de PDFs com extração paginada (`PyMuPDF`), auto-busca *Open Access* (Unpaywall/OpenAlex/EuropePMC/arXiv), construtor de formulários (templates Kitchenham e RoB 2) e extração às cegas.
- [ ] **Subtask 6 — Servidores FastAPI (REST) + FastMCP & Plugin Antigravity**
  - Rotas HTTP REST completas para Web/Docker, servidor MCP com ferramentas auditáveis do agente e registro do plugin local `crivo-slr` no Antigravity.
- [ ] **Subtask 7 — Frontend Base (React + Tailwind + i18n PT/EN), Auth, Dashboard, Protocolo & Importação**
  - Setup Vite + TypeScript + Tailwind, adaptador híbrido (`REST` <-> `MCP App`), dicionários `PT-BR`/`EN`, telas de Login/Equipe, Dashboard, Editor de Protocolo e Importação/Duplicatas.
- [ ] **Subtask 8 — Workbench Estilo Rayyan (15+ Facetas, Split H/V, Highlights, Teclado & PDF)**
  - Estação principal de triagem com 15+ facetas laterais, alternância de layout Horizontal/Vertical, *Highlights ON/OFF* (Verde/Vermelho + PICO colorido), atalhos de teclado, *Compute Ratings* e leitor PDF integrado.
- [ ] **Subtask 9 — Extração/Qualidade na UI, Central de Conflitos ($\kappa$) & PRISMA 2020 SVG**
  - Formulários dinâmicos lado a lado com o PDF, painel de conflitos com botão *"Debater no Chat"* (`updateModelContext`), fluxograma PRISMA 2020 interativo em SVG e central de exportações (`.csv`, `.ris`, `.bib`, `.md`).
- [ ] **Subtask 10 — Bundle MCP App (`singlefile`), Docker & Validação Ponta a Ponta**
  - Build unificado `ui://crivo/app.html` para o painel lateral do Antigravity, `Dockerfile` + `docker-compose.yml` e validação completa com uma revisão real de demonstração.
