/* FlowPilot front-end: every action calls the Flask API. */
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = n => Number(n || 0).toLocaleString();

async function api(url, opts = {}) {
  let res;
  try { res = await fetch(url, opts); } catch { throw new Error("Cannot reach the server. Check that FlowPilot is running."); }
  let data = null; try { data = await res.json(); } catch { /* non-JSON */ }
  if (!res.ok) throw new Error((data && data.error) || `Request failed (${res.status})`);
  return data;
}
const send = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
function toast(msg, type = "") {
  const t = document.createElement("div"); t.className = "toast " + type; t.textContent = msg;
  $("#toasts").append(t); setTimeout(() => t.remove(), 4000);
}
const statusKey = s => (s || "").split(" ")[0];
const badge = (t, k) => `<span class="badge b-${esc(k || statusKey(t))}">${esc(t)}</span>`;
const fileLink = a => `<a href="/analysis/${a.id}">${esc(a.filename)}</a>`;
const reviewState = e => e.status === "Resolved" ? "Resolved" : (e.decision !== "None" ? e.decision : "Pending");
const charts = {};
function chart(id, cfg) {
  if (typeof Chart === "undefined") { $("#" + id).parentElement.innerHTML = '<p class="muted">Charts need Chart.js (internet access to load it).</p>'; return; }
  charts[id]?.destroy(); charts[id] = new Chart($("#" + id), cfg);
}
const palette = { High: "#dc2626", Medium: "#f59e0b", Low: "#60a5fa" };

/* ---------- Dashboard ---------- */
async function initDashboard() {
  const s = await api("/api/stats");
  $("#sFiles").textContent = num(s.files); $("#sRecords").textContent = num(s.records);
  $("#sValid").textContent = num(s.valid); $("#sExc").textContent = num(s.exceptions);
  $("#recent").innerHTML = s.recent.length ? s.recent.map(a => `<tr><td>${fileLink(a)}</td><td>${esc(a.analyzed_at)}</td><td>${num(a.total_records)}</td>
    <td>${num(a.exceptions_count)}</td><td>${badge(a.overall_status)}</td><td><a href="/analysis/${a.id}">Open</a></td></tr>`).join("")
    : `<tr><td colspan="6" class="muted">No analyses yet. <a href="/upload">Upload a spreadsheet</a> to get started.</td></tr>`;
  const opts = { maintainAspectRatio: false, plugins: { legend: { position: "bottom" } } };
  chart("trendChart", { type: "bar", data: { labels: s.trend.map(t => t.filename.slice(0, 16)), datasets: [
    { label: "Valid", data: s.trend.map(t => t.valid), backgroundColor: "#1d4ed8" }, { label: "Exceptions", data: s.trend.map(t => t.exceptions), backgroundColor: "#f59e0b" }] },
    options: { ...opts, scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true } } } });
  chart("sevChart", { type: "doughnut", data: { labels: Object.keys(s.severity), datasets: [{ data: Object.values(s.severity), backgroundColor: Object.keys(s.severity).map(k => palette[k]) }] }, options: opts });
  chart("revChart", { type: "doughnut", data: { labels: Object.keys(s.review), datasets: [{ data: Object.values(s.review), backgroundColor: ["#93c5fd", "#16a34a", "#dc2626", "#1d4ed8"] }] }, options: opts });
}

/* ---------- Upload ---------- */
function initUpload() {
  const dz = $("#dropzone"), input = $("#fileInput"), err = $("#uploadError");
  let token = null, filename = "";
  const showErr = m => { err.textContent = m; err.hidden = !m; };
  async function handle(file) {
    showErr(""); $("#previewCard").hidden = true;
    if (!file) return showErr("No file selected.");
    if (!/\.(csv|xlsx|xlsm)$/i.test(file.name)) return showErr("Unsupported file type. Upload a .csv, .xlsx or .xlsm file.");
    if (file.size === 0) return showErr("The file is empty.");
    if (file.size > 5 * 1024 * 1024) return showErr("File is too large. The limit is 5 MB.");
    const fd = new FormData(); fd.append("file", file);
    try {
      const d = await api("/api/preview", { method: "POST", body: fd });
      token = d.token; filename = d.filename;
      $("#pvName").textContent = d.filename;
      $("#pvMeta").textContent = `${num(d.total_rows)} rows · ${d.total_columns} columns · showing first ${d.rows.length} rows`;
      $("#pvHead").innerHTML = "<tr>" + d.columns.map(c => `<th>${esc(c)}</th>`).join("") + "</tr>";
      $("#pvBody").innerHTML = d.rows.map(r => "<tr>" + r.map(v => `<td>${esc(v)}</td>`).join("") + "</tr>").join("");
      $("#previewCard").hidden = false;
    } catch (e) { showErr(e.message); }
  }
  dz.onclick = () => input.click();
  dz.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } };
  input.onchange = () => handle(input.files[0]);
  ["dragenter", "dragover"].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.add("over"); }));
  ["dragleave", "drop"].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove("over"); }));
  dz.addEventListener("drop", e => handle(e.dataTransfer.files[0]));
  $("#analyzeBtn").onclick = async ev => {
    const btn = ev.target; btn.disabled = true; btn.textContent = "Analyzing…"; showErr("");
    try {
      const d = await api("/api/analyze", send("POST", { token, filename }));
      location.href = "/analysis/" + d.analysis_id;
    } catch (e) { showErr(e.message); btn.disabled = false; btn.textContent = "Analyze spreadsheet"; }
  };
}

