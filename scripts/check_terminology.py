"""Opt-in live terminology contract checks using synthetic codes only."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from inspector.common import ROOT, RUNTIME, config, json_bytes, parse_resource, save_json
from inspector.examples import generate
from inspector.network import Client
from inspector.terminology import interpret, requests_for, validate_terminology

cfg = config()
client = Client(cfg["terminologyBase"])
output = RUNTIME / "terminology-contract"
baseline, _ = generate("baseline", "tx-contract")
result = validate_terminology(baseline, cfg, output / "baseline", client)
checks = [{"case": "baseline", "passed": result["counts"]["fail"] == 0 and result["counts"]["unknown"] == 0,
           "counts": result["counts"]}]
for scenario in ("invalid-code", "wrong-display", "wrong-binding"):
    bundle, _ = generate(scenario, "tx-contract")
    candidates = requests_for(bundle)
    target = next(r for r in candidates if (
        r["operation"] == "ValueSet" and r["path"] == "/entry/7/resource/clinicalStatus" if scenario == "wrong-binding"
        else r["path"] == "/entry/9/resource/code/coding/0"))
    raw, _ = client.request(target["operation"] + "/$validate-code", "POST", json_bytes(target["parameters"]))
    status, message = interpret(parse_resource(raw))
    save_json(output / (scenario + "-request.json"), target)
    (output / (scenario + "-response.json")).write_bytes(raw)
    checks.append({"case": scenario, "passed": status == "fail", "status": status, "message": message})
save_json(output / "checks.json", checks)
for check in checks:
    print(check)
if not all(check["passed"] for check in checks):
    raise SystemExit("Live terminology contract failed or was inconclusive")
