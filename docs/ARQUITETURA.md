# Documentação Técnica — MCP datazoom-saúde

> Servidor MCP em Python que expõe microdados públicos de saúde do Brasil
> (DATASUS/SUS) para qualquer cliente compatível com MCP (Claude Code, Codex,
> Cursor, Opencode, VS Code Copilot).

---

## Visão geral

A ideia central do design:

> **PySUS baixa do FTP do DATASUS → pyarrow normaliza em memória → grava Parquet
> em disco → DuckDB consulta via SQL.** O LLM nunca recebe o microdado bruto;
> recebe só um *manifest* (schema + preview) e os resultados das queries que
> pedir.

Isso resolve o problema fundamental: arquivos do DATASUS têm centenas de
milhares de linhas e dezenas de colunas — despejar isso no contexto do LLM seria
inviável.

---

## Stack e empacotamento

Projeto Python `>=3.10,<3.14`, gerenciado com `uv`, build com `hatchling`,
licença GPL-3.0. Pacote em `src/mcp_datazoom_saude/`. Cinco dependências de
runtime (`pyproject.toml`):

| Dependência     | Papel                                                            |
| --------------- | --------------------------------------------------------------- |
| `mcp[fastmcp]`  | Framework MCP — decorators `@mcp.tool/resource/prompt`, stdio    |
| `PySUS>=2.3.0`  | Cliente DATASUS — baixa arquivos `.dbc`/`.parquet` do FTP oficial |
| `pyarrow`       | Tabela colunar em memória + leitura/escrita Parquet             |
| `duckdb`        | Engine SQL analítica sobre Parquet (consulta zero-copy)         |
| `pydantic`      | Validação dos specs do catálogo + settings via env              |

Entry point: `pyproject.toml` define
`mcp-datazoom-saude = "mcp_datazoom_saude.server:main"`, que roda o servidor
sobre stdio.

---

## Arquitetura: 6 módulos (~1.678 linhas)

```
server.py    (275) → superfície MCP: 6 tools, 2 resources, 1 prompt
metadata.py  (626) → catálogo estático do DATASUS (fonte única da verdade)
backend.py   (152) → wrapper PySUS (tradução para chamadas FTP)
cache.py     (202) → chave determinística + Parquet + manifest sidecar
analytics.py (145) → SQL/agregação DuckDB com limite de linhas
config.py     (98) → settings env-overridable + paths
```

### 1. `metadata.py` — o catálogo (coração do projeto)

Módulo puramente estático, **não toca a rede**. Define dois modelos Pydantic:

- `SystemSpec`: um sistema DATASUS (id, `pysus_fn`, período, `requires_month`,
  `supports_state`, lista de datasets, notas).
- `DatasetSpec`: um subdataset (id, labels pt/en, período próprio, `groups`).

Um `Enum SystemId` lista os 9 sistemas: `sim`, `sinasc`, `sih`, `cnes`, `sia`,
`pni`, `sinan`, `ciha`, `ibge`. Cada um é instanciado como constante (`_SIM`,
`_SINASC`, …) e registrado num dicionário `SYSTEMS`.

Helpers:

- `get_system(sid)` — resolve ou lança `KeyError` com a lista de válidos.
- `get_dataset_spec(system, dataset)` — fallback para o primeiro dataset se `None`.
- `serialise_system()` — converte para JSON do tool output.
- `MVP_SYSTEMS = (SIM, SINASC, CNES)` e `STATES` (27 UFs).

> **Detalhe importante (fonte de falhas comuns):** o comentário no topo admite
> que os ranges de ano são *"observed catalog coverage at introspection time…
> guidance, not hard limits"*. O spec diz que SIM vai até 2024, mas o FTP pode
> só ter até 2022 — por isso `fetch` de anos recentes pode retornar "no files".

### 2. `config.py` — configuração

`Settings(BaseSettings)` do pydantic-settings, com prefixo de env **`MCP_DZS_`**
(ex.: `MCP_DZS_CACHE_DIR`). Campos:

