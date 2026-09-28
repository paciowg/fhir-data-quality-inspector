const $ = selector => document.querySelector(selector);
const escape = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const pretty = value => `<pre class="json"><code>${escape(JSON.stringify(value, null, 2))}</code></pre>`;
const tone = value => ["pass", "complete", "ready", "completed"].includes(value) ? "good" : ["fail", "failed", "error", "fatal", "not-ready"].includes(value) ? "bad" : ["indeterminate", "incomplete", "warning"].includes(value) ? "warn" : "neutral";
const badge = value => `<span class="badge ${tone(value)}">${escape(value)}</span>`;
let current = null;
let tab = "findings";
let pollToken = 0;
let monitorData = null;
let searchGeneration = 0;
let selectedDocument = null;

function showDocument(context, runId = null) {
  const banner = $("#document-banner");
  banner.hidden = false;
  if (!context) {
    banner.innerHTML = `<span class="eyebrow">RUN ${escape(runId || "")}</span><p>Document context is not available yet for this run.</p>`;
    return;
  }
  const authors = (context.authors || []).map(a => a.name).join("; ") || "Not supplied";
  const authorOrganizations = (context.authorOrganizations || []).map(a => a.name).join("; ") || "Not supplied";
  const values = [["Patient", context.patient?.name], ["Custodian organization", context.organization?.name], ["Author", authors],
    ["Author organization", authorOrganizations], ["DocumentReference ID / version", `${context.documentReferenceId || "Unknown"} / ${context.versionId || "not supplied"}`],
    ["Submitted (last-updated proxy)", context.submittedProxy], ["Document date", context.documentDate], ["Status / document status", `${context.status || "Unknown"} / ${context.docStatus || "not supplied"}`],
    ["Content type", (context.contentTypes || []).join(", ")]];
  banner.innerHTML = `<span class="eyebrow">${runId ? "INSPECTION " + escape(runId) : "SELECTED DOCUMENT"}</span><h2>${escape(context.title || "TOC document")}</h2><dl>${values.map(([label,value]) => `<div><dt>${escape(label)}</dt><dd>${escape(value || "Not supplied")}</dd></div>`).join("")}</dl><p class="small-copy">${escape(context.trust || "Source assertions")} / ${escape(context.source || "")}</p>${!runId && selectedDocument ? '<button id="inspect-selected" class="button primary">Inspect selected document</button>' : ""}`;
  if ($("#inspect-selected")) $("#inspect-selected").onclick = () => guarded(() => start({mode:"selected", searchId:selectedDocument.searchId, documentId:context.documentReferenceId}));
}

function clearWorkspace(resetFilters = true) {
  ++pollToken;
  ++searchGeneration;
  current = null;
  monitorData = null;
  selectedDocument = null;
  for (const id of ["report", "progress", "document-banner"]) $("#" + id).hidden = true;
  $("#document-banner").replaceChildren();
  $("#document-results").replaceChildren();
  $("#search-status").textContent = "";
  $("#search-documents").disabled = false;
  if (resetFilters) $("#document-search").reset();
  window.history.replaceState(null, "", location.pathname);
  setBusy(false);
  notify("Select a document from a new search. Existing inspections continue in the background.");
}

async function searchDocuments(event) {
  event.preventDefault();
  clearWorkspace(false);
  const generation = searchGeneration;
  const filters = Object.fromEntries(new FormData($("#document-search")));
  $("#search-documents").disabled = true;
  $("#search-status").textContent = "Searching the FHIR server...";
  try {
    const result = await api("/api/v1/documents/search", filters);
    if (generation !== searchGeneration) return;
    $("#search-status").textContent = `${result.contexts.length} TOC document(s), newest server update first.`;
    $("#document-results").innerHTML = `<details><summary>FHIR search parameters sent</summary><pre class="search-query">${escape(result.parameters.map(([key,value]) => `${key}=${value}`).join("\n"))}</pre></details>` + result.contexts.map((context,index) => `<article class="document-result"><div><strong>${escape(context.patient?.name || "Patient not supplied")}</strong><p>${escape(context.organization?.name || "Organization not supplied")} / ${(context.authors || []).map(a => escape(a.name)).join("; ") || "Author not supplied"}</p><p>Submitted (last-updated proxy): ${escape(context.submittedProxy)}<br>Document date: ${escape(context.documentDate || "Not supplied")}</p><p>${escape(context.documentReferenceId)} / version ${escape(context.versionId)} / ${escape(context.status)}<br>${escape(context.title)}</p></div><button type="button" class="button secondary" data-document="${index}">Select document</button></article>`).join("");
    document.querySelectorAll("[data-document]").forEach(button => button.onclick = () => {
      ++pollToken;
      current = null;
      selectedDocument = {searchId:result.searchId, context:result.contexts[Number(button.dataset.document)]};
      $("#report").hidden = true;
      $("#progress").hidden = true;
      setBusy(false);
      window.history.replaceState(null, "", location.pathname);
      showDocument(selectedDocument.context);
      notify("Document selected. Inspect its captured search version when ready.");
      $("#document-banner").scrollIntoView({block:"nearest"});
    });
  } catch (error) {
    if (generation === searchGeneration) { $("#search-status").textContent = "Search failed. No unfiltered fallback was used."; notify(error.message, true); }
  } finally {
    if (generation === searchGeneration) $("#search-documents").disabled = false;
  }
}

