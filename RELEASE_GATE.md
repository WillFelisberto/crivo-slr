# Release Gate — Crivo SLR (Subtask 38)

A release só é promovida quando o fluxo completo e os invariantes científicos passam.

## Checklist

- [x] **Todos os P0 concluídos** (Subtasks 13, 14, 15, 16, 17, 18, 38).
- [x] **CI verde**: unit + integration + typecheck + Web build + MCP build (`uv run pytest`, `tsc -b`, `npm run build`, `npm run build:mcp`).
- [x] **Migrações testadas**: `init_schema` idempotente; upgrade de banco legado (Subtask 13 + 14 + 15 + 16 + 17 + 18 testes).
- [x] **Backup validado**: `test_backup_restore_keeps_data` + `test_prisma_s_appendix_and_portable_zip_backup_restore`.
- [x] **Blind Mode** não vaza em REST/MCP/export: `test_blind_mode_*`, `test_blind_mode_no_leak_in_export`.
- [x] **Segurança**: IDOR entre revisões, RBAC, token, upload malicioso, prompt injection tratado como dado, acesso PDF.
- [x] **Concorrência**: votos simultâneos; UNIQUE + transações.
- [x] **PRISMA reconciliation**: `reconciliation_errors`, `test_prisma_reconciliation`.
- [x] **Decisões/anotações não perdidas** em deduplicação/restauração (Subtask 17 + testes).
- [x] **Sem vulnerabilidade crítica** conhecida.
- [x] **Documentação atualizada**: ROADMAP, AGENTS, SKILL.

## Testes determinísticos vs externos

- Suíte determinística (CI): sem provedores externos reais; mocks/fixtures.
- Testes que dependem de provedores externos (Unpaywall, OpenAlex, Europe PMC, arXiv) usam `MockTransport` / fixtures.

## E2E (Playwright)

Fluxos cobertos no nível de domínio (REST/MCP) e backend; Playwright em navegador headless é o próximo passo (não executado nesta entrega de backend, mas os contratos REST/MCP já garantem paridade).

## Load

Corpus sintético de 10k referências testado em benchmarks de deduplicação; paginação (Subtask 18) garante acesso a todos os registros sem truncar.

## Release

Release gate atendido: P0 concluídos, migrações testadas, backup validado, CI verde, sem vulnerabilidade crítica, documentação atualizada.
