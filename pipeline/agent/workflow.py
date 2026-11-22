"""Spending Auditor: a multi-step agent workflow over the payments data.

Steps: detect -> scan -> plan -> investigate -> write -> verify -> publish.
Plan, investigate and write use a local Ollama model when available, and fall back to
deterministic templates otherwise. Every run writes a trace to site/data/agent_runs/.
"""
import json
import time
from datetime import datetime, timezone

import db
from agent import llm, signals, templates, tools, verify

STATE = db.ROOT / "state" / "snapshot.json"
RUNS = db.SITE_DATA / "agent_runs"
FINDINGS = db.SITE_DATA / "findings.json"
PER_TYPE = 4  # candidates per signal type shown to the planner


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _compact(sig: dict) -> dict:
    return {"id": sig["id"], "type": sig["type"], "entity": sig["entity"]["label"], "score": sig["score"],
            "metrics": sig["metrics"]}


class Trace:
    def __init__(self, mode: str):
        self.run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.data = {"run_id": self.run_id, "started": _now(), "mode": mode, "steps": [], "llm_calls": 0}
        self._t = None

    def step(self, name: str):
        self._t = time.time()
        self.data["steps"].append({"step": name, "started": _now(), "events": []})
        print(f"agent: [{len(self.data['steps'])}] {name}")

    def event(self, kind: str, **kw):
        self.data["steps"][-1]["events"].append({"kind": kind, **kw})
        if kind == "llm":
            self.data["llm_calls"] += 1

    def done(self, **summary):
        s = self.data["steps"][-1]
        s["seconds"] = round(time.time() - self._t, 2)
        s["summary"] = summary
        print(f"agent:     {json.dumps(summary, ensure_ascii=False)[:200]}")

    def save(self, **final):
        self.data.update(final, finished=_now())
        RUNS.mkdir(parents=True, exist_ok=True)
        (RUNS / f"{self.run_id}.json").write_text(json.dumps(self.data, ensure_ascii=False, indent=1, default=str))
        idx_path = RUNS / "index.json"
        idx = json.loads(idx_path.read_text()) if idx_path.exists() else []
        idx = [r for r in idx if r["run_id"] != self.run_id]
        idx.insert(0, {k: self.data.get(k) for k in ("run_id", "started", "finished", "mode", "llm_calls",
                                                       "new_payments", "candidates", "published")})
        idx_path.write_text(json.dumps(idx[:50], indent=1))


# ---- steps -------------------------------------------------------------------------------------

def detect(con, tr: Trace, full: bool) -> set | None:
    tr.step("detect")
    current = {r[0] for r in con.execute("SELECT work_bill_id FROM pay").fetchall()}
    prev = set(json.loads(STATE.read_text())["bill_ids"]) if STATE.exists() else None
    new = current if prev is None else current - prev
    touched = None
    if prev is not None and not full:
        ids = ", ".join(signals._q(b) for b in new) or "NULL"
        touched = {r[0] for r in con.execute(
            f"SELECT DISTINCT unnest([head_code, ward_key]) FROM pay WHERE work_bill_id IN ({ids})").fetchall()}
    tr.data["new_payments"] = len(new)
    tr.done(first_run=prev is None, full_rescan=full, payments_this_fy=len(current), new_payments=len(new),
            entities_touched="all" if touched is None else len(touched))
    STATE.parent.mkdir(exist_ok=True)
    tr._snapshot = sorted(current)
    return touched


def scan(con, tr: Trace, touched: set | None) -> list[dict]:
    tr.step("scan")
    found = signals.scan(con)
    eligible = [s for s in found if touched is None or s["entity"]["key"] in touched]
    by_type: dict[str, list] = {}
    for s in eligible:
        by_type.setdefault(s["type"], []).append(s)
    candidates = sorted([s for v in by_type.values() for s in v[:PER_TYPE]], key=lambda s: -s["score"])
    tr.data["candidates"] = len(candidates)
    tr.done(signals_found=len(found), eligible=len(eligible),
            by_type={k: len(v) for k, v in by_type.items()}, candidates=[s["id"] for s in candidates])
    return candidates


PLAN_PROMPT = """You plan an audit of public works payments by Bengaluru's city corporations.
Below are candidate issues found by automatic rules. Choose up to {k} that are most worth a resident's
attention: larger amounts first, but include a mix of issue types. For each, list which tools to call.
Tools: {tools}.
Reply with JSON only: {{"issues": [{{"id": "<candidate id>", "reason": "<short reason>", "checks": ["<tool>", ...]}}]}}"""


