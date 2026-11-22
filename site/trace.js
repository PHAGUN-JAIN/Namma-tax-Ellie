// Agent run trace view: a plain-language timeline, a story per issue, and the raw log.
// Uses helpers defined in app.js (D, app, esc, num, load, show, TYPE).
const STEP_LABEL = { detect: "Detect", scan: "Scan", plan: "Plan", investigate: "Investigate", "write + verify": "Write and verify", publish: "Publish" };
const TOOL_LABEL = { query_payments: "looked up payments", head_summary: "pulled the budget head summary",
  ward_summary: "pulled the ward summary", contractor_summary: "checked the contractor's city-wide payments", tenders_for: "searched tenders" };
const ID_TYPE = { spike: "spike", rush: "year_end_rush", repeat: "repeat_works", concentration: "concentration", overspend: "overspend" };
const plural = (n, w, many = w + "s") => `${n} ${n === 1 ? w : many}`;

// One plain-English sentence per step, built from the step summary.
function stepSentence(s) {
  const m = s.summary || {};
  switch (s.step) {
    case "detect":
      if (m.first_run) return `First run: treated all ${num(m.payments_this_fy)} payments this year as new.`;
      return m.new_payments ? `Found ${plural(m.new_payments, "new payment")} since the last run.` : "No new payments since the last run.";
    case "scan": {
      const types = Object.entries(m.by_type || {}).map(([k, v]) => `${v} ${(TYPE[k] || k).toLowerCase()}`).join(", ");
      if (!m.candidates?.length) return `Rules flagged ${plural(m.signals_found, "possible issue")}, but none involve new payments. Nothing to investigate.`;
      return `Rules flagged ${plural(m.eligible, "possible issue")} (${types}) and shortlisted the top ${m.candidates.length}.`;
    }
    case "plan": {
      const chosen = m.chosen || [];
      const byModel = chosen.filter((c) => !c.reason.startsWith("added by score")).length;
      return `Chose ${plural(chosen.length, "issue")} to investigate: ${byModel} picked by the model, ${chosen.length - byModel} added by score.`;
    }
    case "investigate": return `Ran ${plural(m.tool_calls, "data query", "data queries")} across ${plural(m.issues, "issue")}.`;
    case "write + verify": {
      const rejected = s.events.filter((e) => e.kind === "verify" && !e.ok).length;
      return `Wrote ${plural(m.written, "finding")}. ` +
        (rejected ? `The checker rejected ${plural(rejected, "draft")}, which the model then rewrote.` : "Every draft passed the checks first time.");
    }
    case "publish": return `Published ${plural(m.published, "finding")}. The site now has ${m.total_findings} in total.`;
  }
  return "";
}

function rejection(e) {
  const why = [];
  if (e.unsupported_numbers?.length) why.push(`used numbers not found in the data (${e.unsupported_numbers.join(", ")})`);
  if (e.insinuating_words?.length) why.push(`used wording that suggests wrongdoing (“${e.insinuating_words.join("”, “")}”)`);
  if (e.names_entity === false) why.push("didn't name the ward or budget head");
  if (e.reason) why.push(e.reason);
  return why.join("; ");
}

