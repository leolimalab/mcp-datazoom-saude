# Colocar o MCP em funcionamento (registro no harness)

**Timestamp:** 2026-06-30T18:10

## Contexto / motivação
Pedido: ajustar o `mcp-datazoom-saude` e documentar como colocá-lo em
funcionamento. O servidor estava implementado (Fase 0) mas nunca registrado em
nenhum harness, e os configs de exemplo apontavam para um pacote inexistente.

## Diagnóstico
1. **Dev deps fora do venv.** `uv sync` (sem extras) não instalava `pytest`/`ruff`/`mypy`.
   `pytest` resolvia para o shim do pyenv (Python global, sem `pyarrow`) → `pytest -q`
   falhava com `ModuleNotFoundError: No module named 'pyarrow'`, mascarando que o
   código estava OK.
2. **Configs apontam para pacote não publicado.** Todos os `configs/*` e o README
   usam `uvx mcp-datazoom-saude`. PyPI retorna **404** para o pacote → `uvx` falha
   em qualquer harness. Sem caminho de execução local documentado.
3. Servidor nunca registrado no Claude Code do usuário.

## Alterações realizadas
- `uv sync --extra dev` → instalou pytest 9.1.0, ruff, mypy, pytest-asyncio etc.
- **Registro no Claude Code** (escopo local do projeto, grava em `~/.claude.json`):
  ```bash
  claude mcp add datazoom-saude -- \
    uv run --directory "/Users/leonardolima/Projetos/10. MCP-datazoom" mcp-datazoom-saude
  ```
- Novos configs **local-dev** (forma que funciona sem PyPI), via `uv run --directory`:
  - `configs/claude_desktop_config.local.json`
  - `configs/codex.local.toml`
  - `configs/cursor_mcp.local.json`
  - `configs/opencode.local.json`
- `README.md`: nota de aviso "Not yet on PyPI" + bloco de registro no Claude Code
  antes das configs de harness.

## Resultados / validação
- `uv run python -m pytest -q` → **45 passed** em 1.43s.
- Handshake MCP in-process: 7 tools (`list_datasets`, `list_states`,
  `describe_dataset`, `fetch_health_data`, `query_cached_data`, `list_cached`,
  `clear_cache`), 1 resource, 1 prompt.
- `claude mcp list` → `datazoom-saude: ... ✔ Connected`.
- Boot stdio a partir de diretório externo: OK (espera stdin em silêncio).

## Issues remanescentes
- Pacote **não publicado no PyPI**; configs `uvx` originais só funcionarão após
  `uv build` + publish. Local-dev é a via atual.
- Fetch real DATASUS (PySUS→Parquet→DuckDB) ainda não exercitado end-to-end nesta
  sessão (só import + handshake). Validar com `fetch_health_data(system='sim',
  years=2022, states='SP')` quando quiser confirmar download real.
- Backend `uv run pytest` (sem `python -m`) ainda pega shim do pyenv; usar
  `uv run python -m pytest`.

## Arquivos tocados
- `README.md`
- `configs/claude_desktop_config.local.json` (novo)
- `configs/codex.local.toml` (novo)
- `configs/cursor_mcp.local.json` (novo)
- `configs/opencode.local.json` (novo)
- `~/.claude.json` (registro MCP, fora do repo)
