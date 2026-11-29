# Fase 3 — Desafio Arquitetural Adversarial (Red Team / Blue Team) · ADR-022

Dado o Blast Radius crítico ($BR = 13.75 \ge 7.0$), executou-se o confronto formal Red Team vs. Blue Team sobre 4 arquiteturas candidatas no espaço de design:

## 1. Arquiteturas em Disputa

- **Alt A — Proposta Inicial (`ADR-022` Draft):** Modal `10B-Adaptativo` + `TorrentModal` empilhado + migração simples de `showrecord` + Deep Refresh paralelo + `TitlePatchContext`.
- **Alt B — Arquitetura Amplificada & Blindada (`ADR-022` + `AMP-01`..`AMP-06`):** Preserva a topologia limpa de Alt A, adicionando reconstrução SQLite *Create-Copy-Drop-Rename* anti-corrupção de FK (`AMP-01`), pipeline trifásico sem lock SQLite durante I/O de rede + singleflight server-side (`AMP-02`), PK sintética determinística e índice composto `(show_imdb_id, season, episode)` em `4.5M` episódios (`AMP-03`), normalização taxonômica bilíngue no Smart Upgrade (`AMP-04`), controle coordenado de scroll-lock/`AbortController` (`AMP-05`) e telemetria auditável por camada no `RefreshDiffReport` (`AMP-06`).
- **Alt C — Super-Modal Monolítico + Dual-Table `WorkWatchLedger`:** Absorve `TorrentModal` (`702` linhas) dentro do modal de detalhes e cria tabela paralela `WorkWatchLedger` separada de `EpisodeWatchRecord`.
- **Alt D — Patch Incremental nos Modais Existentes sem Rebuild de `ShowRecord`:** Mantém `ShowDetailModal` e dossiê de `CatalogView` separados, copiando campos visuais e usando `tmdb_id` negativo sintético para evitar migração SQLite.

## 2. Ataques Red Team & Respostas Blue Team

1. **Ataque Red Team contra Alt A (Corrupção Silenciosa de FK no SQLite):**
   - *Vetor:* Executar `ALTER TABLE showrecord RENAME TO showrecord_old` reescreve o DDL interno de `seasonrecord` e `releasenotificationrecord` no SQLite moderno. No próximo restart com checagem de integridade, o banco acusa tabela `showrecord_old` inexistente.
   - *Defesa Blue Team em Alt B (`AMP-01`):* Nunca renomear a tabela original! Criar `showrecord_new`, copiar dados deduplicados por `imdb_id` preservando `id`, executar `DROP TABLE showrecord` sob `PRAGMA foreign_keys=OFF` e renomear `showrecord_new -> showrecord`. As FKs filhas permanecem apontando intactas para `"showrecord"`.
2. **Ataque Red Team contra Alt A (Falha em Novos Episódios de Séries Recentes):**
   - *Vetor:* Em séries recentes (*Sight Unseen* S02), `episodes_catalog` pode não conter as linhas da nova temporada; inserir episódios do TVMaze sem `episode_imdb_id` estoura `NOT NULL constraint failed`.
   - *Defesa Blue Team em Alt B (`AMP-03`):* Quando `(show_imdb_id, season, episode)` já existir em `episodes_catalog`, atualizar `title`, `air_date`, `overview`, `rating_score` preservando o `tt...` original; quando for inédito sem `tt...`, gravar `f"{show_imdb_id}:S{season:02d}E{episode:03d}"` determinístico e idempotente.
3. **Ataque Red Team contra Alt C & Alt D:**
   - *Alt C* introduz drift inevitável entre `WorkWatchLedger` e `EpisodeWatchRecord` (quebrando notificações e SMB) e cria um componente React ingovernável (`> 1.500` linhas).
   - *Alt D* perpetua código duplicado de dossiê em dois lugares e mantém a gambiarra de IDs numéricos mistos.
