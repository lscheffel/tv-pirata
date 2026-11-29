---
id: ADR-018-ER
type: er
title: "Evidence Record - ADR-018: Telemetria Honesta por Lanes, Progresso P2P/Sidecar e Administração Mainstream (IMDb, TMDB, TVMaze)"
created: 2026-11-28
updated: 2026-11-28
adr_ref: ADR-018
implementation_status: CONSOLIDADA
tasks_completed: 12/12
completion_rate: 100%
verification_gate: PASSED
---

# Evidence Record — ADR-018: Telemetria Honesta por Lanes, Progresso P2P/Sidecar e Administração Mainstream (IMDb, TMDB, TVMaze)

> **Documento de Evidência e Certificação Algorítmica de Conclusão**  
> Gerado automaticamente pelo Gatekeeper Janitor (`adr-archive / audit.py`).  
> Este artefato constitui a prova imutável e verificável de que o Decision Set da `ADR-018` foi 100% implementado e auditado.

---

## 1. Metadados de Execução e Certificação

| Campo | Valor |
|---|---|
| **ADR Referência** | [`ADR-018`](./ADR-018.md) |
| **Título da Decisão** | Telemetria Honesta por Lanes, Progresso P2P/Sidecar e Administração Mainstream (IMDb, TMDB, TVMaze) |
| **Data de Início (Planejamento)** | 2026-11-22 |
| **Data de Conclusão (Auditoria)** | 2026-11-28 |
| **Taxa de Conclusão de Tarefas** | **100%** (12/12 tarefas concluídas) |
| **Branch Git** | `UI-UX` |
| **Commit SHA de Validação** | `5b4e2db` |
| **Gatekeeper Algorítmico** | `audit.py` (Janitor SOTA Engine) |
| **Status Final de Governança** | `CONSOLIDADA` ✅ |

---

## 2. Contexto Arquitetural & Decisão Implementada

### Diagnóstico e Motivação
Implementação governada dos requisitos estabelecidos na decisão arquitetural ADR-018.

### Solução Arquitetural Efetivada
Arquitetura prescrita em ADR-018 aplicada em conformidade com o Blueprint e Implementation Plan associados.

---

## 3. Matriz Completa de Tarefas Concluídas

Abaixo estão listadas todas as tarefas verificadas e atestadas no checklist de execução:

