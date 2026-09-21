import { scenarios, fixtureFor } from "./fixtures.js";
import { createReport, compareExpected, stableStringify, stageNames } from "./model.js";

const app = document.querySelector("#app");
const state = { view: "inspection", scenario: "newest-invalid", tab: "findings", severity: "all", search: "", finding: null, report: null, history: [], tests: null, busy: false, progress: -1, notice: "", payload: "bundle" };
let nextRun = 1;

const paths = {
  inspect: '<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5M7 10h6M10 7v6"/>',
  history: '<path d="M3 11a9 9 0 1 1 2.6 7M3 4v7h7M12 7v5l3 2"/>',
  tests: '<path d="m4 6 2 2 4-4M13 6h7M4 13l2 2 4-4M13 13h7M5 21h15"/>',
  arrow: '<path d="M5 12h14m-5-5 5 5-5 5"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  file: '<path d="M14 3H5v18h14V8l-5-5Z M14 3v5h5M8 12h8M8 16h6"/>',
  chevron: '<path d="m9 5 7 7-7 7"/>',
  replay: '<path d="M3 10a9 9 0 1 1 2 8M3 3v7h7"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
};
function icon(name, className = "") { return `<svg class="icon ${className}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name] || paths.file}</svg>`; }
function escape(value) { return String(value ?? "").replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]); }
function label(value) { return ({ "pass": "Pass", "fail": "Fail", "ready": "Ready", "not-ready": "Not ready", "not-evaluated": "Not evaluated", "not-run": "Not run", "receipt-order": "Trusted receipt", "last-updated-proxy": "Last-updated proxy" })[value] || value.charAt(0).toUpperCase() + value.slice(1); }
function tone(value) { return ["pass", "ready", "complete", "verified", "completed"].includes(value) ? "good" : ["fail", "failed", "not-ready", "error"].includes(value) ? "bad" : ["indeterminate", "incomplete", "warning", "asserted"].includes(value) ? "warn" : "neutral"; }
function badge(value, text) { return `<span class="badge ${tone(value)}"><span class="badge-dot"></span>${escape(text || label(value))}</span>`; }
function announce(message) { document.querySelector("#announcer").textContent = message; }
function jsonBlock(value) { return `<pre class="json"><code>${escape(JSON.stringify(value, null, 2))}</code></pre>`; }
function activeScenario() { return scenarios.find(item => item.id === state.report.scenarioId); }

function render() {
  const titles = { inspection: ["WORKSPACE / INSPECTIONS", "Document inspection", "Inspect a transition of care document. Follow every finding back to its source."], history: ["WORKSPACE / RUN HISTORY", "Inspection history", "Compare captured runs and replay the same synthetic inputs."], tests: ["DEVELOPER TOOLS / SCENARIOS", "Test the unexpected", "Exercise the boundaries between invalid data, incomplete checks, and execution failures."] };
  const [breadcrumb, title, subtitle] = titles[state.view];
  app.innerHTML = `<div class="shell">
    <aside class="sidebar" aria-label="Primary navigation">
      <a class="brand" href="#inspection" aria-label="FHIR Inspector home"><span class="brand-mark">${icon("inspect")}</span><span>FHIR Inspector<small>DATA QUALITY WORKSPACE</small></span></a>
      <div class="workspace-label">POC WORKSPACE <span>01</span></div>
      <nav>${[["inspection", "inspect", "Document inspection"], ["history", "history", "Run history"], ["tests", "tests", "Scenario tests"]].map(([view, glyph, name]) => `<button class="nav-item ${state.view === view ? "active" : ""}" data-action="view" data-view="${view}" ${state.view === view ? 'aria-current="page"' : ""}>${icon(glyph)}<span>${name}</span>${view === "history" ? `<span class="nav-count">${state.history.length}</span>` : ""}</button>`).join("")}</nav>
      <div class="sidebar-context"><span class="eyebrow">INITIAL USE CASE</span><h3>Transitions of care</h3><p>PACIO TOC · FHIR R4</p><div class="sidebar-divider"></div><span class="eyebrow">MEASURE CONTEXT</span><p>I-CARE exploration</p><small>Illustrative readiness rules.<br>No CMS measure calculation.</small></div>
      <div class="sidebar-bottom"><span class="mode-light"></span> Synthetic data only <span class="version">v0.1</span></div>
    </aside>
    <div class="workspace"><header class="topbar"><span>${breadcrumb}</span><div><span class="demo-pill">INTERACTIVE PROTOTYPE</span><span class="avatar" aria-label="Demo operator">DO</span></div></header>
      <main id="main" tabindex="-1"><div class="page-heading"><div><h1>${title}</h1><p>${subtitle}</p></div>${state.view === "inspection" ? `<button class="button secondary export-button" data-action="export" ${state.busy ? "disabled" : ""}>${icon("download")}Export JSON</button>` : ""}</div>
      <div class="simulation-note"><span class="simulation-dot"></span><strong>Simulation mode</strong><span>FHIR responses and HL7 validator outcomes are simulated. No live server is contacted.</span></div>
      ${state.notice ? `<div class="notice" role="status">${escape(state.notice)}<button class="icon-button" data-action="dismiss" aria-label="Dismiss notification">${icon("close")}</button></div>` : ""}
      ${state.view === "inspection" ? inspectionView() : state.view === "history" ? historyView() : testsView()}
      <footer class="page-footer"><span>FHIR Data Quality Inspector <span class="footer-dot">·</span> Design prototype</span><a href="../docs/design/fhir-data-quality-inspector-guide.md" target="_blank" rel="noopener">Design & implementation guide ${icon("arrow")}</a></footer></main>
    </div></div>${state.finding ? findingDialog() : ""}`;
  bind();
}

