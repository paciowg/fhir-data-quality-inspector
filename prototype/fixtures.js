/** Synthetic fixtures for interface testing. These are not certified IG examples. */
export const scenarios = [
  { id: "newest-invalid", name: "Newest document has errors", category: "Data quality", description: "The newest submission has a missing status and a broken medication reference. Keep it selected.", expected: { conformance: "fail", coverage: "complete", readiness: "not-ready", job: "completed", errors: 2 } },
  { id: "valid", name: "Complete document", category: "Happy path", description: "All simulated checks complete. The illustrative readiness requirements are satisfied.", expected: { conformance: "pass", coverage: "complete", readiness: "ready", job: "completed", errors: 0 } },
  { id: "terminology-offline", name: "Terminology unavailable", category: "Coverage", description: "Profile checks finish, but the terminology service cannot answer. Never report a full pass.", expected: { conformance: "indeterminate", coverage: "incomplete", readiness: "indeterminate", job: "completed", errors: 0 } },
  { id: "identity-conflict", name: "Patient identity conflict", category: "Integrity", description: "The document and its index identify different patients. Block dependent readiness checks.", expected: { conformance: "pass", coverage: "complete", readiness: "indeterminate", job: "completed", errors: 1 } },
  { id: "validator-timeout", name: "Validator timeout", category: "Execution", description: "The simulated validator does not return. Report a tool failure, not a data defect.", expected: { conformance: "indeterminate", coverage: "failed", readiness: "not-evaluated", job: "failed", errors: 1 } },
  { id: "ambiguous-attachment", name: "Ambiguous attachments", category: "Retrieval", description: "Two JSON attachments are eligible. Stop retrieval instead of choosing the first one.", expected: { conformance: "indeterminate", coverage: "not-run", readiness: "not-evaluated", job: "failed", errors: 1 } },
  { id: "no-candidate", name: "No matching document", category: "Discovery", description: "The search has no eligible document. Complete the search without implying validation passed.", expected: { conformance: "indeterminate", coverage: "not-run", readiness: "not-evaluated", job: "completed", errors: 0 } },
  { id: "proxy-order", name: "Submission time unknown", category: "Provenance", description: "Use the last-updated proxy explicitly. Sender identity remains asserted rather than verified.", expected: { conformance: "pass", coverage: "complete", readiness: "ready", job: "completed", errors: 0 } },
];

export const baseline = Object.freeze({
  id: "published-toc-demo", fhirVersion: "4.0.1",
  package: "hl7.fhir.us.pacio-toc#1.0.0", rulePack: "demo-readiness/0.1.0",
  validator: "simulated-hl7-output/0.1.0", terminology: "synthetic-terminology/0.1.0",
  authority: "illustrative-only", measureCalculation: "not-evaluated",
});

export function fixtureFor(id) {
  const scenario = scenarios.find(item => item.id === id);
  if (!scenario) throw new Error(`Unknown scenario: ${id}`);
  const documentReference = {
    resourceType: "DocumentReference", id: "toc-0042",
    meta: { versionId: "1", lastUpdated: "2026-09-21T14:32:00Z", profile: ["http://hl7.org/fhir/us/pacio-toc/StructureDefinition/TOC-DocumentReference"] },
    status: "current", docStatus: "final", date: "2026-09-21T14:30:00Z",
    type: { coding: [{ system: "http://loinc.org", code: "18761-7", display: "Transfer summary note" }] },
    subject: { reference: "Patient/demo-001" }, author: [{ reference: "PractitionerRole/demo-role" }],
    custodian: { reference: "Organization/demo-provider" },
    content: [{ attachment: { contentType: "application/fhir+json", url: "Bundle/toc-0042", creation: "2026-09-21T14:30:00Z" } }],
  };
  const resources = [
    { resourceType: "Composition", id: "toc-composition", status: "final", type: documentReference.type,
      subject: { reference: "Patient/demo-001" }, encounter: { reference: "Encounter/demo-encounter" },
      date: "2026-09-21T14:30:00Z", title: "Transfer summary", author: documentReference.author,
      section: [{ title: "Medications", entry: [{ reference: "MedicationRequest/demo-medication" }] }] },
    { resourceType: "Patient", id: "demo-001", identifier: [{ system: "https://example.org/demo/mrn", value: "SYN-001" }], name: [{ given: ["Alex"], family: "Morgan" }] },
    { resourceType: "Encounter", id: "demo-encounter", status: "finished", class: { system: "http://terminology.hl7.org/CodeSystem/v3-ActCode", code: "IMP" }, subject: { reference: "Patient/demo-001" }, period: { start: "2026-09-18T10:00:00Z", end: "2026-09-21T13:00:00Z" } },
    { resourceType: "Organization", id: "demo-provider", name: "Cedar Grove Rehabilitation", identifier: [{ system: "https://example.org/demo/organization", value: "SYN-ORG-07" }] },
    { resourceType: "Practitioner", id: "demo-clinician", name: [{ prefix: ["Dr."], given: ["Jamie"], family: "Reed" }] },
    { resourceType: "PractitionerRole", id: "demo-role", practitioner: { reference: "Practitioner/demo-clinician" }, organization: { reference: "Organization/demo-provider" } },
    { resourceType: "Observation", id: "demo-heart-rate", status: "final", code: { coding: [{ system: "http://loinc.org", code: "8867-4", display: "Heart rate" }] }, subject: { reference: "Patient/demo-001" }, effectiveDateTime: "2026-09-21T12:00:00Z", valueQuantity: { value: 72, unit: "beats/minute", system: "http://unitsofmeasure.org", code: "/min" } },
    { resourceType: "MedicationRequest", id: "demo-medication", status: "active", intent: "order", medicationCodeableConcept: { text: "Synthetic medication example" }, subject: { reference: "Patient/demo-001" } },
  ];
  const bundle = {
    resourceType: "Bundle", id: "toc-0042", type: "document",
    identifier: { system: "https://example.org/demo/documents", value: "TOC-SYN-0042" },
    timestamp: "2026-09-21T14:30:00Z",
    entry: resources.map(resource => ({ fullUrl: `https://fhir.example.org/r4/${resource.resourceType}/${resource.id}`, resource })),
  };
  const receipt = { receivedAt: "2026-09-21T14:32:00Z", sequence: 42, client: "synthetic-provider-client", organization: "Organization/demo-provider", verified: id !== "proxy-order" };
  if (id === "newest-invalid") {
    delete bundle.entry[6].resource.status;
    bundle.entry[0].resource.section[0].entry[0].reference = "MedicationRequest/missing-medication";
  }
  if (id === "identity-conflict") documentReference.subject.reference = "Patient/demo-002";
  if (id === "ambiguous-attachment") documentReference.content.push({ attachment: { contentType: "application/fhir+json", url: "Bundle/toc-other", creation: "2026-09-21T14:30:00Z" } });
  return { scenarioId: id, documentReference, bundle, receipt, baseline: { ...baseline }, sourceId: "cedar-grove-demo", sourceUrl: "https://fhir.example.org/r4", candidates: id === "no-candidate" ? [] : [
    { id: "toc-0042", version: "1", timestamp: receipt.receivedAt, sequence: 42 },
    { id: "toc-0041", version: "1", timestamp: "2026-09-20T09:15:00Z", sequence: 41 },
  ] };
}
