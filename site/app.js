// Namma Tax Ellie (BOB) static site. Reads precomputed JSON from ./data and renders tabs. No build step.
const D = {};
const app = document.getElementById("app");
let chart;

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const cr = (rupees) => rupees == null ? "–" : "₹" + (rupees / 1e7).toLocaleString("en-IN", { maximumFractionDigits: 1, minimumFractionDigits: 1 }) + " cr";
const crv = (crore) => crore == null ? "–" : "₹" + Number(crore).toLocaleString("en-IN", { maximumFractionDigits: 2 }) + " cr";
const pct = (x) => x == null ? "–" : (100 * x).toFixed(1) + "%";
const num = (x) => Number(x).toLocaleString("en-IN");

async function load(name, fallback) {
  try { const r = await fetch(`data/${name}.json`); if (!r.ok) throw r.status; return await r.json(); }
  catch { return fallback; }
}

// Category charts (departments) are horizontal; monthly charts are vertical.
function bar(canvasId, labels, values, label) {
  if (chart) chart.destroy();
  const monthly = /^\d{4}-\d{2}$/.test(labels[0] || "");
  const valueAxis = monthly ? "y" : "x";
  chart = new Chart(document.getElementById(canvasId), {
    type: "bar",
    data: { labels, datasets: [{ label, data: values.map((v) => v / 1e7), backgroundColor: "#0b6e4f" }] },
    options: { indexAxis: monthly ? "x" : "y", plugins: { legend: { display: false } },
      scales: { [valueAxis]: { title: { display: true, text: "₹ crore" } } } },
  });
}

// ---------- tabs ----------

function overview() {
  const s = D.summary;
  const f = D.findings.findings || [];
  app.innerHTML = `
    <div class="cards">
      <div class="card"><div class="v">${cr(s.paid_gross)}</div><div class="l">works payments, FY ${s.fy} so far</div></div>
      <div class="card"><div class="v">${num(s.payments)}</div><div class="l">bills paid, through ${s.data_through}</div></div>
      <div class="card"><div class="v">${pct(s.citywide_share)}</div><div class="l">booked to city-wide units, not a ward</div></div>
      <div class="card"><div class="v">${s.budgeted ? cr(s.budgeted) : "Not loaded"}</div><div class="l">budgeted (${s.heads_with_budget || 0} heads matched)</div></div>
    </div>
    <div class="panel"><h2>Where the money went, by department</h2><canvas id="c1"></canvas>
      <p class="small muted">Departments are assigned by keyword rules on the budget head and paying office. "Grants & Ward Works" are multi-purpose grants (e.g. Amruth Nagarothana, Mayor's and Minister's discretionary grants).</p></div>
    <div class="panel"><h2>Latest findings from the Spending Auditor agent</h2>
      ${f.slice(0, 3).map(findingCard).join("") || '<p class="muted">No findings yet. Run the pipeline.</p>'}
      <p><a href="#" onclick="show('findings');return false">All findings →</a></p></div>
    ${budgetNote()}`;
  bar("c1", D.departments.map((d) => d.department), D.departments.map((d) => d.paid), "Paid");
}

function budgetNote() {
  if (D.summary.budgeted) return "";
  return `<div class="note">Budget figures aren't loaded yet. Payments are shown on their own until the corporations' budget books are entered in <code>pipeline/ref/budget.csv</code>. Payments already carry budget head codes, so they'll be matched exactly once budgets are added.</div>`;
}

