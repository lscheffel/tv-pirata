---
id: ADR-022
title: "Modal Estendido Soberano (10B-Adaptativo), Estado Pessoal Canônico por IMDb ID, Menu Rápido Universal com Reatividade In-Place e Deep Refresh Paralelo com Scraper Direto do IMDb"
status: ACCEPTED (ELEVATED)
tier: "Tier 2 — Quadra SOTA (DCI 7 | BR 13.75 — CRITICAL / Red-Blue Certified)"
created: "2026-11-28"
updated: "2026-11-28"
depends_on:
  - ADR-008
  - ADR-011
  - ADR-012
  - ADR-015
  - ADR-017
  - ADR-021
implementation_status: PENDENTE
decisions:
  - DEC-001
  - DEC-002
  - DEC-003
  - DEC-004
  - DEC-005
  - DEC-006
  - DEC-007
  - DEC-008
  - DEC-009
decision_set:
  adr: docs/adr/ADR-022.md
  blueprint: docs/adr/ADR-022-BP.md
  todo: docs/adr/ADR-022-TODO.md
  plan: docs/adr/ADR-022-PI.md
elevation_dossier: docs/adr/elevation-ADR-022/
---

# ADR-022: Modal Estendido Soberano (10B-Adaptativo), Estado Pessoal Canônico por IMDb ID, Menu Rápido Universal com Reatividade In-Place e Deep Refresh Paralelo com Scraper Direto do IMDb

## 1. Contexto e Diagnóstico Forense

A auditoria forense sobre o frontend React, os repositórios FastAPI e o banco `data/mainstream.db` (`279.362` obras e `4.529.748` episódios) evidenciou cinco falhas estruturais interdependentes:

1. **Fragmentação em 3 Modais Concorrentes e Descarte de Dados Persistidos:**
   - `ShowDetailModal.tsx` (usado em `DiscoverView`, `SourcesView`, `LibraryView`, `CollectionsView`), o dossiê inline de `CatalogView.tsx` e o legado de `ExplorerView.tsx` exibem subconjuntos incompatíveis de metadados, enquanto clicar em torrents destrói o modal do título (`setSelectedDetailShow(null)`).
   - Embora `data/mainstream.db` já possua `258.051` capas (`92,4%`), `240.193` diretores (`86,0%`), `251.035` elencos (`89,9%`), `256.974` datas completas com mês/ano (`release_date`, `92,0%`), `110.828` trailers (`39,7%`), `75.179` sinopses EN e `68.959` sinopses PT-BR, a UI trunca datas para ano (`.getFullYear()`), achata sinopses num único idioma e oculta elenco, diretor, votos e trailers.
2. **Colisão Cross-Namespace de Identidade e Rigidez de `ShowRecord`:**
   - `ShowRecord.tmdb_id` (`INTEGER NOT NULL`, sem índice físico em `showrecord`) colide com `imdb_num` quando `tmdb_id` é ausente (`library.py:50-53`), `savedShowIds: Set<number>` (`App.tsx:84-88`) mistura chaves primárias locais com `tmdb_id`, não existe `is_favorite` nem flag `in_library`, e `ensureRelationalSynced()` exige upload completo de `UnifiedShow` pelo cliente.
3. **Episódios Ocos em Séries (`#01 Episódio 1`) e Ausência de Índice Composto:**
   - `episodes_catalog` não possui colunas `air_date` e `overview` nem índice composto `(show_imdb_id, season, episode)` sobre suas `4.529.748` linhas, e `CascadingMetadataEnricher` atualiza apenas a tabela `shows`.
4. **Limitação do Extrator de Metadados Sob Demanda:**
   - `_fetch_tier1_imdb` extrai apenas 4 chaves em inglês do `ld+json`, ignorando `__NEXT_DATA__`, `/pt/title/{id}/`, `v3.sg.media-imdb.com/suggestion` e sem ação manual unificada para atualizar capa, sinopse, ficha, episódios e fontes em 1 clique.
