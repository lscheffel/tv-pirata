# Fase 6 — Gate de Decisão Arquitetural · ADR-022

## Veredicto Oficial: **`KEEP + AMPLIFY`**

Com base na reconstrução independente de primeiros princípios (Fase 1), auditoria forense (Fase 2), desafio Red Team / Blue Team sob $BR = 13.75$ (Fase 3) e avaliação algorítmica em 11 dimensões via `matrix_scorer.py` (Fase 4), a arquitetura da **`ADR-022`** é certificada sob o veredicto **`KEEP + AMPLIFY`** (`9.05 / 10.00`, superando o draft inicial em `+1.52` pontos).

### Condições Obrigatórias Incorporadas na Promoção (Fase 7)
1. **Unicidade e Migração Segura (`DEC-003` + `AMP-01`):** Índice `UNIQUE` em `showrecord.imdb_id`, reconstrução *Create-Copy-Drop-Rename* sem corromper FKs filhas, `in_library = 1` para migrados vs `in_library = 0` para criados exclusivamente por Favorito/Assistido, e normalização de `dropped/on_hold`.
2. **Simetria de Temporadas & Episódios (`DEC-002` + `AMP-03`):** `GET /api/explore/works/{work_id}/seasons/{season_num}`, índice composto `idx_episodes_show_se` e PK sintética determinística `show_imdb_id:SxxExxx` quando ausente.
3. **Isolamento Concorrente e Taxonômico no Deep Refresh (`DEC-005` + `AMP-02` + `AMP-04` + `AMP-06`):** Execução trifásica sem transação SQLite aberta durante rede, singleflight lock por `imdb_id`, normalização via `canonical_taxonomy.py` e telemetria detalhada no `RefreshDiffReport`.
4. **Não-Regressão e Pilha Determinística no Cliente (`DEC-001` + `DEC-007` + `AMP-05`):** Merge seletivo por campo não-nulo no `TitlePatchContext`, trava in-flight compartilhada entre card e modal, isolamento de `ESC`/scroll lock entre `TorrentModal` e `ExtendedTitleModal` e preservação/limpeza exata da pilha de similares (`<= 5`).
