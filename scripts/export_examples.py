"""Regenerate reviewable synthetic files after preparing the CI baseline."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from inspector.common import ROOT, save_json
from inspector.examples import SCENARIOS, generate

for scenario in SCENARIOS:
    bundle, reference = generate(scenario, suffix="example-" + scenario)
    folder = ROOT / "examples" / scenario
    save_json(folder / "Bundle.json", bundle)
    save_json(folder / "DocumentReference.json", reference)
    print(scenario)
