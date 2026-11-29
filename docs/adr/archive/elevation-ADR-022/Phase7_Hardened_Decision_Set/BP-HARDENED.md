---
adr_ref: ADR-022
title: "Blueprint Técnico — ExtendedTitleModal (10B-Adaptativo), Migração Safe-Rebuild ShowRecord, Deep Refresh Trifásico e TitlePatchContext"
status: CERTIFIED (ELEVATED)
updated: "2026-11-28"
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007, DEC-009]
---

# ADR-022 Blueprint Técnico (Hardened)

## 1. Arquitetura Global e Fronteiras de Concorrência (C4 — Containers)

```mermaid
flowchart LR
    subgraph UI["Frontend SPA (React 19 + Tailwind)"]
        CTX["TitlePatchContext\npatchesByImdb + userStateByImdb\n+ Shared In-Flight Lock + Selective Merge"]
        MENU["TitleQuickActionsMenu (⋮)\nShowCard | Hero | Roleta | Biblio | Coleções | Modal"]
        MOD["ExtendedTitleModal (z-50)\nLayout 10B-Adaptativo + Similares Stack (<=5)"]
        TMOD["TorrentModal Empilhado (z-60)\ninitialSeason + Top-Layer ESC & Coord ScrollLock"]
    end

    subgraph API["FastAPI Backend (Stateless HTTP Boundary)"]
        DOS["GET /api/explore/works/{id}\nGET /api/explore/works/{id}/seasons/{s}"]
        REF["POST /api/explore/works/{id}/deep-refresh\nPOST /api/explore/works/{id}/fetch-ptbr\n(Singleflight asyncio.Lock per imdb_id)"]
        LIB["POST /api/library/works/{imdb_id}/state\nPOST /api/watches/works/{imdb_id}/..."]
    end

    subgraph FANOUT["Phase 2: Pure Async HTTP Fan-Out (Zero SQLite Lock)"]
        TIER["TMDB (pt-BR/en-US + credits/videos/providers)\n+ TVMaze (/episodes 1-shot) + YIFY"]
        IMDB["IMDb 3-Layer Direct Scraper\n__NEXT_DATA__ -> ld+json -> /pt/\n|| v3.sg.media-imdb.com + Wikidata SPARQL"]
        P2P["SourcesRegistryService\nJIT P2P Sources Refresh"]
    end

    subgraph DB["SQLite Dual-SSOT"]
        MS[("data/mainstream.db\nshows | episodes_catalog (+air_date, overview, idx_episodes_show_se)\nshowrecord (imdb_id UNIQUE, in_library, is_favorite)")]
        SRC[("data/sources.db\nexternal_releases | catalogrelease | shows")]
    end

    MENU --> CTX
    MOD --> CTX
    MOD -- "Empilha z-60 sem desmontar" --> TMOD
    CTX --> DOS
    CTX --> REF
    CTX --> LIB
    REF --> TIER
    REF --> IMDB
    REF --> P2P
    DOS --> MS
    DOS --> SRC
    LIB --> MS
    REF -- "Phase 1 Read / Phase 3 Short Commit\n+ canonical_taxonomy.py" --> MS
    P2P --> SRC
```

---

## 2. Protocolo de Migração SQLite & Esquema Relacional (`DEC-003`, `AMP-01`, `AMP-03`)

### 2.1 Reconstrução *Create-Copy-Drop-Rename* de `showrecord` (`src/backend/core/database.py`)
Para evitar que o SQLite `>= 3.26` reescreva as FKs de `seasonrecord`, `showtaglink` e `releasenotificationrecord` para uma tabela temporária renomeada:

1. Detectar necessidade de migração via `inspect(active_engine)` (se `tmdb_id` for `NOT NULL` ou `in_library`/`is_favorite` ausentes ou `uq_showrecord_imdb_id` ausente).
2. Abrir conexão dedicada com `PRAGMA foreign_keys=OFF` e `PRAGMA legacy_alter_table=ON` dentro de `BEGIN IMMEDIATE`:
   - Criar `showrecord_new` com `id INTEGER NOT NULL PRIMARY KEY`, `tmdb_id INTEGER NULL`, `tvmaze_id INTEGER NULL`, `imdb_id VARCHAR NULL`, `title VARCHAR NOT NULL`, `original_title VARCHAR NULL`, `overview VARCHAR NOT NULL`, `poster_url VARCHAR NULL`, `backdrop_url VARCHAR NULL`, `rating FLOAT NOT NULL`, `genres VARCHAR NOT NULL`, `first_air_date VARCHAR NULL`, `status VARCHAR NULL`, `user_status VARCHAR NOT NULL`, `is_favorite BOOLEAN NOT NULL DEFAULT 0`, `in_library BOOLEAN NOT NULL DEFAULT 1`, `created_at DATETIME NOT NULL`, `updated_at DATETIME NOT NULL`.
   - Normalizar `user_status` (`'dropped' -> 'abandoned'`, `'on_hold' -> 'paused'`), deduplicar eventuais linhas com mesmo `imdb_id` (mantendo o menor `id` referenciado por `seasonrecord` e redirecionando FKs órfãs se existirem), e copiar com `in_library = 1` para todos os registros legados.
   - `DROP TABLE showrecord` -> `ALTER TABLE showrecord_new RENAME TO showrecord`.
   - Criar `CREATE UNIQUE INDEX IF NOT EXISTS uq_showrecord_imdb_id ON showrecord(imdb_id) WHERE imdb_id IS NOT NULL`, `CREATE INDEX IF NOT EXISTS idx_showrecord_tmdb_id ON showrecord(tmdb_id)` e `CREATE INDEX IF NOT EXISTS idx_showrecord_library_status ON showrecord(in_library, is_favorite, user_status)`.
   - Executar `PRAGMA foreign_key_check` (abortando com rollback imediato se retornar qualquer violação).

### 2.2 Evolução de `episodes_catalog` (`AMP-03`)
- `ALTER TABLE episodes_catalog ADD COLUMN air_date TEXT` e `ADD COLUMN overview TEXT` (se ausentes).
- `CREATE INDEX IF NOT EXISTS idx_episodes_show_se ON episodes_catalog(show_imdb_id, season, episode)`.
- Regra de PK para novos episódios sem `tt...` individual: `episode_imdb_id = f"{show_imdb_id}:S{season:02d}E{episode:03d}"`.

---

## 3. Máquina de Estados Pessoal & Contratos Tipados (`DEC-002`, `DEC-004`, `DEC-005`, `DEC-006`)

### 3.1 Semântica Ortogonal (`in_library` × `is_favorite` × `user_status`)
- **Migração de registros legados:** `in_library = True`.
- **Novo registro via `+ Biblioteca`:** `in_library = True`, `user_status = payload.user_status or "plan_to_watch"`.
- **Novo registro exclusivo via `♥ Favoritar` ou `Status = Assistido / Abandonado`:** `in_library = False` (não polui a aba *Minha Lista*, mas alimenta afinidade, aba *♥ Favoritos*, aba *Assistidos* e filtro global `exclude_watched`).
- **`DiscoveryEngineRepository`:** `saved_library_map` e `data_sources=personal_library` filtram `ShowRecord.in_library == True`; `watched_imdbs` filtra `ShowRecord.user_status.in_(["completed", "watching", "abandoned"])`.

### 3.2 Esquemas Pydantic Principais
```python
class UserTitleStateDTO(BaseModel):
    imdb_id: str
    show_record_id: Optional[int] = None
    in_library: bool = False
    is_favorite: bool = False
    user_status: Literal[
        "unwatched", "plan_to_watch", "watching", "completed", "paused", "abandoned"
    ] = "unwatched"
    watched_episodes_count: int = 0
    total_episodes_count: int = 0

class UpdateWorkStatePayload(BaseModel):
    in_library: Optional[bool] = None
    is_favorite: Optional[bool] = None
    user_status: Optional[
        Literal["unwatched", "plan_to_watch", "watching", "completed", "paused", "abandoned"]
    ] = None
    mark_all_episodes: Optional[bool] = None

class RefreshDiffReport(BaseModel):
    imdb_id: str
    force: bool = False
    fields_updated: list[str] = []
    episodes_updated: int = 0
    sources_count: int = 0
    releases_found: int = 0
    imdb_scrape_status: Literal[
        "ok_next_data", "ok_ld_json", "waf_202_fallback", "skipped", "error"
    ] = "skipped"
    warnings: list[str] = []
```