- Cache: `cache_dir` default `~/.cache/mcp-datazoom-saude`.
- Anti-flood: `max_query_rows=200`, `head_rows=5`.
- Rede: `fetch_timeout_s=600`, `fetch_retries=3`.

`Paths.from_settings()` deriva os subdiretórios `parquet/`, `sidecar/`, `pysus/`
e os cria no import. Também seta `PYSUS_CACHEPATH` para dentro do próprio cache,
fazendo o PySUS guardar os downloads ali.

Razão de ser tudo env-overridable: o **mesmo pacote roda em vários harnesses sem
editar código** (há configs prontos em `configs/` para 5 clientes).

### 3. `backend.py` — wrapper PySUS

Traduz uma requisição MCP em chamadas PySUS reais. Peças:

- `_GROUP_MAP` — mapeia o id de dataset para o código de grupo do DATASUS que o
  PySUS aceita no parâmetro `group=`. Ex.: SIM →
  `{"general": None, "fetal": "DOfet", "maternal": "DOmat",
  "external_causes": "DOext", "infant": "DOinf"}`.
- `_pysus_fn(system)` — `getattr(pysus, system.pysus_fn)` dinâmico (ex.:
  `pysus.sim`).

`fetch(params)` faz:

1. Resolve system/dataset/group.
2. Se `states == "all"`, itera as 27 UFs (PySUS não aceita "all").
3. Monta `kwargs = {state, year}`, adicionando `group` e `month` quando aplicável.
4. **Sempre pede lista-de-paths, nunca `as_dataframe`** — para controlar a união
   de schemas.
5. `_read_parquet_paths()` lê todos com `pq.read_table` e une com
   `pa.concat_tables(promote_options="default")` — isso resolve colunas
   divergentes entre anos diferentes.
6. Se nenhum path voltou → `RuntimeError("PySUS returned no files…")`.

Retorna `(pa.Table, source_label, elapsed_s)`.

### 4. `cache.py` — determinismo e persistência

`FetchParams` é um `@dataclass(frozen=True)`. O método `cache_key()` calcula um
**sha1 dos parâmetros canonicalizados** (anos ordenados, UFs em upper+sorted,
etc.), truncado a 16 hex. Mesmos parâmetros → mesma chave → mesmo arquivo
(queries subsequentes reusam o Parquet sem rebaixar nada).

Cada fetch grava 2 arquivos:

- `parquet/<key>.parquet` — os dados, compressão **zstd**.
- `sidecar/<key>.json` — o `Manifest`: schema, rows, cols, bytes, **head de 5
  linhas**, source, timing.

Funções: `write_parquet_and_manifest()`, `read_manifest()` (cache hit
instantâneo, pula download), `list_cached()`, `clear_cache()`, e os
normalizadores `normalise_states/years`.

> **Princípio de design:** o manifest **não** é o microdado. O LLM só vê
> metadados; para ver linhas precisa rodar uma query.

### 5. `analytics.py` — DuckDB

`_connect(parquet_path)` abre DuckDB `:memory:` e registra o Parquet como view
chamada `data` via `read_parquet('<path>')` (o path é interpolado com escape de
aspas porque DuckDB não aceita parâmetro preparado dentro de `CREATE VIEW`).

`_enforce_limit()` anexa `LIMIT 200` se a query do usuário não tiver LIMIT —
proteção anti-flood de contexto.

`query_data()` roda o SQL → `to_arrow_table()` → `to_pylist()` → retorna
`{columns, rows, truncated, row_count, limit_applied}`. É read-only (SELECT).

Há também `aggregate_data()` (group-by parametrizado) e `summarize_columns()`
(min/max/avg/nulls/unique por coluna), mas **não estão expostos como tool** nesta
Fase 0.

### 6. `server.py` — a superfície MCP