function departments(sel) {
  const ds = D.departments;
  const d = ds.find((x) => x.department === sel) || ds[0];
  app.innerHTML = `
    <div class="panel"><h2>Departments, FY ${D.summary.fy}</h2>
      <table><tr><th>Department</th><th class="n">Budgeted</th><th class="n">Paid</th><th class="n">Used</th><th class="n">Bills</th><th class="n">Budget heads</th></tr>
      ${ds.map((x) => `<tr class="click" onclick="departments('${esc(x.department)}')" ${x === d ? 'style="background:#eef6f2"' : ""}>
        <td>${esc(x.department)}</td><td class="n">${cr(x.budgeted)}</td><td class="n">${cr(x.paid)}</td>
        <td class="n">${x.budgeted ? pct(x.paid / x.budgeted) : "–"}</td><td class="n">${num(x.payments)}</td><td class="n">${x.heads}</td></tr>`).join("")}
      </table></div>
    <div class="panel"><h2>${esc(d.department)}: payments by month</h2><canvas id="c2"></canvas>
      <h3>Largest budget heads</h3>
      <table><tr><th>Code</th><th>Budget head</th><th class="n">Budgeted</th><th class="n">Paid</th></tr>
      ${d.top_heads.map((h) => { const full = D.heads.find((x) => x.code === h.code) || {};
        return `<tr><td>${esc(h.code)}</td><td>${esc(h.name)}</td><td class="n">${cr(full.budgeted)}</td><td class="n">${cr(h.paid)}</td></tr>`; }).join("")}
      </table></div>`;
  bar("c2", d.monthly.map((m) => m.m), d.monthly.map((m) => m.paid), "Paid");
}

function wards(query = "") {
  const q = query.trim().toLowerCase();
  const list = D.wards.filter((w) => !q || w.name?.toLowerCase().includes(q) || String(w.number) === q).slice(0, 40);
  app.innerHTML = `
    <div class="panel"><h2>Find your ward</h2>
      <input type="search" id="wq" placeholder="Ward name or number, e.g. Koramangala" value="${esc(query)}">
      <p class="small muted">Ward names and numbers are as recorded in the payment data, which still uses the old BBMP ward schemes (198, 225 or 243 wards). Mapping to the new 369 GBA wards is planned.</p>
      <table><tr><th>Ward</th><th>Scheme</th><th>Office area</th><th class="n">Paid</th><th class="n">Bills</th><th class="n">Contractors</th></tr>
      ${list.map((w) => `<tr class="click" onclick="ward('${esc(w.key)}')"><td>${esc(w.name)} <span class="muted">#${w.number}</span></td>
        <td>${w.scheme}</td><td>${esc(w.office_area)}</td><td class="n">${cr(w.paid)}</td><td class="n">${w.payments}</td><td class="n">${w.contractors}</td></tr>`).join("")}
      </table>${list.length === 40 ? '<p class="small muted">Showing the first 40. Type to narrow down.</p>' : ""}</div>
    <div class="panel"><h2>City-wide spending (not counted in any ward)</h2>
      <p class="small">${cr(D.summary.citywide_paid)} (${pct(D.summary.citywide_share)}) of this year's payments were booked to city-wide units. This money may benefit your ward, but the records don't say which ward.</p>
      <table><tr><th>Unit</th><th>Department</th><th class="n">Paid</th></tr>
      ${D.citywide.slice(0, 8).map((c) => `<tr><td>${esc(c.unit)}</td><td>${esc(c.department)}</td><td class="n">${cr(c.paid)}</td></tr>`).join("")}</table></div>`;
  const inp = document.getElementById("wq");
  inp.oninput = () => { const v = inp.value; wards(v); const i = document.getElementById("wq"); i.focus(); i.setSelectionRange(v.length, v.length); };
}

