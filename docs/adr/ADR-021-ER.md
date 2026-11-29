---
id: ADR-021-ER
type: er
title: "Evidence Record - ADR-021: Confiabilidade dos Motores IMDb/EZTV, Motor de Vitrine Orgânica (Hero Vivo, Roleta Contrastante e 10 Listas Inteligentes em Loop de 100), Curadoria Configurável e Separação Descobrir vs. Catálogo"
created: 2026-11-28
updated: 2026-11-28
adr_ref: ADR-021
implementation_status: CONSOLIDADA
tasks_completed: 17/17
completion_rate: 100%
verification_gate: PASSED
---

# Evidence Record — ADR-021: Confiabilidade dos Motores IMDb/EZTV, Motor de Vitrine Orgânica (Hero Vivo, Roleta Contrastante e 10 Listas Inteligentes em Loop de 100), Curadoria Configurável e Separação Descobrir vs. Catálogo

> **Documento de Evidência e Certificação Algorítmica de Conclusão**  
> Gerado automaticamente pelo Gatekeeper Janitor (`adr-archive / audit.py`).  
> Este artefato constitui a prova imutável e verificável de que o Decision Set da `ADR-021` foi 100% implementado e auditado.

---

## 1. Metadados de Execução e Certificação

| Campo | Valor |
|---|---|
| **ADR Referência** | [`ADR-021`](./ADR-021.md) |
| **Título da Decisão** | Confiabilidade dos Motores IMDb/EZTV, Motor de Vitrine Orgânica (Hero Vivo, Roleta Contrastante e 10 Listas Inteligentes em Loop de 100), Curadoria Configurável e Separação Descobrir vs. Catálogo |
| **Data de Início (Planejamento)** | 2026-11-28 |
| **Data de Conclusão (Auditoria)** | 2026-11-28 |
| **Taxa de Conclusão de Tarefas** | **100%** (17/17 tarefas concluídas) |
| **Branch Git** | `UI-UX` |
| **Commit SHA de Validação** | `5b4e2db` |
| **Gatekeeper Algorítmico** | `audit.py` (Janitor SOTA Engine) |
| **Status Final de Governança** | `CONSOLIDADA` ✅ |

---

## 2. Contexto Arquitetural & Decisão Implementada

### Diagnóstico e Motivação
Implementação governada dos requisitos estabelecidos na decisão arquitetural ADR-021.

### Solução Arquitetural Efetivada
Arquitetura prescrita em ADR-021 aplicada em conformidade com o Blueprint e Implementation Plan associados.

---

## 3. Matriz Completa de Tarefas Concluídas

Abaixo estão listadas todas as tarefas verificadas e atestadas no checklist de execução:

| ID | Descrição da Tarefa | Status de Execução | Validação |
|---|---|:---:|:---:|
| `T01` | **T1.1** Adicionar `check_remote_revisions()` e limpeza de `.tmp` órfãos em `scripts/imdb-metadata-catalog.py`, retornando delta explícito (`delta_inserted`, `delta_updated`, `local_lm`, `remote_lm`, `cache_status`) sem silenciar falha de `HEAD`. | ✅ Concluído | Aprovado no Gate |
| `T02` | **T1.2** Refatorar `src/backend/services/imdb_sync_service.py` para 2 estágios (download HTTP paralelo sem lock SQLite → pausa cooperativa + commit + FTS5 + `refresh_global_facets_cache` + retomada), isolando `PYTEST_CURRENT_TEST` do `mainstream_engine` global. | ✅ Concluído | Aprovado no Gate |
| `T03` | **T1.3** Integrar checagem `HEAD` do IMDb no modo `novidades` de `src/backend/services/hydration_orchestrator.py` (disparando auto-sync de `ratings`+`basics`+`akas` se revisão remota > 24h). | ✅ Concluído | Aprovado no Gate |
| `T04` | **T2.1** Implementar paginação por watermark (`max_pages=25`, parada após 2 págs consecutivas conhecidas, delay `0.35s` + backoff `429/5xx`) e dual-write atômico (`CatalogRelease`/`CatalogShow` + `ExternalRelease(source_key="eztv")` + criação de `EZTVShow` + propagação `has_eztv`) em `src/backend/services/catalog_indexer.py`. | ✅ Concluído | Aprovado no Gate |
| `T05` | **T2.2** Remover bypass `if rec.source_key == "eztv": continue` em `src/backend/services/sources_registry.py` (`_recompute_source_counters`) e atualizar `state.sources["eztv"]` (`titles_indexed`, `releases_indexed`, `last_run_at`) em `hydration_orchestrator.py`. | ✅ Concluído | Aprovado no Gate |
| `T06` | **T2.3** Habilitar `eztv` como alvo opcional no modo `varredura` de `hydration_orchestrator.py` para retro-preencher episódios das séries da Biblioteca (`showrecord`). | ✅ Concluído | Aprovado no Gate |
| `T07` | **T3.1** Evoluir `src/backend/repositories/preferences.py` para `schema_version: Literal[1, 2] = 2` (migração automática de v1) com `default_smart_lists_v2()`, `discovery_variance_pct`, `hero_auto_rotate`, `hero_interval_sec`, `impression_ttl_hours`, `hidden_builtin_shortcuts` e `custom_shortcuts`. | ✅ Concluído | Aprovado no Gate |
| `T08` | **T3.2** Criar `src/backend/services/discovery_feed.py` com normalização bilíngue de `showrecord`, fórmula de variância `0–100%` sobre pools pré-filtrados, alocação por escassez crescente garantindo 1.000 títulos 100% únicos nas 10 listas (7 Gerais + 3 Personalizadas), Hero pool (12–15), Roleta estratificada (3 contrastes por escopo) e ring-buffer `discovery_impressions_v1` (máx. 200, TTL 48h). | ✅ Concluído | Aprovado no Gate |
| `T09` | **T3.3** Expor `GET /api/explore/feed` (*read-only*) e `POST /api/explore/impressions` em `src/backend/api/explore.py`. | ✅ Concluído | Aprovado no Gate |
| `T10` | **T4.1** Atualizar `src/frontend/src/types/index.ts`, `src/frontend/src/services/api.ts` e `src/frontend/src/context/PreferencesContext.tsx` para contratos v2 e endpoints `/explore/feed` e `/explore/impressions`. | ✅ Concluído | Aprovado no Gate |
| `T11` | **T4.2** Atualizar `src/frontend/src/components/Navbar.tsx` (5 abas de 1 palavra: **Descobrir · Catálogo · Fontes · Biblioteca · Coleções**) e `src/frontend/src/App.tsx` (elevação de `catalogFilters: FilterSnapshot` e ponte `openCatalogWithFilters`). | ✅ Concluído | Aprovado no Gate |
| `T12` | **T4.3** Refatorar `HeroBanner.tsx` (auto-rotação 12s pausável no hover, setas, indicadores, motivo de destaque) e `ShowCarousel.tsx` (janela circular virtualizada ~24 cards, loop contínuo até 100, botão *"Abrir no Catálogo"*). | ✅ Concluído | Aprovado no Gate |
| `T13` | **T4.4** Extrair `DiscoverView.tsx` (Hero + Atalhos Mistos sem *Diretor* + Roleta Contextual com escopo + 10 Listas) e `CatalogView.tsx` (Filtros no topo + Busca FTS5 + Pessoas + Calendário + botão **"Fixar como Atalho"**) substituindo o monólito `ExplorerView.tsx`. | ✅ Concluído | Aprovado no Gate |
| `T14` | **T4.5** Atualizar `HydrationConsoleCard.tsx` para exibir delta/revisão remota do IMDb, contadores reais do EZTV e opção EZTV na Varredura. | ✅ Concluído | Aprovado no Gate |
| `T15` | **T5.1** Criar `src/frontend/src/components/settings/DiscoveryFeedPanel.tsx` e integrá-lo como 5ª categoria em `SettingsSidebar.tsx` e `StatusConfigView.tsx` (reordenação das 10+ listas, limite 20–100, ordenação, só com mídia, variância global e por lista, Hero, TTL e gestão de Atalhos). | ✅ Concluído | Aprovado no Gate |
| `T16` | **T5.2** Escrever suíte de testes unitários e de integração cobrindo IMDb 2-estágios/hermeticidade, EZTV watermark/contadores, `DiscoveryFeedService` (deduplicação 100%, variância, impressões, perfil bilíngue) e migração de preferências `v1 → v2`. | ✅ Concluído | Aprovado no Gate |
| `T17` | **T5.3** Validar `make lint && make test && make build-front`, reconciliar documentação canônica e emitir `ADR-021-ER.md`. | ✅ Concluído | Aprovado no Gate |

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

Com a geração deste Evidence Record, os artefatos de trabalho da `ADR-021` foram promovidos e arquivados:

* **ADR Primária:** [`docs/adr/archive/ADR-021.md`](./archive/ADR-021.md)
* **Blueprint:** [`docs/adr/archive/ADR-021-BP.md`](./archive/ADR-021-BP.md)
* **Checklist TODO:** [`docs/adr/archive/ADR-021-TODO.md`](./archive/ADR-021-TODO.md)
* **Implementation Plan:** [`docs/adr/archive/ADR-021-PI.md`](./archive/ADR-021-PI.md)

---

## 7. Certificado Algorítmico de Fechamento

```text
[CERTIFICADO DE IMPLEMENTAÇÃO E GOVERNANÇA]
ADR: ADR-021
DATA: 2026-11-28
HASH DE VALIDAÇÃO: 6C972794AFE385C1
GATEKEEPER: adr-archive / audit.py v2.1.0
VEREDITO: DECISION SET CONSOLIDADO COM SUCESSO
```