_STR = {"type": "string"}
_STRS = {"type": "array", "items": _STR}
PLAN_SCHEMA = {"type": "object", "required": ["issues"], "properties": {"issues": {"type": "array", "items": {
    "type": "object", "required": ["id", "reason", "checks"],
    "properties": {"id": _STR, "reason": _STR, "checks": _STRS}}}}}
WRITE_SCHEMA = {"type": "object",
                "required": ["title", "what_happened", "why_it_matters", "ordinary_explanations", "questions_to_ask"],
                "properties": {"title": _STR, "what_happened": _STR, "why_it_matters": _STR,
                               "ordinary_explanations": _STRS, "questions_to_ask": _STRS}}


def plan(tr: Trace, candidates: list[dict], use_llm: bool, k: int) -> list[dict]:
    tr.step("plan")
    by_id = {s["id"]: s for s in candidates}
    chosen, how = [], "template: top candidates by score"
    if use_llm and candidates:
        msgs = [{"role": "system", "content": PLAN_PROMPT.format(k=k, tools=", ".join(tools.FUNCS))},
                {"role": "user", "content": json.dumps([_compact(s) for s in candidates], ensure_ascii=False)}]
        parsed, res = llm.chat_json(msgs, PLAN_SCHEMA)
        tr.event("llm", purpose="plan", seconds=res["seconds"], output=res["message"].get("content", "")[:2000])
        for it in (parsed or {}).get("issues", [])[:k]:
            if isinstance(it, dict) and it.get("id") in by_id and it["id"] not in [c["sig"]["id"] for c in chosen]:
                checks = [c for c in it.get("checks", []) if c in tools.FUNCS]
                chosen.append({"sig": by_id[it["id"]], "reason": str(it.get("reason", ""))[:300], "checks": checks})
        how = f"llm chose {len(chosen)}"
        rejected = len((parsed or {}).get("issues", [])) - len(chosen)
        if rejected > 0:
            tr.event("note", text=f"dropped {rejected} planner entries with unknown or duplicate ids")
    # Top up: the best candidate of each type first, then by score.
    best_per_type = list({s["type"]: s for s in reversed(candidates)}.values())
    for s in sorted(best_per_type, key=lambda s: -s["score"]) + candidates:
        if len(chosen) >= k:
            break
        if s["id"] not in [c["sig"]["id"] for c in chosen]:
            chosen.append({"sig": s, "reason": "added by score (top of its type first)", "checks": []})
    tr.done(method=how, chosen=[{"id": c["sig"]["id"], "reason": c["reason"], "checks": c["checks"]} for c in chosen])
    return chosen


INVESTIGATE_PROMPT = """You investigate one possible issue in Bengaluru public works payments.
Call tools to gather evidence: who was paid, for what, where, and whether the pattern holds up.
Use the exact codes and keys given in the issue; do not invent ward keys or names.
Months are YYYY-MM. Data covers the current financial year (from April 2026). Make at most {n} tool calls.
When you have enough evidence, stop calling tools and reply with 2-3 sentences of notes."""


def investigate(con, tr: Trace, item: dict, use_llm: bool, max_calls: int) -> tuple[list[dict], str]:
    sig = item["sig"]
    results, notes, seen = [], "", set()

    def run_tool(name, args, by):
        key = (name, json.dumps(args, sort_keys=True))
        if key in seen:
            return {"error": "already called with these arguments; use the earlier result"}
        seen.add(key)
        res = tools.call(con, name, args)
        results.append({"name": name, "args": args, "by": by, "result": res})
        tr.event("tool", issue=sig["id"], name=name, args=args, by=by, error=res.get("error"))
        return res

    if use_llm:
        hint = f" Suggested checks: {', '.join(item['checks'])}." if item["checks"] else ""
        msgs = [{"role": "system", "content": INVESTIGATE_PROMPT.format(n=max_calls)},
                {"role": "user", "content": "Issue: " + json.dumps(_compact(sig), ensure_ascii=False)
                 + f"\nEntity key: {sig['entity']['key']} ({sig['entity']['kind']})." + hint}]
        for _ in range(max_calls + 1):
            res = llm.chat(msgs, tools=tools.SCHEMAS)
            msg = res["message"]
            calls = msg.get("tool_calls") or []
            tr.event("llm", purpose="investigate", issue=sig["id"], seconds=res["seconds"],
                     tool_calls=[c["function"]["name"] for c in calls],
                     **({"recovered_from_text": True} if msg.get("recovered_from_text") else {}))
            msgs.append({"role": "assistant", "content": msg.get("content", ""),
                         "tool_calls": [{"function": c["function"]} for c in calls]})
            if not calls:
                notes = (msg.get("content") or "").strip()
                break
            for c in calls:
                if len(results) >= max_calls:
                    out = {"error": "tool call limit reached; write your notes now"}
                else:
                    out = run_tool(c["function"]["name"], c["function"].get("arguments") or {}, "llm")
                msgs.append({"role": "tool", "tool_name": c["function"]["name"],
                             "content": json.dumps(out, ensure_ascii=False, default=str)[:3000]})
    # Make sure the core evidence exists even if the model skipped it.
    for name, args in templates.default_plan(sig):
        if not any(r["name"] == name and "error" not in r["result"] for r in results):
            run_tool(name, args, "template")
    return results, notes