$("#document-search").onsubmit = searchDocuments;
$("#clear-document").onclick = () => clearWorkspace();

function renderMonitor(data, runId) {
  monitorData = data;
  $("#run-validator").textContent = `HL7 FHIR Validator ${data.validator.version} / ${data.validator.source}`;
  $("#elapsed").textContent = `Elapsed: ${Math.floor(data.elapsedSeconds / 60)}m ${data.elapsedSeconds % 60}s${data.state === "queued" ? " (waiting in queue)" : ""}`;
  $("#percent").textContent = `${data.estimatedPercent}%${data.state === "failed" ? " / inspection failed" : ""}`;
  $("#completion").value = data.estimatedPercent;
  $("#estimate-note").textContent = data.estimateNote;
  $("#level-note").textContent = data.levelNote;
  $("#live-output-download").hidden = data.sections.length === 0;
  $("#live-output-download").href = `/api/v1/inspections/${runId}/validator-output`;
  renderConsole();
}

function renderConsole() {
  if (!monitorData) return;
  const level = $("#message-level").value;
  const output = monitorData.sections.map(section => {
    const lines = section.lines.filter(line => level === "all" || line.level === "error" || (level === "warning" && line.level === "warning"));
    return `--- ${section.target} ---\n${lines.map(line => line.text).join("\n") || "No messages match this filter."}`;
  }).join("\n\n");
  const consoleWindow = $("#validator-output");
  const previousScroll = consoleWindow.scrollTop;
  consoleWindow.textContent = output || "Waiting for validator output. Preparation and retrieval run before Java starts.";
  consoleWindow.scrollTop = $("#auto-scroll").checked ? consoleWindow.scrollHeight : previousScroll;
  $("#log-status").textContent = monitorData.sections.some(section => section.truncated) ? "Showing the latest 64 KiB per validator. Download includes the full output." : "Captured output; refreshed every 1.5 seconds while running.";
}

function terminologyRow(check) {
  const parameters = check.parameters?.parameter || [];
  const codings = check.codings || parameters.flatMap(p => p.valueCoding ? [p.valueCoding] : p.valueCodeableConcept?.coding || []);
  // Older captured reports have only JSON pointers. Derive a navigable FHIRPath
  // without changing their persisted evidence or treating a pointer as FHIRPath.
  const pointer = check.path || "";
  const path = check.fhirPath || (check.target || "Bundle") + pointer.split("/").slice(1).map(part => /^\d+$/.test(part) ? `[${part}]` : "." + part.replace(/^(value|effective|onset|abatement|performed|occurrence)([A-Z].*)$/, "$1.ofType($2)")).join("");
  const valueSet = check.operation === "ValueSet" ? parameters.find(p => p.name === "url")?.valueUri : null;
  const versions = (check.response?.parameter || []).filter(p => /version/i.test(p.name)).map(p => p.valueString || p.valueUri || p.valueCode).filter(Boolean);
  return `<details class="live-finding"><summary>${badge(check.status)}<strong>${escape(check.message)}${codings.map(c => `<span class="terminology-code">${escape(c.system)} | ${escape(c.code)}${c.display ? " | " + escape(c.display) : ""}${c.version ? " (" + escape(c.version) + ")" : ""}</span>`).join("")}<small>FHIRPath: ${escape(path)}</small><small>${escape(check.operation)} $validate-code${valueSet ? " / ValueSet: " + escape(valueSet) : ""}</small></strong></summary><p>JSON pointer: ${escape(pointer)}<br>Terminology provider: ${escape(check.provider)}<br>Returned version: ${escape(versions.join(", ") || "Not supplied")}</p>${pretty(check)}</details>`;
}

$("#message-level").onchange = renderConsole;
$("#auto-scroll").onchange = renderConsole;

async function api(path, body) {
  const response = await fetch(path, body ? {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)} : {});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
  return result;
}

