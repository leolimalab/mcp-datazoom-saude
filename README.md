# mcp-datazoom-saude

[![Status: Alpha](https://img.shields.io/badge/status-alpha-orange)](#)
[![License: GPL-3.0-or-later](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](LICENSE)

**Servidor MCP para consultar dados públicos de saúde do Brasil (DATASUS/SUS) a partir de qualquer cliente compatível com MCP.**

Construído sobre o [PySUS](https://github.com/AlertaDengue/PySUS) (acesso ao DATASUS nativo em Python), este servidor expõe SIM (mortalidade), SINASC (nascidos vivos), SIH (internações hospitalares), CNES (leitos / estabelecimentos), SIA (procedimentos ambulatoriais), PNI (imunização), SINAN (agravos de notificação) e outros como **tools MCP** — assim, agentes no Claude Code, Codex, Opencode, Cursor e VS Code Copilot podem baixar, consultar e agregar microdados de saúde do Brasil sem sair do próprio ambiente.

> **Status:** Alpha — em desenvolvimento ativo (Fase 0/1). Nem todos os sistemas estão expostos ainda.

> ⚠️ **Prova de conceito.** Este projeto é um **protótipo experimental (Fase 0)**,
> criado para validar o pipeline técnico (PySUS → Parquet → DuckDB → MCP). **Não
> é um produto pronto para produção** e **não deve ser usado para decisões
> clínicas, epidemiológicas, de política pública ou de qualquer natureza
> crítica.** Os resultados podem conter erros e não passaram por validação
> científica. Sempre confira os números diretamente nas fontes oficiais do
> DATASUS. Veja as [Limitações](#limitações-e-escopo) antes de usar.

---

## Índice

- [Limitações e escopo](#limitações-e-escopo)

- [Por quê](#por-quê)
- [Princípios de design](#princípios-de-design)
- [Arquitetura](#arquitetura)
- [Pré-requisitos por sistema operacional](#pré-requisitos-por-sistema-operacional)
- [Instalação](#instalação)
- [Configuração por cliente (Windows / Linux / macOS)](#configuração-por-cliente)
- [Passo a passo de uso](#passo-a-passo-de-uso)
- [Exemplo completo — do prompt à resposta](#exemplo-completo--do-prompt-à-resposta)
- [Localização do cache por SO](#localização-do-cache-por-so)
- [Ferramentas (tools)](#ferramentas-tools)
- [Solução de problemas](#solução-de-problemas)
- [Licença](#licença)

---

## Limitações e escopo

> Leia esta seção antes de tirar qualquer conclusão a partir dos resultados.

Este é um **protótipo / prova de conceito (Fase 0)**. O objetivo foi validar que
o pipeline técnico funciona ponta a ponta — **não** entregar uma ferramenta
analítica confiável. Limitações conhecidas:

**Escopo e maturidade**
- **Fase 0 = validação de pipeline.** Só uma parte dos sistemas está de fato
  utilizável (MVP: **SIM, SINASC, CNES**). Outros aparecem no catálogo mas podem
  falhar ou não retornar dados.
- **Sem harmonização.** Os nomes e códigos das variáveis são os **brutos do
  DATASUS** (ex.: `CAUSABAS`, `CODMUNRES`, `OBITOGRAV`). Não há tradução,
  rotulagem de categorias nem dicionário de valores embutido — isso está previsto
  para a Fase 2. Interpretar os códigos é responsabilidade de quem consulta.
- **Não publicado no PyPI.** Instalação apenas a partir do código-fonte.

**Corretude dos dados**
- **Sem validação científica/estatística.** As consultas de exemplo (ex.:
  definição de "óbito materno") são heurísticas simplificadas, **não** seguem
  necessariamente as definições oficiais do Ministério da Saúde (ex.: razão de
  mortalidade materna, investigação de óbitos, correção de sub-registro).
- **Volumes baixos enganam.** Em recortes municipais o número de casos costuma ser
  pequeno; "principal causa" pode empatar ou variar muito ano a ano. Resultados
  não têm significância estatística garantida.
- **Códigos de município/UF** precisam estar corretos (IBGE 6 dígitos). Um código
  errado retorna silenciosamente zero linhas, não um erro.
- **Dado bruto ≠ dado tratado.** Não há tratamento de sub-registro, óbitos mal
  definidos, duplicidades ou reclassificação de causa — coisas que estudos
  oficiais fazem.

**Cobertura e disponibilidade**
- **Defasagem de publicação.** O DATASUS publica o microdado definitivo com ~1,5
  ano de atraso. O "último ano" real quase nunca é o ano corrente, e os períodos
  do `list_datasets` são **cobertura observada**, não garantia — anos recentes
  podem falhar com `PySUS returned no files`.
- **Dependência de terceiros.** Depende do FTP do DATASUS estar no ar e do PySUS
  continuar compatível. Fora do controle deste projeto.
- **PNI limitado** a 1994–2019 via FTP (2023+ exige ingestão manual, prevista
  para a Fase 2).

**Técnicas**
- **Sem autenticação/limites de uso.** Pensado para uso local por um único
  usuário; não endurecido para ambientes multiusuário ou expostos à rede.
- **`states="all"` é custoso.** Itera as 27 UFs e baixa tudo — lento e pesado em
  disco.
- **Limite de linhas.** As queries retornam no máximo `max_query_rows` (default
  **200**) para não estourar o contexto do LLM; agregue no SQL em vez de puxar
  linhas cruas.

> **Em resumo:** use para **explorar e prototipar**, nunca como fonte oficial.
> Para números que embasem decisões, valide diretamente no
> [TabNet/DATASUS](https://datasus.saude.gov.br/informacoes-de-saude-tabnet/) e
> com as definições metodológicas oficiais.

---

## Por quê

O pacote R [`datazoom.saude`](https://github.com/datazoompuc/datazoom.saude) é uma excelente camada de harmonização para o DATASUS, mas exige R + um parser em C na máquina. Este projeto migra para uma stack **100% Python** via PySUS, que já converte arquivos `.dbc`/`.dbf` para Parquet e oferece um cache local em SQLite — tornando o MCP trivialmente distribuível via `uvx`, sem nenhuma dependência fora do Python.

## Princípios de design

1. **Nunca inundar o contexto do LLM.** As tools `fetch_*` gravam o Parquet em disco e retornam apenas um *manifest* compacto (`cache_key`, `rows`, `cols`, `schema`, `head(5)`, `bytes`). Toda inspeção pesada passa pelas tools `query_data`/`aggregate_data` (apoiadas em DuckDB), que devolvem JSON com limite de linhas.
2. **Python puro, sem R.** Usa o PySUS como backend do DATASUS.
3. **Multi-cliente por padrão.** O transporte stdio funciona em qualquer lugar (Claude Code/Desktop, Codex, Opencode, Cursor, VS Code Copilot). HTTP/SSE é opcional.
4. **Cache em primeiro lugar.** Cada busca é chaveada por `(system, dataset, years, states, raw, keep_all, language)` e cacheada como Parquet + um sidecar JSON; requisições repetidas são instantâneas e offline.

---

## Arquitetura

Documentação técnica completa em **[`docs/ARQUITETURA.md`](docs/ARQUITETURA.md)**.

Pipeline central:

> **PySUS baixa do FTP do DATASUS → pyarrow normaliza em memória → grava Parquet
> em disco → DuckDB consulta via SQL.** O LLM nunca recebe o microdado bruto;
> recebe só um *manifest* (schema + preview de 5 linhas) e os resultados das
> queries que pedir.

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

Módulos (`src/mcp_datazoom_saude/`):

| Módulo         | Papel                                                         |
| -------------- | ------------------------------------------------------------ |
| `server.py`    | Superfície MCP: 6 ferramentas, 2 recursos, 1 prompt          |
| `metadata.py`  | Catálogo estático do DATASUS (fonte única da verdade)        |
| `backend.py`   | Wrapper PySUS (tradução para chamadas FTP)                   |
| `cache.py`     | Chave determinística (sha1) + Parquet + manifest sidecar     |
| `analytics.py` | SQL/agregação via DuckDB com limite de linhas                |
| `config.py`    | Settings env-overridable (`MCP_DZS_*`) + paths               |

---

## Pré-requisitos por sistema operacional

Você precisa de **[uv](https://docs.astral.sh/uv/)** (gerenciador de pacotes/ambientes Python). O uv instala e gerencia o Python 3.10+ automaticamente, então não é obrigatório ter Python pré-instalado.

### macOS

```bash
# Instale o uv (via script oficial)
curl -LsSf https://astral.sh/uv/install.sh | sh

# …ou via Homebrew
brew install uv

# Reabra o terminal e confirme
uv --version
```

### Linux

```bash
# Instale o uv (via script oficial)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Recarregue o PATH (ou reabra o terminal)
source ~/.bashrc   # bash
# source ~/.zshrc  # zsh

uv --version
```

> Distros baseadas em Debian/Ubuntu: se `curl` não existir, `sudo apt install -y curl`.

### Windows

No **PowerShell**:

```powershell
# Instale o uv (via script oficial)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# …ou via winget
winget install --id=astral-sh.uv -e

# Reabra o PowerShell e confirme
uv --version
```

> Alternativamente, no WSL2 use exatamente os passos da seção **Linux**.

---

## Instalação

Enquanto o pacote **não está no PyPI**, rode a partir deste checkout.

```bash
# 1. Clone o repositório
git clone https://github.com/leolimalab/mcp-datazoom-saude.git
cd mcp-datazoom-saude

# 2. Crie o ambiente e instale as dependências
uv sync

# 3. (Opcional) rode o servidor manualmente para validar
uv run mcp-datazoom-saude
#   → fica aguardando no transporte stdio; encerre com Ctrl+C
```

No **Windows/PowerShell** os comandos são idênticos (`git clone`, `uv sync`, `uv run mcp-datazoom-saude`).

> Quando publicado no PyPI, bastará `uvx mcp-datazoom-saude` — sem clonar. Os
> snippets `uvx` nas seções abaixo assumem esse cenário futuro; para rodar do
> checkout atual, use a forma **local-dev** (`uv run --directory <repo>`),
> disponível como `configs/*.local.*`.

---

## Configuração por cliente

Substitua `<REPO>` pelo caminho absoluto do seu clone.

- macOS/Linux: `/home/voce/mcp-datazoom-saude` ou `/Users/voce/mcp-datazoom-saude`
- Windows: `C:\\Users\\voce\\mcp-datazoom-saude` (use barras duplas no JSON)

### Claude Code (mais rápido — via CLI)

**macOS/Linux:**
```bash
claude mcp add datazoom-saude -- \
  uv run --directory "<REPO>" mcp-datazoom-saude
claude mcp list   # → datazoom-saude: ... ✔ Connected
```

**Windows (PowerShell):**
```powershell
claude mcp add datazoom-saude -- uv run --directory "C:\Users\voce\mcp-datazoom-saude" mcp-datazoom-saude
claude mcp list
```

### Claude Desktop / Claude Code (`claude_desktop_config.json`)

Local do arquivo:
- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
- **Linux:** `~/.config/Claude/claude_desktop_config.json`

Local-dev (rodando do checkout):
```json
{
  "mcpServers": {
    "datazoom-saude": {
      "command": "uv",
      "args": ["run", "--directory", "<REPO>", "mcp-datazoom-saude"]
    }
  }
}
```

Publicado no PyPI (futuro):
```json
{
  "mcpServers": {
    "datazoom-saude": { "command": "uvx", "args": ["mcp-datazoom-saude"] }
  }
}
```

### Opencode (`opencode.json`)
```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "datazoom-saude": {
      "type": "local",
      "command": ["uv", "run", "--directory", "<REPO>", "mcp-datazoom-saude"]
    }
  }
}
```

### Codex (`codex.toml`)
```toml
[mcp_servers.datazoom-saude]
command = "uv"
args = ["run", "--directory", "<REPO>", "mcp-datazoom-saude"]
```

### Cursor (`.cursor/mcp.json`)
```json
{
  "mcpServers": {
    "datazoom-saude": {
      "command": "uv",
      "args": ["run", "--directory", "<REPO>", "mcp-datazoom-saude"]
    }
  }
}
```

> Configs prontos (local-dev e PyPI) estão em `configs/` — copie o `*.local.*`
> e ajuste o caminho.

---

## Passo a passo de uso

Fluxo recomendado dentro do agente (a ordem importa — **sempre liste antes de
buscar**):

**1. Liste os sistemas disponíveis** — use a *tool* `list_datasets` (sem
argumentos). Retorna os 9 sistemas DATASUS com período, se exigem mês e se
aceitam filtro por estado.

**2. Detalhe o dataset alvo** — `describe_dataset(system="sim",
dataset="general")`. Confirma período aceito, se `months` é obrigatório e os
grupos PySUS.

**3. Descubra o "último ano"** — o catálogo é orientação, não limite rígido. O
FTP do DATASUS publica microdado definitivo com defasagem (~1,5 ano). Se o ano
mais recente falhar com *"PySUS returned no files"*, tente o anterior:

```
fetch_health_data(system="sim", dataset="general", states="RJ", years=2024) → falha
fetch_health_data(system="sim", dataset="general", states="RJ", years=2023) → falha
fetch_health_data(system="sim", dataset="general", states="RJ", years=2022) → OK
```

**4. Baixe o microdado** — `fetch_health_data(...)`. Baixa do FTP, grava Parquet
comprimido (zstd) em disco e retorna um **manifest** compacto: `file_path`,
`rows`, `cols`, `schema` (todas as colunas) e `head` (5 linhas). O microdado
**não** vem no retorno.

- Use `raw_data=true` para manter as colunas brutas do DATASUS (ex.: `CAUSABAS`,
  `CODMUNRES`, `OBITOGRAV`) — necessário para análises por causa/município.
- Sistemas `sih`/`cnes`/`sia`/`ciha` exigem `months` (1–12).
- `states` aceita `"SP"`, `["RJ","SP"]` ou `"all"` (itera as 27 UFs).

**5. Consulte via SQL** — `query_cached_data(file_path, sql)`. Roda DuckDB
read-only sobre o Parquet (registrado como view `data`). Um `LIMIT 200` é
anexado automaticamente se você não informar um.

### Exemplo real — principal causa de óbito materno

Pergunta: *"Qual a principal causa de morte em gestantes em São Gonçalo (RJ) no
último ano?"*

```sql
-- Após fetch_health_data(system="sim", dataset="general",
--                         states="RJ", years=2022, raw_data=true)
-- São Gonçalo = código IBGE 6 dígitos 330490

SELECT substr(CAUSABAS, 1, 3) AS cid3, COUNT(*) AS obitos
FROM data
WHERE CODMUNRES = '330490'
  AND SEXO = '2'
  AND (OBITOGRAV = '1' OR OBITOPUERP = '1' OR CAUSABAS LIKE 'O%')
GROUP BY cid3
ORDER BY obitos DESC;
```

Codificações úteis do SIM: `SEXO` (1=masc, 2=fem); `CAUSABAS` = causa básica
(CID-10, cap. XV = `O00`–`O99` = gravidez/parto/puerpério); `OBITOGRAV`/
`OBITOPUERP` (1=sim); `CODMUNRES` = município de residência (IBGE 6 dígitos);
`IDADE` (3 díg: 1º=unidade, 4=anos → `426` = 26 anos).

### Gerenciar o cache

- `list_cached()` — lista todos os fetches em cache (mais recentes primeiro).
- `clear_cache(cache_key?)` — apaga uma entrada ou o cache inteiro (se omitido).

---

## Exemplo completo — do prompt à resposta

Esta seção mostra o MCP **em funcionamento**: o que acontece, passo a passo,
desde a pergunta do usuário até a resposta final, incluindo cada chamada de tool
e o raciocínio entre elas.

> **Pergunta do usuário:**
> *"Qual a principal causa de mortalidade materna no município de São Paulo?"*

O agente traduz a pergunta em sistema (`sim` = mortalidade), recorte geográfico
(município de São Paulo, UF `SP`) e período ("principal causa" → último ano
disponível). A seguir, o fluxo:

### Etapa 1 — Descobrir os sistemas (`list_datasets`)

```
list_datasets()
```

Regra do servidor: *sempre listar antes de buscar*. O agente identifica que
mortalidade materna vem do sistema **`sim`**, que aceita filtro por estado e não
exige mês.

### Etapa 2 — Detalhar o dataset (`describe_dataset`)

```
describe_dataset(system="sim", dataset="maternal")
```

Confirma o período (1996–2024) e como buscar. **Observação prática:** o subset
`maternal` depende do grupo PySUS `DOmat`, que nem sempre está disponível no
FTP; a estratégia robusta é buscar o dataset `general` e **filtrar as causas
maternas por SQL** (CID-10 capítulo XV, `O00`–`O99`, mais as flags de
gravidez/puerpério).

### Etapa 3 — Descobrir o "último ano" (tentativa decrescente)

O catálogo é orientação, não limite rígido: o FTP publica o microdado definitivo
com defasagem. O agente tenta o ano mais recente e recua até obter dados:

```
fetch_health_data(system="sim", dataset="general", states="SP", years=2024)
   → RuntimeError: PySUS returned no files … (não publicado)
fetch_health_data(system="sim", dataset="general", states="SP", years=2023)
   → RuntimeError: PySUS returned no files … (não publicado)
fetch_health_data(system="sim", dataset="general", states="SP", years=2022,
                  raw_data=true)
   → OK
```

### Etapa 4 — Baixar o microdado (`fetch_health_data`)

A chamada bem-sucedida acima baixa do FTP, grava um Parquet comprimido (zstd) em
disco e retorna um **manifest** compacto — nunca o microdado inteiro:

```jsonc
{
  "cache_key": "…",
  "file_path": "~/.cache/mcp-datazoom-saude/parquet/<hash>.parquet",
  "rows": 300000+,            // óbitos gerais em SP, 2022
  "cols": 87,                 // colunas brutas do SIM (raw_data=true)
  "schema": [ … ],            // nomes/tipos de todas as colunas
  "head": [ … 5 linhas … ],   // preview
  "cache_hit": false
}
```

O agente usa `raw_data=true` para preservar as colunas brutas necessárias:
`CAUSABAS`, `CODMUNRES`, `SEXO`, `OBITOGRAV`, `OBITOPUERP`.

### Etapa 5 — Consultar por SQL (`query_cached_data`)

O município de São Paulo tem código IBGE de 6 dígitos **`355030`**. O agente
define "óbito materno" como mulher (`SEXO='2'`) residente no município, com causa
obstétrica (`CAUSABAS LIKE 'O%'`) **ou** flag de gravidez/puerpério, e agrupa por
categoria CID-10 de 3 dígitos para achar a predominante:

```sql
SELECT substr(CAUSABAS, 1, 3) AS cid3, COUNT(*) AS obitos
FROM data
WHERE CODMUNRES = '355030'
  AND SEXO = '2'
  AND (OBITOGRAV = '1' OR OBITOPUERP = '1' OR CAUSABAS LIKE 'O%')
GROUP BY cid3
ORDER BY obitos DESC;
```

O DuckDB registra o Parquet como view `data`, roda a query read-only e devolve
as linhas agregadas (com `LIMIT 200` anexado automaticamente).

### Etapa 6 — Montar a resposta

O agente lê o ranking retornado, traduz o código CID-10 vencedor para linguagem
natural e responde — deixando claro o ano de referência e a ressalva
metodológica:

> Em **São Paulo (SP)**, no último ano disponível no DATASUS (**2022**), a
> principal categoria de causa de mortalidade materna foi **[categoria CID-10 de
> maior contagem no resultado]**, seguida por [demais categorias]. Observação:
> "principal causa" com volume baixo pode empatar no nível de código de 4
> dígitos — agregar por categoria de 3 dígitos ou por série multi-ano
> (ex.: 2018–2022) dá um ranking mais estável.

### Resumo do fluxo

```
Pergunta do usuário
   → list_datasets()                         (descobre: sistema = sim)
   → describe_dataset(sim, maternal)         (confirma período/estratégia)
   → fetch_health_data(sim, general, SP, 2024) → falha
   → fetch_health_data(sim, general, SP, 2023) → falha
   → fetch_health_data(sim, general, SP, 2022, raw_data=true) → Parquet + manifest
   → query_cached_data(file_path, SQL agregando CID-10)  → ranking
   → resposta em linguagem natural (com ano de referência + ressalva)
```

Apenas a chamada de `fetch` bem-sucedida acessa a rede (FTP DATASUS). Perguntas
seguintes sobre o mesmo recorte (mesmo estado/ano) reaproveitam o Parquet em
cache — respostas instantâneas e offline.

---

## Localização do cache por SO

Por padrão o cache fica em `~/.cache/mcp-datazoom-saude` (Parquet + sidecar
JSON + cache interno do PySUS). Resolvido a partir de `Path.home()`:

| SO       | Caminho padrão                                              |
| -------- | ----------------------------------------------------------- |
| macOS    | `/Users/<voce>/.cache/mcp-datazoom-saude`                   |
| Linux    | `/home/<voce>/.cache/mcp-datazoom-saude`                    |
| Windows  | `C:\Users\<voce>\.cache\mcp-datazoom-saude`                 |

Sobrescreva com a variável de ambiente **`MCP_DZS_CACHE_DIR`**:

```bash
# macOS/Linux
export MCP_DZS_CACHE_DIR="/dados/cache-saude"
```
```powershell
# Windows (PowerShell)
$env:MCP_DZS_CACHE_DIR = "D:\dados\cache-saude"
```

Outras variáveis (mesmo prefixo `MCP_DZS_`): `MCP_DZS_MAX_QUERY_ROWS` (default
200), `MCP_DZS_HEAD_ROWS` (5), `MCP_DZS_FETCH_TIMEOUT_S` (600),
`MCP_DZS_FETCH_RETRIES` (3), `MCP_DZS_LOG_LEVEL` (INFO).

---

## Ferramentas (tools)

| Ferramenta | Descrição | Status |
|------------|-----------|--------|
| `list_datasets` | Enumera sistemas, subdatasets, períodos, suporte a UF | ✅ Fase 0 |
| `list_states` | 27 UFs + `"all"` | ✅ Fase 0 |
| `describe_dataset` | Detalhe de um sistema/dataset (grupos, período, mês) | ✅ Fase 0 |
| `fetch_health_data` | Baixa → Parquet + manifest (sem microdado no contexto) | ✅ Fase 0 |
| `query_cached_data` | SQL sobre o Parquet em cache (linhas limitadas) | ✅ Fase 0 |
| `list_cached` / `clear_cache` | Gerência de cache | ✅ Fase 0 |
| `aggregate_data` | Group-by + métricas sobre o cache | 🔜 Fase 2 |
| `summarize_columns` | mín/máx/média/distintos/nulos | 🔜 Fase 2 |
| `fetch_vaccines` | Ingestão manual do PNI (`data_path`) | 🔜 Fase 2 |

Recursos: `datasus://systems`, `datasus://system/{id}/schema`.
Prompt: `epidemiological_profile(state, year)`.

---

## Solução de problemas

**`PySUS returned no files for … years=[2024]`** — o ano pedido ainda não foi
publicado no FTP do DATASUS. Os períodos do `list_datasets` são cobertura
observada, não garantia. Tente o ano anterior (microdado definitivo tem
defasagem de ~1,5 ano).

**`Input should be a valid integer, unable to parse string as an integer` no
`epidemiological_profile`** — esse é um **prompt**, não uma ferramenta, e a
assinatura exige `year: int`. Não passe texto livre. Para listar os datasets use
a *ferramenta* `list_datasets`.

**`claude mcp list` mostra "Failed to connect"** — confirme `uv --version` no
mesmo terminal, que o `--directory` aponta para a raiz do repo (onde está o
`pyproject.toml`) e que o `uv sync` rodou sem erro.

---

## Licença

GPL-3.0-or-later (herdada do PySUS).