function inspectionView() {
  const report = state.report;
  return `<section class="panel control-panel" aria-label="Inspection controls"><div class="field source-field"><label for="source">FHIR source</label><select id="source" ${state.busy ? "disabled" : ""}><option>Cedar Grove · demo source</option></select></div><div class="field scenario-field"><label for="scenario">Test scenario</label><select id="scenario" ${state.busy ? "disabled" : ""}>${scenarios.map(item => `<option value="${item.id}" ${item.id === state.scenario ? "selected" : ""}>${escape(item.name)}</option>`).join("")}</select></div><button class="button primary" data-action="run" ${state.busy ? "disabled" : ""}>${state.busy ? '<span class="spinner"></span> Inspecting...' : `${icon("inspect")}Run inspection`}</button><div class="controls-foot"><span>Scope: <strong>synthetic patient SYN-001</strong></span><span>Baseline: <strong>PACIO TOC 1.0.0</strong></span><span>Rules: <strong>demo-readiness 0.1.0</strong></span></div></section>
    ${state.busy ? `<section class="panel progress-panel" role="status"><div><span class="eyebrow">INSPECTION IN PROGRESS</span><h2>${escape(stageNames[Math.min(state.progress, 4)])} synthetic evidence</h2><p>The steps below simulate the proposed inspection pipeline.</p></div><div class="pipeline">${pipeline(true)}</div></section>` : reportView(report)}`;
}

function reportView(report) {
  const selected = report.selected;
  const scenario = activeScenario();
  return `<section class="report-heading"><div class="document-heading"><span class="document-icon">${icon("file")}</span><div><div class="overline">${selected ? "SELECTED DOCUMENT" : "DISCOVERY RESULT"} <span>· ${escape(report.runId)}</span></div><h2>${selected ? "Transition of care summary" : "No eligible document found"}</h2><p>${selected ? `DocumentReference/${escape(selected.id)} <span>·</span> Version ${escape(selected.version)} <span>·</span> Alex Morgan <span class="synthetic-label">SYNTHETIC</span>` : "The search completed. Document validation was not performed."}</p></div></div><div class="report-meta">${badge(report.job, `Job ${report.job}`)}<small>${escape(scenario.name)}</small></div></section>
  <section class="summary-grid" aria-label="Independent inspection results">${[
    ["01", "FHIR conformance", report.conformance, report.job === "failed" ? "No complete validator result" : "Simulated profile and terminology checks"],
    ["02", "Check coverage", report.coverage, report.coverage === "complete" ? "All required simulated checks finished" : "Missing checks stay visible"],
    ["03", "Data readiness", report.readiness, "Illustrative rules · not an I-CARE score"],
    ["04", "Measure calculation", "not-evaluated", "Authoritative specification required"],
  ].map(([number, name, value, caption]) => `<article class="result-card ${tone(value)}"><div class="result-label"><h3>${name}</h3><span>${number}</span></div><div class="result-value"><span class="result-dot"></span>${label(value)}</div><p>${caption}</p></article>`).join("")}</section>
  <div class="pipeline-bar"><span class="eyebrow">INSPECTION PIPELINE</span><div class="pipeline">${pipeline(false)}</div></div>
  <section class="panel detail-panel"><div class="tabs" role="tablist" aria-label="Report views">${[["findings", "Findings", report.findings.length], ["document", "Document & provenance", ""], ["manifest", "Run manifest", ""]].map(([id, name, count]) => `<button role="tab" aria-selected="${state.tab === id}" id="tab-${id}" aria-controls="report-content" class="tab ${state.tab === id ? "selected" : ""}" data-action="tab" data-tab="${id}">${name}${count !== "" ? `<span>${count}</span>` : ""}</button>`).join("")}</div><div id="report-content" role="tabpanel" aria-labelledby="tab-${state.tab}">${state.tab === "findings" ? findingsView() : state.tab === "document" ? documentView() : manifestView()}</div></section>`;
}

