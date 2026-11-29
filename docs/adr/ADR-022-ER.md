---
id: ADR-022-ER
type: er
title: "Evidence Record - ADR-022: Modal Estendido Soberano (10B-Adaptativo), Estado Pessoal Canônico por IMDb ID, Menu Rápido Universal com Reatividade In-Place e Deep Refresh Paralelo com Scraper Direto do IMDb"
created: 2026-11-28
updated: 2026-11-28
adr_ref: ADR-022
implementation_status: CONSOLIDADA
tasks_completed: 8/8
completion_rate: 100%
verification_gate: PASSED
---

# Evidence Record — ADR-022: Modal Estendido Soberano (10B-Adaptativo), Estado Pessoal Canônico por IMDb ID, Menu Rápido Universal com Reatividade In-Place e Deep Refresh Paralelo com Scraper Direto do IMDb

> **Documento de Evidência e Certificação Algorítmica de Conclusão**  
> Gerado automaticamente pelo Gatekeeper Janitor (`adr-archive / audit.py`).  
> Este artefato constitui a prova imutável e verificável de que o Decision Set da `ADR-022` foi 100% implementado e auditado.

---

## 1. Metadados de Execução e Certificação

| Campo | Valor |
|---|---|
| **ADR Referência** | [`ADR-022`](./ADR-022.md) |
| **Título da Decisão** | Modal Estendido Soberano (10B-Adaptativo), Estado Pessoal Canônico por IMDb ID, Menu Rápido Universal com Reatividade In-Place e Deep Refresh Paralelo com Scraper Direto do IMDb |
| **Data de Início (Planejamento)** | 2026-11-28 |
| **Data de Conclusão (Auditoria)** | 2026-11-28 |
| **Taxa de Conclusão de Tarefas** | **100%** (8/8 tarefas concluídas) |
| **Branch Git** | `UI-UX` |
| **Commit SHA de Validação** | `5b4e2db` |
| **Gatekeeper Algorítmico** | `audit.py` (Janitor SOTA Engine) |
| **Status Final de Governança** | `CONSOLIDADA` ✅ |

---

## 2. Contexto Arquitetural & Decisão Implementada

### Diagnóstico e Motivação
Implementação governada dos requisitos estabelecidos na decisão arquitetural ADR-022.

### Solução Arquitetural Efetivada
Arquitetura prescrita em ADR-022 aplicada em conformidade com o Blueprint e Implementation Plan associados.

---

## 3. Matriz Completa de Tarefas Concluídas

Abaixo estão listadas todas as tarefas verificadas e atestadas no checklist de execução:

| ID | Descrição da Tarefa | Status de Execução | Validação |
|---|---|:---:|:---:|
| `T01` | **T1.1** Atualizar `ShowRecord` (`db.py`) e `IMDbEpisodeCatalog` (`catalog_domain.py`) e implementar reconstrução *Create-Copy-Drop-Rename* (`AMP-01`) em `database.py` (`init_db()`): `tmdb_id NULL`, `uq_showrecord_imdb_id` (`UNIQUE`), `is_favorite`, `in_library` (`1` migrados vs `0` novos por Favorito/Assistido), normalização `dropped/on_hold`, `PRAGMA foreign_key_check`, além de `air_date`, `overview` e `idx_episodes_show_se` em `episodes_catalog` (`AMP-03`). | ✅ Concluído | Aprovado no Gate |
| `T02` | **T1.2** Refatorar `library.py` para batch upsert transacional sem `flush()` em loop, expor `POST /api/library/works/{imdb_id}/state`, `POST /api/watches/works/{imdb_id}/episodes/{s}/{e}/toggle` e `POST /api/watches/works/{imdb_id}/seasons/{s}/watch-all`, e ajustar `saved_library_map` (`in_library == True`) + `watched_imdbs` (`abandoned` incluso) em `discovery_engine.py`. | ✅ Concluído | Aprovado no Gate |
| `T03` | **T1.3** Implementar Scraper Direto do IMDb em 3 camadas (`__NEXT_DATA__` -> `ld+json` -> `/pt/` ∥ `v3.sg.media-imdb.com/suggestion` + Wikidata SPARQL sob `HTTP 202`, cap `2.5 MB`/`6s`, regex `^tt\d{7,10}$`) e pipeline trifásico `POST /api/explore/works/{id}/deep-refresh?force=false|true` (`AMP-02`, singleflight lock, hidratação paralela de episódios TVMaze 1-shot / máx. 4 temporadas com PK sintética `show_imdb_id:SxxExxx`, guarda `canonical_taxonomy.py` `AMP-04` e `RefreshDiffReport` `AMP-06`) + `POST /api/explore/works/{id}/fetch-ptbr`. | ✅ Concluído | Aprovado no Gate |
| `T04` | **T1.4** Evoluir `GET /api/explore/works/{id}` (dossiê unificado bilíngue, `user_state`, `seasons` inline `<=300` eps / `Temporada 1` + `seasons_meta` `>300` eps) e expor `GET /api/explore/works/{id}/seasons/{season_num}`. | ✅ Concluído | Aprovado no Gate |
| `T05` | **T2.1** Atualizar `types.ts` e `api.ts` e criar `TitlePatchContext.tsx` indexado por `imdb_id` (substituindo `savedShowIds: Set<number>`), com merge seletivo não-regressivo por campo não-nulo (`Replace-on-Success` no cliente), trava in-flight compartilhada entre card e modal e Toast Diff objetivo. | ✅ Concluído | Aprovado no Gate |
| `T06` | **T2.2** Criar `<TitleQuickActionsMenu />` reutilizável e integrá-lo em `ShowCard.tsx`, `HeroBanner.tsx`, Roleta (`DiscoverView.tsx`), `LibraryView.tsx` (adicionando filtros `Minha Lista`, `♥ Favoritos`, `Assistindo`, `Assistidos`, `Pausados/Abandonados`), `CollectionsView.tsx` e `ExtendedTitleModal.tsx`. | ✅ Concluído | Aprovado no Gate |
| `T07` | **T2.3** Construir `ExtendedTitleModal.tsx` (`10B-Adaptativo`: capa `2:3` + backdrop, `Mês/Ano`, `★ Nota + Votos` clicável ao IMDb, controles pessoais, sinopse `PT | EN` com JIT no clique `PT`, trailer condicional YouTube inline vs IMDb externo, faixas separadas *Streams Oficiais* vs *Fontes P2P/SMB*, créditos clicáveis com top 6 atores + expansão, abas `Episódios (N)` com paginação `>300` + filtro `>25` e `Similares & Proveniência` com pilha `<= 5` + `AbortController`) e coordenar empilhamento do `TorrentModal.tsx` (`initialSeason`, `ESC` isolado e scroll lock compartilhado `AMP-05`), extinguindo modais duplicados em `CatalogView.tsx` e `App.tsx`. | ✅ Concluído | Aprovado no Gate |
| `T08` | **T2.4** Criar suíte de testes herméticos (`tests/integration/test_adr022_modal_and_deep_refresh.py`) cobrindo migração SQLite, unicidade `imdb_id`, `in_library`, Scraper IMDb (`200` e WAF `202`), paginação `>300` eps e validar `make lint && make test && make build-front`. | ✅ Concluído | Aprovado no Gate |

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

Com a geração deste Evidence Record, os artefatos de trabalho da `ADR-022` foram promovidos e arquivados:

* **ADR Primária:** [`docs/adr/archive/ADR-022.md`](./archive/ADR-022.md)
* **Blueprint:** [`docs/adr/archive/ADR-022-BP.md`](./archive/ADR-022-BP.md)
* **Checklist TODO:** [`docs/adr/archive/ADR-022-TODO.md`](./archive/ADR-022-TODO.md)
* **Implementation Plan:** [`docs/adr/archive/ADR-022-PI.md`](./archive/ADR-022-PI.md)

---

## 7. Certificado Algorítmico de Fechamento

```text
[CERTIFICADO DE IMPLEMENTAÇÃO E GOVERNANÇA]
ADR: ADR-022
DATA: 2026-11-28
HASH DE VALIDAÇÃO: 779B941140D66E80
GATEKEEPER: adr-archive / audit.py v2.1.0
VEREDITO: DECISION SET CONSOLIDADO COM SUCESSO
```
