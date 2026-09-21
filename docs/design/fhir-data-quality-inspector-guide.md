# FHIR Data Quality Inspector

## Proof of concept design and implementation guide

Prepared for the CMS iQIES development team and collaborating measure teams  
Design version 0.1 | September 21, 2026 | Proposed architecture

This guide describes a deterministic FHIR R4 application that retrieves a PACIO Transitions of Care document, checks its conformance and data integrity, and explains whether its contents are usable for specified quality measure data requirements. It gives product managers a demonstration scope, architects an integration contract, and engineers an implementation sequence with executable reference examples.

The recommended first release is a read-only inspection service alongside the designated FHIR server. It produces an evidence-based report without changing the submitted document. Keep FHIR conformance, measure data readiness, and actual measure calculation as separate results. A valid document can still lack data needed for a measure; a data error does not necessarily establish a measure failure.

**Delivery boundary.** This package is a design and implementation guide with a small, tested reference implementation of report aggregation. It does not deliver or claim a deployed Inspector, an iQIES integration, a live validator test, or an implemented I-CARE measure. The proposed service, endpoints, user interface, and deployment instructions below are implementation specifications. The runnable example is deliberately narrower.

**I-CARE dependency.** The repository describes I-CARE as a developing CMS quality measure. An authoritative measure identifier, specification version, population definition, and executable logic were not supplied or identified in the public sources reviewed. This guide does not infer them from the acronym. Illustrative rules use a `demo-readiness` namespace and must not be represented as CMS requirements or I-CARE scoring.

## 1 Purpose and success criteria

