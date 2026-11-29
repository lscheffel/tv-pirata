---
adr_ref: ADR-022
title: "Checklist Executável (TODO) — ADR-022 Hardened"
status: CONCLUIDA
updated: "2026-11-28"
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007]
---

# ADR-022 TODO List (1:1 com Blueprint & PI)

## Bloco 1 — Persistência Safe-Rebuild, APIs Atômicas & Deep Refresh com Scraper IMDb (`DEC-002`..`DEC-006`, `AMP-01`..`AMP-04`, `AMP-06`)
- [x] **T1.1** Atualizar `ShowRecord` (`db.py`) e `IMDbEpisodeCatalog` (`catalog_domain.py`) e implementar reconstrução *Create-Copy-Drop-Rename* (`AMP-01`) em `database.py` (`init_db()`): `tmdb_id NULL`, `uq_showrecord_imdb_id` (`UNIQUE`), `is_favorite`, `in_library` (`1` migrados vs `0` novos por Favorito/Assistido), normalização `dropped/on_hold`, `PRAGMA foreign_key_check`, além de `air_date`, `overview` e `idx_episodes_show_se` em `episodes_catalog` (`AMP-03`).
- [x] **T1.2** Refatorar `library.py` para batch upsert transacional sem `flush()` em loop, expor `POST /api/library/works/{imdb_id}/state`, `POST /api/watches/works/{imdb_id}/episodes/{s}/{e}/toggle` e `POST /api/watches/works/{imdb_id}/seasons/{s}/watch-all`, e ajustar `saved_library_map` (`in_library == True`) + `watched_imdbs` (`abandoned` incluso) em `discovery_engine.py`.
- [x] **T1.3** Implementar Scraper Direto do IMDb em 3 camadas (`__NEXT_DATA__` -> `ld+json` -> `/pt/` ∥ `v3.sg.media-imdb.com/suggestion` + Wikidata SPARQL sob `HTTP 202`, cap `2.5 MB`/`6s`, regex `^tt\d{7,10}$`) e pipeline trifásico `POST /api/explore/works/{id}/deep-refresh?force=false|true` (`AMP-02`, singleflight lock, hidratação paralela de episódios TVMaze 1-shot / máx. 4 temporadas com PK sintética `show_imdb_id:SxxExxx`, guarda `canonical_taxonomy.py` `AMP-04` e `RefreshDiffReport` `AMP-06`) + `POST /api/explore/works/{id}/fetch-ptbr`.
- [x] **T1.4** Evoluir `GET /api/explore/works/{id}` (dossiê unificado bilíngue, `user_state`, `seasons` inline `<=300` eps / `Temporada 1` + `seasons_meta` `>300` eps) e expor `GET /api/explore/works/{id}/seasons/{season_num}`.

## Bloco 2 — Reatividade `TitlePatchContext`, Menu `⋮` Universal & `ExtendedTitleModal` (`DEC-001`, `DEC-007`, `AMP-05`)
- [x] **T2.1** Atualizar `types.ts` e `api.ts` e criar `TitlePatchContext.tsx` indexado por `imdb_id` (substituindo `savedShowIds: Set<number>`), com merge seletivo não-regressivo por campo não-nulo (`Replace-on-Success` no cliente), trava in-flight compartilhada entre card e modal e Toast Diff objetivo.
- [x] **T2.2** Criar `<TitleQuickActionsMenu />` reutilizável e integrá-lo em `ShowCard.tsx`, `HeroBanner.tsx`, Roleta (`DiscoverView.tsx`), `LibraryView.tsx` (adicionando filtros `Minha Lista`, `♥ Favoritos`, `Assistindo`, `Assistidos`, `Pausados/Abandonados`), `CollectionsView.tsx` e `ExtendedTitleModal.tsx`.
- [x] **T2.3** Construir `ExtendedTitleModal.tsx` (`10B-Adaptativo`: capa `2:3` + backdrop, `Mês/Ano`, `★ Nota + Votos` clicável ao IMDb, controles pessoais, sinopse `PT | EN` com JIT no clique `PT`, trailer condicional YouTube inline vs IMDb externo, faixas separadas *Streams Oficiais* vs *Fontes P2P/SMB*, créditos clicáveis com top 6 atores + expansão, abas `Episódios (N)` com paginação `>300` + filtro `>25` e `Similares & Proveniência` com pilha `<= 5` + `AbortController`) e coordenar empilhamento do `TorrentModal.tsx` (`initialSeason`, `ESC` isolado e scroll lock compartilhado `AMP-05`), extinguindo modais duplicados em `CatalogView.tsx` e `App.tsx`.
- [x] **T2.4** Criar suíte de testes herméticos (`tests/integration/test_adr022_modal_and_deep_refresh.py`) cobrindo migração SQLite, unicidade `imdb_id`, `in_library`, Scraper IMDb (`200` e WAF `202`), paginação `>300` eps e validar `make lint && make test && make build-front`.