Instancia `FastMCP("datazoom-saude", instructions=...)`. As `instructions` viram
o texto que aparece no system prompt do servidor ("Always call list_datasets
before fetching…").

**6 tools** (`@mcp.tool()` — a docstring vira o JSON schema):

- `list_datasets` — catálogo completo.
- `list_states` — 27 UFs.
- `describe_dataset(system, dataset?)` — detalhe de um sistema/dataset.
- `fetch_health_data(...)` — orquestra: valida `months` obrigatório, monta
  `FetchParams`, checa cache, senão chama `pysus_fetch` + grava, retorna manifest
  com flag `cache_hit`.
- `query_cached_data(file_path, sql)` — delega para analytics.
- `list_cached` / `clear_cache`.

**2 resources** (`@mcp.resource`): `datasus://systems` e
`datasus://system/{id}/schema` — catálogo como recurso navegável.

**1 prompt** (`@mcp.prompt`): `epidemiological_profile(state, year)` — template
de fluxo guiado.

> **Atenção a um erro comum:** a assinatura exige `year: int`. Chamar o prompt
> com texto livre (ex.: "liste os datasets?") faz o FastMCP tentar parsear a
> string → int e o Pydantic falha na validação. Para listar datasets use a
> **tool** `list_datasets`, não o prompt.

---

## Fluxo end-to-end (uma chamada de fetch + query)

```
LLM → fetch_health_data(sim, general, RJ, 2022)
  server.py:  valida via metadata → FetchParams → cache_key (sha1)
              read_manifest? miss
  backend.py: pysus.sim(state="RJ", year=[2022])   ← FTP DATASUS
              list[parquet paths] → pa.concat_tables
  cache.py:   pq.write_table(zstd) + sidecar JSON
  server.py:  retorna manifest (N cols, head de 5, file_path)
LLM → query_cached_data(file_path, SQL)
  analytics.py: DuckDB view "data" → LIMIT 200 → rows JSON
```

---

## Decisões de design notáveis

1. **Catálogo estático vs. introspecção em runtime** — `list_datasets` responde
   sem rede: rápido e determinístico, mas pode divergir do FTP real (causa de
   falhas em anos recentes).
2. **Manifest pattern** — separar "baixar" de "ler" evita despejar centenas de
   milhares de linhas no contexto; o LLM decide o que consultar via SQL.
3. **Cache por hash de parâmetros** — idempotente, reusa entre perguntas e entre
   sessões.
4. **Portabilidade entre harnesses** — settings via env + configs prontos em
   `configs/` para 5 clientes.
5. **Fase 0 = validar o pipeline** (a própria docstring do `server.py` diz
   isso). Harmonização — traduzir nomes de variáveis e o `keep_all` agregando por
   município — é passthrough hoje, marcada para a Fase 2.

---

## Estado atual (Fase 0)

Pelos registros em `Atualizações/`: pivot para PySUS em 2026-06-18, posto em
funcionamento em 2026-06-30. MVP = SIM/SINASC/CNES. Testes em `tests/` cobrindo
backend, cache, metadata, analytics e server. Lint com ruff, type-check com mypy
(não-strict).

### Sistemas DATASUS expostos

| Sistema  | Descrição                          | Período*    | Mês? | Estado? |
| -------- | ---------------------------------- | ----------- | ---- | ------- |
| `sim`    | Mortalidade (óbitos / CID-10)      | 1979–2024   | não  | sim     |
| `sinasc` | Nascidos vivos                     | 1994–2022   | não  | sim     |
| `sih`    | Internações hospitalares (AIH)     | 1992–2026   | sim  | sim     |
| `cnes`   | Estabelecimentos de saúde          | 2005–2026   | sim  | sim     |
| `sia`    | Procedimentos ambulatoriais        | 1994–2026   | sim  | sim     |
| `pni`    | Imunização (doses aplicadas)       | 1994–2019   | não  | sim     |
| `sinan`  | Agravos de notificação             | 2000–2024   | não  | não†    |
| `ciha`   | Internação hospitalar amostral     | 2010–2026   | sim  | sim     |
| `ibge`   | Censo / referência geográfica      | 1991–2022   | não  | não     |

\* Períodos = cobertura observada do catálogo, não limites rígidos.
† SINAN é indexado por código de doença (ex.: DENG), não por UF.
