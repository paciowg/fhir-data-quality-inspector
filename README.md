# FHIR Data Quality Inspector

A standalone application which analyzes FHIR data in context of one or more IGs needed to support a given goal or quality measure.|

The initial scope will test the PACIO Transitions of Care (TOC) FHIR IG in support of a developing CMS I-CARE quality measure with subsequent use cases that apply to other CMS quality measures.

See [Run on GitHub](docs/github-deployment.md) for the live Inspector in a private Codespace and the simulated demo on GitHub Pages.

## Initial connected prototype

The connected prototype uses the TOC CI package, the configured PACIO R4 open server, a local HL7 validator, and real terminology API calls. Only synthetic demonstration data is supported.

```bash
./scripts/setup.sh
.venv/bin/python scripts/prepare_baseline.py
./scripts/start.sh
```

Open [the live prototype](http://127.0.0.1:8766/live/). Search for a TOC document, select a result, then choose **Inspect selected document**. The expandable synthetic demonstration tools also provide local fixtures and publication of uniquely named examples. Read the [implementation notes](docs/design/implementation-status.md) for configuration, CI constraints, tested behavior, and remaining limits. Examples with deliberate defects are in [examples/](examples/README.md).

Requirements: Python 3.11+, Java (tested with 24.0.2), curl, and sufficient memory for a 3 GiB validator heap. Setup creates `.venv` and installs `requirements.txt`, including `python-docx` for Word generation. The application itself uses the standard library. Java, curl, and optional Node.js diagram tooling are system dependencies, not Python packages. First validation takes several minutes. The default deliberately reports incomplete full-IG terminology coverage; official I-CARE calculation is disabled.

### Service lifecycle (macOS/Linux)

`./scripts/start.sh` runs the API, UI, and inspection worker together in the background using `.venv`. It waits for HTTP readiness and logs to `.runtime/service.log`. Repeating the command is safe. Use `./scripts/start.sh --port 8767` to choose another port; only one service may use this workspace's evidence store.

`./scripts/stop.sh` sends SIGTERM to the identified managed process, closes HTTP intake, and lets accepted requests and queued inspections finish. It waits up to 60 seconds by default. Use `./scripts/stop.sh --timeout 900` for a longer wait. A timeout leaves shutdown draining; it never force-kills the validator or discards queued work. Rerun the stop command after checking the log. SIGINT/Ctrl-C also drains work when running `.venv/bin/python -m inspector` in the foreground; use Ctrl-C in that terminal to stop a foreground process.

Scripts work from any directory. Set `PYTHON_BIN=/path/to/python3` when running setup to select the interpreter. Activation is optional (`source .venv/bin/activate`); the lifecycle scripts select `.venv` automatically. Run tests with `.venv/bin/python -m unittest discover -s tests -v`. Baseline preparation is a separate, explicit step and is not repeated by start/stop. The service also hosts the simulated UI at `/prototype/`, so a second static-file server is unnecessary.

### Live validation and downloads

The UI shows the installed baseline's HL7 validator version and the captured version for each inspection. During an inspection, the left pane shows the stage, elapsed time, and estimated completion; the right pane streams captured console output by polling every 1.5 seconds. Progress uses stage and elapsed time against a seven-minute planning baseline, not a percentage supplied by Java. It stays below 100% until the job completes; a completed job can still contain validation errors.

Choose **All output**, **Warnings and errors**, or **Errors only** to filter the console, and turn **Follow output** off to read earlier messages. Console severity is inferred from keywords because Java output is unstructured. Filtering changes only the display. The window retains the latest 64 KiB per validator invocation; the download contains complete captured output. Quiet loading periods do not necessarily mean the process is stuck.

The Terminology tab displays submitted code systems, codes, displays, and FHIRPath locations for passed, failed, and unknown checks. Expanded details include the JSON pointer, terminology provider, returned version, request, and response. A ValueSet result applies to the submitted CodeableConcept as a whole and does not assert that every individual coding passed.

**Download validator output** exports console logs, invocation commands, and available OperationOutcome JSON as one text file; during execution this is a snapshot. **Download report JSON** exports the complete structured report. **Download entire report (ZIP)** includes that report and the captured evidence listed in its manifest, including validator and terminology files. Report downloads become available when the job finishes, including failed jobs with partial evidence. Existing reports remain readable.

Read-only API endpoints under `/api/v1/inspections/{id}` are `/monitor`, `/validator-output`, `/report`, and `/report.zip`. The ZIP is an evidence package, not a standalone copy of the Java runtime or IG package cache.

### Find and select TOC documents

The live workspace searches the configured FHIR server for current DocumentReferences with `type=18761-7`. This search is not restricted to the Inspector demonstration tag or a declared TOC profile; inspection validates the selected resource against the configured profiles. A matching type code is not proof of TOC conformance. Continue to use synthetic test data on this public endpoint.

Patient first and last names become `patient:Patient.given` and `patient:Patient.family`. Author name uses the selected target type, for example `author:PractitionerRole.practitioner.name` or `author:Practitioner.name`. Organization name uses either `custodian:Organization.name` or `author:PractitionerRole.organization.name`. These are server-side FHIR prefix searches combined with AND. Display-only references cannot participate in these chains. The UI exposes the exact parameters sent; unsupported-search warnings fail the search rather than dropping filters.

Results are ordered by `meta.lastUpdated` descending and labeled **Submitted (last-updated proxy)**. This is not a verified submission receipt: edits can change order. `DocumentReference.date` is displayed separately. Names come from included Patient, Organization, PractitionerRole, and Practitioner resources, with reference display/ID fallbacks when unavailable. The search follows bounded pagination and fails with a request to narrow the search if it exceeds 20 pages or 1,000 documents.

Selecting a result binds the inspection to that search snapshot's DocumentReference ID and version. The Inspector uses a historical read and does not substitute the newest document. Search snapshots are saved in `.runtime/searches`; selected-run context is retained with the run and exported report. The attachment follows the existing same-server retrieval rules; an unversioned attachment URL can still change independently of its DocumentReference.

The banner shows patient, custodian, authors, author organizations, document ID/version, dates, status, and content types. It changes when another result or historical run is opened. **Clear / new document** resets the banner, filters, results, report, and monitor. It does not cancel a running inspection; that run remains accessible in history.

The search API is `POST /api/v1/documents/search` with optional `author`, `authorType`, `organization`, `organizationRole`, `given`, and `family` string fields. It returns a `searchId` and result contexts. Queue a selection with `POST /api/v1/inspections` and `{"mode":"selected","searchId":"...","documentId":"..."}`. `GET /api/v1/inspections/{id}/context` reads the run's saved banner context.

## Design and UI prototype

- [Design guide and editable diagrams](docs/design/README.md)
- [Interactive UI test harness](prototype/README.md)
- [UI walkthrough and screenshots](docs/design/ui-mockups.md)

Run the synthetic-data UI from the repository root:

```bash
python3 -m http.server 8765 --bind 127.0.0.1
```

Then open [the local prototype](http://127.0.0.1:8765/prototype/). It includes inspection reports, evidence drill-down, provenance, replay, run history, and eight deterministic test scenarios. FHIR and validator responses are simulated; no live integration or official measure calculation is enabled.