function pipeline(running) {
  return state.report.stages.map((stage, index) => {
    const status = running ? (index < state.progress ? "complete" : index === state.progress ? "running" : "not-run") : stage.state;
    return `<div class="pipeline-step ${tone(status)} ${status === "running" ? "running" : ""}"><span class="step-icon">${status === "complete" ? icon("check") : status === "failed" ? "!" : index + 1}</span><span>${stage.name}<small>${label(status)}</small></span></div>${index < 4 ? '<span class="step-line"></span>' : ""}`;
  }).join("");
}

function findingsView() {
  const report = state.report;
  return `<div class="findings-toolbar"><div class="filter-chips" aria-label="Filter findings by severity">${[["all", "All findings", report.findings.length], ["error", "Errors", report.counts.error], ["warning", "Warnings", report.counts.warning], ["information", "Information", report.counts.information]].map(([id, text, count]) => `<button class="filter-chip ${state.severity === id ? "selected" : ""}" data-action="severity" data-severity="${id}" aria-pressed="${state.severity === id}">${text}<span class="count ${id}">${count}</span></button>`).join("")}</div><label class="search-field">${icon("inspect")}<input id="finding-search" type="search" placeholder="Find a rule or resource" aria-label="Search findings" value="${escape(state.search)}"></label></div><div id="finding-results">${findingRows()}</div><div class="findings-foot"><span>${icon("file")} Every finding retains its source evidence.</span><span>Integrity: ${badge(report.integrity)}</span></div>`;
}

function findingRows() {
  const findings = state.report.findings.filter(finding => (state.severity === "all" || finding.severity === state.severity) && `${finding.title} ${finding.id} ${finding.path} ${finding.source}`.toLowerCase().includes(state.search.toLowerCase()));
  if (!findings.length) return '<div class="empty-state"><span class="empty-symbol">✓</span><h3>No matching findings</h3><p>Try another severity filter or search term. The result badges above still reflect the full report.</p></div>';
  return `<div class="findings-table"><div class="finding-table-head"><span>SEVERITY</span><span>FINDING / SOURCE</span><span>EVIDENCE LOCATION</span><span></span></div>${findings.map(finding => `<button class="finding-row" data-action="finding" data-finding="${finding.id}">${badge(finding.severity)}<span class="finding-main"><strong>${escape(finding.title)}</strong><small><span class="rule-id">${finding.id}</span><span>·</span>${finding.source}</small></span><span class="evidence-path">${escape(finding.path)}</span>${icon("chevron")}</button>`).join("")}</div>`;
}