function ward(key) {
  const w = D.wards.find((x) => x.key === key);
  const related = (D.findings.findings || []).filter((f) => f.entity.kind === "ward" && f.entity.key === key);
  app.innerHTML = `
    <p><a href="#" onclick="wards();return false">← All wards</a></p>
    <div class="cards">
      <div class="card"><div class="v">${cr(w.paid)}</div><div class="l">paid in ${esc(w.name)}, FY ${D.summary.fy}</div></div>
      <div class="card"><div class="v">${w.payments}</div><div class="l">bills</div></div>
      <div class="card"><div class="v">${w.contractors}</div><div class="l">contractors paid</div></div>
    </div>
    ${related.map(findingCard).join("")}
    <div class="panel"><h2>By department</h2><canvas id="c3"></canvas></div>
    <div class="panel"><h2>Largest payments</h2>
      <table><tr><th>Date</th><th>Work</th><th>Contractor</th><th class="n">Paid</th><th>Bill ID</th></tr>
      ${w.top_works.map((b) => `<tr><td>${b.date}</td><td>${esc(b.work)}</td><td>${esc(b.contractor)}</td><td class="n">${cr(b.paid)}</td><td>${esc(b.bill_id)}</td></tr>`).join("")}
      </table><p class="small muted">Look up a bill ID on the <a href="${D.summary.sources.portal}" target="_blank" rel="noopener">BBMP Works Bill portal</a>.
      Ward: ${esc(w.name)}, number ${w.number} in the ${w.scheme}-ward scheme.</p></div>
    <div class="note">City-wide spending (${cr(D.summary.citywide_paid)} this year) is not included above.</div>`;
  bar("c3", w.by_department.map((d) => d.department), w.by_department.map((d) => d.paid), "Paid");
}

const TYPE = { spike: "Spending spike", year_end_rush: "Year-end rush", overspend: "Over budget",
  repeat_works: "Repeat works", concentration: "One contractor dominates" };

function findingCard(f) {
  return `<div class="panel finding" data-fid="${esc(f.id)}">
    <div><span class="badge t">${TYPE[f.type] || f.type}</span><span class="badge ok">✓ numbers verified</span>
      <span class="badge">${esc(f.writer)}</span></div>
    <h2 style="margin-top:8px">${esc(f.title)}</h2>
    <p>${esc(f.what_happened)}</p><p>${esc(f.why_it_matters)}</p>
    <h3>Ordinary explanations</h3><ul>${f.ordinary_explanations.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
    <h3>Questions you could ask</h3><ul>${f.questions_to_ask.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
    <details><summary>Evidence and how the agent got here</summary>
      <h3>Verified facts</h3><ul>${f.evidence.facts.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
      <h3>Bills</h3><table><tr><th>Bill ID</th><th>Date</th><th>Ward</th><th>Work</th><th>Contractor</th><th class="n">Paid</th></tr>
      ${f.evidence.bills.map((b) => `<tr><td>${esc(b.bill_id)}</td><td>${b.date}</td><td>${esc(b.ward)}</td><td>${esc(b.work)}</td><td>${esc(b.contractor)}</td><td class="n">${crv(b.paid_cr)}</td></tr>`).join("")}</table>
      <h3>Tools called</h3><div class="ev">${f.evidence.tool_calls.map((t) => `${t.by === "llm" ? "agent" : "baseline"} → ${t.name}(${JSON.stringify(t.args)})`).join("\n")}</div>
      ${f.plan_reason ? `<p class="small"><b>Why the planner picked it:</b> ${esc(f.plan_reason)}</p>` : ""}
      <p class="small">Sources: ${f.sources.map((s) => `<a href="${s.url}" target="_blank" rel="noopener">${esc(s.label)}</a>`).join(" · ")} ·
        <a href="#" onclick="run('${f.run_id}');return false">Agent run ${f.run_id}</a></p>
    </details></div>`;
}

function findings() {
  const f = D.findings.findings || [];
  app.innerHTML = `<div class="note" style="margin-bottom:16px"><b>These are patterns, not proof.</b> Automatic rules flag unusual spending; the agent gathers evidence and writes it up.
    Every number in each finding was checked against the data before publishing. Each finding lists ordinary reasons the pattern can happen.</div>
    ${f.map(findingCard).join("") || '<p class="muted">No findings yet.</p>'}`;
}