5. **Silos de Estado no Frontend:**
   - `HeroBanner`, `Roleta`, `LibraryView` e `CollectionsView` não compartilham menu `⋮` unificado, e atualizações pontuais forçavam reload completo perdendo posição de scroll.

---

## 2. Decision Ledger (`DEC-XXX`)

| DEC-ID | Decisão Técnica / Requisito | Origem | Classificação | Status | Alvo |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `DEC-001` | **Modal Estendido Soberano (`ExtendedTitleModal`, Layout `10B-Adaptativo`) & Pilha Determinística (`C1` / `AMP-05`):** Unificar 100% das inspeções de filmes e séries num único modal global com Visão Geral imediata (backdrop compacto + capa `2:3`, título + original, `Mês/Ano` de `release_date`, duração, classificação, país/idioma, status, `★ Nota + Votos` clicável ao IMDb + chips secundários TMDB/TVMaze, controles pessoais, sinopse `PT | EN`, trailer condicional YouTube `<iframe>` inline vs IMDb/externo em nova aba, faixas separadas *Onde Assistir (Streams Oficiais)* vs *Fontes de Mídia Indexadas (P2P/SMB)*, categorias, diretor/criadores e top 6 atores clicáveis via `openCatalogWithFilters` com `+N ver todos` e personagem em tooltip/expansão) + abas inferiores `Episódios (N)` (somente séries) e `Similares & Proveniência`. `TorrentModal` empilha-se em `z-[60]` acima do dossiê (`z-50`) com `initialSeason`: `ESC`/backdrop fecha apenas o `TorrentModal` preservando a pilha interna de similares (`<= 5` referências leves + `AbortController`); fechar o `ExtendedTitleModal` limpa a pilha e libera o scroll lock coordenado. | Garimpo `C1`, Reevaluator §2.4, Elevação `F-05` | `ARCHITECTURAL_DECISION` | `CONFIRMED` | ADR-022, BP, PI, TODO |
| `DEC-002` | **Contrato Simétrico de Dossiê & Paginação Sob Demanda de Temporadas (`C1/C3` / `AMP-03`):** Evoluir `GET /api/explore/works/{work_id}` entregando `seasons` inline até `300` episódios e apenas `Temporada 1` + `seasons_meta` acima de `300` episódios (`2.377` séries longas). Expor `GET /api/explore/works/{work_id}/seasons/{season_num}?hydrate=false|true` para carga por temporada e hidratação além do teto de 4 do Deep Refresh, criar índice composto `idx_episodes_show_se(show_imdb_id, season, episode)` e filtro local acima de 25 episódios/temporada. | Garimpo `8C/8D`, Reevaluator §2.2, Elevação `F-03` | `ARCHITECTURAL_DECISION` | `CONFIRMED` | ADR-022, BP, PI, TODO |
| `DEC-003` | **Migração *Create-Copy-Drop-Rename* de `showrecord` (`imdb_id UNIQUE`, `in_library`, `is_favorite`) & `episodes_catalog` (`C2` / `AMP-01`):** Reconstruir `showrecord` em `init_db()` sem usar `RENAME TO old` (evitando reescrita corrompida de FKs filhas no SQLite `>= 3.26`): deduplicar eventuais `imdb_id` repetidos, tornar `tmdb_id` `NULL`able, criar índice `UNIQUE` `uq_showrecord_imdb_id`, adicionar `is_favorite` (`0`) e `in_library` (`1` para migrados; `0` para novos registros criados apenas por Favorito/Assistido), normalizar `dropped -> abandoned` e `on_hold -> paused`, preservar 100% dos `id`s primários e validar `PRAGMA foreign_key_check`. Adicionar `air_date` e `overview` em `episodes_catalog`. Filtrar `saved_library_map` por `in_library == True` e incluir `abandoned` em `watched_imdbs`. | Garimpo `C2`, Reevaluator §2.1, Elevação `F-01` | `ARCHITECTURAL_DECISION` | `CONFIRMED` | ADR-022, BP, PI, TODO |
| `DEC-004` | **Persistência Atômica em Batch sob Fonte Única `EpisodeWatchRecord` (`C2 / 3A-Otimizado`):** Manter `ShowRecord -> SeasonRecord -> EpisodeRecord -> EpisodeWatchRecord` como única fonte de verdade (compatível com `LocalMediaRecord` SMB e `ReleaseNotificationRecord`), extinguindo `ensureRelationalSynced()` e expondo `POST /api/library/works/{imdb_id}/state`, `POST /api/watches/works/{imdb_id}/episodes/{s}/{e}/toggle` e `POST /api/watches/works/{imdb_id}/seasons/{s}/watch-all` com batch upsert transacional sem `flush()` em loop. | Garimpo `C2` | `ARCHITECTURAL_DECISION` | `CONFIRMED` | ADR-022, BP, PI, TODO |
| `DEC-005` | **Deep Refresh Trifásico Livre de Lock SQLite + Scraper IMDb em 3 Camadas Anti-WAF (`C3` / `AMP-02`, `AMP-03`, `AMP-04`, `AMP-06`):** Expor `POST /api/explore/works/{work_id}/deep-refresh?force=false|true` em 3 fases (Read Snapshot -> Async HTTP Fan-Out sob Singleflight `asyncio.Lock` por `imdb_id` -> Short Atomic Commit) executando `Metadados ∥ Episódios (TVMaze 1-shot ou máx. 4 temporadas TMDB/IMDb com PK sintética show_imdb_id:SxxExxx quando sem tt...) ∥ Fontes P2P`. O Scraper IMDb valida `^tt\d{7,10}$`, limita `2.5 MB` / `6s`, dispara `v3.sg.media-imdb.com/suggestion` em paralelo a `/title/{id}/` e `/pt/title/{id}/` (`__NEXT_DATA__` -> `ld+json` -> Wikidata SPARQL sob `HTTP 202`), auto-resolve `imdb_id` ausente via `TMDB/TVMaze`, normaliza gêneros/provedores via `canonical_taxonomy.py`, aplica `Replace-on-Success` por campo mesmo com `force=true` e retorna `RefreshDiffReport` auditável. | Garimpo `C3`, Elevação `F-02`/`F-03`/`F-04` | `ARCHITECTURAL_DECISION` | `CONFIRMED` | ADR-022, BP, PI, TODO |
| `DEC-006` | **Sinopse Bilíngue Explícita & Busca JIT Sob Intenção (`C4`):** Trafegar `synopsis_ptbr` e `synopsis_en` separadamente no dossiê (`PT-BR` padrão; fallback `EN-US` com selo *"Disponível apenas em EN"* e zero auto-fetch na abertura). Expor `POST /api/explore/works/{work_id}/fetch-ptbr` acionado apenas sob clique explícito em `PT` quando vazio, com trava in-flight e memoização negativa de sessão. | Garimpo `C4` | `TECHNICAL_REQUIREMENT` | `CONFIRMED` | ADR-022, BP, PI, TODO |
| `DEC-007` | **`<TitleQuickActionsMenu />` Universal & `TitlePatchContext` Não-Regressivo (`C5`):** Integrar menu `⋮` desacoplado em `ShowCard`, `HeroBanner`, `Roleta`, `LibraryView`, `CollectionsView` e Modal (com botão `↻` de 1 clique no header do Modal e *"Forçar re-busca limpa (`force=true`)"* dentro do `⋮`, compartilhando a mesma trava in-flight por `imdb_id`). `TitlePatchContext` substitui `savedShowIds: Set<number>`, aplica merge seletivo estrito por campo não-nulo (`Replace-on-Success` no cliente), exibe Toast Diff estruturado e invalida caches silenciosamente. | Garimpo `C5`, Reevaluator §2.3 | `ARCHITECTURAL_DECISION` | `CONFIRMED` | ADR-022, BP, PI, TODO |
| `DEC-008` | **Alternativas Rejeitadas:** Proibido (a) absorver `TorrentModal` num Super-Modal monolítico; (b) criar tabela paralela `WorkWatchLedger`; (c) construir UI manual Top-3 para vínculo de `imdb_id`; (d) usar `ALTER TABLE showrecord RENAME TO old` corrompendo FKs; (e) manter transação SQLite aberta durante scraping HTTP; (f) usar browser headless, bypass de CAPTCHA/WAF ou seletores CSS voláteis no IMDb. | Garimpo Derrubadas, Elevação Fase 3 | `REJECTED_ALTERNATIVE` | `REJECTED` | ADR-022 |
| `DEC-009` | **Restrição Zero-Dependência Extra & Governança Anti-Bot:** Implementar 100% com a stack nativa existente (FastAPI, SQLModel/SQLite, `httpx`, React 19, TypeScript, Tailwind) sem novos pacotes de runtime e com degradação graciosa imediata sob WAF `HTTP 202`. | Políticas Globais | `SYSTEM_CONSTRAINT` | `CONFIRMED` | ADR-022, BP |

