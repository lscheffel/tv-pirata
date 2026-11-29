---
adr_ref: ADR-022
title: "Plano de Implementação (PI) — ADR-022 Hardened"
status: CERTIFIED (ELEVATED)
updated: "2026-11-28"
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007]
---

# ADR-022 Plano de Implementação (Fases e Gates)

## Bloco 1 — Persistência SQLite Safe-Rebuild, Scraper IMDb 3-Camadas & APIs Atômicas (`DEC-002`..`DEC-006`, `AMP-01`..`AMP-04`, `AMP-06`)
- **Escopo Backend:**
  1. `src/backend/models/db.py` + `catalog_domain.py` + `core/database.py`:
     - Atualizar `ShowRecord` (`tmdb_id` opcional, `imdb_id` `UNIQUE`, `is_favorite`, `in_library`) e `IMDbEpisodeCatalog` (`air_date`, `overview`).
     - Implementar reconstrução transacional *Create-Copy-Drop-Rename* (`AMP-01`) em `init_db()` com deduplicação defensiva de `imdb_id`, `in_library=1` nos migrados, normalização `dropped/on_hold`, `PRAGMA foreign_key_check` e criação de `uq_showrecord_imdb_id` + `idx_episodes_show_se` (`AMP-03`).
  2. `src/backend/repositories/library.py` + `discovery_engine.py` + `api/library.py` + `api/watches.py`:
     - Implementar batch upsert transacional de temporadas/episódios a partir de `episodes_catalog` (zero `flush()` em loop) e endpoints `POST /api/library/works/{imdb_id}/state`, `POST /api/watches/works/{imdb_id}/episodes/{s}/{e}/toggle` e `POST /api/watches/works/{imdb_id}/seasons/{s}/watch-all`.
     - Filtrar `saved_library_map` por `ShowRecord.in_library == True` e expandir `watched_imdbs` para `completed`, `watching` e `abandoned`.
  3. `src/backend/services/cascading_enricher.py` + `repositories/discovery_engine.py` + `api/explore.py`:
     - Implementar Scraper Direto do IMDb em 3 camadas (`__NEXT_DATA__` -> `ld+json` -> `/pt/` ∥ `v3.sg.media-imdb.com/suggestion` + Wikidata SPARQL sob `HTTP 202`, cap `2.5 MB`/`6s`, `^tt\d{7,10}$`).
     - Implementar `POST /api/explore/works/{id}/deep-refresh?force=false|true` trifásico (`AMP-02`, singleflight lock por `imdb_id`) com hidratação paralela de episódios (`TVMaze /episodes` 1-shot ou máx. 4 temporadas TMDB/IMDb + PK sintética `show_imdb_id:SxxExxx`), guarda taxonômica via `canonical_taxonomy.py` (`AMP-04`) e `RefreshDiffReport` (`AMP-06`).
     - Evoluir `GET /api/explore/works/{id}` (`<=300` eps inline / `>300` eps `Temporada 1` + `seasons_meta`), criar `GET /api/explore/works/{id}/seasons/{season_num}` e `POST /api/explore/works/{id}/fetch-ptbr`.
- **Gate de Verificação do Bloco 1:**
  - Suíte hermética `pytest` + `respx` validando: (a) migração *Create-Copy-Drop-Rename* preservando FKs de `seasonrecord`/`releasenotificationrecord` e `PRAGMA foreign_key_check` limpo; (b) `uq_showrecord_imdb_id` e semântica `in_library=1` (migrado) vs `in_library=0` (novo Favorito/Assistido); (c) Scraper IMDb extraindo `__NEXT_DATA__`/`ld+json` e degradando graciosamente sob `HTTP 202` WAF sem apagar dados existentes (`Replace-on-Success`); (d) hidratação de episódios com PK sintética e paginação `>300` episódios.

## Bloco 2 — Frontend: `TitlePatchContext`, `<TitleQuickActionsMenu />` & `ExtendedTitleModal` (`DEC-001`, `DEC-007`, `AMP-05`)
- **Escopo Frontend:**
  1. `src/frontend/src/types.ts` + `services/api.ts` + `context/TitlePatchContext.tsx`:
     - Contratos tipados completos, `TitlePatchContext` indexado por `imdb_id` (extinguindo `savedShowIds: Set<number>`), merge seletivo não-regressivo por campo não-nulo, trava in-flight compartilhada por `imdb_id` e memoização negativa de sessão para `fetch-ptbr`.
  2. `src/frontend/src/components/TitleQuickActionsMenu.tsx` + Superfícies:
     - Integrar menu `⋮` universal em `ShowCard.tsx`, `HeroBanner.tsx`, Roleta (`DiscoverView.tsx`), `LibraryView.tsx` (com filtros `Minha Lista`, `♥ Favoritos`, `Assistindo`, `Assistidos`, `Pausados/Abandonados`), `CollectionsView.tsx` e `ExtendedTitleModal.tsx`.
  3. `src/frontend/src/components/ExtendedTitleModal.tsx` + `TorrentModal.tsx` + `CatalogView.tsx` + `App.tsx`:
     - Construir `ExtendedTitleModal` (`10B-Adaptativo`: capa `2:3` + backdrop compacto, `Mês/Ano`, `★ Nota + Votos` clicável ao IMDb, controles pessoais independentes, toggle `PT-BR | EN-US` com JIT no clique `PT`, trailer condicional YouTube inline vs IMDb externo, faixas separadas *Streams Oficiais* vs *Fontes P2P/SMB*, créditos clicáveis com top 6 atores + expansão, abas `Episódios (N)` com paginação `>300` e filtro `>25`, e `Similares & Proveniência` com pilha `<= 5` e `AbortController`).
     - Empilhar `TorrentModal` (`z-[60]`, `initialSeason`) com captura isolada de `ESC` e scroll lock coordenado (`AMP-05`), removendo os modais duplicados de `CatalogView.tsx` e `ShowDetailModal.tsx`.
- **Gate Final de Fechamento:**
  - `make lint && make test && make build-front` 100% verdes (zero erros de `ruff`, `pytest`, `tsc` e `vite build`).