function notify(message, error = false) {
  $("#notice").textContent = message;
  $("#notice").className = error ? "error" : "";
}

async function guarded(action) {
  try { await action(); }
  catch (error) { notify(error.message, true); }
}

function setBusy(busy) {
  for (const id of ["latest", "local", "submit"]) $("#" + id).disabled = busy;
  if ($("#inspect-selected")) $("#inspect-selected").disabled = busy;
}

async function history() {
  const jobs = await api("/api/v1/inspections");
  $("#history").innerHTML = jobs.length ? jobs.map(job => `<article class="history-row"><div><strong>${escape(job.created)}</strong><p class="small-copy">${escape(job.stage)} / ${escape(job.id.slice(0,12))}</p></div>${badge(job.state)}<button class="button secondary" data-run="${job.id}">Open run</button></article>`).join("") : '<p class="live-empty">No inspections yet. Publish a synthetic example or inspect one locally.</p>';
  document.querySelectorAll("[data-run]").forEach(button => button.onclick = () => guarded(() => watch(button.dataset.run)));
}

async function start(request) {
  const token = ++pollToken;
  setBusy(true);
  try {
    const {runId} = await api("/api/v1/inspections", request);
    if (token !== pollToken) { await history(); return; }
    notify("Inspection queued. Results will appear here as the real adapters finish.");
    await history();
    if (token === pollToken) await watch(runId);
  } catch (error) {
    if (token === pollToken) setBusy(false);
    throw error;
  }
}

async function watch(runId) {
  window.history.replaceState(null, "", "?run=" + encodeURIComponent(runId));
  const token = ++pollToken;
  ++searchGeneration;
  selectedDocument = null;
  current = null;
  $("#report").hidden = true;
  $("#progress").hidden = true;
  $("#document-results").replaceChildren();
  $("#search-status").textContent = "";
  $("#search-documents").disabled = false;
  showDocument(null, runId);
  setBusy(true);
  try {
    for (;;) {
      const job = await api("/api/v1/inspections/" + runId);
      if (token !== pollToken) return;
      const running = ["queued", "running"].includes(job.state);
      const context = await api("/api/v1/inspections/" + runId + "/context");
      if (token !== pollToken) return;
      showDocument(context, runId);
      const monitoring = await api("/api/v1/inspections/" + runId + "/monitor");
      if (token !== pollToken) return;
      renderMonitor(monitoring, runId);
      $("#progress").hidden = false;
      $("#stage").textContent = job.stage;
      $("#run-id").textContent = runId;
      if (!running) {
        current = job.result;
        if (current) {
          notify(job.state === "completed" ? "Inspection completed. Review the results below." : "Inspection failed. Review the captured diagnostics below.", job.state !== "completed");
          tab = "findings";
          renderReport();
        }
        else notify("Run has no report: " + job.stage, true);
        await history();
        break;
      }
      $("#report").hidden = true;
      await new Promise(resolve => setTimeout(resolve, 1500));
    }
  } finally {
    if (token === pollToken) setBusy(false);
  }
}