---

## 3. Alternativas Consideradas e Trade-offs (Matriz 11 Dimensões · `matrix_scorer.py`)

| Alternativa | Score Ponderado | Veredicto | Motivo Principal |
| :--- | :---: | :---: | :--- |
| **Alt B — Arquitetura Amplificada & Blindada (`ADR-022` + `AMP-01`..`AMP-06`)** | **`9.05`** | **ACEITA (`KEEP + AMPLIFY`)** | Elimina corrupção de FKs SQLite, write-locks durante I/O HTTP, falha de PK em novos episódios e regressão taxonômica. |
| **Alt A — Proposta Inicial (`ADR-022` Draft)** | `7.53` | Superada (`-1.52`) | Vulnerável à reescrita de FKs no SQLite (`F-01`), write-lock no Deep Refresh (`F-02`) e PK nula em episódios novos (`F-03`). |
| **Alt D — Patch Incremental Dual-Modal sem Rebuild** | `6.79` | Rejeitada (`-2.26`) | Mantém modais duplicados e colisões numéricas de identidade na Biblioteca. |
| **Alt C — Super-Modal Monolítico + Dual Ledger** | `6.52` | Rejeitada (`-2.53`) | Cria drift entre duas tabelas de `is_watched` e monólito React de difícil manutenção. |

