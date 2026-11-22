# AGENTS.md — Plan mode

This file provides guidance to agents planning changes to this repository.

## Architectural constraints

- **The pipeline is stateless except for two files:** `pipeline/state/snapshot.json` (previous run's bill IDs for incremental detect) and `site/data/findings.json` (accumulated findings). Everything else is recomputed each run.
- **The agent workflow is a linear pipeline, not a DAG.** Each step's output is passed directly to the next; there is no message bus or shared mutable state between steps. All state flows through the `Trace` object and explicit function return values.
- **`findings.json` is append-only by design.** `publish()` merges new findings with old ones, keeping all historical findings. Never design a feature that truncates it without a flag.
- **DuckDB views are read-only from the agent's perspective.** The agent tools only call `SELECT`. No tool writes to the DB or the Parquet files. This is a deliberate guardrail.
- **The LLM is called at three points only:** plan (choose candidates), investigate (tool-use loop), write (finding text). All other steps are deterministic. Plans that add LLM calls elsewhere need to justify the deviation.
- **Template fallback must be maintained for every LLM step.** The `use_llm=False` path through `plan()`, `investigate()`, and `write_and_verify()` must always produce valid output. Never add a code path that only works with an LLM.
- **Scanner functions in `agent/signals.py` are independent.** `SCANNERS` is a list called in sequence; they don't share state. New signal types are added to this list — no other wiring needed.
- **The site is purely read-only JSON consumption.** `site/app.js` fetches local JSON files; there is no API endpoint. Any feature requiring write-back (e.g., user comments) requires a separate server component not in scope for v1.
- **Financial year is hardcoded in `db.py`.** When a new FY starts, `FY_START` and `FY_LABEL` must be updated — there is no auto-detection.