WRITE_PROMPT = """You write short, neutral findings about Bengaluru public spending for ordinary residents.
Explain clearly what the rules flagged and why a resident might want to look closer.
Rules:
- Use ONLY the numbers in FACTS, written exactly as they appear there. Do not calculate new numbers.
- Plain English, no jargon. Do not accuse any person or company of wrongdoing,
  and do not suggest fraud or unfairness. Describe the pattern only.
- Keep each fact's time period as stated; do not mix periods.
Reply with JSON only, with these keys:
 "title": at most 12 words, naming the ward or budget head,
 "what_happened": 2-3 sentences,
 "why_it_matters": 1-2 sentences,
 "ordinary_explanations": 2-3 short legitimate reasons this could happen,
 "questions_to_ask": 2 short questions a resident could ask the corporation"""

TEXT_KEYS = ["title", "what_happened", "why_it_matters"]


def _texts(d: dict) -> list[str]:
    return [str(d.get(k, "")) for k in TEXT_KEYS] + [str(x) for x in d.get("ordinary_explanations", [])] \
        + [str(x) for x in d.get("questions_to_ask", [])]


def _valid_shape(d) -> bool:
    return isinstance(d, dict) and all(isinstance(d.get(k), str) and d.get(k) for k in TEXT_KEYS) \
        and isinstance(d.get("ordinary_explanations"), list) and isinstance(d.get("questions_to_ask"), list)


def write_and_verify(tr: Trace, sig: dict, results: list[dict], use_llm: bool) -> dict:
    fact_list = templates.facts(sig, results)
    evidence = {"metrics": sig["metrics"], "bills": sig["sample_bills"], "facts": fact_list,
                "tools": [r["result"] for r in results], "entity": sig["entity"]}
    if use_llm:
        msgs = [{"role": "system", "content": WRITE_PROMPT},
                {"role": "user", "content": f"Subject: {sig['entity']['label']}\n"
                 + "Automatic rules flagged this because "
                 + templates.FLAGGED_BECAUSE[sig["type"]] + "\nFACTS:\n- " + "\n- ".join(fact_list)}]
        for attempt in (1, 2, 3):
            parsed, res = llm.chat_json(msgs, WRITE_SCHEMA)
            tr.event("llm", purpose="write", issue=sig["id"], attempt=attempt, seconds=res["seconds"],
                     output=res["message"].get("content", "")[:1500])
            if not _valid_shape(parsed):
                tr.event("verify", issue=sig["id"], attempt=attempt, ok=False, reason="bad JSON shape")
                msgs += [{"role": "assistant", "content": res["message"].get("content", "")},
                         {"role": "user", "content": "Return JSON with exactly the keys listed, all filled in."}]
                continue
            bad = verify.check(_texts(parsed), evidence)
            named = verify.mentions_entity([parsed["title"], parsed["what_happened"]], sig["entity"])
            loaded = verify.insinuations(_texts(parsed))
            ok = not bad and named and not loaded
            tr.event("verify", issue=sig["id"], attempt=attempt, ok=ok,
                     unsupported_numbers=bad, names_entity=named, insinuating_words=loaded)
            if ok:
                return {**parsed, "writer": f"ollama:{llm.MODEL}", "evidence": evidence}
            problems = []
            if bad:
                problems.append(f"These numbers are not in FACTS: {', '.join(bad)}. Use only numbers from FACTS, exactly as written.")
            if not named:
                problems.append(f"The title and what_happened must name \"{sig['entity']['label']}\".")
            if loaded:
                problems.append(f"Remove these words, which suggest wrongdoing: {', '.join(loaded)}. "
                                "Describe the pattern neutrally and say what a resident could check.")
            msgs += [{"role": "assistant", "content": res["message"].get("content", "")},
                     {"role": "user", "content": " ".join(problems) + " Rewrite the JSON."}]
    draft = templates.write(sig, fact_list)
    bad = verify.check(_texts(draft), evidence)
    loaded = verify.insinuations(_texts(draft))
    tr.event("verify", issue=sig["id"], attempt="template", ok=not bad and not loaded,
             unsupported_numbers=bad, insinuating_words=loaded)
    writer = "template" if not use_llm else "template (LLM drafts failed verification)"
    return {**draft, "writer": writer, "evidence": evidence, "verified": not bad and not loaded}


