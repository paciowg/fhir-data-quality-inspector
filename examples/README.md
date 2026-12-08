# Synthetic FHIR examples

These fixtures represent a fictional rehabilitation transition. They contain no real patient data. `baseline` is the starting dataset, not a claim of full TOC CI conformance: the actual HL7 validator reports an overlapping Bundle slice match, and complete IG terminology coverage remains pending.

Each directory contains a document `Bundle.json` and its `DocumentReference.json`. The Bundle contains 17 resources, 15 Composition sections, and realistic coded clinical information. Metadata is generated from the captured CI Composition constraints; section codes are not inferred from labels.

| Directory | Intended difference |
| --- | --- |
| baseline | Realistic starting data; direct Bundle terminology checks passed |
| invalid-code | Heart-rate Observation contains a nonexistent LOINC code |
| wrong-display | Heart-rate code has the incorrect display Body weight |
| wrong-binding | Allergy clinical status uses a valid condition code outside the allergy value set |
| missing-status | Observation.status is absent |
| broken-reference | Medication section points to an absent document entry |

The semantic checks distinguish code existence/display from value-set membership. A coded walking observation is included for post-acute context; its use here is not an official I-CARE mapping. Empty sections indicate unavailable information, not a clinically verified absence.

Regenerate after preparing the baseline:

```bash
python3 scripts/export_examples.py
```

Use the live UI's **Publish synthetic example** action to submit these scenarios. It generates new unique IDs, writes supporting resources and the Bundle, then references the actual stored Bundle version. Do not PUT the review fixtures repeatedly under their static example IDs on a shared server.

Run live terminology assertions with `python3 scripts/check_terminology.py`. The command contacts the configured public terminology service and retains its evidence under `.runtime/terminology-contract/`.