CMS describes iQIES as the Internet Quality Improvement and Evaluation System. The public overview establishes product context, but does not document an integration API for this proof of concept. Treat the integration boundary in this guide as a proposal to agree with the iQIES team. [CMS iQIES overview](https://qtso.cms.gov/software/iqies)

The demonstration should show a provider submitting a document, a FHIR server making it discoverable, and the Inspector returning reproducible findings linked to source data. The first supported payload is a FHIR R4 JSON document Bundle referenced by a TOC DocumentReference attachment URL. Generative AI, probabilistic interpretation of narrative, and automatic correction of submitted data are outside scope.

The initial end-to-end demonstration succeeds when:

- An authorized operator can select a configured source and inspect its latest eligible submission within a stated patient or demonstration scope.
- The report identifies the document, patient, claimed authors and custodian, and independently verified sender information when available.
- Structural, profile, terminology, reference, and illustrative readiness findings remain distinguishable and retain their evidence locations.
- An invalid newest candidate is reported; it is never silently replaced with an older valid document.
- Replaying captured inputs with the same configuration produces the same substantive findings and counts.
- A terminology outage, incomplete search, or validator crash cannot produce a successful validation label.

The application evaluates computable rules. It cannot prove that the document is clinically true, complete relative to all care delivered, or sufficient for a whole measurement period merely because the available fields pass checks. FHIR validation itself has similar limits. [FHIR R4 validation](https://hl7.org/fhir/R4/validation.html)

## 2 Standards baseline and decisions

Use FHIR R4 version 4.0.1. The published PACIO TOC artifacts page identifies package `hl7.fhir.us.pacio-toc#1.0.0` and its Bundle, Composition, and DocumentReference profiles. Use the published package as the initial comparison baseline. [PACIO TOC artifacts](https://hl7.org/fhir/us/pacio-toc/artifacts.html)

| Decision | Proposed first implementation |
| --- | --- |
| Payload | JSON FHIR document Bundle; inspect the original bytes |
| Discovery | Configured source and scope; explicit ordering policy |
| Validation | Local HL7 Java validator behind a small adapter |
| Terminology | Controlled local service with pinned content and expansions |
| Evaluation | Versioned deterministic data readiness rules |
| Integration | Asynchronous inspection API with JSON and HTML reports |
| Persistence | SQLite job metadata and protected artifact files for one workstation |
| Demonstration data | Synthetic data only |

Configure these canonical profile URLs independently of display names:

```text
http://hl7.org/fhir/us/pacio-toc/StructureDefinition/TOC-DocumentReference
http://hl7.org/fhir/us/pacio-toc/StructureDefinition/TOC-Bundle
http://hl7.org/fhir/us/pacio-toc/StructureDefinition/TOC-Composition
```

**Development baseline caution.** A read-only inspection of the neighboring TOC IG checkout on September 21 found branch `mlt-postpub`, commit `1c0a30ad7bf3ecb74c7a03f0daefd8fa900b3c1e`. Its `TOCBundle.fsh` has the document-type constraint commented out, and `sushi-config.yaml` uses `current` for some dependencies. A version label of 1.0.0 therefore does not establish identical package content. This is a local observation, not a claim about the published package.

If the demonstration needs that development branch, build and archive its package and dependency closure under a separate baseline identifier. Record package SHA-256 hashes, source commit, build inputs, and validator configuration. Never substitute it silently for the published baseline. The Inspector's document-only contract still requires `Bundle.type = document`, even if the selected profile permits additional Bundle types.

Before accepting a baseline, inventory the actual package manifest and inherited profiles. Resolve every dependency to an immutable artifact, including any originally declared as `current`. Do not hand-select a newer US Core or PACIO dependency without checking compatibility. Preserve a manifest of package IDs, versions, canonical URLs, and hashes.

## 3 Architecture and responsibilities

![System context and inspection components](diagrams/architecture.svg)

Figure 1. The Inspector reads source data and retains a separate inspection record. The future measure engine is an optional downstream consumer.

**Sending system.** Assemble the clinical document with its Composition and referenced resources. Store the document and publish its TOC DocumentReference after the attachment is available. Send enough identity and submission metadata for attribution. A successful HTTP write is a storage acknowledgement, not evidence of complete conformance.

**FHIR server.** Store and expose DocumentReference plus the referenced document through Bundle, Binary, or an agreed attachment service. Authenticate callers, enforce resource access, and expose the capabilities required by the retrieval contract. Preserve document versions or supply immutable attachments.

**Inspector.** Discover candidates, freeze the selected input, resolve document references, collect attribution evidence, run validation and readiness rules, and publish a report. The source connector, validator adapter, rule engine, and report writer are separate modules in one deployable service. A small worker process is sufficient for the POC; a distributed microservice architecture is unnecessary.

**iQIES integration.** An authorized caller requests an inspection and retrieves its status/report using a source alias rather than an arbitrary URL. iQIES ownership of ingestion, patient matching, and acceptance decisions remains an integration decision. Do not assume the POC can write directly into existing iQIES stores.

**AQR collaboration.** Ask the AQR team to confirm its remit, available CQL artifacts, engines, and measure stewardship process. Reuse authoritative measure logic where it exists. The Inspector contributes retrieval, input quality evidence, and traceable readiness results.

## 4 Submission and discovery contract

A document Bundle is a stored clinical document; it is not a transaction request. Posting a document to `[base]/Bundle` does not, by itself, create every embedded resource as an independently searchable resource. If a sending system uses a transaction to store the document and its index, the transaction is an outer transport envelope; the referenced payload remains a document Bundle. [FHIR R4 Bundle](https://hl7.org/fhir/R4/bundle.html)

Agree a source onboarding record containing FHIR base URL, R4 capability evidence, authorization method, accessible patient scope, supported search parameters and sorting, attachment locations, receipt-order mechanism, and maximum payload size. `GET [base]/metadata` is the starting point; capability declarations must be confirmed with contract tests.

**Define latest before writing the query.** For the intended workflow, latest means the most recently accepted submission in the authorized source/scope, ordered by a trusted, server-assigned receipt timestamp and unique sequence. Prefer an ingestion receipt ledger that points to the exact DocumentReference version. The ledger may belong to the source gateway; it does not require a new FHIR resource type.

Where that receipt evidence is unavailable, support an explicitly named `last-updated-proxy` mode. It orders matching DocumentReferences by `meta.lastUpdated`, which can reflect metadata edits rather than a new submission. Show this limitation in the report. `DocumentReference.date` describes creation of the reference; document clinical time, attachment creation, and submission time must remain separate. [FHIR R4 DocumentReference](https://hl7.org/fhir/R4/documentreference.html)

Illustrative proxy query, constructed with an HTTP client's query encoder:

```text
GET [base]/DocumentReference
  ?_profile=http://hl7.org/fhir/us/pacio-toc/StructureDefinition/TOC-DocumentReference
  &status=current
  &_sort=-_lastUpdated
  &_count=50
```

Add the agreed patient filter where applicable. A global latest-document view is appropriate only for a controlled demonstration dataset. This query is a capability-dependent example, not a portable guarantee. `_profile` narrows declared profile membership; it does not establish conformance. If unsupported, scan a bounded authorized candidate set and apply the documented declaration/type policy locally, recording the fallback. Never silently broaden authorization scope. [FHIR R4 search](https://hl7.org/fhir/R4/search.html)

**Selection algorithm.** Fix a cutoff and selection policy, follow authorized `next` links, and consider only actual match resources. Sort by the agreed timestamp descending, then logical ID and opaque version ID lexically for ties. Gather the complete boundary-timestamp group before selecting. A lexical tie-break provides repeatability, not clinical precedence. Where search snapshots are unavailable, detect changes across pages and fail or restart within a bounded retry policy. An incomplete or capped scan cannot claim a globally latest result.

Select the latest candidate first, then validate it. Keep invalid candidates visible. Record excluded statuses, replacement relationships, filters, cutoff, selected ID/version, and ordering basis. Never search backward until a document passes. In receipt mode, an unavailable receipt target is a retrieval failure for that submission.

## 5 Retrieval and immutable evidence

![Inspection workflow and failure handling](diagrams/workflow.svg)

Figure 2. Each inspection preserves inputs before evaluation. Failures remain visible as explicit stage outcomes.

Read the selected version with `DocumentReference/{id}/_history/{versionId}` when supported. If the server cannot provide historical reads, capture the returned bytes and version metadata and label the source as mutable; detect changes before and after dependent retrieval where possible. Save raw bytes before parsing, with restricted permissions and a SHA-256 digest.

Inspect every `content` entry. Choose the attachment matching the configured FHIR JSON representation and format policy. Do not automatically choose `content[0]`. If more than one eligible attachment describes different content and the source contract provides no deterministic preference, report ambiguity and stop dependent evaluation. Record the selected array index and URL.

The first implementation supports an attachment URL yielding a Bundle or a FHIR Binary containing JSON. For Binary, decode `data`, enforce the decoded size limit, and check its content type. Inline attachment data and XML can be separately enabled later; otherwise report them as unsupported without calling the document invalid solely for using a valid FHIR representation.

Resolve relative URLs against the configured FHIR base. Check scheme, exact approved origin and allowed path before every fetch, including pagination and redirects. Disable redirects initially. Use source-specific authorization; never forward the FHIR bearer token to a different attachment origin. Enforce network egress rules and DNS/address checks against unapproved internal endpoints. A URL originating in a FHIR resource is still untrusted input.

Compare declared size and attachment hash when supplied and applicable to the retrieved representation. R4 Attachment.hash uses base64-encoded SHA-1; the Inspector's independent SHA-256 audit digest is a different field and does not replace it. Neither hash proves sender identity. Preserve the exact document bytes rather than a reserialized JSON approximation. [FHIR R4 Attachment definitions](https://hl7.org/fhir/R4/datatypes-definitions.html#Attachment.hash)

Apply configurable bounds before parsing: proposed starting limits are 20 MiB decoded document bytes, 10,000 Bundle entries, 100 search pages, 30 seconds per network request, and 120 seconds per validator invocation. These are POC policy choices to tune with representative data. Exceeding a bound yields an explicit incomplete or unsupported result, never an empty successful report. Retry transient reads at most twice with a bounded delay; do not retry authorization failures as if they were network outages.

## 6 Resource extraction and identity

Index all Bundle entries, preserving entry order, fullUrl, resource type, ID, version, and original JSON pointer. Then traverse the Composition's clinical and administrative references to identify the document graph. Validation covers all entries, including resources outside the measure-relevant graph; readiness checks consume only evidence permitted by their rule definitions. A FHIR document is anchored by its first-entry Composition and includes the resources needed for its document context. [FHIR R4 documents](https://hl7.org/fhir/R4/documents.html)

Use a resolver with explicit precedence and ambiguity detection:

1. Resolve a `#contained-id` only within the resource containing the reference.
2. Resolve an exact `urn:uuid:` or absolute fullUrl within the Bundle.
3. Resolve relative `ResourceType/id` using FHIR Bundle base-context rules; honor a requested history version.
4. Reject ambiguous matches, missing required targets, and type mismatches as findings.
5. Fetch external support resources only under a configured policy, recording their versions and separate provenance.

Do not treat a bare ID as globally unique or silently choose among duplicate logical IDs. Use the FHIR reference rules, including the relationship between fullUrl and relative references. Do not strip version suffixes indiscriminately. [FHIR R4 references](https://hl7.org/fhir/R4/references.html)

Keep the captured document immutable. A required document reference that is missing inside the Bundle remains a document-integrity finding even if the resource can be found elsewhere. Optional external enrichment can add information to the report; it must not repair the original silently. Traverse recursively with visited keys and depth/size limits. Nested documents get their own boundary and do not automatically join the primary measure dataset.

**Patient consistency.** Compare the resolved identity of the DocumentReference subject, Composition subject, and patient-scoped clinical resources. Compare identifiers as system/value pairs under the source's patient matching policy. Different local Patient IDs are not proof of different people, and identical names are not proof of the same person. Conflicting or unresolved identity blocks dependent readiness rules and is reported separately from structural validation.

## 7 Sender and provenance reporting

Distinguish the authenticated submitter from clinical authors, the document custodian, and the organization represented in a care encounter. These roles may refer to different people and organizations. A DocumentReference and the document it indexes can also have different provenance. [FHIR R4 DocumentReference](https://hl7.org/fhir/R4/documentreference.html)

| Report field | Evidence to preserve | Interpretation |
| --- | --- | --- |
| Verified submitter | Trusted receipt, authenticated client, mapped organization | Transport identity when independently established |
| Claimed author | DocumentReference.author and Composition.author | Assertion made by the submitted resource |
| Claimed custodian | DocumentReference.custodian and Composition.custodian | Organization maintaining the document |
| Provider affiliation | PractitionerRole.practitioner and organization | Resolve roles without merging distinct providers |
| Patient | Subject references and identifier system/value | Apply access controls and display minimization |
| Clinical episode | Encounter and service period | Context for later temporal rules |
| Provenance activity | Provenance targets, agents, recorded and occurrence | Attribute activity to the exact resource/version |

Where supported, query Provenance for the selected DocumentReference, Bundle, and relevant resources, following pagination. Preserve `agent.who`, `agent.onBehalfOf`, agent role/type, `entity`, `recorded`, occurrence, and versioned target references. Provenance is additional evidence; an unverified sender-supplied Provenance resource is not independent authentication. [FHIR R4 Provenance](https://hl7.org/fhir/R4/provenance.html)

Use attribution states `verified`, `asserted`, `unresolved`, and `conflicting`. For example, a custodian named in the document is `asserted`; a gateway receipt bound to an authenticated organizational client may be `verified`. Record the verification method. A missing sender identity should produce a specific finding and show `unresolved`, rather than guessing from the first Organization in the Bundle.

Resolve references in the captured graph before querying external administrative resources. Record external identity lookups separately so that a later directory change cannot alter an old report. Validate and capture such resources if they are used as evidence. Keep identifier namespaces explicit; do not equate an NPI, CMS certification number, and FHIR logical ID.

## 8 Validation layers and local validator

Run checks in layers and retain stage coverage. FHIR validation can check structure, cardinalities, invariants, profiles, and computable terminology bindings, but it does not establish every narrative or business requirement. [FHIR R4 validation](https://hl7.org/fhir/R4/validation.html)

| Layer | Checks | Responsible component |
| --- | --- | --- |
| Acquisition | Authorized retrieval, media type, limits, hashes | Source connector |
| Base FHIR | Resource types, datatypes, required fields, invariants | HL7 validator |
| IG conformance | Explicit TOC profiles and inherited constraints | HL7 validator with locked packages |
| Terminology | Codes, binding strength, versions and units | Validator and controlled terminology service |
| Document integrity | Reference resolution, subject consistency, document scope | Inspector graph checks |
| Measure readiness | Required evidence, timing and completeness | Versioned rule pack |

Run the validator on the DocumentReference and on the intact Bundle against explicit expected profiles; claimed `meta.profile` alone is insufficient. Preserve Bundle context to avoid false unresolved-reference errors caused by validating extracted resources alone. Add targeted resource validation when the rule pack requires a profile not already enforced by Bundle constraints. Apply the expected Composition profile to the root in context. Record every profile actually applied.

The local CLI isolates conformance tooling from the web application and makes the execution parameters reviewable. Obtain an approved validator release from the official project, pin its JAR digest and compatible Java runtime, and exercise it on known-good and known-bad fixtures. The original Confluence link could not be retrieved during this review; validate command behavior using the chosen binary's help and release documentation. [HL7 validator releases](https://github.com/hapifhir/org.hl7.fhir.core/releases)

Illustrative command template, to verify against the selected release:

```bash
java -jar "$VALIDATOR_JAR" "$BUNDLE_FILE" \
  -version 4.0.1 \
  -ig "$TOC_PACKAGE_FILE" \
  -profile http://hl7.org/fhir/us/pacio-toc/StructureDefinition/TOC-Bundle \
  -tx "$LOCAL_TERMINOLOGY_URL" \
  -output "$OUTCOME_FILE"
```

`TOC_PACKAGE_FILE` is the locked local package archive. Preload the full dependency closure and control network egress: supplying one archive does not prove that all dependencies are local. Use an isolated work directory per invocation. Launch with an argument array, `shell=False`, bounded runtime, memory limits, and protected stdout/stderr. Do not construct a shell command from document content.

Parse structured OperationOutcome output; retain the raw result and invocation manifest. Preserve severity, code, details, diagnostics, expression, and legacy location when present. Test whether the selected CLI emits one OperationOutcome or a results container for the chosen invocation. Missing, malformed, or unexpected output is a tool failure. An exit code alone is neither proof of successful validation nor sufficient classification of a data error. [FHIR R4 OperationOutcome](https://hl7.org/fhir/R4/operationoutcome.html)

## 9 Determinism and outcome semantics

Use an explicit run manifest: raw input hashes; selected IDs and versions; attachment representation; application commit; rule pack hash; FHIR version; validator JAR/Java versions; package closure; terminology versions/expansions; policy hash; source cutoff; and measurement period if relevant. Time-sensitive rules receive an explicit evaluation time. Do not depend on the wall clock or an unrecorded live terminology expansion.

Choose controlled local terminology for a complete demonstration. Pin code-system releases, expansion parameters, and value-set content. A missing terminology service or unsupported binding produces incomplete coverage. `-tx n/a`, if used for a structural-only troubleshooting run, must label terminology as not performed; it cannot produce a fully validated result. Cached answers need versioned keys and a recorded cache baseline.

![Independent result dimensions](diagrams/outcomes.svg)

Figure 3. Data findings, execution coverage, and readiness are separate dimensions. Actual measure calculation remains optional.

Each required stage has state `complete`, `incomplete`, `failed`, or `not-run`. The job has state `queued`, `running`, `completed`, or `failed`. A completed job means processing finished; it does not mean the data passed. An incomplete coverage result can coexist with known errors.

Use `pass`, `fail`, or `indeterminate` for conformance: known conformance errors imply fail; otherwise missing required coverage implies indeterminate; only complete required coverage with no errors permits pass. Warning and information counts remain visible. Readiness is `ready`, `not-ready`, `indeterminate`, or `not-evaluated`; record per-rule `pass`, `fail`, `unknown`, or `not-applicable` with the reason. A severity and a readiness decision are distinct properties.

Do not convert an unknown patient identity, unavailable terminology lookup, or absent measurement period into a false clinical assertion. A missing required data element may legitimately make the document not ready while the patient's numerator/denominator membership remains unknown. Actual measure results are `not-evaluated` until an approved measure engine and sufficient dataset are supplied.

For reproducible comparison, sort findings by stable rule/source key and evidence path. Preserve all raw findings; any presentation grouping retains counts and links to constituent items. Exclude run ID, start/end times, and runtime metrics from substantive-result equality tests. Use exact input hashes plus configuration hashes for cache keys, scoped to tenant/source authorization.

## 10 I CARE rule pack and evidence mapping

The first pack is an illustrative readiness pack. Before enabling an I-CARE pack, obtain the full name and identifier, steward, version/effective date, intended setting, patient/encounter population, measurement period, data elements, temporal logic, value sets, missing-data policy, exclusions, and authoritative expected results. Clarify whether I-CARE is document-level, episode-level, or population-level and whether it is expressed in CQL.

Build a traceability register linking each authoritative requirement to its source section, a FHIR expression, profile/package version, terminology binding, evaluation rule, and positive/negative/unknown fixtures. Have the measure steward review this register. The CMS Data Element Library may help identify standardized assessment items, but item correspondence alone does not establish a measure's inclusion or scoring logic. [CMS Data Element Library](https://del.cms.gov/DELWeb/pubHome)

| Illustrative rule | Candidate evidence | Demonstration behavior |
| --- | --- | --- |
| DEMO-IDENTITY-01 | Composition.subject and DocumentReference.subject | Resolved identities must agree |
| DEMO-EPISODE-01 | Composition.encounter and Encounter.period | Report whether episode context is available |
| DEMO-MEDICATION-01 | Configured medication section and its entries or emptyReason | Distinguish populated, explicitly empty, and missing |
| DEMO-OBSERVATION-01 | Configured Observation code, effective time, value and unit | Check computable usability for a declared requirement |
| DEMO-TIMING-01 | Relevant clinical time and configured interval | Evaluate only when time precision is sufficient |

These are candidate patterns, not assertions that I-CARE requires these elements. Do not hard-code a specific clinical code, threshold, lookback period, or numerator definition until approved. Preserve distinctions between `dataAbsentReason`, empty section reason, omitted data, and an explicit negative answer. FHIR Must Support requirements need actor-specific interpretation; they do not universally mean that every instance must populate the element.

Proposed rule pack contract:

```json
{
  "id": "demo-readiness",
  "version": "0.1.0",
  "authority": "illustrative-only",
  "measureId": null,
  "rules": [{
    "id": "DEMO-IDENTITY-01",
    "implementation": "same_document_subject",
    "dependsOn": ["reference-resolution"],
    "onMissingEvidence": "unknown",
    "blocksReadiness": true
  }]
}
```

Use a registry of approved functions or a constrained, pinned FHIRPath engine. Never evaluate arbitrary Python or SQL embedded in a pack. Each rule returns stable IDs, status, evidence paths, expected condition, observed value, and a short remediation hint. Keep rule-specific data gaps separate from base FHIR/IG violations, so a rule pack cannot silently redefine conformance.

## 11 Relationship to CQL and existing tooling

CQL is a deterministic language for clinical knowledge, including quality measurement. It can express data quality checks as well as population logic. The architectural distinction is responsibility: this POC emphasizes discovery, document integrity, attribution, and explainable input readiness; a CQL evaluation pipeline typically executes approved clinical expressions over a defined dataset. These capabilities can be composed. [Clinical Quality Language tooling](https://github.com/cqframework/clinical_quality_language)

| Concern | Inspector responsibility | CQL or measure tooling role |
| --- | --- | --- |
| Document retrieval | Select and preserve the submitted document | Consume an explicit evaluation dataset |
| FHIR profile checks | Run profiles, invariants and terminology checks | Usually rely on upstream validation; explicit rules can overlap |
| Data usability | Locate missing, ambiguous or inconsistent evidence | Reuse measure-specific expressions where available |
| Temporal and population logic | Pass context and report prerequisites | Execute authoritative clinical logic |
| Results | Inspection report and source evidence | MeasureReport and evaluated population results |

FHIR's quality measurement ecosystem includes Measure and Library artifacts, CQL/ELM logic, and MeasureReport results. The Quality Measure IG describes measure representation, while Using CQL With FHIR addresses CQL's FHIR integration. Do not assume versions of these guides or their data models are interchangeable. [Quality Measure IG](https://hl7.org/fhir/us/cqfmeasures/) and [Using CQL With FHIR](https://hl7.org/fhir/uv/cql/)

The CQFramework translator/runtime and CQF Ruler are concrete prior-art candidates for collaboration and a later execution adapter. Evaluate compatibility, supported FHIR version, packaging, deployment, and licensing before choosing an engine. These tools do not establish which systems AQR currently operates. [CQFramework](https://github.com/cqframework/clinical_quality_language) and [CQF Ruler](https://github.com/cqframework/cqf-ruler)

An eventual adapter can call an agreed implementation of `Measure/$evaluate-measure` with explicit period and subject parameters. The operation evaluates a measure and returns a MeasureReport; support must be verified on the selected server. The Inspector's own JSON report must not masquerade as a MeasureReport. [FHIR R4 evaluate measure operation](https://hl7.org/fhir/R4/measure-operation-evaluate-measure.html)

Agree with AQR on one authoritative implementation of each clinical rule, null/missing-data semantics, value-set versions, patient context, and fixture expectations. If the engine retrieves data from a FHIR endpoint, give it a controlled snapshot or reproducible data provider; otherwise it may evaluate data different from the inspected document. A single latest TOC document may not contain all encounters or observations needed for a longitudinal measure.

## 12 Service and reporting contracts

Proposed API, to be implemented within the Inspector rather than assumed to exist in iQIES:

```text
POST /api/v1/inspections
GET  /api/v1/inspections/{runId}
GET  /api/v1/inspections/{runId}/report
GET  /api/v1/inspections/{runId}/report.html
```

The create request carries `sourceId`, authorized scope, selection mode, baseline ID, rule pack ID/version, and optional measurement period. It returns HTTP 202 and a status Location. Reject unknown configurations with a clear 4xx error; do not accept caller-supplied remote URLs or validator command options. Enforce the caller's source/patient access on both create and report retrieval. An idempotency key is scoped to caller and request digest; return a conflict when reused with different input.

The status endpoint exposes job and stage states. A no-match search returns a completed job with outcome `no-candidate`, validation `not-run`, and a plain explanation; it is not a validation pass. A retrieval or execution failure records available evidence and an actionable error. The report becomes immutable when the job finishes; a retry or reinspection creates a linked new run.

The report should contain:

- Run identity, selection basis/cutoff, source alias, and configuration fingerprint.
- Sender attribution with trust state; authors, custodian, providers, and minimal patient context.
- DocumentReference ID/version, master identifier, status/docStatus, creation date, document identifier, Composition metadata, attachment representation/hash, and clinical period.
- Separate conformance, terminology coverage, integrity, readiness, and measure-calculation results.
- Counts by severity and stage; findings with rule/source, evidence path, diagnostics, and remediation guidance.
- Resource inventory and references to raw outcomes, captured evidence, and the reproducibility manifest.

Illustrative finding shape:

```json
{
  "id": "finding-001",
  "source": "document-integrity",
  "ruleId": "DEMO-IDENTITY-01",
  "severity": "error",
  "status": "unknown",
  "resource": "Composition/example",
  "jsonPointer": "/entry/0/resource/subject/reference",
  "message": "Subject reference cannot be resolved",
  "blocksReadiness": true
}
```

The user interface starts with document and sender identity, followed by separate result badges and a filterable findings list. Allow drill-down to the affected field and source metadata. Display unknown coverage prominently. Escape all diagnostics, titles, and narrative when generating HTML; do not render incoming FHIR XHTML directly as trusted application markup. JSON is the integration output; HTML supports demonstration and review.

## 13 Implementation sequence and code organization

Use a small Python service, typed models, and a local Java validator process for the first implementation. FastAPI, an HTTP client, and SQLite are reasonable proposed components; package versions should be selected and locked during implementation. Existing iQIES language and hosting standards may justify equivalent adapters in another language. Keep domain logic independent of the web framework.

```text
src/inspector/
  api.py                 # Request validation and authorization
  jobs.py                # Persistent job and stage transitions
  sources/fhir.py        # Capability tests and paged discovery
  sources/attachments.py # Controlled attachment retrieval
  documents.py           # Immutable document graph and resolver
  attribution.py         # Claimed and verified identities
  validation/hl7.py      # Local validator process adapter
  rules/                 # Approved deterministic rule functions
  reports.py             # Stable findings and report generation
  storage.py             # Protected artifacts and metadata
tests/
  unit/ contract/ integration/ fixtures/
```

Implement and demonstrate in four increments:

1. **Captured-file inspection.** Load synthetic DocumentReference and Bundle fixtures, preserve bytes, build the graph, run the local validator, and create a JSON report. Exit criterion: known structural defects appear with correct source locations.
2. **FHIR retrieval.** Add capability tests, scoped latest selection, attachment retrieval, receipt/proxy labeling, and provenance collection. Exit criterion: server-submitted documents produce the same findings as captured-file inspection.
3. **Readiness and reporting.** Add the illustrative rule registry and HTML report. Replace or supplement it with a steward-approved I-CARE pack when available. Exit criterion: absent and ambiguous evidence produce the agreed distinct outcomes.
4. **iQIES and AQR demonstration.** Add authenticated asynchronous API integration and optional measure adapter. Exit criterion: the teams can explain each reported decision from the same captured evidence and manifest.

Use named functions and typed result objects. Keep network access out of rule functions. Document public adapter contracts and non-obvious FHIR identity handling; avoid comments that merely restate assignments. Errors should identify stage, safe error code, and retryability. Do not use broad exception handling to replace failed processing with empty findings.

**Executable companion.** `examples/report_core.py` demonstrates coverage-aware conformance aggregation, OperationOutcome severity counting, and readiness classification with no external dependencies. `examples/test_report_core.py` tests the boundary cases. It is reference code for one module, not a FHIR parser, complete validator, or service. Run from the repository root:

```bash
python3 docs/design/examples/report_core.py
python3 -m unittest discover -s docs/design/examples -v
```

## 14 Deployment and demonstration runbook

The proposed local stack contains a synthetic-data FHIR R4 server, the Inspector API and worker, the pinned validator JAR and packages, a controlled terminology service, and protected artifact storage. Use one worker initially to bound JVM memory and simplify reproducibility. A persistent validator process may reduce startup cost later, after checking isolation and concurrency behavior.

Create a deployment manifest with container image digests or equivalent runtime locks, package hashes, source capabilities, baseline configuration, synthetic fixtures, and expected findings. Store tokens in environment-managed secrets. Package cache creation belongs to setup, not an unpredictable first patient inspection. Configuration placeholders are not an executable deployment; implement the stack and run this checklist before claiming an end-to-end demonstration.

1. Verify source metadata and the actual search/sort/history behaviors with synthetic data. Verify that unsupported search parameters are detected, not ignored.
2. Start terminology and validator prerequisites; run known-good and known-bad conformance fixtures. Confirm supported code-system/value-set versions.
3. Submit the Bundle or Binary, then its DocumentReference. Capture receipt identity and ordering evidence, or explicitly enable proxy mode.
4. Request an inspection and follow the job status. Open JSON and HTML reports and verify sender attribution, document metadata, stage coverage, and source-linked findings.
5. Submit a newer defective document and rerun. Show that it is selected and reported, rather than skipped in favor of the earlier document.
6. Demonstrate a missing required readiness element, broken reference, terminology outage, and validator timeout. Explain the different resulting states.
7. Replay captured inputs under the same manifest and compare substantive reports. Then change a rule pack version intentionally and show a separately labeled reinspection.

Record the source server build, validator runtime, package manifest, commands, fixture hashes, outcome counts, and observed latency. Measure cold and warm validator execution separately. Proposed performance target: finish a 5 MiB / 1,000-entry synthetic document within two minutes on the agreed demonstration workstation after cache preparation. Treat this as a benchmark target, not measured performance or a product guarantee.

For a larger deployment, move metadata to a managed database, use encrypted object storage, add a durable queue and bounded workers, and define retention, access auditing, disaster recovery, and operational ownership. Preserve the same report and manifest contracts. No production authorization, certification, or CMS acceptance is implied by this POC.

## 15 Test matrix and acceptance evidence

| Scenario | Required observable result |
| --- | --- |
| Known-good document and complete services | Conformance pass only after all required checks complete |
| Missing required profile element | Error and exact affected field; conformance fail |
| TOC profile declaration but invalid content | Declared membership does not bypass validation |
| Newest candidate invalid | Newest candidate retained and its findings shown |
| Equal timestamps across search pages | Complete tie group and stable policy applied |
| Search truncated or changed mid-scan | No unsupported claim of latest selection |
| Transaction supplied as document | Explicit document-contract rejection |
| Multiple eligible attachments | Deterministic contracted choice or ambiguity finding |
| Binary JSON and relative URL | Correct decoding, source-bound resolution and limits |
| Duplicate fullUrl or unresolved reference | Integrity findings; no arbitrary target selection |
| Patient or provenance conflict | Conflict shown and dependent rules blocked |
| Missing value versus explicit absence | Distinct rule outcomes with source evidence |
| Terminology unavailable | Coverage incomplete; no complete-validation pass |
| Validator timeout or malformed output | Tool failure distinct from data findings |
| Unauthorized attachment or redirect | Fetch blocked without forwarding credentials |
| Replay with identical locked inputs | Equal substantive findings and counts |

Use unit tests for rule semantics and reference resolution; contract tests for the exact FHIR server and validator adapters; integration tests for submission through report generation. Maintain synthetic positive, negative, and unknown fixtures with explicit expected outcomes. Validate fixtures before naming one conformant; an example from an IG is useful test input but not proof that it passes the selected baseline.

The acceptance record should include which tests were actually run, input and configuration hashes, expected versus observed findings, and unresolved gaps. A demonstration with illustrative rules cannot satisfy acceptance of the I-CARE mapping. That requires steward-approved specifications and expected cases.

**Verification for this delivery.** The companion aggregation example and its tests are executed as part of preparing this guide. The Word guide and diagrams are rendered and visually reviewed. No FHIR server, local validator JAR, terminology endpoint, production iQIES API, or authoritative I-CARE artifact was supplied for an end-to-end test. Implementation milestones above remain proposed work.

## 16 Additional decisions and risks

**Coverage beyond one document.** A latest-document demonstration is useful for intake quality, but a measure may require multiple encounters, assessment versions, or a full reporting period. Define dataset completeness separately from document validity. Decide whether later stages need a longitudinal query or cohort ingestion process.

**Time and amendments.** Preserve timestamp offsets and precision. Do not turn a date-only clinical event into a precise instant. Define amended, appended, replaced, and entered-in-error document handling with the source team. Reinspection should link to the original run and retain both results rather than overwrite history.

**Privacy and operational controls.** Use synthetic fixtures initially; minimize patient details in dashboards and logs. Reports, validator diagnostics, attachments, and hashes tied to patient records need the same access and retention controls as other sensitive artifacts. Establish encryption, least-privilege access, deletion policy, audit trails, and data-use approval before real patient data is introduced.

**Terminology and rule governance.** Budget for terminology licensing, version updates, expansion reproducibility, and package compatibility review. Assign ownership for distinguishing source-data defects from incorrect IG constraints, terminology gaps, and rule bugs. Keep suppressions explicit, scoped, time-limited, and visible; never delete raw findings.

**Scope of meaning.** Avoid deriving computable clinical facts from free text. A narrative can be present without satisfying a coded-data requirement. Unit conversion, score derivation, and code mapping need explicit, tested rules and provenance; preserve original values alongside any derived evidence.

**Team decisions needed before integration.** The product owner should confirm the authoritative I-CARE specification and demonstration scenario. The FHIR platform team should supply receipt ordering, authorization, and capability details. The iQIES team should agree API/report consumption and acceptance ownership. AQR and the measure steward should agree executable measure logic and expected fixtures. These decisions do not block construction of the generic inspection pipeline, but they do block claims of official measure support.

## 17 Sources and artifact maintenance

Primary sources were reviewed September 21, 2026. Links to unversioned guide landing pages can change; archive the exact implementation packages and measure artifacts used for a run. Source citations support standards facts; architecture choices, limits, endpoints, and the roadmap in this guide are recommendations.

- [CMS iQIES overview](https://qtso.cms.gov/software/iqies) establishes product context.
- [PACIO TOC published artifacts](https://hl7.org/fhir/us/pacio-toc/artifacts.html) identifies the published package and profiles.
- [PACIO TOC DocumentReference profile](https://hl7.org/fhir/us/pacio-toc/StructureDefinition-TOC-DocumentReference.html) defines the document index profile.
- [FHIR R4 documents](https://hl7.org/fhir/R4/documents.html), [Bundle](https://hl7.org/fhir/R4/bundle.html), and [references](https://hl7.org/fhir/R4/references.html) define document structure and reference context.
- [FHIR R4 DocumentReference](https://hl7.org/fhir/R4/documentreference.html), [search](https://hl7.org/fhir/R4/search.html), and [Provenance](https://hl7.org/fhir/R4/provenance.html) support discovery and attribution.
- [FHIR R4 validation](https://hl7.org/fhir/R4/validation.html), [OperationOutcome](https://hl7.org/fhir/R4/operationoutcome.html), and [validator releases](https://github.com/hapifhir/org.hl7.fhir.core/releases) support the validation adapter design.
- [Using the FHIR Validator](https://confluence.hl7.org/spaces/FHIR/pages/35718580/Using+the+FHIR+Validator) is the user-provided operational reference; retrieval was unavailable during this review.
- [FHIR R4 Attachment definitions](https://hl7.org/fhir/R4/datatypes-definitions.html#Attachment.hash) distinguish the standard attachment hash from the Inspector audit hash.
- [Using CQL With FHIR](https://hl7.org/fhir/uv/cql/), [Quality Measure IG](https://hl7.org/fhir/us/cqfmeasures/), and [evaluate measure](https://hl7.org/fhir/R4/measure-operation-evaluate-measure.html) describe the measure execution integration surface.
- [CQFramework tooling](https://github.com/cqframework/clinical_quality_language) and [CQF Ruler](https://github.com/cqframework/cqf-ruler) are implementation prior art to evaluate with AQR.
- [CMS Data Element Library](https://del.cms.gov/DELWeb/pubHome) is a candidate source for standardized assessment item mapping, subject to measure-specific review.

The Markdown file is the editable prose source. The Word file contains the same guide with formatted tables, hyperlinks, and figures. Each diagram has an SVG for reuse and a `.drawio` file containing editable shapes, labels, and connectors. Open the `.drawio` file in diagrams.net to revise it, then export a replacement SVG and update the Word figure. Diagrams are not flattened screenshots in the editable files.

The `tools/build_artifacts.py` script regenerates the initial diagrams and Word layout from the Markdown and diagram definitions. It will overwrite generated diagrams, so preserve manual draw.io edits before running it. The artifact index in `README.md` describes dependencies and verification evidence.
