"""Run the whole pipeline: fetch -> build -> Spending Auditor agent.

  uv run run.py                 incremental: investigate only what changed since the last run
  uv run run.py --full          rescan everything
  uv run run.py --refresh       re-download the source datasets first
  ELLIE_LLM=none uv run run.py    force the offline template mode
  ELLIE_MODEL=mistral-nemo ...    use a different Ollama model
"""
import argparse

import build
import db
import fetch
from agent import workflow

p = argparse.ArgumentParser()
p.add_argument("--full", action="store_true", help="rescan all signals, not just new activity")
p.add_argument("--refresh", action="store_true", help="re-download source datasets")
p.add_argument("--max-issues", type=int, default=5)
p.add_argument("--max-calls", type=int, default=6, help="tool calls per issue")
p.add_argument("--skip-agent", action="store_true")
a = p.parse_args()

fetch.main(force=a.refresh)
con = db.connect()
build.build(con)
if not a.skip_agent:
    t = workflow.run(full=a.full, max_issues=a.max_issues, max_calls=a.max_calls)
    print(f"done: run {t['run_id']} published {t.get('published', 0)} findings, {t['llm_calls']} LLM calls")
