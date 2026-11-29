---
id: ADR-020-ER
type: er
title: "Evidence Record - ADR-020: Simplificação Finita da Hidratação (Novidades vs. Varredura Profunda), Corte de Votos Configurável e UX em 2 Camadas"
created: 2026-11-28
updated: 2026-11-28
adr_ref: ADR-020
implementation_status: CONSOLIDADA
tasks_completed: 8/8
completion_rate: 100%
verification_gate: PASSED
---

# Evidence Record — ADR-020: Simplificação Finita da Hidratação (Novidades vs. Varredura Profunda), Corte de Votos Configurável e UX em 2 Camadas

> **Documento de Evidência e Certificação Algorítmica de Conclusão**  
> Gerado automaticamente pelo Gatekeeper Janitor (`adr-archive / audit.py`).  
> Este artefato constitui a prova imutável e verificável de que o Decision Set da `ADR-020` foi 100% implementado e auditado.

---

## 1. Metadados de Execução e Certificação

| Campo | Valor |
|---|---|
| **ADR Referência** | [`ADR-020`](./ADR-020.md) |
| **Título da Decisão** | Simplificação Finita da Hidratação (Novidades vs. Varredura Profunda), Corte de Votos Configurável e UX em 2 Camadas |
| **Data de Início (Planejamento)** | 2026-11-22 |
| **Data de Conclusão (Auditoria)** | 2026-11-28 |
| **Taxa de Conclusão de Tarefas** | **100%** (8/8 tarefas concluídas) |
| **Branch Git** | `UI-UX` |
| **Commit SHA de Validação** | `5b4e2db` |
| **Gatekeeper Algorítmico** | `audit.py` (Janitor SOTA Engine) |
| **Status Final de Governança** | `CONSOLIDADA` ✅ |

---

## 2. Contexto Arquitetural & Decisão Implementada

### Diagnóstico e Motivação
Implementação governada dos requisitos estabelecidos na decisão arquitetural ADR-020.

### Solução Arquitetural Efetivada
Arquitetura prescrita em ADR-020 aplicada em conformidade com o Blueprint e Implementation Plan associados.

---

## 3. Matriz Completa de Tarefas Concluídas

Abaixo estão listadas todas as tarefas verificadas e atestadas no checklist de execução:

| ID | Descrição da Tarefa | Status de Execução | Validação |
|---|---|:---:|:---:|
| `T01` | **T01:** Adicionar `run_mode`, `sweep_min_votes`, `sweep_enabled_sources`, `recent_pages_per_source`, `last_novidades_at`, `last_novidades_count` e `vote_tier_counts`/`nyaasi_sweep_totals` em `hydration_orchestrator.py` (`DEC-001`, `DEC-002`). | ✅ Concluído | Aprovado no Gate |
| `T02` | **T02:** Atualizar `SourcesRegistryService.select_sweep_works` para aceitar `min_votes: int = 1000` (`DEC-002`). | ✅ Concluído | Aprovado no Gate |
| `T03` | **T03:** Implementar lógica finita de `run_mode == "novidades"` (1 ciclo completo sem mutar `recent_exhausted` e encerrando como `COMPLETED`) e `run_mode == "varredura"` (pulando fontes com `bootstrap_completed=True` e não habilitadas em `sweep_enabled_sources`), além de `update_config` reabrindo `bootstrap_completed` ao ampliar o corte (`DEC-001`, `DEC-002`, `AMP-01`..`AMP-03`). | ✅ Concluído | Aprovado no Gate |
| `T04` | **T04:** Expor `run_mode` em `/hydration/start` e criar `POST /api/explore/hydration/config` em `src/backend/api/explore.py` (`DEC-001`, `DEC-002`). | ✅ Concluído | Aprovado no Gate |
| `T05` | **T05:** Atualizar `src/frontend/src/types.ts` e `src/frontend/src/services/api.ts` (`DEC-001`..`DEC-003`). | ✅ Concluído | Aprovado no Gate |
| `T06` | **T06:** Redesenhar `HydrationConsoleCard.tsx` com **Modo Simples** (padrão: última atualização, 1 linha de status vivo, barra de progresso, ETA, botões `Atualizar Novidades` e `Varredura Profunda`) e **Modo Avançado** (toggle persistido no `localStorage` com configurações de `sweep_min_votes`, checkboxes por fonte, `recent_pages`, Mainstream, P2P, Tabela Técnica e Monitor de Atividade) (`DEC-003`, `AMP-04`). | ✅ Concluído | Aprovado no Gate |
| `T07` | **T07:** Adicionar testes herméticos cobrindo `run_mode="novidades"`, `run_mode="varredura"` pulando `DELTA`, `sweep_min_votes` dinâmico e `POST /api/explore/hydration/config`. | ✅ Concluído | Aprovado no Gate |
| `T08` | **T08:** Executar `make lint && make test && make build-front` com 100% de aprovação. | ✅ Concluído | Aprovado no Gate |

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

Com a geração deste Evidence Record, os artefatos de trabalho da `ADR-020` foram promovidos e arquivados:

* **ADR Primária:** [`docs/adr/archive/ADR-020.md`](./archive/ADR-020.md)
* **Blueprint:** [`docs/adr/archive/ADR-020-BP.md`](./archive/ADR-020-BP.md)
* **Checklist TODO:** [`docs/adr/archive/ADR-020-TODO.md`](./archive/ADR-020-TODO.md)
* **Implementation Plan:** [`docs/adr/archive/ADR-020-PI.md`](./archive/ADR-020-PI.md)

---

## 7. Certificado Algorítmico de Fechamento

```text
[CERTIFICADO DE IMPLEMENTAÇÃO E GOVERNANÇA]
ADR: ADR-020
DATA: 2026-11-28
HASH DE VALIDAÇÃO: CBB640B19837279E
GATEKEEPER: adr-archive / audit.py v2.1.0
VEREDITO: DECISION SET CONSOLIDADO COM SUCESSO
```
