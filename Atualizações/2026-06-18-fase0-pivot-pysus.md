# Pivot R→PySUS + execução da Fase 0

**Data:** 2026-06-18
**Sessão:** Detecção de ambiente, pivot de arquitetura (R → PySUS), bootstrap do projeto, scaffold de módulos, spike end-to-end e validação do servidor MCP stdio.
**Status:** Fase 0 concluída. Pronto para Fase 1 (MVP).

---

## 1. Contexto / motivação

Dando sequência ao planejamento registrado em `2026-06-18-planejamento-mcp.md`, iniciei a Fase 0 (Setup & spike). O plano original previa Python + FastMCP com bridge subprocess para R (`datazoom.saude`), mas a detecção de ambiente revelou que **R não está instalado** no host (PATH, Homebrew, `/Library/Frameworks`, `/Applications`, conda — nenhum). O usuário pediu para fazer tudo em Python.

Avaliei três caminhos e identifiquei uma alternativa que elimina a dependência de R: **PySUS 2.x** (`AlertaDengue/PySUS`), biblioteca Python nativa (230★, v2.3.0 de jun/2026, ativa) que faz o mesmo que `datazoom.saude` — baixa do DATASUS, converte `.dbc`/`.dbf` para Parquet, cache SQLite — sem R e sem parser C próprio (usa `pyreaddbc`).

## 2. Diagnóstico — o que mudou

| Aspecto | Plano original | Após pivot |
|---|---|---|
| Backend de dados | R + `datazoom.saude` + `arrow` (subprocess `Rscript`) | **PySUS 2.3.0** (Python puro, `pyreaddbc` para `.dbc`) |
| Dependência não-Python | R no host ou Docker | **Nenhuma** — puro Python, distribuível via `uvx` |
| Parser `.dbc` | C/Rcpp do `datazoom.saude` | `pyreaddbc` (Python) embutido no PySUS |
| Cache | Parquet + sidecar JSON (nosso) | Parquet + sidecar JSON (nosso) + cache SQLite do PySUS |
| Origem dos dados | FTP DATASUS (via R) | FTP + **DuckLake** (S3 da Fiocruz) via PySUS |
| Harmonização eng/pt | Dicionários do `datazoom.saude` | **Não herdada** — fica como tarefa da Fase 4 (via DuckDB) |
| Licença | MIT planejado | **GPL-3.0-or-later** (herdado do PySUS) |

**Cobertura PySUS vs `datazoom.saude`** (validada via `pysus.list_files`):

| Sistema | PySUS | datazoom.saude | Período (catálogo PySUS) |
|---|---|---|---|
| SIM (mortalidade) | ✓ `sim` | ✓ | 1979–2024 |
| SINASC (nascidos) | ✓ `sinasc` | ✓ | 1994–2022 |
| SIH (internações) | ✓ `sih` | ✓ | 1992–2026 (mensal) |
| CNES (estabelecimentos/leitos) | ✓ `cnes` | ✓ (LT) | 2005–2026 (mensal) |
| SIA/SIASUS (ambulatorial) | ✓ `sia` | ✓ | 1994–2026 (mensal) |
| PNI (vacinas) | ✓ `pni` | ✓ | 1994–2019 (FTP); 2023+ manual |
| SINAN (agravos) | ✓ `sinan` | ✗ (bônus) | 2000–2024 |
| CIHA | ✓ `ciha` | ✗ (bônus) | 2010–2026 |
| IBGE | ✓ `ibge` | ✗ (bônus) | 1991–2022 |

PySUS cobre **todos** os 7 sistemas do `datazoom.saude` + 3 bônus (SINAN, CIHA, IBGE).

## 3. Decisão confirmada com o usuário

- **Backend:** pivotar para PySUS (Python nativo, sem R). ✓
- Mantidas as demais decisões: Python + FastMCP, MVP com mortality+births+hospital_beds, vacinas só modo manual, transporte stdio.

## 4. Alterações realizadas

