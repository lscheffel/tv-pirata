# Fase 8 — Relatório de Re-Auditoria & Certificação Final · ADR-022

## 1. Matriz de Fechamento dos Achados Adversariais (Fase 2 -> Fase 7)

| Achado | Severidade Original | Amplificação Aplicada | Status Pós-Elevação | Verificação no Decision Set Hardened |
| :--- | :---: | :---: | :---: | :--- |
| **`F-01`** | 🔴 CRITICAL | `AMP-01` (*Create-Copy-Drop-Rename* + `uq_showrecord_imdb_id` + `PRAGMA foreign_key_check`) | **RESOLVIDO** | Formalizado em `ADR-022.md` (`DEC-003`), `ADR-022-BP.md` (§2.1) e `T1.1`. |
| **`F-02`** | 🟠 MAJOR | `AMP-02` (Pipeline Trifásico sem lock SQLite + Singleflight `asyncio.Lock` por `imdb_id`) | **RESOLVIDO** | Formalizado em `ADR-022.md` (`DEC-005`), `ADR-022-BP.md` (§3.3) e `T1.3`. |
| **`F-03`** | 🟠 MAJOR | `AMP-03` (PK sintética `show_imdb_id:SxxExxx` + índice composto `idx_episodes_show_se`) | **RESOLVIDO** | Formalizado em `ADR-022.md` (`DEC-002`/`DEC-005`), `ADR-022-BP.md` (§2.2) e `T1.1`/`T1.3`. |
| **`F-04`** | 🟠 MAJOR | `AMP-04` (Guarda `canonical_taxonomy.py` + comparador de qualidade por idioma) | **RESOLVIDO** | Formalizado em `ADR-022.md` (`DEC-005`), `ADR-022-BP.md` (§3.3) e `T1.3`. |
| **`F-05`** | 🟡 MINOR | `AMP-05` (Scroll lock coordenado + `ESC` top-layer + `AbortController`) | **RESOLVIDO** | Formalizado em `ADR-022.md` (`DEC-001`), `ADR-022-BP.md` (§4) e `T2.3`. |

---

## 2. Auditoria de Cobertura do Portfólio (`adr-generator` Fase 4 + Ajustes REEVALUATOR)

- [x] **100% Ledger Coverage:** `DEC-001`..`DEC-009` integralmente rastreados entre `ADR-022.md`, `ADR-022-BP.md`, `ADR-022-PI.md` e `ADR-022-TODO.md` (`T1.1`..`T2.4`).
- [x] **Ajuste Obrigatório 1 (`C2` — Unicidade & `in_library`):** Índice `UNIQUE` `uq_showrecord_imdb_id`, `in_library=1` para migrados vs `in_library=0` para novos por Favorito/Assistido e normalização `dropped/on_hold` cravados em `DEC-003` e `BP §2.1 / §3.1`.
- [x] **Ajuste Obrigatório 2 (`C1/C3` — Paginação por Temporada):** Endpoint `GET /api/explore/works/{work_id}/seasons/{season_num}` documentado em `DEC-002`, `BP §3` e `T1.4`.
- [x] **Ajuste Obrigatório 3 (`C3/C5` — Não-Regressão & Lock Compartilhado):** Merge seletivo por campo não-nulo no `TitlePatchContext` e trava `refreshingByImdb` compartilhada entre botão `↻` do header do modal e `<TitleQuickActionsMenu />` cravados em `DEC-007` e `BP §4`.
- [x] **Ajuste Obrigatório 4 (`C1` — Fronteira da Pilha de Modais):** Fechamento isolado do `TorrentModal` preservando a pilha de similares (`<= 5`) e limpeza ao fechar `ExtendedTitleModal` cravados em `DEC-001` e `BP §4`.
- [x] **Zero Achados Pendentes:** `0 CRITICAL` · `0 MAJOR` · `0 MINOR` em aberto.

**Status Final do Gate:** **CERTIFIED SOTA+ (Pronto para Implementação — Bloco 1)**.
