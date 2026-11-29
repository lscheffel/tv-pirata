---
id: ADR-019-ER
type: er
title: "Evidence Record - ADR-019: Integridade do Acervo YIFY/YTS: Prioridade de Mirrors API v2, Filtro por Formato na Ingestão e Auto-Cura de Presença Fantasma"
created: 2026-11-28
updated: 2026-11-28
adr_ref: ADR-019
implementation_status: CONSOLIDADA
tasks_completed: 7/7
completion_rate: 100%
verification_gate: PASSED
---

# Evidence Record — ADR-019: Integridade do Acervo YIFY/YTS: Prioridade de Mirrors API v2, Filtro por Formato na Ingestão e Auto-Cura de Presença Fantasma

> **Documento de Evidência e Certificação Algorítmica de Conclusão**  
> Gerado automaticamente pelo Gatekeeper Janitor (`adr-archive / audit.py`).  
> Este artefato constitui a prova imutável e verificável de que o Decision Set da `ADR-019` foi 100% implementado e auditado.

---

## 1. Metadados de Execução e Certificação

| Campo | Valor |
|---|---|
| **ADR Referência** | [`ADR-019`](./ADR-019.md) |
| **Título da Decisão** | Integridade do Acervo YIFY/YTS: Prioridade de Mirrors API v2, Filtro por Formato na Ingestão e Auto-Cura de Presença Fantasma |
| **Data de Início (Planejamento)** | 2026-11-22 |
| **Data de Conclusão (Auditoria)** | 2026-11-28 |
| **Taxa de Conclusão de Tarefas** | **100%** (7/7 tarefas concluídas) |
| **Branch Git** | `UI-UX` |
| **Commit SHA de Validação** | `5b4e2db` |
| **Gatekeeper Algorítmico** | `audit.py` (Janitor SOTA Engine) |
| **Status Final de Governança** | `CONSOLIDADA` ✅ |

---

## 2. Contexto Arquitetural & Decisão Implementada

### Diagnóstico e Motivação
Implementação governada dos requisitos estabelecidos na decisão arquitetural ADR-019.

### Solução Arquitetural Efetivada
Arquitetura prescrita em ADR-019 aplicada em conformidade com o Blueprint e Implementation Plan associados.

---

## 3. Matriz Completa de Tarefas Concluídas

Abaixo estão listadas todas as tarefas verificadas e atestadas no checklist de execução:

| ID | Descrição da Tarefa | Status de Execução | Validação |
|---|---|:---:|:---:|
| `T01` | **T01:** Adicionar `mirror_strategy` (`official_first` | `accel_first`) em `YIFYAdapterConfig` e ajustar `_candidate_endpoints` em `src/backend/providers/sources/yify_adapter.py` (`DEC-001`). | ✅ Concluído | Aprovado no Gate |
| `T02` | **T02:** Adicionar validação estrita de `info_hash` (`40` hex ou `32` base32) e `seeds >= 1` em `_movies_to_presence_candidates` e `_movies_to_candidates`, e filtrar `tvSeries`/`tvMiniSeries` via `mainstream_session` em `persist_sync_candidates` (`DEC-003`). | ✅ Concluído | Aprovado no Gate |
| `T03` | **T03:** Passar `mainstream_session` para `YIFYSourceAdapter.persist_sync_candidates` em `HydrationOrchestratorService.run_single_step` (`DEC-003`). | ✅ Concluído | Aprovado no Gate |
| `T04` | **T04:** Implementar auto-cura (`replace_on_empty_success`) em `SourcesRegistryService.get_releases_for_imdb` para remover `yts:presence:*` quando busca ao vivo padrão retornar `ok` com 0 releases (`DEC-002`). | ✅ Concluído | Aprovado no Gate |
| `T05` | **T05:** Estender `SourcesRegistryService.prune_obsolete_releases` para limpar marcadores `yts:presence:*` vinculados a `tvSeries`/`tvMiniSeries` em `mainstream.db` (`DEC-004`). | ✅ Concluído | Aprovado no Gate |
| `T06` | **T06:** Adicionar testes herméticos (com `respx`) cobrindo `mirror_strategy`, exclusão de `tvSeries` na ingestão/poda e remoção automática de `yts:presence:` no Stage 2 JIT vazio. | ✅ Concluído | Aprovado no Gate |
| `T07` | **T07:** Executar `make lint && make test` com 100% de aprovação. | ✅ Concluído | Aprovado no Gate |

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

Com a geração deste Evidence Record, os artefatos de trabalho da `ADR-019` foram promovidos e arquivados:

* **ADR Primária:** [`docs/adr/archive/ADR-019.md`](./archive/ADR-019.md)
* **Blueprint:** [`docs/adr/archive/ADR-019-BP.md`](./archive/ADR-019-BP.md)
* **Checklist TODO:** [`docs/adr/archive/ADR-019-TODO.md`](./archive/ADR-019-TODO.md)
* **Implementation Plan:** [`docs/adr/archive/ADR-019-PI.md`](./archive/ADR-019-PI.md)

---

## 7. Certificado Algorítmico de Fechamento

```text
[CERTIFICADO DE IMPLEMENTAÇÃO E GOVERNANÇA]
ADR: ADR-019
DATA: 2026-11-28
HASH DE VALIDAÇÃO: E87C644DE9DFB322
GATEKEEPER: adr-archive / audit.py v2.1.0
VEREDITO: DECISION SET CONSOLIDADO COM SUCESSO
```
