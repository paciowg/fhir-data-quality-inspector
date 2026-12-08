# Interactive UI test harness

This dependency-free web prototype implements the design guide's user flows using synthetic fixtures. It makes no FHIR or terminology requests and does not invoke the HL7 validator. Simulated outcomes and illustrative readiness rules are labeled throughout the interface.

## Run

From the repository root:

```bash
python3 -m http.server 8765 --bind 127.0.0.1
```

Open [the prototype](http://127.0.0.1:8765/prototype/). No package installation or build step is required. Use localhost rather than opening the HTML file directly: browser modules and SHA-256 hashing need an appropriate browser context.

## Explore the mockups

- **Document inspection:** choose one of eight scenarios and run the simulated pipeline. The initial report deliberately shows an invalid newest document.
- **Findings:** filter by severity, search by rule/resource, and open a finding to inspect its evidence and suggested next step.
- **Document & provenance:** inspect sender trust, selected/older candidates, and the captured synthetic FHIR JSON.
- **Run manifest:** inspect input/configuration SHA-256 hashes and replay the captured fixture. Comparison excludes run identity and timestamps.
- **Run history:** reopen earlier reports and inspect replay lineage. History exists only in memory and resets on refresh.
- **Scenario tests:** run all eight cases against fixed expectations and inspect individual assertion results.
- **Export JSON:** download the selected report, captured fixture, and manifest.

The layout supports desktop and mobile screens. Navigation, filters, tabs, and the finding drawer support keyboard access; the drawer traps focus, closes with Escape, and restores focus to its originating finding.

## Scenarios

| Scenario | Expected distinction |
| --- | --- |
| Newest document has errors | Keep the newest candidate; show conformance and integrity failures |
| Complete document | Pass all simulated checks; illustrative readiness is ready |
| Terminology unavailable | No complete conformance pass with incomplete coverage |
| Patient identity conflict | Simulated structural pass can coexist with failed document integrity |
| Validator timeout | Execution failure does not establish invalid FHIR data |
| Ambiguous attachments | Stop before retrieval rather than choose the first attachment |
| No matching document | Search completes, but no validation is performed |
| Submission time unknown | Label last-updated ordering as a proxy and sender identity as asserted |

## Implementation

- `fixtures.js`: synthetic resources, scenario mutations, and fixed expected outcomes.
- `model.js`: deterministic fixture checks, coverage semantics, canonical JSON comparison, and SHA-256 hashing. The tiny reference resolver supports only the supplied fixtures; it is not a general FHIR resolver.
- `app.js`: in-memory run lifecycle, screen rendering, evidence drawer, exports, and scenario execution.
- `styles.css`: responsive visual design with reduced-motion support.
- `model.test.js`: scenario and boundary tests using Node's built-in test runner.

Run tests with Node.js 22 or newer:

```bash
node --test prototype/model.test.js
```

The example fixture is intentionally abbreviated and is not claimed to conform to PACIO TOC 1.0.0. A scenario named "Complete document" describes the simulated scenario contract. No published package content is loaded. Hashes identify canonical synthetic fixture/configuration JSON, not a captured response from a real FHIR server. All measure calculation remains `not-evaluated`.

## Connect a real implementation later

Replace the simulation orchestration with the guide's asynchronous inspection API. Keep job state, check coverage, conformance, integrity, readiness, and measure calculation separate. Preserve the source-linked finding contract and immutable report behavior. Implement server-side authorization, safe retrieval, exact byte capture, real package/version locks, and a validator adapter before enabling live sources.

Do not reuse the fixture checks as clinical validation or I-CARE logic. The authoritative I-CARE specification, expected cases, and steward approval remain prerequisites.