function documentView() {
  const report = state.report;
  if (!report.selected) return '<div class="empty-state"><h3>No document to display</h3><p>The synthetic source returned no eligible document. There is no captured document or sender evidence for this run.</p></div>';
  const captured = report.stages[1].state === "complete";
  return `<div class="document-grid"><article class="metadata-card"><span class="eyebrow">SENDER ATTRIBUTION</span><h3>Cedar Grove Rehabilitation</h3>${badge(report.attribution, report.attribution === "verified" ? "Verified in synthetic receipt" : "Asserted in document")}
  <dl><dt>Submission evidence</dt><dd>${report.attribution === "verified" ? "Synthetic gateway receipt #42" : "No trusted receipt available"}</dd><dt>Claimed author</dt><dd>Dr. Jamie Reed <span class="muted">· PractitionerRole</span></dd><dt>Claimed custodian</dt><dd>Cedar Grove Rehabilitation</dd><dt>Patient</dt><dd>Alex Morgan <span class="mono">SYN-001</span></dd><dt>Document integrity</dt><dd>${badge(report.integrity)}</dd></dl></article>
  <article class="metadata-card"><span class="eyebrow">DOCUMENT SELECTION</span><h3>The newest candidate stays selected</h3><p class="small-copy">${report.selectionMode === "receipt-order" ? "Ordered by synthetic receipt time and sequence, before validation." : "Ordered by meta.lastUpdated. This may reflect an edit, not a new submission."}</p><div class="candidate-list">${report.input.candidates.map((candidate, index) => `<div><span class="candidate-icon">${icon("file")}</span><span><strong>${candidate.id}</strong><small>${candidate.timestamp.replace("T", " · ").replace("Z", " UTC")}</small></span>${index === 0 ? badge("complete", "Selected") : '<span class="muted">Older</span>'}</div>`).join("")}</div><div class="selection-note">${badge(report.selectionMode === "receipt-order" ? "complete" : "warning", label(report.selectionMode))}<small>Profile declaration is not proof of conformance.</small></div></article></div>
  <div class="payload-heading"><div><h3>Captured evidence</h3><p>${captured ? `${report.input.bundle.entry.length} synthetic Bundle entries · Original fixture shown without repair` : "Retrieval stopped. Only the DocumentReference is available."}</p></div><label class="field"><span class="sr-only">Evidence resource</span><select id="payload-select"><option value="bundle" ${state.payload === "bundle" ? "selected" : ""} ${captured ? "" : "disabled"}>Document Bundle</option><option value="documentReference" ${state.payload === "documentReference" || !captured ? "selected" : ""}>DocumentReference</option></select></label></div>${jsonBlock(report.input[captured ? state.payload : "documentReference"])}`;
}

function manifestView() {
  const report = state.report;
  return `<div class="manifest-intro"><div><span class="eyebrow">REPRODUCIBLE BY DESIGN</span><h3>The inputs behind this result</h3><p>Replay uses the same synthetic fixture and baseline. Run IDs and execution times are excluded from comparison.</p></div><button class="button secondary" data-action="replay">${icon("replay")}Replay & compare</button></div><dl class="manifest-grid"><div><dt>FHIR version</dt><dd>R4 · 4.0.1</dd></div><div><dt>IG baseline label</dt><dd>PACIO TOC 1.0.0</dd></div><div><dt>Rule pack</dt><dd class="mono">demo-readiness/0.1.0</dd></div><div><dt>Validator adapter</dt><dd>Simulated output · not a Java invocation</dd></div><div class="wide"><dt>Synthetic input SHA-256</dt><dd class="hash">${report.manifest.inputSha256}</dd></div></dl><details class="manifest-details"><summary>View complete manifest</summary>${jsonBlock(report.manifest)}</details><div class="manifest-note">No published IG package or terminology content was loaded by this UI. Baseline versions are demonstration labels; the hashes identify the fixture and its simulation configuration.</div>`;
}