### 3.3 Pipeline Trifásico do Deep Refresh & Scraper IMDb (`AMP-02`, `AMP-04`, `AMP-06`)
1. **Fase 1 (Snapshot Read):** Valida/resolve `imdb_id` (`^tt\d{7,10}$`, ou cross-ref determinístico `TMDB /external_ids` / `TVMaze externals.imdb` para itens live) e lê snapshot de `IMDbCatalogShow` + `EZTVShow` encerrando a leitura sem transação aberta.
2. **Fase 2 (Pure Async HTTP Fan-Out sob Singleflight Lock por `imdb_id`):**
   - **Ramo A (Metadados Obra):** `TMDB` (`pt-BR` + `en-US` com `credits,videos,watch/providers,release_dates`) + `TVMaze` + `YIFY` + **IMDb Direct Scraper** (disparado se faltar qualquer campo do dossiê estendido ou `force=true`):
     - Em paralelo: `GET https://v3.sg.media-imdb.com/suggestion/{first}/{imdb_id}.json` (`<120ms`, poster HD `i.imageUrl`, estrelas `s`, ano `y`) ∥ `GET https://www.imdb.com/title/{imdb_id}/` ∥ `GET https://www.imdb.com/pt/title/{imdb_id}/` (streaming cap `2.5 MB`, timeout `6.0s`).
     - Parser estruturado: `__NEXT_DATA__` (`aboveTheFoldData`: `plot`, `releaseDate`, `principalCredits`, `ratingsSummary`, `primaryVideos`, `genres`, `certificate`) -> fallback `application/ld+json` -> fallback Wikidata SPARQL (`P57` diretor, `P161` elenco, `P577` data, `P18` imagem) se `HTTP 202` WAF.
   - **Ramo B (Episódios para Séries):** `TVMaze /shows/{id}/episodes` (1-shot completo) como primário; fallback TMDB/IMDb limitado a máx. `4` temporadas por clique (`active_season`, `S01`, última temporada).
   - **Ramo C (Fontes P2P):** `SourcesRegistryService` refresh JIT (`Replace-on-Success`).
3. **Fase 3 (Short Atomic Commit + Guarda Taxonômica):**
   - Normaliza gêneros e provedores via `canonical_taxonomy.py` (`AMP-04`), aplica *Smart Upgrade* (`Replace-on-Better`) ou `force=true` estritamente para chaves retornadas não-vazias (`Replace-on-Success`), faz batch upsert de `episodes_catalog`, invalida `discovery_cache`/`catalog_cache` e retorna `{dossier, diff}`.

---

## 4. Arquitetura Frontend: Pilha de Modais, `TitlePatchContext` e `<TitleQuickActionsMenu />` (`DEC-001`, `DEC-007`, `AMP-05`)

1. **`TitlePatchContext.tsx`:**
   - Indexa `patchesByImdb: Record<string, Partial<TitleSummaryPatch>>` e `userStateByImdb: Record<string, UserTitleStateDTO>`.
   - **Invariante de Não-Regressão no Cliente:** `applyPatch(imdbId, incoming)` ignora propriedades `null`, `undefined`, strings vazias `""` ou arrays vazios quando o estado anterior já possui valor válido.
   - **Trava In-Flight Compartilhada:** `refreshingByImdb: Set<string>` impede disparos duplicados simultâneos entre o botão `↻` do header do `ExtendedTitleModal` e o item correspondente em `<TitleQuickActionsMenu />`.
2. **Coordenação de Pilha (`ExtendedTitleModal` `z-50` + `TorrentModal` `z-60`):**
   - Scroll lock único em `App.tsx`: `document.body.style.overflow = (selectedDetailShow || selectedTorrentShow) ? "hidden" : ""`.
   - Tecla `Escape`: se `selectedTorrentShow` estiver ativo, fecha apenas `selectedTorrentShow` mantendo `selectedDetailShow` e `similarHistoryStack` (`<= 5`) intactos; se apenas `selectedDetailShow` estiver ativo, fecha o dossiê e limpa `similarHistoryStack`.
   - Trailer condicional: URLs `youtube.com`/`youtu.be` abrem `<iframe>` `youtube-nocookie.com/embed/{id}` sob clique; URLs `imdb.com/video/...` ou externas abrem em nova aba segura (`rel="noopener noreferrer"`).
