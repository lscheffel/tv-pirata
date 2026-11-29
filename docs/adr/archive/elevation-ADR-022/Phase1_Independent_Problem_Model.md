# Fase 1 — Modelo Independente do Problema (First Principles) · ADR-022

## 1. Declaração Fundamental do Problema
O ecossistema audiovisual Dual-SSOT (`data/mainstream.db` com `279.362` obras e `4.529.748` episódios + `data/sources.db`) possui dados canônicos abundantes já persistidos (`92,4%` capas, `86,0%` diretores, `89,9%` elenco, `92,0%` datas completas com mês/ano, `39,7%` trailers), mas a camada de apresentação e mutação de estado pessoal sofre de **fragmentação estrutural tripla**:
1. **Fragmentação de Superfície:** Três modais incompatíveis disputam a exibição de títulos, perdendo contexto ao inspecionar fontes P2P/SMB e omitindo ficha técnica, sinopse bilíngue, trailer e votos.
2. **Acoplamento Frágil de Identidade Pessoal:** O estado do usuário (`ShowRecord`) acoplava-se historicamente a `tmdb_id INTEGER NOT NULL`, misturando espaços numéricos (`id`, `tmdb_id`, `imdb_num`) em `Set<number>` e exigindo clonagem prévia da árvore de episódios pelo cliente.
3. **Assimetria de Enriquecimento Sob Demanda:** Não há operação unitária resiliente que permita ao usuário atualizar simultaneamente capa, sinopse bilíngue, ficha técnica, árvore de episódios e fontes P2P com fallback direto na página do IMDb e propagação instantânea na UI sem recarregar a página.

## 2. Objetivos & Invariantes Inegociáveis
- **I-01 (Unicidade Soberana de Modal):** Todo clique de inspeção de título em qualquer superfície deve abrir o mesmo `ExtendedTitleModal` (`10B-Adaptativo`), empilhando o `TorrentModal` sem desmontar o dossiê nem perder a pilha de navegação entre similares (`<= 5`).
- **I-02 (Identidade Canônica String):** `imdb_id` (`^tt\d{7,10}$`) é a chave primária lógica de estado pessoal e reatividade de UI; nenhuma operação pode colidir `tmdb_id`, `imdb_num` e `ShowRecord.id`.
- **I-03 (Integridade Relacional Zero-Perda):** A evolução de `showrecord` deve preservar `100%` dos IDs primários existentes, mantendo íntegros `seasonrecord`, `showtaglink`, `localmediarecord` e `releasenotificationrecord`, distinguindo `in_library=1` (migrados) de `in_library=0` (novos registros criados apenas por Favorito/Assistido).
- **I-04 (Isolamento de Locks SQLite — Herança ADR-017):** Nenhuma chamada HTTP externa (`IMDb`, `TMDB`, `TVMaze`, `Sidecar P2P`) pode ocorrer dentro de uma transação SQLite aberta.
- **I-05 (Não-Regressão fim-a-fim sob WAF/Falha Parcial):** Tanto o backend (`Smart Upgrade` / `force=true`) quanto o `TitlePatchContext` no cliente devem operar sob `Replace-on-Success` por campo não-nulo; bloqueios AWS WAF (`HTTP 202`) jamais podem apagar dados válidos existentes.
- **I-06 (Orçamento de Escala & Viewport):** Séries `> 300` episódios (`2.377` no banco) não podem serializar milhares de episódios num único payload inicial, e viewports `1366x768` devem exibir ficha técnica e ações primárias sem abas bloqueantes nem vazamento de scroll lock.

## 3. Atores, Contratos de E/S e Condições de Falha
- **Entradas Críticas:** `work_id` (`ttXXXXXXX` ou numérico), mutações de estado pessoal (`in_library`, `is_favorite`, `user_status`, check de episódio/temporada) e comandos manuais (`deep-refresh?force=...`, `fetch-ptbr`).
- **Condições de Falha Reais a Suportar:** `HTTP 202 Accepted` sem corpo da AWS WAF em `www.imdb.com`; `episodes_catalog` sem `episode_imdb_id` oficial ao inserir episódios novos vindos do TVMaze/TMDB; cliques duplos concorrentes entre card e modal; `ALTER TABLE RENAME` corrompendo FKs no SQLite `>= 3.26`.
