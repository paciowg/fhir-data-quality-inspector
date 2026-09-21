# FHIR Data Quality Inspector

A standalone application which analyzes FHIR data in context of one or more IGs needed to support a given goal or quality measure.|

The initial scope will test the PACIO Transitions of Care (TOC) FHIR IG in support of a developing CMS I-CARE quality measure with subsequent use cases that apply to other CMS quality measures.

## Design and UI prototype

- [Design guide and editable diagrams](docs/design/README.md)
- [Interactive UI test harness](prototype/README.md)
- [UI walkthrough and screenshots](docs/design/ui-mockups.md)

Run the synthetic-data UI from the repository root:

```bash
python3 -m http.server 8765 --bind 127.0.0.1
```

Then open [the local prototype](http://127.0.0.1:8765/prototype/). It includes inspection reports, evidence drill-down, provenance, replay, run history, and eight deterministic test scenarios. FHIR and validator responses are simulated; no live integration or official measure calculation is enabled.