| ID | Descrição da Tarefa | Status de Execução | Validação |
|---|---|:---:|:---:|
| `T01` | **T01:** Estender `HydrationCoverageSummary`, `PillarSourceCursor` e `HydrationPipelineStatus` em `hydration_orchestrator.py` com campos Mainstream (`with_tmdb_id`, `series_total`, `series_with_tvmaze_id`, `tmdb_configured`, `imdb_last_sync_at`), `metadata_batches_executed`, `ema_rates`, `sidecar_eta_seconds` e `target_provider` (`DEC-001`, `DEC-002`, `DEC-004`, `DEC-005`). | ✅ Concluído | Aprovado no Gate |
| `T02` | **T02:** Atualizar `SmartBootstrapDetector.refresh_modes` e `_apply_live_telemetry` para computar cobertura real de TMDB/TVMaze, EMA persistida por fonte em `sync_state`, `sweep_pct` e `sidecar_eta_seconds` (`DEC-001`, `DEC-004`). | ✅ Concluído | Aprovado no Gate |
| `T03` | **T03:** Implementar silenciamento do evento `"0 de 0"` quando `proc_m == 0` (com notificação única de conclusão), incremento de `metadata_batches_executed`, suporte a `target_provider` / `metadata_mode` e transição automática `recent -> sweep` após 2 páginas sem matches (`DEC-002`, `DEC-005`, `DEC-007`). | ✅ Concluído | Aprovado no Gate |
| `T04` | **T04:** Expor `target_provider`, `metadata_mode` e `POST /api/explore/hydration/sources/{source_key}/skip-recent` em `src/backend/api/explore.py` (`DEC-005`, `DEC-007`). | ✅ Concluído | Aprovado no Gate |
| `T05` | **T05:** Atualizar tipos TypeScript (`src/frontend/src/types.ts`) e cliente API (`src/frontend/src/services/api.ts`) para Bloco 1 e Bloco 2 (`DEC-003`..`DEC-008`). | ✅ Concluído | Aprovado no Gate |
| `T06` | **T06:** Refatorar `HydrationConsoleCard.tsx` com banner de 2 níveis, bloco Mainstream (`IMDb`, `TMDB`, `TVMaze`), micro-barras `%` nos cards P2P, selo `"100% verificado (máximo das APIs)"` e gaveta de Tabela Técnica recolhida por padrão (`DEC-002`, `DEC-003`, `DEC-006`). | ✅ Concluído | Aprovado no Gate |
| `T07` | **T07:** Criar `src/backend/services/imdb_sync_service.py` encapsulando download condicional, upsert em `data/mainstream.db` (com toggle `include_episodes`) e reconstrução `shows_fts`, com estado em etapas (`DEC-008`). | ✅ Concluído | Aprovado no Gate |
| `T08` | **T08:** Expor endpoints `GET /api/explore/imdb/status`, `POST /api/explore/imdb/sync` e `POST /api/explore/imdb/reindex-fts` em `src/backend/api/explore.py` (`DEC-008`). | ✅ Concluído | Aprovado no Gate |
| `T09` | **T09:** Conectar ações do card `IMDb (Base Canônica)` em `HydrationConsoleCard.tsx` ao polling de `IMDbSyncJobStatus` (`DEC-008`). | ✅ Concluído | Aprovado no Gate |
| `T10` | **T10:** Adicionar testes herméticos de integração/unidade em `tests/` cobrindo EMA persistida, `sidecar_eta_seconds`, silenciamento `0 de 0`, `skip-recent`, `target_provider` e `IMDbCanonicalSyncService` (mockado). | ✅ Concluído | Aprovado no Gate |
| `T11` | **T11:** Executar `make lint && make test` + `npm run build` (`make build-front`) com 100% de aprovação. | ✅ Concluído | Aprovado no Gate |
| `T12` | **T12:** Reconciliar documentação e arquivar `ADR-018` via `adr-archive`. | ✅ Concluído | Aprovado no Gate |

---

## 4. Verificação de Integridade e Validações Realizadas

| Dimensão de Validação | Método de Verificação | Veredito |
|---|---|:---:|
| **Conformidade de Escopo (DAG)** | Inspeção estrita contra TODO / PI | **PASSOU** ✅ |
| **Isolamento de Escopo** | Scope Isolation / Offloading para Registry | **PASSOU** ✅ |
| **Sincronização Documental** | Atualização de referências e status | **PASSOU** ✅ |
| **Rastreabilidade de Artefatos** | Decision Set completo (ADR, BP, TODO, PI) | **PASSOU** ✅ |

---

## 5. Gestão de Débitos Técnicos (Tech Debt Registry)

### Débitos Mitigados por esta ADR

- Nenhum débito pré-existente foi explicitamente vinculado a esta ADR.

### Débitos Incidentais Descarregados Durante a Execução

- Zero débitos secundários registrados durante o ciclo desta ADR.

---

## 6. Rastreabilidade e Arquivamento de Artefatos

Com a geração deste Evidence Record, os artefatos de trabalho da `ADR-018` foram promovidos e arquivados:

* **ADR Primária:** [`docs/adr/archive/ADR-018.md`](./archive/ADR-018.md)
* **Blueprint:** [`docs/adr/archive/ADR-018-BP.md`](./archive/ADR-018-BP.md)
* **Checklist TODO:** [`docs/adr/archive/ADR-018-TODO.md`](./archive/ADR-018-TODO.md)
* **Implementation Plan:** [`docs/adr/archive/ADR-018-PI.md`](./archive/ADR-018-PI.md)

---

## 7. Certificado Algorítmico de Fechamento

```text
[CERTIFICADO DE IMPLEMENTAÇÃO E GOVERNANÇA]
ADR: ADR-018
DATA: 2026-11-28
HASH DE VALIDAÇÃO: 94FD09664784160E
GATEKEEPER: adr-archive / audit.py v2.1.0
VEREDITO: DECISION SET CONSOLIDADO COM SUCESSO
```