/* ---------- Analysis + human review ---------- */
function initAnalysis() {
  const id = document.body.dataset.analysisId; let data;
  const f = { q: "", sev: "", st: "" };
  const load = async () => { try { data = await api(`/api/analysis/${id}`); render(); } catch (e) { const b = $("#loadError"); b.textContent = e.message; b.hidden = false; } };
  function render() {
    const d = data, locked = d.finalized;
    $("#head").innerHTML = `<div class="row-between"><div><h2>${esc(d.filename)}</h2><p class="muted">Analyzed ${esc(d.analyzed_at)} · ${locked ? "Finalized " + esc(d.finalized_at) : "Draft – awaiting human review"}</p></div>
      <div>${badge(d.overall_status)} ${locked ? badge("Finalized", "Final") : ""}</div></div>
      <p>${esc(d.status_note)}</p>${d.ai_error ? `<p class="hint">${esc(d.ai_error)}</p>` : `<p class="hint">Note written by: ${d.note_source === "ai" ? "AI assistant" : "built-in generator"}</p>`}`;
    $("#summary").innerHTML = [["Total records", d.total_records, ""], ["Valid records", d.valid_records, ""], ["Exceptions", d.exceptions_count, "warn"],
      ["High severity", d.exceptions.filter(e => e.severity === "High").length, "warn"]].map(([l, v, c]) => `<div class="card stat ${c}"><span>${l}</span><strong>${num(v)}</strong></div>`).join("");
    $("#obs").innerHTML = d.observations.map(o => `<li>${esc(o)}</li>`).join("");
    $("#acts").innerHTML = d.recommended_actions.map(o => `<li>${esc(o)}</li>`).join("");
    renderRows();
    const open = d.exceptions.filter(e => reviewState(e) === "Pending").length;
    $("#finalCard").innerHTML = locked
      ? `<h2>Report finalized</h2><p>${esc(d.final_comment || "No final comment.")}</p><a class="btn primary" href="/report/${d.id}.pdf">Download PDF</a> <a class="btn" href="/report/${d.id}.csv">Download CSV</a>`
      : `<h2>Finalize report</h2><p class="muted">${open ? open + " exception(s) still need a decision." : "All exceptions reviewed."} Finalizing locks the review; nothing is published or shared automatically.</p>
         <textarea id="finalComment" placeholder="Final comment (optional)" maxlength="1000"></textarea><p><button class="btn primary" id="finalBtn">Finalize report</button>
         <a class="btn" href="/report/${d.id}.pdf">Draft PDF</a> <a class="btn" href="/report/${d.id}.csv">Draft CSV</a></p>`;
  }
  function renderRows() {
    const q = f.q.toLowerCase();
    const list = data.exceptions.filter(e => (!f.sev || e.severity === f.sev) && (!f.st || reviewState(e) === f.st) &&
      (!q || `${e.row} ${e.issue} ${e.column || ""} ${e.explanation} ${e.comment} ${Object.values(e.record).join(" ")}`.toLowerCase().includes(q)));
    $("#exBody").innerHTML = list.length ? list.map(e => {
      const st = reviewState(e), lock = data.finalized ? "disabled" : "";
      const rec = Object.keys(e.record).length ? Object.entries(e.record).map(([k, v]) => `<b>${esc(k)}:</b> ${esc(v) || "∅"}`).join(" · ") : "Header row";
      return `<tr class="sev-${e.severity} ${st === "Resolved" ? "done" : ""}" data-id="${e.id}"><td>${e.row}</td><td>${badge(e.severity)}</td>
        <td><strong>${esc(e.issue)}</strong><div class="muted">${esc(e.explanation)}</div><div class="hint">Suggestion: ${esc(e.suggestion)}</div></td>
        <td class="rec">${rec}</td><td>${badge(st)}</td>
        <td><div class="acts"><button class="btn sm" data-a="approve" ${lock}>${e.decision === "Approved" ? "Undo approve" : "Approve"}</button>
        <button class="btn sm danger" data-a="reject" ${lock}>${e.decision === "Rejected" ? "Undo reject" : "Reject"}</button>
        <button class="btn sm" data-a="resolve" ${lock}>${e.status === "Resolved" ? "Reopen" : "Resolve"}</button></div>
        <input class="cm" placeholder="Add comment" value="${esc(e.comment)}" maxlength="1000" ${lock}> <button class="btn sm" data-a="comment" ${lock}>Save</button></td></tr>`;
    }).join("") : `<tr><td colspan="6" class="muted">${data.exceptions.length ? "No exceptions match your filters." : "No exceptions found. All records passed validation."}</td></tr>`;
  }
  async function patch(eid, body) {
    try { const upd = await api(`/api/analysis/${id}/exceptions/${eid}`, send("PATCH", body)); const i = data.exceptions.findIndex(e => e.id === eid); data.exceptions[i] = upd; render(); }
    catch (e) { toast(e.message, "error"); }
  }
  $("#exBody").addEventListener("click", ev => {
    const b = ev.target.closest("button[data-a]"); if (!b) return;
    const tr = b.closest("tr"), eid = +tr.dataset.id, e = data.exceptions.find(x => x.id === eid);
    ({ approve: () => patch(eid, { decision: e.decision === "Approved" ? "None" : "Approved" }),
       reject: () => patch(eid, { decision: e.decision === "Rejected" ? "None" : "Rejected" }),
       resolve: () => patch(eid, { status: e.status === "Resolved" ? "Pending" : "Resolved" }),
       comment: () => patch(eid, { comment: tr.querySelector(".cm").value }) })[b.dataset.a]();
  });
  $("#fq").oninput = e => { f.q = e.target.value; renderRows(); };
  $("#fsev").onchange = e => { f.sev = e.target.value; renderRows(); };
  $("#fst").onchange = e => { f.st = e.target.value; renderRows(); };
  document.addEventListener("click", async ev => {
    if (ev.target.id !== "finalBtn") return;
    try { await api(`/api/analysis/${id}/finalize`, send("POST", { comment: $("#finalComment").value })); toast("Report finalized."); load(); }
    catch (e) { toast(e.message, "error"); }
  });
  load();
}