async function runs() {
  const idx = D.runs;
  app.innerHTML = `<div class="panel"><h2>Spending Auditor runs</h2>
    <p class="small">Each run works through these steps: <b>detect</b> new payments → <b>scan</b> with rules → <b>plan</b> what to investigate (LLM) →
    <b>investigate</b> with data tools (LLM tool calls) → <b>write</b> (LLM) → <b>verify</b> every number → <b>publish</b>.</p>
    <table><tr><th>Run</th><th>Mode</th><th class="n">New payments</th><th class="n">Candidates</th><th class="n">LLM calls</th><th class="n">Published</th></tr>
    ${idx.map((r) => `<tr class="click" onclick="run('${r.run_id}')"><td>${r.run_id}</td><td>${esc(r.mode)}</td><td class="n">${r.new_payments ?? "–"}</td>
      <td class="n">${r.candidates ?? "–"}</td><td class="n">${r.llm_calls}</td><td class="n">${r.published ?? 0}</td></tr>`).join("")}</table></div>`;
}

// run(id), the agent run trace view, lives in trace.js.

function about() {
  const s = D.summary.sources;
  const t = D.tenders;
  const corps = [...new Set(t.map((x) => x.corporation))];
  app.innerHTML = `<div class="panel"><h2>What this is</h2>
    <p>Namma Tax Ellie follows public money in Bengaluru's five GBA city corporations: what was budgeted, and what was paid out for works, by department and by ward.
    A Spending Auditor agent checks new payments for unusual patterns and writes up what it finds, with evidence.</p>
    <h3>Sources</h3><ul>
      <li>Works payments: <a href="${s.payments}">Vonter/blr-municipal-accounts</a>, from the <a href="${s.portal}">BBMP IFMS and Works Bill portals</a>. ODbL.</li>
      <li>Tenders: <a href="${s.tenders}">Vonter/blr-tenders-bids</a>, from KPPP. ODbL. For tender-level analysis see <a href="${s.civictrace}">CivicTrace</a>.</li>
      <li>Budgets: corporation budget books on <a href="https://opencity.in/">OpenCity</a>, entered by hand with page references.</li></ul>
    <h3>Limits you should know</h3><ul>
      <li>Payments cover works bills only. Salaries and running costs aren't included.</li>
      <li>Wards use the old BBMP numbering in the payment records. They're not yet mapped to the 369 GBA wards.</li>
      <li>Payments don't record which corporation paid. Offices are grouped by old BBMP zone, or by corporation where the office name says so.</li>
      <li>Departments are assigned by keyword rules and can be wrong for some budget heads.</li>
      <li>The verifier checks every number in a finding against the data. It does not check wording, so read the evidence.</li>
      <li>Amounts are gross bill amounts, before deductions. Contractor phone numbers and emails are removed.</li></ul>
    <h3>Tenders published this year (context)</h3>
    <table><tr><th>Corporation</th><th class="n">Tenders</th><th class="n">Estimated value</th></tr>
    ${corps.map((c) => { const r = t.filter((x) => x.corporation === c);
      return `<tr><td>${esc(c)}</td><td class="n">${num(r.reduce((a, x) => a + x.tenders, 0))}</td><td class="n">${cr(r.reduce((a, x) => a + (x.estimated || 0), 0))}</td></tr>`; }).join("")}
    </table>
    <p class="small muted">Data built ${D.summary.built_at}. Derived data is published under the ODbL.</p></div>`;
}

const TABS = { overview, departments, wards, findings, runs, about };
function show(tab) {
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  TABS[tab]();
  window.scrollTo(0, 0);
}
document.getElementById("tabs").onclick = (e) => { if (e.target.dataset.tab) show(e.target.dataset.tab); };

(async () => {
  const names = ["summary", "departments", "heads", "wards", "citywide", "tenders"];
  const vals = await Promise.all(names.map((n) => load(n, null)));
  names.forEach((n, i) => (D[n] = vals[i]));
  if (!D.summary) { app.innerHTML = "<p>Data not found. Run <code>uv run run.py</code> in <code>pipeline/</code> first.</p>"; return; }
  D.findings = await load("findings", { findings: [] });
  D.runs = await load("agent_runs/index", []);
  overview();
})();
