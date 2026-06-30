# Planejamento do MCP datazoom.saude

**Data:** 2026-06-18
**Sessão:** Análise do repositório `datazoompuc/datazoom.saude` e planejamento de um servidor MCP multi-harness para consulta de dados de saúde do DATASUS.
**Status:** Plano aprovado (decisões confirmadas). Implementação não iniciada — apenas documentação.

---

## 1. Contexto / motivação

Construir um servidor **MCP (Model Context Protocol)** que exponha os dados de saúde pública brasileira do **DATASUS/SUS** a agentes de código em múltiplos harnesses (Claude Code, Codex, Opencode, Cursor, VS Code Copilot). O MCP deve reaproveitar ao máximo o pacote R [`datazoompuc/datazoom.saude`](https://github.com/datazoompuc/datazoom.saude) (CRAN, PUC-Rio), que já resolve download, parsing `.dbc` (C/Rcpp), limpeza e padronização — evitando reimplementação e divergência do upstream.

## 2. Diagnóstico — o que o repositório oferece

**Pacote R** (v0.10.0.9000; 83% R, 10% C, 6,8% HTML). Depende de `data.table`, `dplyr`, `Hmisc`, `readr`, `sf`, `XML`, `lubridate`, `readxl`, `purrr`, `janitor`, `Rcpp` (linkingTo).

**7 funções públicas (`NAMESPACE`):**

| Função                         | Sistema     | Subdatasets                                                                                  | Período   | Filtro UF          |
|--------------------------------|-------------|----------------------------------------------------------------------------------------------|-----------|--------------------|
| `load_mortality`               | SIM         | general, fetal, external_causes, infant, maternal                                            | 1979–     | só `general`       |
| `load_births`                  | SINASC      | –                                                                                            | 1994–     | sim                |
| `load_hospital_admissions`     | SIH         | reduced_aih, professional_services, rejected_aih, rejected_aih_error                         | 2008–     | sim                |
| `load_hospital_beds`           | CNES-LT     | –                                                                                            | 2005–     | sim                |
| `load_outpatient_procedures`   | SIASUS      | 10 subdatasets (ambulatory_production, bariatric_surgery*, medicines, nephrology, psychosocial, home_care, ...) | 1994– | sim |
| `load_oncology_case`           | Painel Onc. | –                                                                                            | 2013–     | não                |
| `load_vaccines`                | SI-PNI      | –                                                                                            | 1994–     | sim (1 UF/requisição) |

**Padrão de parâmetros** (consistente entre funções): `dataset?`, `time_period`/`year` (escalar ou vetor), `states`/`state` (UF ou `"all"`), `raw_data` (bool, default `FALSE`), `keep_all?` (bool), `language` (`"eng"`/`"pt"`).

**Fluxo interno confirmado em `R/mortality.R`:** enumeração de arquivos no FTP do DATASUS via `RCurl::getURL`, filtragem por ano/UF, download `.dbc`, descompressão com `dbc2dbf` (C/Rcpp), renomeação/rotulagem via dicionários, agregação opcional por município (`keep_all=FALSE`), retorno `tibble`.

**Restrições críticas para o MCP:**
- **Vacinas**: scraping via `chromote` (Chrome headless) para 1994–2022; **manual obrigatório** (arquivo `.xls`/`.xlsx` baixado pelo usuário) para 2023+. Inviável de orquestrar limpo via MCP → tratada como caso especial.
- **Volume**: microdados de 1 UF/ano chegam a centenas de MB (SIM, SIH). Devolver `tibble` inteiro ao LLM = estouro de contexto.
- **Instabilidade DATASUS**: timeouts frequentes → exige retry + cache agressivo.
- **Dependência R + parser `.dbc` em C**: não vale reimplementar em Python; o gargalo é o parser proprietário.

## 3. Decisões confirmadas

| Decisão                | Escolha                          |
|------------------------|----------------------------------|
| Linguagem do MCP       | **Python + FastMCP** (SDK oficial `mcp` + DuckDB/PyArrow) |
| Bridge para o R        | **Subprocess `Rscript`** chamando `r/run_load.R` (reaproveita 100% do `datazoom.saude`) |
| Escopo do MVP (Fase 1) | **3 sistemas**: mortality + births + hospital_beds |
| Vacinas                | **Só modo manual** (`data_path`); sem scraping/headless Chrome no MCP |
| Transporte             | **stdio** primário (todos os harnesses suportam); HTTP/SSE opcional na Fase 3 |

Alternativas descartadas: reimplementação Python pura (esforço enorme + divergência do upstream); MCP escrito em R (SDKs imaturos, startup lento, empacotamento difícil); Plumber REST + wrapper (evolução possível na Fase 3 para deploy compartilhado, mas mais peças no caso local).

## 4. Arquitetura

```
Harness (Claude Code / Codex / Opencode / Cursor / VS Code Copilot)
        │  stdio (MCP)
        ▼
┌──────────────────────────────────┐
│  MCP Server (Python / FastMCP)   │  tools, resources, prompts
│  ├─ rbridge.py  → Rscript        │  subprocess + shim R
│  ├─ cache.py    (Parquet+JSON)   │  chave por (sistema, dataset, anos, UFs, raw_data, keep_all, language)
│  ├─ analytics.py (DuckDB)        │  SQL/agregações sobre Parquet
│  └─ metadata.py (catálogo)       │  enumeração estática de sistemas/datasets
└──────────┬───────────────────────┘
           ▼  subprocess
┌──────────────────────────────────┐
│  R: datazoom.saude::load_*()     │  r/run_load.R
│  → arrow::write_parquet()        │  + sidecar JSON (nrow, ncol, schema, head)
└──────────────────────────────────┘
```

**Princípio anti-estouro de contexto:** o LLM **nunca** recebe microdados. Ferramentas `fetch_*` salvam Parquet em disco e devolvem apenas `{cache_key, file_path, rows, cols, schema, head(5), bytes, elapsed}`. Análises posteriores rodam via **DuckDB** sobre o Parquet, retornando JSON pequeno (com cap de linhas).

## 5. Catálogo de ferramentas / resources / prompts

**Discovery (barato, sempre seguro):**
- `list_datasets` → 7 sistemas + subdatasets, período, suporte a UF/`keep_all`
- `describe_dataset(system, dataset?)` → colunas, tipos, dicionário, exemplo, tamanho estimado
- `list_states` → 27 UFs + `"all"`
- `get_strategies_products(year, state)` → enumerações de vacina (strategy/product)

**Fetch (pesado, salva em disco):**
- `fetch_health_data(system, dataset?, years, states?, raw_data?, keep_all?, language?)` → `{cache_key, file_path, rows, cols, schema, head, bytes, elapsed}`
- `fetch_vaccines(year, state, strategy, product, doses?, data_path?, language?)` → mesmo shape (só modo manual)

**Analytics (sob demanda, JSON pequeno):**
- `query_data(cache_key, sql)` → rows com cap (ex.: 200)
- `aggregate_data(cache_key, group_by[], metrics[])`
- `summarize_columns(cache_key, columns[])` → min/max/mean/unique/nulls

**Cache:**
- `list_cached` → arquivos em cache com metadados
- `clear_cache(cache_key?)` → limpa cache (total ou específico)

**Resources:** `datasus://dictionary/{system}`, `datasus://dataset/{system}/{dataset}/schema`, `datasus://ftp-links/{system}`

**Prompts:** `epidemiological_profile(state, year)`, `vaccination_coverage(state, year, product)`, `hospital_capacity_comparison(states[], years[])`

## 6. Estrutura de pastas (planejada)

```
mcp-datazoom-saude/
├── README.md
├── pyproject.toml            # uv project; deps: mcp[fastmcp], duckdb, pyarrow, pydantic
├── src/mcp_datazoom_saude/
│   ├── __init__.py
│   ├── server.py             # FastMCP server, definições de tools/resources/prompts
│   ├── config.py             # paths, env vars, detecção do R/Rscript
│   ├── rbridge.py            # subprocess Rscript + orquestração do shim
│   ├── cache.py              # cache key, lookup, eviction
│   ├── analytics.py          # queries DuckDB sobre Parquet
│   └── metadata.py           # catálogo estático de sistemas/datasets
├── r/
│   └── run_load.R            # entry point Rscript (carrega datazoom.saude, salva Parquet + sidecar JSON)
├── configs/                  # exemplos de config por harness
│   ├── claude_desktop_config.json
│   ├── codex.toml
│   ├── opencode.json
│   └── cursor_mcp.json
├── tests/
├── docs/
└── Atualizações/
    ├── README.md             # índice cronológico
    └── 2026-06-18-planejamento-mcp.md   (este arquivo)
```

**Compatibilidade cross-harness (stdio):** Claude Code, Claude Desktop, Codex, Opencode, Cursor e VS Code Copilot suportam stdio. Exemplo Opencode:
```json
{ "mcp": { "datazoom-saude": { "type": "local", "command": ["uvx","mcp-datazoom-saude"] } } }
```

## 7. Plano em fases

| Fase | Duração | Entregáveis |
|------|---------|-------------|
| **0 — Setup & spike** | 1–2 d | repo, `pyproject`, validar `Rscript`→Parquet end-to-end, escolher Python/FastMCP, criar `Atualizações/` (✓ nesta sessão) |
| **1 — MVP** | 3–5 d | `rbridge` + cache Parquet + `list_datasets`/`fetch_health_data`/`query_data`; cobertura **mortality + births + hospital_beds**; configs Claude Code + Opencode; testes manuais |
| **2 — Cobertura completa** | 3–4 d | `hospital_admissions`, `outpatient_procedures`, `oncology_case`, `vaccines` (modo manual); `describe_dataset`/`aggregate_data`/`list_cached`/`clear_cache`; resources + prompts; configs Codex + Cursor |
| **3 — Robustez** | 3–5 d | transport HTTP/SSE opcional (`--transport http`), Docker com R + `datazoom.saude` pré-instalado, limites de tamanho/timeout, logging estruturado, seção de troubleshooting |
| **4 — Extras** | opcional | auto-install do pacote R, fallback `.rds`/`.csv` quando `arrow` ausente, publicação no MCP Registry, empacotamento `uvx`/`npx`, validação Pydantic |

## 8. Riscos & mitigações

- **DATASUS instável** → retry exponencial + cache agressivo + timeouts configuráveis + mensagem clara à LLM
- **Parser `.dbc` em C** → não reimplementar; depender do pacote R; fallback `read.dbc::read.dbc` se necessário
- **Microdados pesados** → sempre Parquet + summary; DuckDB on-demand; cap de linhas em `query_data`
- **Vacinas com scraping** → não suportar modo scraping no MCP; aceitar só `data=` (arquivo manual); documentar limitação
- **Dependência R no host** → Docker oficial (Fase 3) + script de bootstrap + checagem clara no startup do MCP
- **Versionamento R** → pinar versão de `datazoom.saude` + testes de regressão

## 9. Issues remanescentes / pendências

- [ ] Validar no spike (Fase 0) se `arrow::write_parquet` está disponível ou se precisa de fallback `.rds`/`.csv`
- [ ] Definir limites concretos: cap de linhas em `query_data`, timeout por download, tamanho máximo de cache
- [ ] Decidir política de cache eviction (LRU por tamanho? por idade?)
- [ ] Confirmar se `read.dbc::read.dbc` é viável como fallback Python-side caso R não esteja instalado (impacta Fase 4)
- [ ] Definir versão mínima do R e do `datazoom.saude` suportadas
- [ ] Decidir licença do MCP (provável: MIT, alinhado ao upstream)

## 10. Arquivos tocados nesta sessão

- `Atualizações/README.md` (criado — índice cronológico)
- `Atualizações/2026-06-18-planejamento-mcp.md` (criado — este registro)

Nenhum código foi produzido; apenas documentação de planejamento, conforme decisão do usuário.