---

## 4. Consequências

- **Positivas:**
  - Modal estendido único, rico e consistente em todas as superfícies do aplicativo tanto para filmes quanto para séries.
  - Persistência pessoal 100% livre de colisões numéricas (`imdb_id` canônico `UNIQUE`), separando *Minha Lista* (`in_library`), *Favoritos* e *Assistidos/Abandonados*.
  - Hidratação sob demanda resiliente (capa, sinopse PT/EN, ficha, episódios e fontes P2P) com atualização instantânea na UI sem perder a posição de rolagem.
- **Negativas / Mitigações:**
  - *Reconstrução física de `showrecord` no startup:* Mitigada pelo protocolo *Create-Copy-Drop-Rename* idempotente validado por `PRAGMA foreign_key_check`.
  - *Bloqueios intermitentes AWS WAF (`HTTP 202`) em `www.imdb.com`:* Mitigados por consulta paralela à `suggestion CDN` (`<120ms`, sem WAF), fallback Wikidata SPARQL e invariante `Replace-on-Success` no servidor e no `TitlePatchContext`.

---

## 5. Referências

- Dossiê de Elevação Completo (8 Fases): [docs/adr/elevation-ADR-022/](file:///home/loupan/projetosVS/tv-pirata/docs/adr/elevation-ADR-022/EXECUTIVE_SUMMARY.md)
- Blueprint Técnico: [ADR-022-BP.md](file:///home/loupan/projetosVS/tv-pirata/docs/adr/ADR-022-BP.md)
- Plano de Implementação: [ADR-022-PI.md](file:///home/loupan/projetosVS/tv-pirata/docs/adr/ADR-022-PI.md)
- Checklist Executável: [ADR-022-TODO.md](file:///home/loupan/projetosVS/tv-pirata/docs/adr/ADR-022-TODO.md)
- Evidence Record: *(pendente de execução)*