// Per-issue story: why it was picked, what was checked, how the write-up went.
function issueStories(t) {
  const chosen = t.steps.find((s) => s.step === "plan")?.summary?.chosen || [];
  const events = t.steps.flatMap((s) => s.events);
  const findingsById = Object.fromEntries((D.findings.findings || []).map((f) => [f.id, f]));
  return chosen.map((c, i) => {
    const ev = events.filter((e) => e.issue === c.id);
    const tools = ev.filter((e) => e.kind === "tool");
    const checks = ev.filter((e) => e.kind === "verify");
    const last = checks[checks.length - 1];
    const f = findingsById[c.id];
    const type = ID_TYPE[c.id.split(":")[0]];
    const lines = [];
    lines.push(`<li><b>Why:</b> ${c.reason.startsWith("added by score") ? "high score from the rules" : "the model said “" + esc(c.reason) + "”"}</li>`);
    if (tools.length) {
      lines.push(`<li><b>Checked:</b> ${tools.map((x) => `${x.by === "llm" ? "the agent" : "a baseline check"} ${TOOL_LABEL[x.name] || x.name}` +
        (x.error ? ` <span class="muted">(no result)</span>` : "")).join("; ")}</li>`);
    }
    checks.filter((v) => !v.ok).forEach((v) => lines.push(`<li>❌ <b>Draft ${esc(v.attempt)} rejected:</b> it ${esc(rejection(v))}</li>`));
    if (last?.ok) {
      const who = last.attempt === "template" ? "Fallback text" : `Draft ${last.attempt}`;
      const link = f ? ` → <a href="#" onclick="openFinding('${esc(c.id)}');return false">“${esc(f.title)}”</a>` : "";
      lines.push(`<li>✅ <b>${who} passed</b> the number and wording checks${link}</li>`);
    } else if (last) {
      lines.push(`<li>⛔ <b>Not published:</b> no draft passed the checks.</li>`);
    }
    return `<div class="story"><span class="badge t">${TYPE[type] || ""}</span> <b>${i + 1}. ${esc(f?.entity?.label || c.id)}</b><ul>${lines.join("")}</ul></div>`;
  }).join("");
}

function openFinding(id) {
  show("findings");
  const el = document.querySelector(`[data-fid="${CSS.escape(id)}"]`);
  if (el) { el.querySelector("details").open = true; el.scrollIntoView(); }
}

function rawEvent(e) {
  if (e.kind === "tool") return `🔧 ${e.by === "llm" ? "agent" : "baseline"} called ${e.name}(${JSON.stringify(e.args)})${e.error ? "  ✗ " + e.error : ""}`;
  if (e.kind === "llm") return `🧠 LLM ${e.purpose}${e.issue ? " · " + e.issue : ""}${e.attempt ? " · attempt " + e.attempt : ""} (${e.seconds}s)` +
    (e.tool_calls ? " → " + (e.tool_calls.join(", ") || "done") : "") + (e.recovered_from_text ? " [tool call parsed from text]" : "");
  if (e.kind === "verify") return `${e.ok ? "✅" : "❌"} verify ${e.issue} attempt ${e.attempt}${rejection(e) ? " · " + rejection(e) : ""}`;
  return `📝 ${e.text}`;
}

async function run(id) {
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("on", b.dataset.tab === "runs"));
  const t = await load(`agent_runs/${id}`, null);
  if (!t) { app.innerHTML = `<p>Run ${esc(id)} not found.</p>`; return; }
  const secs = Math.round(t.steps.reduce((a, s) => a + (s.seconds || 0), 0));
  const model = t.mode.startsWith("ollama:") ? `Model: ${esc(t.mode.slice(7))}, running locally` : esc(t.mode);
  const nEvents = t.steps.reduce((a, s) => a + s.events.length, 0);
  app.innerHTML = `<p><a href="#" onclick="show('runs');return false">← All runs</a></p>
    <div class="panel"><h2>Run ${esc(t.run_id)}</h2>
      <p class="small muted">${model} · ${plural(t.llm_calls, "model call")} · ${secs} seconds</p>
      <ol class="timeline">${t.steps.map((s) => `<li><b>${STEP_LABEL[s.step] || esc(s.step)}</b>
        <span class="muted small">${s.seconds}s</span><br>${esc(stepSentence(s))}</li>`).join("")}</ol></div>
    ${t.steps.some((s) => s.step === "plan") ? `<div class="panel"><h2>What happened to each issue</h2>${issueStories(t)}</div>` : ""}
    <div class="panel"><details><summary>Full technical log (${nEvents} events)</summary>
      ${t.steps.map((s, i) => `<div class="step"><b>${i + 1}. ${esc(s.step)}</b> <span class="muted small">${s.seconds}s</span>
        <div class="ev">${esc(JSON.stringify(s.summary))}</div>
        ${s.events.length ? `<div class="ev">${esc(s.events.map(rawEvent).join("\n"))}</div>` : ""}</div>`).join("")}
    </details></div>`;
}
