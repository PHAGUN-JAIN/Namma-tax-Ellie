# AGENTS.md

This file provides guidance to agents when working with code in this repository.

## Stack
- Python 3.12, managed by **uv** (no pip/venv commands — always use `uv run`)
- DuckDB (in-process, no server): all queries via `db.connect()` which returns a fresh in-memory connection with pre-built views
- No test framework, no linter config — no `pytest`, `ruff`, or `mypy` configured
- Frontend: `site/index.html` + `site/app.js` + `site/trace.js` (agent run trace view), no build step, no bundler

## Commands
All pipeline commands must be run from `pipeline/` directory:
```sh
cd pipeline
uv run run.py                      # fetch → build → agent (incremental)
uv run run.py --full               # agent rescans all signals, not just new payments
uv run run.py --refresh            # re-download source Parquet files first
uv run run.py --skip-agent         # fetch + build only
ELLIE_LLM=none uv run run.py        # offline mode: templates, no LLM needed
uv run build.py                    # rebuild site/data/*.json only (has __main__ guard)
cd ../site && python3 -m http.server 8765   # serve the static site
```

## Project-specific patterns

### Path constants (never hardcode paths)
All shared paths are constants in [`pipeline/db.py`](pipeline/db.py): `ROOT`, `RAW`, `REF`, `SITE_DATA`. Import from `db`, not `pathlib.Path(__file__)` ad hoc.

### DuckDB connection — always use `db.connect()`
The connection in `db.connect()` is in-memory with 4 views pre-registered: `pay_all`, `pay`, `budget`, `tenders`. Do not create a file-backed connection. `pay` already filters to FY 2026-27 (`date >= DATE 'FY_START'`).

### SQL quoting helper `_q()`
Use `signals._q(value)` (or the local `_q`) for all DuckDB string interpolation — it escapes single quotes. Never use f-string interpolation directly into SQL without it.

### Amounts are in rupees in the DB; always convert to crore for output
Use `_cr(value)` from `agent/signals.py` (also re-exported from `agent/tools.py`). `CR = 1e7`. Never output raw rupee amounts in findings or JSON.

### LLM provider is Ollama only (default `mistral-nemo`)
`agent/llm.py` talks to a local Ollama instance. Control via env vars: `ELLIE_LLM=none` (template fallback), `ELLIE_MODEL=<name>`, `OLLAMA_HOST=<url>`. Raises `llm.LLMUnavailable` on failure — callers must catch it and fall back to `use_llm=False`. mistral-nemo sometimes emits tool calls as `[TOOL_CALLS][...]` text; `llm._recover_text_tool_calls` converts these into structured calls.

### Agent workflow is always completable offline
The pipeline never requires an LLM. Steps 3–5 (plan/investigate/write) fall back to `agent/templates.py` when `ELLIE_LLM=none` or Ollama is unreachable. `findings.json` is always produced.

### Verify step checks numbers and wording
`agent/verify.py`: `check()` rejects numbers not present in the evidence; `insinuations()` rejects words that suggest wrongdoing (`INSINUATING` list); `mentions_entity()` requires the ward or head to be named. Add new banned phrases to `INSINUATING`, not to prompts only. Planner reasons and investigator notes go through the same checks (`workflow._clean`) before they reach `findings.json`.

### JSON output style
All `site/data/*.json` are written with `json.dumps(..., ensure_ascii=False, indent=1)`. Use `ensure_ascii=False` everywhere for Kannada text to survive. `default=str` is used in run traces to handle dates.

### Signal IDs are stable compound keys
Format: `"<type>:<entity_key>[:<extra>]"` (e.g. `overspend:P3877`, `spike:P3877:2026-08`, `repeat:225:206:<sha1_8>`). The ID is used for deduplication in `findings.json`.

### Financial year constant
`FY_START = "2026-04-01"` and `FY_LABEL = "2026-27"` live in `db.py`. When writing SQL for FY filtering use `date >= DATE '{db.FY_START}'`.

### No tests exist
There is no test suite. Validate changes by running `ELLIE_LLM=none uv run run.py` from `pipeline/` and checking that `site/data/findings.json` and other JSON files are produced without errors.

## Code style (inferred from codebase)
- Module-level docstring on every file explaining its responsibility
- Private helpers prefixed with `_` (e.g. `_rows`, `_cr`, `_q`, `_compact`)
- Signal functions return `list[dict]` with the schema `{id, type, entity, metrics, score, sample_bills}`
- Tool functions accept `con` as first positional arg, then keyword-only filters; return `{"error": "..."}` dict (not exception) on bad input
- `SITE_DATA.mkdir(parents=True, exist_ok=True)` before every write to `site/data/`