### 4.1 Detecção de ambiente (F0.1)
- Python 3.10.14 (`pyenv`), `uv` 0.9.28, Homebrew 5.1.15 disponíveis.
- R **ausente** em todos os locais padrão (motivador do pivot).
- PySUS 2.3.0 no PyPI: `requires-python <3.14,>=3.10`, GPL, já traz `duckdb>=1.4.4`, `pyarrow>=11`, `pydantic>=2.12`, `pyreaddbc>=2.0.4`, `pandas`, `sqlalchemy`, `boto3`.

### 4.2 Bootstrap do projeto (F0.2)
Criados:
- `pyproject.toml` — projeto `mcp-datazoom-saude` v0.1.0a0, GPL-3.0-or-later, deps `PySUS>=2.3.0`, `mcp[fastmcp]>=1.0.0`, `duckdb`, `pyarrow`, `pydantic`; script `mcp-datazoom-saude = "...server:main"`; ruff/mypy/pytest configurados; hatchling backend; `src/` layout.
- `.python-version` (3.10), `.gitignore` (Python + caches de projeto), `README.md` (com configs por harness).
- `uv sync` executado: venv criado, todas as deps instaladas (pysus 2.3.0, mcp 1.28.0, duckdb 1.5.4, pyarrow 24.0.0, pydantic 2.13.4, pyreaddbc 2.0.4).

### 4.3 Scaffold de módulos (F0.3)
Criados em `src/mcp_datazoom_saude/`:

| Arquivo | Responsabilidade |
|---|---|
| `__init__.py` | versão do pacote |
| `config.py` | `Settings` (env `MCP_DZS_*`), `Paths` (cache/parquet/sidecar/pysus), redireciona `PYSUS_CACHEPATH` |
| `metadata.py` | catálogo estático: 9 `SystemSpec` (SIM, SINASC, SIH, CNES, SIA, PNI, SINAN, CIHA, IBGE), `DatasetSpec`, `STATES` (27 UFs), `MVP_SYSTEMS`, serialização JSON |
| `cache.py` | `FetchParams` (chave sha1 determinística), `Manifest` (sidecar: schema/head/rows/bytes), `write_parquet_and_manifest`, `read_manifest`, `list_cached`, `clear_cache` |
| `backend.py` | wrapper PySUS: resolve `group=` por (sistema,dataset), itera UFs para `states="all"`, lê Parquet paths com pyarrow (schema union), fallback DataFrame→Parquet |
| `analytics.py` | DuckDB sobre Parquet: `query_data` (SELECT com LIMIT automático), `aggregate_data` (group-by), `summarize_columns` |
| `server.py` | FastMCP: 6 tools (`list_datasets`, `list_states`, `fetch_health_data`, `query_cached_data`, `list_cached`, `clear_cache`), 1 resource (`datasus://systems`), 1 prompt (`epidemiological_profile`), `main()` stdio |

Configs por harness em `configs/`: `claude_desktop_config.json`, `opencode.json`, `codex.toml`, `cursor_mcp.json` — todos via `uvx mcp-datazoom-saude`.

**Qualidade:** `ruff check` e `mypy` limpos (0 erros). Corrigidos durante o scaffold: `FastMCP.__init__` não aceita `version=`; type narrowing em `months`; linhas longas em `metadata.py`.

### 4.4 Spike ponte Python→PySUS (F0.4)
Executado `fetch_health_data(system='sinasc', years=2018, states='AC')`:
- PySUS baixou `DNAC2018.parquet` do DuckLake (S3 Fiocruz, `nbg1.your-objectstorage.com`) em ~12s.
- `pyarrow` uniu schemas; `cache.py` persistiu Parquet (428KB, zstd) + sidecar JSON.
- **Manifest retornado:** 16.543 linhas, 61 colunas, schema completo, head(5), `cache_key=e1c9f812a4060290`.
- **Cache hit** (2ª chamada idêntica): 0.0011s (vs 12s iniciais). ✓
- **DuckDB query** sobre o Parquet: top municípios por nascimentos (Rio Branco 120040 = 9046), distribuição de idade materna — ambas corretas. ✓
- Corrigido: DuckDB não aceita prepared statement em `CREATE VIEW ... read_parquet(?)`; trocado por interpolação com escaping de aspas.