function historyView() {
  return `<div class="section-title"><h2>${state.history.length} captured ${state.history.length === 1 ? "run" : "runs"}</h2><span class="subtle-pill">This browser session only</span></div><section class="panel history-panel">${state.history.map(report => `<article class="history-row"><div class="history-icon">${icon("history")}</div><div class="history-name"><span class="eyebrow">${report.runId} ${report.replayOf ? `· REPLAY OF ${report.replayOf}` : ""}</span><h3>${scenarios.find(item => item.id === report.scenarioId).name}</h3><p>${report.selected ? report.selected.id : "No candidate"} · ${new Date(report.createdAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</p></div><div class="history-status"><small>CONFORMANCE</small>${badge(report.conformance)}</div><div class="history-status"><small>READINESS</small>${badge(report.readiness)}</div><button class="button text-button" data-action="open-run" data-run="${report.runId}">Open report ${icon("arrow")}</button></article>`).join("")}</section><div class="history-note">Runs are kept in memory for this demonstration and reset on refresh. Export JSON to retain a report. Production persistence is described in the design guide.</div>`;
}

function testsView() {
  const passed = state.tests?.filter(test => test.pass).length;
  return `<section class="test-banner"><div><span class="eyebrow">DETERMINISTIC SCENARIO SUITE</span><h2>${state.tests ? `${passed} of ${scenarios.length} scenarios passed` : "Eight scenarios. Explicit expectations."}</h2><p>Compare the harness results with fixed expectations for conformance, coverage, readiness, and job state.</p></div><button class="button primary" data-action="test-all" ${state.busy ? "disabled" : ""}>${icon("tests")}${state.busy ? "Running suite..." : "Run all scenarios"}</button></section><div class="scenario-grid">${scenarios.map((scenario, index) => { const result = state.tests?.find(test => test.id === scenario.id); return `<article class="scenario-card"><div class="scenario-card-top"><span class="scenario-number">${String(index + 1).padStart(2, "0")}</span><span class="eyebrow">${scenario.category}</span>${result ? badge(result.pass ? "pass" : "fail") : '<span class="untested">Not run</span>'}</div><h3>${scenario.name}</h3><p>${scenario.description}</p><div class="expected-states"><div><span>Conformance</span>${badge(scenario.expected.conformance)}</div><div><span>Readiness</span>${badge(scenario.expected.readiness)}</div></div>${result ? `<details class="test-assertions"><summary>${result.checks.filter(check => check.pass).length}/${result.checks.length} assertions passed</summary><ul>${result.checks.map(check => `<li class="${check.pass ? "good" : "bad"}">${check.pass ? "✓" : "!"} ${check.field}: ${check.actual}${check.pass ? "" : ` (expected ${check.expected})`}</li>`).join("")}</ul></details>` : ""}<button class="button text-button" data-action="load-scenario" data-scenario="${scenario.id}" ${state.busy ? "disabled" : ""}>Inspect this scenario ${icon("arrow")}</button></article>`; }).join("")}</div><p class="test-scope">These tests verify prototype behavior and local example logic. They do not validate FHIR IG conformance or official I-CARE requirements.</p>`;
}

function findingDialog() {
  const finding = state.report.findings.find(item => item.id === state.finding);
  return `<div class="dialog-backdrop"><section class="finding-dialog" role="dialog" aria-modal="true" aria-labelledby="finding-title" tabindex="-1"><header><span class="eyebrow">FINDING DETAILS</span><button class="icon-button" data-action="close-finding" aria-label="Close finding details">${icon("close")}</button></header><div class="dialog-body">${badge(finding.severity)}<h2 id="finding-title">${escape(finding.title)}</h2><div class="finding-origin"><span class="mono">${finding.id}</span> · ${finding.source}</div><p>${escape(finding.message)}</p><h3>Evidence location</h3><div class="path-block">${escape(finding.path)}</div><h3>Observed evidence</h3>${jsonBlock(finding.evidence)}<h3>Suggested next step</h3><p>${escape(finding.remediation)}</p><div class="dialog-disclaimer">Synthetic evidence · Read-only inspection · No source data was modified</div></div><footer><button class="button secondary" data-action="close-finding">Back to findings</button><button class="button primary" data-action="show-evidence">View document ${icon("arrow")}</button></footer></section></div>`;
}

function bind() {
  document.querySelectorAll("[data-action]").forEach(button => button.addEventListener("click", () => action(button)));
  document.querySelector("#scenario")?.addEventListener("change", event => { state.scenario = event.target.value; });
  document.querySelector("#finding-search")?.addEventListener("input", event => { state.search = event.target.value; document.querySelector("#finding-results").innerHTML = findingRows(); document.querySelectorAll(".finding-row").forEach(button => button.addEventListener("click", () => action(button))); });
  document.querySelector("#payload-select")?.addEventListener("change", event => { state.payload = event.target.value; render(); document.querySelector("#payload-select").focus(); });
  document.querySelector(".brand")?.addEventListener("click", event => { event.preventDefault(); state.view = "inspection"; render(); });
  document.querySelectorAll('[role="tab"]').forEach(tab => tab.addEventListener("keydown", event => {
    const tabs = ["findings", "document", "manifest"];
    if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      const index = tabs.indexOf(state.tab);
      state.tab = tabs[event.key === "Home" ? 0 : event.key === "End" ? 2 : (index + (event.key === "ArrowRight" ? 1 : 2)) % 3];
      render(); document.querySelector(`#tab-${state.tab}`).focus();
    }
  }));
  if (state.finding) {
    document.querySelector('[data-action="close-finding"]').focus();
    document.querySelector(".finding-dialog").addEventListener("keydown", event => {
      if (event.key === "Escape") { event.preventDefault(); closeFinding(); }
      if (event.key === "Tab") {
        const buttons = [...document.querySelectorAll(".finding-dialog button")];
        if (event.shiftKey && document.activeElement === buttons[0]) { event.preventDefault(); buttons.at(-1).focus(); }
        else if (!event.shiftKey && document.activeElement === buttons.at(-1)) { event.preventDefault(); buttons[0].focus(); }
      }
    });
    document.querySelector(".shell").inert = true;
  }
}

function closeFinding() { const id = state.finding; state.finding = null; render(); document.querySelector(`[data-finding="${id}"]`)?.focus(); }
const pause = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));