function renderReport() {
  const report = current;
  $("#report").hidden = false;
  $("#report").innerHTML = `<div class="live-report-header"><div><span class="eyebrow">CAPTURED INSPECTION</span><h2>${escape(report.document?.title || report.outcome || "Inspection result")}</h2><p>${escape(report.runId)} / Job ${escape(report.job)}</p></div><div><a class="button secondary" href="/api/v1/inspections/${report.runId}/report">Download report JSON</a><a class="button secondary" href="/api/v1/inspections/${report.runId}/report.zip">Download entire report (ZIP)</a><a class="button secondary" href="/api/v1/inspections/${report.runId}/validator-output">Download validator output</a><button id="replay" class="button secondary" ${report.job !== "completed" ? "disabled" : ""}>Replay captured evidence</button></div></div>
    <div class="summary-grid">${[["FHIR conformance", report.conformance], ["Check coverage", report.coverage], ["Data readiness", report.readiness], ["Document integrity", report.integrity]].map(([name,value]) => `<article class="result-card ${tone(value)}"><div class="result-label"><h3>${name}</h3></div><div class="result-value">${escape(value)}</div></article>`).join("")}</div>
    <p class="live-status-note">Measure calculation: <strong>not evaluated</strong>. Readiness rules are illustrative. ${report.selection?.selectionMode === "last-updated-proxy" ? "Latest is based on meta.lastUpdated, which may reflect edits. " : ""}Sender identity is asserted, not authenticated.${report.replay ? " Replay verified captured evidence; it did not call external services or rerun Java." : ""}</p>
    <section class="panel"><div class="tabs" role="tablist" aria-label="Inspection details">${[["findings","Findings"],["terminology","Terminology"],["provenance","Document & provenance"],["manifest","Manifest"]].map(([id,label]) => `<button class="tab ${tab === id ? "selected" : ""}" role="tab" aria-selected="${tab === id}" data-tab="${id}">${label}</button>`).join("")}</div><div id="report-content"></div></section>`;
  $("#replay").onclick = () => guarded(() => start({mode:"replay", replayOf:report.runId}));
  document.querySelectorAll("[data-tab]").forEach(button => button.onclick = () => { tab = button.dataset.tab; renderReport(); document.querySelector(`[data-tab="${tab}"]`).focus(); });
  if (tab === "findings") {
    $("#report-content").innerHTML = '<div class="live-filters"><select id="severity" aria-label="Finding severity"><option value="all">All severities</option><option>error</option><option>fatal</option><option>warning</option><option>information</option></select><input id="search" type="search" aria-label="Search findings" placeholder="Search source, message, or location"></div><div id="findings"></div>';
    $("#severity").onchange = renderFindings;
    $("#search").oninput = renderFindings;
    renderFindings();
  } else if (tab === "terminology") {
    const tx = report.terminology;
    $("#report-content").innerHTML = tx ? `<div class="live-tab-body"><h3>Actual terminology API results</h3><p>${escape(tx.scope)}</p><div class="live-terms">${Object.entries(tx.counts).map(([label,count])=>`<div>${escape(label)}<strong>${count}</strong></div>`).join("")}</div><p>Responses preserve the service's returned versions. Live terminology content is not frozen.</p>${tx.checks.map(terminologyRow).join("")}</div>` : '<p class="live-empty">Terminology checks were not performed for this run.</p>';
  } else if (tab === "provenance") {
    $("#report-content").innerHTML = `<div class="live-tab-body"><h3>Source assertions and captured document context</h3><p>No authenticated sender receipt is available from the open endpoint. Provider and patient details are synthetic assertions.</p><p><a href="/api/v1/inspections/${report.runId}/bundle" target="_blank" rel="noopener">Captured Bundle JSON</a> &middot; <a href="/api/v1/inspections/${report.runId}/document-reference" target="_blank" rel="noopener">Captured DocumentReference JSON</a></p>${pretty({selection:report.selection,document:report.document,attribution:report.attribution,inventory:report.inventory})}</div>`;
  } else {
    $("#report-content").innerHTML = `<div class="live-tab-body"><h3>Evidence and configuration fingerprints</h3><p>Original bytes, validator outcomes, process logs, and terminology responses are retained in the local run directory. Fresh evaluation may differ if live terminology changes.</p>${pretty(report.manifest || {message:"No complete manifest: inspection failed before capture finished"})}</div>`;
  }
}

function renderFindings() {
  const severity = $("#severity").value;
  const search = $("#search").value.toLowerCase();
  const findings = current.findings.filter(f => (severity === "all" || f.severity === severity) && JSON.stringify(f).toLowerCase().includes(search));
  $("#findings").innerHTML = findings.length ? findings.map(f => `<details class="live-finding"><summary>${badge(f.severity)}<strong>${escape(f.message)}<small>${escape(f.source)} / ${escape(f.jsonPointer || f.expressions?.join(", ") || f.ruleId)}</small></strong></summary>${pretty(f)}</details>`).join("") : '<p class="live-empty">No findings match this filter.</p>';
}

$("#latest").onclick = () => guarded(() => start({mode:"latest"}));
$("#local").onclick = () => guarded(() => start({mode:"fixture",scenario:$("#scenario").value}));
$("#refresh").onclick = () => guarded(history);
$("#submit").onclick = () => guarded(async () => {
  setBusy(true);
  try {
    notify("Publishing uniquely named synthetic resources to the configured public server...");
    const result = await api("/api/v1/examples", {scenario:$("#scenario").value});
    notify(`Published ${result.documentReference}. Select Inspect latest submission to retrieve and validate it.`);
  } finally { setBusy(false); }
});

guarded(async () => {
  const cfg = await api("/api/v1/config");
  $("#source").textContent = cfg.configuration.fhirBase;
  $("#validator-version").textContent = `HL7 FHIR Validator ${cfg.validator.version} / ${cfg.validator.source}`;
  $("#scenario").innerHTML = cfg.scenarios.map(s=>`<option value="${s}">${s.replaceAll("-"," ")}</option>`).join("");
  await history();
  const run = new URLSearchParams(location.search).get("run");
  if (run) await watch(run);
});
