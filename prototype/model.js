/** Pure fixture evaluation plus reproducible hashing; no network or clinical engine. */
export const stageNames = ["Discover", "Retrieve", "Resolve", "Validate", "Report"];

export function stableStringify(value) {
  if (Array.isArray(value)) return `[${value.map(stableStringify).join(",")}]`;
  if (value !== null && typeof value === "object") return `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${stableStringify(value[key])}`).join(",")}}`;
  return JSON.stringify(value);
}

export async function sha256(value) {
  const bytes = new TextEncoder().encode(stableStringify(value));
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
}

export function inspectFixture(input) {
  const { scenarioId, bundle, documentReference, receipt } = input;
  const findings = [];
  const stages = stageNames.map(name => ({ name, state: "complete" }));
  const report = {
    simulation: true, scenarioId, sourceId: input.sourceId, job: "completed", outcome: "inspected",
    selected: null, selectionMode: receipt.verified ? "receipt-order" : "last-updated-proxy",
    conformance: "pass", coverage: "complete", integrity: "pass", readiness: "ready",
    measureCalculation: "not-evaluated", attribution: receipt.verified ? "verified" : "asserted",
    findings, stages, input, baseline: input.baseline,
  };
  function finding(id, severity, source, title, message, path, remediation, evidence, status = "fail") {
    findings.push({ id, severity, source, title, message, path, remediation, evidence, status });
  }
  function cannotEvaluate(from, state) {
    stages.forEach((stage, index) => { if (index >= from && index < 4) stage.state = index === from ? state : "not-run"; });
    report.conformance = "indeterminate";
    report.readiness = "not-evaluated";
    report.integrity = from <= 2 ? "not-evaluated" : "pass";
    report.coverage = from < 3 ? "not-run" : state;
  }

  if (input.candidates.length === 0) {
    report.outcome = "no-candidate";
    cannotEvaluate(1, "not-run");
    finding("DISCOVERY-EMPTY", "information", "Discovery", "No matching document", "The synthetic search returned no eligible TOC DocumentReference.", "DocumentReference search", "Submit a document within the configured source and patient scope, then inspect again.", { resourceType: "Bundle", type: "searchset", total: 0 }, "unknown");
  } else {
    // Select before validation. A bad newest candidate must remain visible.
    report.selected = [...input.candidates].sort((a, b) => b.timestamp.localeCompare(a.timestamp) || (receipt.verified ? b.sequence - a.sequence : a.id.localeCompare(b.id)))[0];
    if (documentReference.content.length !== 1) {
      report.job = "failed";
      cannotEvaluate(1, "failed");
      finding("ATTACHMENT-AMBIGUOUS", "error", "Retrieval", "Two eligible attachments", "There is no configured preference between these JSON documents. No attachment was retrieved.", "/content", "Define an explicit representation preference or publish one unambiguous document attachment.", documentReference.content, "unknown");
    } else {
      const composition = bundle.entry[0].resource;
      const subjectMatches = composition.subject.reference === documentReference.subject.reference;
      if (!subjectMatches) {
        report.integrity = "fail";
        report.readiness = "indeterminate";
        finding("DEMO-IDENTITY-01", "error", "Document integrity", "Patient identities disagree", "The index and the Composition identify different synthetic patients. Clinical readiness cannot be determined.", "/entry/0/resource/subject", "Reconcile patient identity at the source. Do not infer identity from patient names.", { documentReferenceSubject: documentReference.subject, compositionSubject: composition.subject }, "unknown");
      }
      if (scenarioId === "validator-timeout") {
        report.job = "failed";
        cannotEvaluate(3, "failed");
        finding("VALIDATOR-TIMEOUT", "error", "Execution", "Validator did not finish", "A simulated 120-second timeout interrupted the validator. No validator conformance result is available.", "validation.hl7", "Check the worker and package cache, then retry the same captured inputs.", { timeoutSeconds: 120, operationOutcome: null }, "unknown");
      } else {
        const observation = bundle.entry[6].resource;
        if (!observation.status) {
          report.conformance = "fail";
          finding("FHIR-OBS-STATUS", "error", "FHIR conformance", "Observation status is missing", "The simulated validator reports the required Observation.status element is absent.", "/entry/6/resource/status", "Include a valid Observation.status at the sending system, then resubmit the document.", observation);
        }
        const medicationReference = composition.section[0].entry[0].reference;
        const medicationExists = bundle.entry.some(({ resource }) => `${resource.resourceType}/${resource.id}` === medicationReference);
        if (!medicationExists) {
          report.integrity = "fail";
          report.readiness = "not-ready";
          finding("DEMO-MEDICATION-01", "error", "Document integrity", "Medication reference cannot be resolved", "The medication section references a resource absent from this document. The illustrative medication readiness requirement fails.", "/entry/0/resource/section/0/entry/0/reference", "Include the referenced resource in the document or correct its reference. An external resource does not repair this captured document.", { reference: medicationReference, matchingBundleEntries: 0 });
          finding("DEMO-MEDICATION-02", "warning", "Data readiness", "Medication evidence is incomplete", "The illustrative rule cannot establish a usable medication section from the captured graph. This is not an I-CARE scoring decision.", "/entry/0/resource/section/0", "Resolve the missing section entry and rerun the illustrative readiness pack.", composition.section[0], "unknown");
        }
        if (scenarioId === "terminology-offline") {
          report.conformance = "indeterminate";
          report.coverage = "incomplete";
          report.readiness = "indeterminate";
          stages[3].state = "incomplete";
          finding("TX-UNAVAILABLE", "warning", "Terminology", "Terminology checks did not complete", "The simulated terminology service is unavailable. Absence of conformance errors does not establish a pass.", "/entry/6/resource/code", "Restore the controlled terminology service and repeat this inspection using the same baseline.", { requestedCode: observation.code, serviceState: "unavailable" }, "unknown");
        }
      }
      if (!receipt.verified) {
        finding("SOURCE-RECEIPT", "warning", "Provenance", "Submission order is a proxy", "This source has no trusted receipt. meta.lastUpdated may reflect an index edit; the sending organization is asserted.", "/meta/lastUpdated", "Connect a trusted ingestion receipt to distinguish submissions from metadata changes.", { lastUpdated: documentReference.meta.lastUpdated, custodian: documentReference.custodian }, "unknown");
      }
      finding("DEMO-SCOPE", "information", "Data readiness", "Measure calculation is not enabled", "The demo-readiness pack is illustrative. An authoritative I-CARE specification is required before implementing measure logic.", "baseline.rulePack", "Agree the specification, version, mappings, and expected fixtures with the measure steward.", { rulePack: input.baseline.rulePack, authority: "illustrative-only", measureCalculation: "not-evaluated" }, "not-applicable");
    }
  }
  report.counts = Object.fromEntries(["error", "warning", "information"].map(severity => [severity, findings.filter(item => item.severity === severity).length]));
  return report;
}

export function compareExpected(report, expected) {
  const actual = { conformance: report.conformance, coverage: report.coverage, readiness: report.readiness, job: report.job, errors: report.counts.error };
  return Object.entries(expected).map(([field, value]) => ({ field, expected: value, actual: actual[field], pass: actual[field] === value }));
}

export async function createReport(input) {
  const report = inspectFixture(input);
  return { ...report, manifest: {
    inputSha256: await sha256(input), configSha256: await sha256(input.baseline),
    selectionMode: report.selectionMode, cutoff: "2026-09-21T15:00:00Z",
    ...input.baseline, measurementPeriod: null,
    hashScope: "Canonical synthetic fixture JSON; not live FHIR response bytes",
  } };
}
