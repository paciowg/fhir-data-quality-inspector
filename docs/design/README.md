# FHIR Data Quality Inspector design package

Design version 0.1, prepared September 21, 2026.

**Implementation update 0.2:** the [connected prototype supplement](implementation-status.md) supersedes the original published-package choice with the user-requested CI snapshot and documents real FHIR, Java-validator, and terminology behavior. The [Word supplement](implementation-status.docx) contains the same implementation notes. The original 0.1 proposal remains below as a dated architecture reference.

Start with the [Markdown guide](fhir-data-quality-inspector-guide.md) or the [Microsoft Word guide](fhir-data-quality-inspector-guide.docx). The Word version renders to 18 Letter-size pages. Both contain the same design, technical contracts, CQL comparison, implementation sequence, demonstration runbook, acceptance matrix, and source references.

This delivery is a design package with a small executable reporting example. It is not a deployed Inspector or an implementation of the developing I-CARE measure. Official I-CARE mapping requires an authoritative specification and steward-reviewed expected cases.

## Diagrams

An [interactive UI test harness and mockup walkthrough](ui-mockups.md) supplements the design. It includes desktop and mobile inspection views, provenance, evidence drill-down, replay, run history, and eight deterministic synthetic scenarios. See the [prototype README](../../prototype/README.md) to run it locally.

| Diagram | View or reuse | Edit in diagrams.net |
| --- | --- | --- |
| Architecture and system boundaries | [SVG](diagrams/architecture.svg) | [draw.io](diagrams/architecture.drawio) |
| Inspection workflow | [SVG](diagrams/workflow.svg) | [draw.io](diagrams/workflow.drawio) |
| Independent result dimensions | [SVG](diagrams/outcomes.svg) | [draw.io](diagrams/outcomes.drawio) |

The draw.io files contain native shapes, editable text, and connected edges. They are not embedded screenshots. Open them in diagrams.net using **File > Open from > Device**. Export an updated SVG after editing and replace the corresponding Word figure. The Word figures themselves are embedded high-resolution images for rendering compatibility.

## Runnable reference example

The [reporting core](examples/report_core.py) demonstrates severity aggregation and explicit handling of incomplete validation coverage and unknown readiness. It uses the Python standard library and synthetic findings. It does not implement network retrieval, a FHIR validator, clinical rules, or the proposed service API.

From the repository root, using Python 3.10 or newer:

```bash
python3 docs/design/examples/report_core.py
python3 -m unittest discover -s docs/design/examples -v
```

The example deliberately returns `indeterminate` for conformance and readiness, with `measureCalculation` set to `not-evaluated`. Terminology coverage is incomplete; a warning alone is insufficient to imply that all checks passed.

## Regeneration

[build_artifacts.py](tools/build_artifacts.py) generates the three diagram pairs and the Word guide. Dependencies are Python 3.10 or newer with `python-docx`, and Node.js with `sharp`. Set `NODE_BINARY` and `NODE_PATH` when these are supplied by a managed runtime. The authoring run used the Codex bundled runtime version 26.909.12148.

```bash
python3 docs/design/tools/build_artifacts.py
```

This command overwrites generated SVG, draw.io, and Word files. Preserve any manual draw.io changes first, or update the diagram definitions in the script. Prose changes belong in the Markdown source. Re-render the Word file and review all pages after regeneration; pagination may change with fonts or renderer versions.

## Original design verification record

These checks describe the original 0.1 delivery. The connected prototype has a separate [implementation verification record](verification-record.json) with live runs, terminology checks, and browser verification.

- All 12 reporting-core tests passed, including malformed outcomes, incomplete/failed coverage, known errors with incomplete coverage, readiness unknowns, and deterministic replay.
- The reference example executed and produced the expected synthetic JSON report.
- The final Word file was rendered with the documents skill renderer, and all 18 page images were visually reviewed.
- The Word package contains all 17 numbered guide sections, 3 figures with alternative text, and 41 hyperlinks.
- All 3 draw.io XML files were parsed and checked for native vertices and connected edges; their SVG counterparts were rendered and inspected in the Word figures.
- Live FHIR retrieval, the Java validator, terminology services, iQIES integration, and authoritative I-CARE rules were not executed. The guide identifies them as implementation and acceptance work.

Rendering images and the temporary PDF were retained only in a temporary QA directory, outside this deliverable folder.