async function runInspection() {
  state.busy = true; state.finding = null; state.notice = "";
  const scenario = state.scenario;
  for (let stage = 0; stage < 5; stage++) { state.progress = stage; render(); await pause(160); }
  const report = await createReport(fixtureFor(scenario));
  state.report = { ...report, runId: `RUN-${String(nextRun++).padStart(3, "0")}`, createdAt: new Date().toISOString() };
  state.history.unshift(state.report);
  state.busy = false; state.tab = "findings"; state.severity = "all"; state.search = "";
  render(); announce(`Inspection finished. ${report.counts.error} errors. Conformance ${report.conformance}.`);
}

async function replay() {
  const original = state.report;
  const replayed = await createReport(structuredClone(original.input));
  const { runId, createdAt, replayOf, ...substantive } = original;
  const equal = stableStringify(substantive) === stableStringify(replayed);
  state.report = { ...replayed, runId: `RUN-${String(nextRun++).padStart(3, "0")}`, createdAt: new Date().toISOString(), replayOf: runId };
  state.history.unshift(state.report);
  state.notice = equal ? `Replay matched ${runId}: identical substantive findings, coverage, and input/configuration hashes.` : `Replay differs from ${runId}. Review the exported reports before accepting this result.`;
  render(); announce(state.notice);
}

async function action(button) {
  const name = button.dataset.action;
  if (state.busy) return;
  try {
    if (name === "view") { state.view = button.dataset.view; state.notice = ""; render(); document.querySelector("#main").focus(); }
    if (name === "run") await runInspection();
    if (name === "tab") { state.tab = button.dataset.tab; render(); document.querySelector(`#tab-${state.tab}`).focus(); }
    if (name === "severity") { state.severity = button.dataset.severity; render(); document.querySelector(`[data-severity="${state.severity}"]`).focus(); }
    if (name === "finding") { state.finding = button.dataset.finding; render(); }
    if (name === "close-finding") closeFinding();
    if (name === "show-evidence") { state.finding = null; state.tab = "document"; render(); document.querySelector("#tab-document").focus(); }
    if (name === "dismiss") { state.notice = ""; render(); }
    if (name === "load-scenario") { state.scenario = button.dataset.scenario; state.view = "inspection"; await runInspection(); }
    if (name === "open-run") { state.report = state.history.find(report => report.runId === button.dataset.run); state.scenario = state.report.scenarioId; state.view = "inspection"; state.tab = "findings"; state.severity = "all"; state.search = ""; render(); }
    if (name === "replay") await replay();
    if (name === "export") {
      const url = URL.createObjectURL(new Blob([JSON.stringify(state.report, null, 2)], { type: "application/json" }));
      const link = document.createElement("a"); link.href = url; link.download = `inspector-${state.report.runId.toLowerCase()}.json`; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      announce("Synthetic inspection report exported as JSON.");
    }
    if (name === "test-all") {
      state.busy = true; render();
      await pause(150);
      state.tests = await Promise.all(scenarios.map(async scenario => { const report = await createReport(fixtureFor(scenario.id)); const checks = compareExpected(report, scenario.expected); return { id: scenario.id, checks, pass: checks.every(check => check.pass) }; }));
      state.busy = false; render(); announce(`${state.tests.filter(test => test.pass).length} of ${scenarios.length} scenarios passed.`);
    }
  } catch (error) {
    // Surface unexpected UI/tooling errors; never turn them into a passing report.
    state.busy = false; state.notice = `Harness error: ${error.message}`; render(); announce(state.notice); console.error(error);
  }
}

try {
  const report = await createReport(fixtureFor(state.scenario));
  state.report = { ...report, runId: `RUN-${String(nextRun++).padStart(3, "0")}`, createdAt: new Date().toISOString() };
  state.history = [state.report];
  render();
} catch (error) {
  app.innerHTML = `<main class="startup-error"><h1>The prototype could not start</h1><p>${escape(error.message)}</p><p>Serve the repository over localhost as described in prototype/README.md. A secure browser context is required for SHA-256 hashing.</p></main>`;
  console.error(error);
}