def _clean(tr: Trace, sig: dict, label: str, text: str, evidence) -> str:
    """Return text if it passes the number and wording checks, else an empty string."""
    if not text:
        return ""
    bad, loaded = verify.check([text], evidence), verify.insinuations([text])
    if bad or loaded:
        tr.event("note", text=f"hid {label} for {sig['id']}: unsupported numbers {bad}, words {loaded}")
        return ""
    return text


def publish(tr: Trace, findings: list[dict]) -> int:
    tr.step("publish")
    old = json.loads(FINDINGS.read_text()).get("findings", []) if FINDINGS.exists() else []
    new_ids = {f["id"] for f in findings}
    merged = findings + [f for f in old if f["id"] not in new_ids]
    merged.sort(key=lambda f: (-f.get("score", 0)))
    FINDINGS.write_text(json.dumps({"updated": _now(), "latest_run": tr.run_id, "findings": merged},
                                   ensure_ascii=False, indent=1, default=str))
    STATE.write_text(json.dumps({"saved": _now(), "bill_ids": tr._snapshot}))
    tr.data["published"] = len(findings)
    tr.done(published=len(findings), total_findings=len(merged))
    return len(findings)


# ---- entry point -------------------------------------------------------------------------------

def run(full: bool = False, max_issues: int = 5, max_calls: int = 6) -> dict:
    use_llm, reason = llm.available()
    tr = Trace(mode=reason if use_llm else f"template ({reason})")
    print(f"agent: run {tr.run_id}, mode = {tr.data['mode']}")
    con = db.connect()
    touched = detect(con, tr, full)
    candidates = scan(con, tr, touched)
    findings = []
    if candidates:
        chosen = plan(tr, candidates, use_llm, max_issues)
        tr.step("investigate")
        investigated = []
        for item in chosen:
            try:
                results, notes = investigate(con, tr, item, use_llm, max_calls)
            except llm.LLMUnavailable as e:
                tr.event("note", text=f"LLM failed ({e}); using template investigation")
                results, notes = investigate(con, tr, item, False, max_calls)
            investigated.append((item, results, notes))
        tr.done(issues=len(investigated), tool_calls=sum(len(r) for _, r, _ in investigated))
        tr.step("write + verify")
        for item, results, notes in investigated:
            sig = item["sig"]
            try:
                w = write_and_verify(tr, sig, results, use_llm)
            except llm.LLMUnavailable as e:
                tr.event("note", text=f"LLM failed ({e}); using template text")
                w = write_and_verify(tr, sig, results, False)
            if w.get("verified") is False:
                tr.event("note", text=f"dropped {sig['id']}: template text failed verification")
                continue
            findings.append({
                "id": sig["id"], "type": sig["type"], "entity": sig["entity"], "score": sig["score"],
                "metrics": sig["metrics"], "run_id": tr.run_id, "generated": _now(), "verified": True,
                "writer": w["writer"], "plan_reason": _clean(tr, sig, "plan reason", item["reason"], w["evidence"]),
                "investigator_notes": _clean(tr, sig, "investigator notes", notes, w["evidence"]),
                **{k: w[k] for k in TEXT_KEYS + ["ordinary_explanations", "questions_to_ask"]},
                "evidence": {"facts": w["evidence"]["facts"], "bills": sig["sample_bills"],
                             "tool_calls": [{"name": r["name"], "args": r["args"], "by": r["by"]} for r in results]},
                "sources": [{"label": "Payments dataset (Vonter/blr-municipal-accounts)", "url": db.PAYMENTS_DATASET},
                            {"label": "BBMP Works Bill portal (search by bill ID)", "url": db.WORKS_BILL_PORTAL}],
            })
        writers = [f["writer"] for f in findings]
        tr.done(written=len(findings), by_writer={w: writers.count(w) for w in set(writers)})
    else:
        tr.event("note", text="no new candidate issues since the last run")
    publish(tr, findings)
    tr.save()
    return tr.data