/* ---------- History & Reports ---------- */
async function initList(kind) {
  const list = await api("/api/analyses"), body = $("#rows");
  if (!list.length) { body.innerHTML = `<tr><td colspan="7" class="muted">Nothing here yet. <a href="/upload">Analyze a spreadsheet</a>.</td></tr>`; return; }
  body.innerHTML = list.map(a => kind === "history"
    ? `<tr><td>${fileLink(a)}</td><td>${esc(a.analyzed_at)}</td><td>${num(a.total_records)}</td><td>${num(a.valid_records)}</td><td>${num(a.exceptions_count)}</td><td>${badge(a.overall_status)}</td>
       <td><a href="/analysis/${a.id}">Open</a> · <a href="#" data-del="${a.id}">Delete</a></td></tr>`
    : `<tr><td>${fileLink(a)}</td><td>${esc(a.analyzed_at)}</td><td>${badge(a.overall_status)}</td>
       <td>${a.finalized ? badge("Finalized", "Final") : badge(a.open_count + " open", "Pending")}</td>
       <td><a href="/report/${a.id}.pdf">PDF</a> · <a href="/report/${a.id}.csv">CSV</a>${a.finalized ? "" : ' <span class="muted">(draft)</span>'}</td></tr>`).join("");
  body.onclick = async ev => {
    const id = ev.target.dataset.del; if (!id) return; ev.preventDefault();
    if (!confirm("Delete this analysis and its review data?")) return;
    try { await api("/api/analysis/" + id, { method: "DELETE" }); toast("Analysis deleted."); initList(kind); } catch (e) { toast(e.message, "error"); }
  };
}

document.addEventListener("DOMContentLoaded", () => {
  $("#menuBtn")?.addEventListener("click", () => $("#sidebar").classList.toggle("open"));
  const page = document.body.dataset.page;
  const run = { dashboard: initDashboard, upload: initUpload, analysis: initAnalysis, history: () => initList("history"), reports: () => initList("reports") }[page];
  if (run) Promise.resolve(run()).catch(e => toast(e.message, "error"));
});
