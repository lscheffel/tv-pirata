# Fase 4 — Matriz Comparativa de Avaliação (11 Dimensões) & Blast Radius · ADR-022

## 1. Cálculo Oficial do Blast Radius Index ($BR$)

Calculado algoritmicamente via `matrix_scorer.py`:

$$BR = (N_{\text{dependents}} \times 1.5) + (R_{\text{data}} \times 2.0) + (H_{\text{rollback}} \times 0.5)$$

| Variável | Valor | Justificativa Empírica |
| :--- | :---: | :--- |
| $N_{\text{dependents}}$ | `6` | 6 subsistemas dependentes: (1) `db.py` + `database.py` + `library.py`, (2) `cascading_enricher.py` (Deep Refresh + Scraper IMDb), (3) `discovery_engine.py` + `explore.py` (Dossiê + Paginação Temporadas + Filtros `in_library`), (4) `TitlePatchContext` + `App.tsx`, (5) `ExtendedTitleModal` + `TorrentModal`, (6) `TitleQuickActionsMenu` em `ShowCard`/`HeroBanner`/`Roleta`/`LibraryView`/`CollectionsView`. |
| $R_{\text{data}}$ | `2` | Migração transacional de estado em `showrecord` (`tmdb_id NULL`, `imdb_id UNIQUE`, `in_library`, `is_favorite`) + evolução aditiva em `episodes_catalog` (`air_date`, `overview`, índice composto). |
| $H_{\text{rollback}}$ | `1.5` | ~1.5h para restaurar snapshot de `showrecord` e reverter rotas mantendo `shows` e `episodes_catalog` compatíveis. |
| **$BR$ Final** | **`13.75`** | **CRITICAL (One-Way Door)** -> Protocolo Adversarial Red Team / Blue Team executado integralmente na Fase 3. |

---

## 2. Matriz Comparativa Ponderada (11 Dimensões Canônicas)

Executado via `/home/loupan/.gemini/config/skills/adr-architecture-elevation/scripts/matrix_scorer.py` (`weight_sum = 1.00`):

| Critério | Peso | Alt A (Inicial) | Alt B (Amplificada & Blindada) | Alt C (Super-Modal + Dual Ledger) | Alt D (Patch Dual-Modal) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Correctness** | `0.15` | 7.6 | **9.5** | 7.2 | 6.0 |
| **Code/Ops Complexity** | `0.08` | 7.4 | 7.6 | 4.8 | **8.4** |
| **Robustness** | `0.14` | 7.0 | **9.4** | 6.4 | 6.2 |
| **Testability** | `0.08` | 7.8 | **9.2** | 6.2 | 7.2 |
| **Operability** | `0.09` | 7.5 | **9.1** | 6.6 | 6.5 |
| **Performance ($P_{95}$)** | `0.11` | 7.4 | **9.2** | 7.8 | 6.8 |
| **Security (STRIDE)** | `0.08` | 7.8 | **9.3** | 7.6 | 7.5 |
| **Maintainability** | `0.10` | 8.0 | **9.1** | 5.5 | 5.2 |
| **Build/Run Cost** | `0.05` | 8.0 | 8.2 | 5.8 | **8.8** |
| **Reversibility** | `0.06` | 7.2 | **8.8** | 5.2 | 8.6 |
| **Scalability** | `0.06` | 7.4 | **9.0** | 7.6 | 6.0 |
| **TOTAL PONDERADO** | **`1.00`** | **`7.53`** | **`9.05`** | **`6.52`** | **`6.79`** |

### Resultado Algorítmico
- **Vencedora:** **`Alt_B_Amplified_Hardened` (`9.05`)**
- **2º Lugar:** `Alt_A_Initial_ADR022` (`7.53`) — **Margem de vitória: `+1.52` pontos**
- **3º Lugar:** `Alt_D_Incremental_DualModal` (`6.79`)
- **4º Lugar:** `Alt_C_SuperModal_DualLedger` (`6.52`)