### 4.5 Servidor MCP stdio (F0.5)
Validado com **client MCP real** (`mcp.client.stdio`):
- `stdio_client(["uv","run","mcp-datazoom-saude"])` → `ClientSession` → `initialize()`.
- `list_tools()` retornou 6 tools; `call_tool("list_datasets")` e `call_tool("list_states")` executaram com sucesso via protocolo stdio.
- Isso confirma compatibilidade com Claude Code, Codex, Opencode, Cursor e VS Code Copilot (todos suportam stdio).

## 5. Resultados / métricas / validação

| Verificação | Resultado |
|---|---|
| `uv sync` | OK — todas deps instaladas |
| `ruff check src/` | All checks passed |
| `mypy src/` | Success: no issues found in 7 source files |
| Import de todos os módulos | OK |
| PySUS fetch real (SINASC/AC/2018) | 16.543 linhas, 61 cols, 428KB Parquet, 12s |
| Cache hit | 0.0011s (11000× mais rápido) |
| DuckDB query sobre Parquet | OK — agregações corretas |
| Handshake MCP stdio | OK — 6 tools, 2 calls executadas |
| Tools registradas | `list_datasets`, `list_states`, `fetch_health_data`, `query_cached_data`, `list_cached`, `clear_cache` |
| Resources | `datasus://systems` |
| Prompts | `epidemiological_profile` |

## 6. Issues remanescentes / pendências

- [ ] **Harmonização eng/pt** não herdada do `datazoom.saude` — marcada para Fase 4 (via dicionários + DuckDB).
- [ ] **`keep_all=False`** (agregação por município) ainda é passthrough no `backend.py` — implementar na Fase 2.
- [ ] **Mapeamento `group=`** em `_GROUP_MAP` (backend.py) só cobre SIM/SIH/CNES/SIA parcialmente; completar na Fase 2.
- [ ] **Vacinas (PNI)**: PySUS cobre 1994–2019 via FTP; 2023+ manual — `fetch_vaccines(data_path=...)` a implementar na Fase 2.
- [ ] **SIH/CNES/SIA mensais**: `requires_month=True` validado no metadata, mas spike só cobriu SINASC (anual). Testar fetch mensal na Fase 1.
- [ ] **`states="all"`** itera 27 UFs sequencialmente — paralelizar com `asyncio` na Fase 3 (performance).
- [ ] **Timeouts/retries** do DATASUS ainda não implementados no `backend.py` — Fase 3.
- [ ] **Testes automatizados** (pytest) não criados — adicionar na Fase 1.
- [] **Publicação** no PyPI/uvx para `uvx mcp-datazoom-saude` funcionar fora do repo — Fase 4.

## 7. Arquivos tocados nesta sessão

**Criados:**
- `pyproject.toml`, `.python-version`, `.gitignore`, `README.md`
- `src/mcp_datazoom_saude/__init__.py`
- `src/mcp_datazoom_saude/config.py`
- `src/mcp_datazoom_saude/metadata.py`
- `src/mcp_datazoom_saude/cache.py`
- `src/mcp_datazoom_saude/backend.py`
- `src/mcp_datazoom_saude/analytics.py`
- `src/mcp_datazoom_saude/server.py`
- `configs/claude_desktop_config.json`
- `configs/opencode.json`
- `configs/codex.toml`
- `configs/cursor_mcp.json`
- `Atualizações/README.md` (atualizado índice)
- `Atualizações/2026-06-18-fase0-pivot-pysus.md` (este registro)

**Gerados automaticamente:** `uv.lock`, `.venv/`, `.mypy_cache/`, `.ruff_cache/`, `~/.cache/mcp-datazoom-saude/` (cache de dados).

**Não modificados:** `Atualizações/2026-06-18-planejamento-mcp.md` (mantido como registro histórico do plano original com R).
