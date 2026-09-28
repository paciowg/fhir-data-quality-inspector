# FHIR Data Quality Inspector Initial Prototype

Implementation supplement 0.2 | September 21, 2026

The initial prototype now uses real FHIR retrieval, a local HL7 validator, and real terminology API calls with synthetic data. It can publish a uniquely named example to the configured open server, discover the newest tagged document, retrieve its versioned attachment, and produce an inspection report. The original 0.1 guide remains the architectural proposal; this supplement supersedes its published-package baseline and describes the implemented scope.

No additional product decision was needed to begin. Three conditions remain visible in every demonstration: CI content must be frozen for a run, the open server does not authenticate the submitter, and I-CARE readiness rules remain illustrative until an authoritative measure specification is supplied. A clean terminology result alone does not establish complete FHIR or measure conformance.

## 1 Configured baseline

The source is [PACIO R4 test](https://gw.interop.community/pacior4test/open). Its CapabilityStatement advertises FHIR 4.0.1, HAPI FHIR 6.0.0, and the required search, read, historical read, create, and update interactions. Actual submission, scoped search, and versioned retrieval were exercised with synthetic resources.

The profiles come from the requested [TOC continuous build](https://build.fhir.org/ig/HL7/fhir-transitions-of-care-ig/index.html), not the published-release package. The downloaded package identifies itself as `hl7.fhir.us.pacio-toc#1.0.0`, built September 10, 2026. It contains the TOC Bundle, Composition, and DocumentReference profiles. The package is a changing CI build, not an authorized publication.

`config/inspector.json` selects the endpoints, profiles, limits, and validator mode. `config/baseline-lock.json` records the exact TOC archive digest, validator digest, and content fingerprints for 80 packages, including the validator's cross-version support package. The isolated runtime cache retains mutable `current` dependencies as captured bytes. Generated validator index files are excluded from content fingerprints; profile, terminology, manifest, and other package source files are included.

The CI package mixes US Core 8.0.1 and 9.0.0 targets. Both are retained. Two older dependencies request R4 core 4.0.0; the lock records the deliberate choice of the configured 4.0.1 technical correction. No TOC profile was rewritten to make an example pass.

The local validator is HL7 version 6.10.4, executed with Java 24.0.2 during verification. Its command line contains no AI option. Java is given an isolated package home, a 3 GiB heap limit, and a 300-second limit per invocation. Network retrieval by the validator is disabled in the default mode; it reads the frozen packages. Terminology API requests are performed separately by the Inspector.

## 2 Run and use the prototype

Use Python 3.11 or newer, Java, and curl. The Python service uses only the standard library. This keeps the first workstation deployment small; it is not a production HTTP server or an authenticated iQIES service.

```bash
python3 scripts/prepare_baseline.py
python3 -m inspector --port 8766
```

Open [the live UI](http://127.0.0.1:8766/live/). The existing simulated mockups remain available at `/prototype/` on the same service.

1. Select a synthetic example. **Inspect locally** runs actual validators on a generated document without publishing it.
2. **Publish synthetic example** creates new, uniquely named resources on the public test server. The sender helper stores supporting identity resources and the Bundle first, then publishes its DocumentReference with a version-specific Bundle URL. It does not overwrite existing demonstration IDs or delete server resources.
3. **Inspect latest submission** searches only the configured TOC profile and the `inspector-poc-v1` demonstration tag. It selects before validation and retains an invalid newest candidate.
4. Review findings, terminology responses, claimed provenance, resource inventory, and the evidence manifest. Export JSON or reopen a report from persisted run history.
5. **Replay captured evidence** verifies the retained artifact hashes and reproduces the stored observations. It does not rerun Java or ask the live terminology server for new answers. A new inspection is a fresh evaluation and may differ as external terminology changes.

The setup command retains an existing runtime baseline. On a fresh workstation, the committed lock is checked against downloaded/cache content. If the CI build or a dependency changed, setup fails rather than silently adopting new bytes. Restore the archived baseline, or intentionally prepare a fresh runtime with `--accept-new-snapshot` and review the resulting lock changes. Preserve previous runtime evidence before replacing a baseline.

## 3 Synthetic data and terminology

The baseline Bundle contains 17 resources and the 15 required TOC Composition sections. Its clinical context includes diabetes, penicillin allergy, metformin, influenza vaccination, physical therapy, a walking assessment, smoking status, heart rate, and hemoglobin A1c. Sections without supplied clinical information use an explicit unavailable reason; this does not assert that the patient has no condition or no prior care.

The examples use LOINC, SNOMED CT, RxNorm, CVX, UCUM, HL7 codes, and the TOC temporary CodeSystem. The walking assessment uses [LOINC 83204-8](https://loinc.org/83204-8), with a coded assistance answer. These are synthetic demonstrations, not a mapping of CMS I-CARE requirements.

The default terminology service is `https://tx.fhir.org/r4`. The Inspector sends Coding values to [CodeSystem validate code](https://hl7.org/fhir/R4/codesystem-operation-validate-code.html), retaining the request, response, source location, returned version, and status. Four explicit clinical/verification status bindings use [ValueSet validate code](https://hl7.org/fhir/R4/valueset-operation-validate-code.html). TOC temporary codes are checked deterministically against the frozen, complete CodeSystem because the public service does not necessarily host this CI artifact.

Code validity, display validity, and membership in a particular value set are different checks. The `wrong-binding` example supplies a valid condition-status code in an allergy-status element; the code exists, but the allergy value set rejects it. The examples also include invalid code, incorrect display, missing required status, and unresolved document reference cases.

Direct API checks cover coded values and selected bindings, not every inherited IG binding. Therefore the default reports full conformance coverage as incomplete, even when every direct terminology check passes. Known conformance errors still produce `fail`; otherwise incomplete coverage produces `indeterminate`. A terminology outage is `unknown`, not an invalid-code finding.

`validatorTerminology: true` can route Java terminology checks to the configured service, but this optional mode was not accepted as complete in this delivery. It permits Java network activity and does not provide a frozen terminology dataset. Keep the default for the verified demonstration. A controlled terminology deployment and complete IG binding coverage are follow-on work.

## 4 Retrieval and reporting behavior

Latest means the greatest `meta.lastUpdated` within the tagged demonstration cohort and fixed cutoff, with a deterministic ID/version tie-break. It is explicitly a last-updated proxy, since editing an index can change its order. Two complete bounded scans must agree before selection. This detects common changes but is not a transactional server snapshot or a trusted ingestion ledger.

The source adapter rechecks profile, status, tag, identity, and cutoff locally, follows only same-origin pagination links, and fails on incomplete scans. It retrieves the exact DocumentReference version and accepts exactly one JSON attachment URL. Direct Bundle JSON and Binary-wrapped JSON are supported. It saves response bytes before parsing, checks attachment size/SHA-1 when provided, and records independent SHA-256 evidence digests.

Attachment and pagination URLs stay within the configured HTTPS origin and FHIR path. Redirects, path escapes, and nonpublic DNS results are rejected. The default limits are 20 MiB per response, 100 search pages, 10,000 Bundle entries, 30 seconds per HTTP request, and 1,000 coding checks. Selected transient GET failures receive at most two retries; each attempt is recorded.

The report distinguishes job state, conformance, coverage, document integrity, illustrative readiness, and measure calculation. Findings preserve validator FHIRPath expressions without pretending they are JSON pointers. The graph checker reports JSON pointers separately. Incoming resource narrative and diagnostics are escaped in the UI.

Authors, custodian, patient, provider roles, and any embedded Provenance are captured from the document. They remain assertions. The prototype does not query external Provenance or establish an authenticated sender identity.

## 5 API and implementation map

| Interface | Behavior |
| --- | --- |
| POST `/api/v1/inspections` | Queue latest, local fixture, or captured-evidence replay; return 202 |
| GET `/api/v1/inspections` | List recent persisted jobs |
| GET `/api/v1/inspections/{id}` | Read job state, current stage, and completed result |
| GET `/api/v1/inspections/{id}/report` | Download the JSON report |
| GET `/api/v1/inspections/{id}/report.html` | Open the interactive report view |
| POST `/api/v1/examples` | Publish one supported synthetic scenario to the configured server |

Example inspection requests are `{"mode":"latest"}`, `{"mode":"fixture","scenario":"invalid-code"}`, and `{"mode":"replay","replayOf":"RUN_ID"}`. Arbitrary source URLs and validator command arguments are rejected. There is one inspection worker and a bounded queue of eight jobs. SQLite records jobs; `.runtime/runs/{id}` retains evidence and reports. The service binds to loopback, checks Host/Origin on writes, and does not expose its runtime directory as static files.

`inspector/source.py` handles discovery and capture; `documents.py` checks the graph; `validator.py` runs Java; `terminology.py` performs terminology checks; `service.py` orchestrates; `storage.py` persists; and `api.py` exposes the local service. `live/` is the connected UI. `examples/` contains editable JSON fixtures; `scripts/export_examples.py` regenerates them from the fixture builder.

## 6 Verification and observed limits

The baseline synthetic document was successfully published and retrieved from the configured server. Both DocumentReference and Bundle were passed to the actual local validator against explicit TOC profiles, with the Composition profile applied inside the Bundle. All 54 direct Bundle terminology checks passed. Targeted live tests correctly rejected an invalid LOINC code, a wrong display, and a wrong value-set binding.

The baseline validation found one Bundle error: an observation matches both the `simple-observation` and `vital-signs` slices. This is retained in the report. It is an issue to review against the CI slicing definitions; the baseline example is not labeled fully conformant. Full terminology coverage also remains incomplete by design in the default mode.

The first source search encountered HTTP 500 with a server database duplicate-key diagnostic. Bounded retries enabled a subsequent run. This is recorded as a server reliability limitation; a failed search does not become a no-document or passing result.

Cold validator invocations took approximately three minutes each on the authoring workstation. DocumentReference plus Bundle validation therefore took about six minutes, before final terminology requests. The proposal's two-minute performance target has not been met. Loading the full dependency set dominates runtime; a reusable validator process is a practical next improvement after isolation tests.

Run local tests and the opt-in live terminology contract separately:

```bash
python3 -m unittest discover -s tests -v
node --test prototype/model.test.js
python3 scripts/check_terminology.py
```

The current Python suite covers graph resolution, identity, immutable inputs, unsafe URLs, search scope/cutoff/pagination, terminology outage semantics, malformed validator output, API boundaries, persistence, and replay tampering. Browser verification covers the connected UI at mobile and desktop widths. The committed verification record gives the exact completed runs and test counts.

## 7 Remaining acceptance work

Before claiming a conformant positive fixture, resolve the observed TOC slice overlap with the IG maintainers and rerun the locked baseline. Before claiming complete semantic conformance, validate all inherited bindings with controlled terminology content. Before claiming I-CARE support, obtain the authoritative measure definition, mappings, and steward-approved expected cases.

Before using real patient data or connecting iQIES, add authentication, source/patient authorization, managed secrets, protected storage/retention, operational deployment controls, and an agreed iQIES interface. The local standard-library HTTP server, demonstration tag, and public terminology service are suitable only for this initial synthetic-data prototype. API idempotency, durable queue recovery, external provenance enrichment, fresh deterministic Java replay, and broader conformance acceptance tests remain follow-on work.
