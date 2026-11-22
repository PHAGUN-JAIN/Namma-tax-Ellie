# AGENTS.md — Agent (coding) mode

This file provides guidance to agents when writing or modifying code in this repository.

## Critical coding rules

- **Never hardcode paths.** Use constants from `db.py`: `ROOT`, `RAW`, `REF`, `SITE_DATA`.
- **Always use `_q(value)` for SQL interpolation** (`signals._q` or local copy). Raw f-string SQL will break on contractor names with apostrophes.
- **All monetary output must use `_cr()`** (divides by `1e7`). The DB stores raw rupees; findings and tool responses use crore.
- **Tool functions return `{"error": "..."}` on bad input**, not exceptions. `tools.call()` wraps `TypeError` from bad kwargs — keep that pattern for any new tool.
- **New signals must follow the signal dict schema exactly**: `{id, type, entity: {kind, key, label}, metrics, score, sample_bills}`. Missing keys will cause `KeyError` in `workflow.py:_compact()`.
- **Signal IDs must be stable and unique**: use format `"<type>:<entity_key>[:<extra>]"`. They are used for dedup in `findings.json`.
- **Do not add file-backed DuckDB connections.** `db.connect()` returns in-memory only; the views depend on Parquet files at `RAW/`.
- **`findings.json` must remain valid after every run.** `publish()` merges old findings — write tests by running `ELLIE_LLM=none uv run run.py` and checking the file parses.
- **Use `ensure_ascii=False`** in every `json.dumps` call that may touch Kannada text (findings, templates, run traces).
- **`uv run` from `pipeline/`** — there is no `pyproject.toml` at the repo root; running `uv run` from the wrong directory will fail.
- **New agent tools must be added to both `FUNCS` and `SCHEMAS`** in `agent/tools.py`. The LLM uses `SCHEMAS` for structured calling; `FUNCS` is used by `tools.call()`.
