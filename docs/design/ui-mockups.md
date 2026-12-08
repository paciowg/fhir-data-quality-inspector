# UI mockups and interactive test harness

Prepared September 21, 2026. These mockups implement the inspection workflow from the [design guide](fhir-data-quality-inspector-guide.md) as a working, dependency-free browser prototype.

The prototype uses synthetic FHIR fixtures and simulated validator outcomes. It demonstrates interaction and reporting contracts; it does not connect to a FHIR server, load IG packages, invoke the Java validator, or calculate an official I-CARE measure. No generative AI is used in its logic.

## Open the harness

From the repository root:

```bash
python3 -m http.server 8765 --bind 127.0.0.1
```

Open [the interactive prototype](http://127.0.0.1:8765/prototype/). The [implementation README](../../prototype/README.md) describes the source files, tests, and integration boundary.

## 1. Document inspection

Select a scenario and run the inspection. The pipeline shows discovery, retrieval, reference resolution, validation, and report generation. A completed job can contain data errors: job completion and data quality remain separate.

Four result cards distinguish FHIR conformance, check coverage, illustrative data readiness, and measure calculation. Document integrity appears alongside findings and provenance. Filters and search narrow the findings; each finding opens a drawer with its source path, observed evidence, and suggested next step.

![Desktop document inspection with independent result cards and source-linked findings](../../output/playwright/inspection-desktop.png)

The default scenario deliberately selects a defective newest document. It never silently substitutes an older document that passes the checks.

## 2. Evidence, provenance, and replay

The **Document & provenance** tab identifies the synthetic submitting organization, author, custodian, and patient. It distinguishes a trusted synthetic receipt from identities merely asserted in a document. Candidate timestamps show why the newest document was selected. A resource selector displays the captured synthetic DocumentReference or document Bundle.

The **Run manifest** tab exposes the baseline labels, simulated validator adapter, and input/configuration SHA-256 hashes. **Replay & compare** evaluates the captured fixture again and compares substantive results while excluding run IDs and execution timestamps. **Export JSON** downloads the report, captured fixture, and manifest.

The hashes cover canonical synthetic JSON. They are not hashes of real FHIR HTTP response bytes. The live implementation must capture and hash those original bytes separately.

| View | Saved mockup |
| --- | --- |
| Finding evidence drawer | [Screenshot](../../output/playwright/finding-evidence.png) |
| Document and sender provenance | [Screenshot](../../output/playwright/document-provenance.png) |
| Manifest and replay | [Screenshot](../../output/playwright/run-manifest.png) |
| Inspection history | [Screenshot](../../output/playwright/run-history.png) |
| Mobile inspection | [Screenshot](../../output/playwright/inspection-mobile.png) |

Run history is in memory and resets when the page reloads. Opening a historical report preserves its original scenario. Replaying creates a new run linked to the original.

## 3. Scenario test suite

**Scenario tests** executes eight fixture cases against fixed expectations for conformance, coverage, readiness, job state, and error count. Expand the assertions on a card to inspect expected behavior, or select **Inspect this scenario** to open its report.

![Scenario suite showing eight passing cases](../../output/playwright/scenario-tests.png)

| Case | Expected behavior |
| --- | --- |
| Newest document has errors | Select newest; expose missing status and broken medication reference |
| Complete document | Pass the simulated checks; mark illustrative readiness ready |
| Terminology unavailable | Report incomplete coverage and indeterminate conformance |
| Patient identity conflict | Preserve simulated structural pass while reporting failed integrity and indeterminate readiness |
| Validator timeout | Report failed execution; do not infer that the data is invalid |
| Ambiguous attachments | Stop retrieval before selecting an attachment arbitrarily |
| No matching document | Complete discovery without claiming validation occurred |
| Submission time unknown | Disclose last-updated ordering as a proxy and sender identity as asserted |

These expectations describe this harness. They do not constitute clinical acceptance cases or evidence of PACIO TOC conformance. The intentionally abbreviated fixture is not claimed to conform to the published IG.

## Suggested review walkthrough

1. Open the default report. Compare **Job completed**, **FHIR conformance: Fail**, and **Check coverage: Complete**.
2. Filter to errors, search for `medication`, and open the unresolved-reference finding. Inspect its JSON path and evidence.
3. Open **Document & provenance** and review candidate selection and sender attribution.
4. Open **Run manifest**, replay the captured fixture, and confirm the comparison matches. Export the report and inspect the replay link in **Run history**.
5. Run **Terminology unavailable** and **Validator timeout**. Confirm the UI separates missing coverage from tool failure and invalid data.
6. Run all eight scenarios in **Scenario tests**. Review the identity-conflict and ambiguous-attachment cases.

## Verification

- All 18 Node model tests passed, including scenario contracts, non-mutation, replay, hash sensitivity, incomplete coverage, and explicit failure behavior.
- All eight scenarios ran through the browser inspection flow; the UI suite passed all eight cases with five assertions each.
- Browser checks covered severity filtering, search, evidence details, Escape dismissal and focus restoration, payload selection, replay, JSON download, and run history.
- Inspection layout had no horizontal page overflow at widths of 320, 390, 768, 1024, and 1440 pixels. The scenario grid and evidence drawer also worked at mobile sizes.
- The isolated browser session reported no console errors or warnings and no external resource requests. Saved screenshots were reviewed for desktop and mobile presentation.

This was a Chromium-based browser check, not a complete accessibility audit or a cross-browser certification. Live FHIR, terminology, validator, iQIES, and authoritative I-CARE integrations remain outside this mockup.

## Implementation handoff

The browser source is directly editable in [prototype/](../../prototype/). It uses native HTML, CSS, and JavaScript modules, with no framework, build step, or external font dependency. This keeps the interaction model easy to inspect and adapt.

For a real test harness, replace fixture orchestration with the asynchronous inspection API described in the guide. Preserve the independent outcome dimensions, source-linked findings, immutable captured inputs, and replay lineage. Implement server-side authentication and authorization, safe attachment retrieval, exact response-byte retention, actual package locks, a real validator adapter, and durable job/report storage before enabling live endpoints. The fixture checker is illustrative and must not become the clinical validation engine.
