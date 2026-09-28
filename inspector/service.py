"""Inspection orchestration. Every operational failure becomes a failed job."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess
import traceback

from .common import InspectionError, ROOT, RUNTIME, config, digest, json_bytes, now, parse_resource, save_json
from .documents import inspect_document, finding
from .examples import generate
from .source import FhirSource
from .terminology import validate_terminology
from .validator import baseline_lock, validate_file
from .discovery import selected_snapshot, capture_selected, document_context

# Freeze the executing source fingerprint at import; edits during a long job must
# not be misrepresented as the code that produced that job's observations.
APPLICATION_SHA256 = digest(json_bytes({p.name: digest(p.read_bytes()) for p in sorted((ROOT / "inspector").glob("*.py"))}))


def execute(store, run_id: str, request: dict) -> None:
    folder, cfg = store.folder(run_id), config()
    report = {"runId": run_id, "startedAt": now(), "simulation": False, "syntheticScope": request["mode"] != "selected",
              "sourceId": cfg["sourceId"], "conformance": "indeterminate", "coverage": "not-run",
              "integrity": "not-evaluated", "readiness": "not-evaluated", "measureCalculation": "not-evaluated",
              "rulePack": "demo-readiness/0.2.0", "findings": [], "configuration": cfg}
    state = "completed"
    save_json(folder / "started.json", {"startedAt": report["startedAt"]})
    try:
        if (folder / "context.json").is_file():
            report["documentContext"] = json.loads((folder / "context.json").read_text())
        store.update(run_id, "running", "Verifying captured evidence" if request["mode"] == "replay" else "Preparing locked baseline")
        capture = folder / "capture"
        capture.mkdir()
        if request["mode"] == "replay":
            original = store.get(request["replayOf"])
            if not original or original["state"] != "completed" or not original["result"]:
                raise InspectionError("replay-unavailable", "Replay requires a completed original inspection")
            # Replay stored observations, including terminology responses; never query live services.
            original_folder = store.folder(request["replayOf"])
            manifest = original["result"].get("manifest", {})
            for name, expected in manifest.get("artifacts", {}).items():
                source = (original_folder / name).resolve()
                if not source.is_relative_to(original_folder.resolve()) or digest(source.read_bytes()) != expected:
                    raise InspectionError("replay-evidence-changed", "Captured evidence failed hash verification")
            substantive = {key: value for key, value in original["result"].items()
                           if key not in ("runId", "startedAt", "finishedAt", "replayOf", "replay")}
            report = {**substantive, "runId": run_id, "startedAt": now(), "replayOf": original["id"],
                      "replay": {"mode": "verified-capture-replay", "matched": True,
                                 "meaning": "Verified original evidence hashes and reproduced stored observations; no fresh clinical or terminology evaluation"}}
            # Preserve evidence with the new run so its manifest remains self-contained.
            for name in manifest.get("artifacts", {}):
                destination = folder / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(original_folder / name, destination)
        else:
            lock = baseline_lock()
            save_json(folder / "baseline-lock.json", lock)
            save_json(folder / "configuration.json", cfg)
            if request["mode"] == "latest":
                store.update(run_id, "running", "Discovering latest tagged synthetic document")
                report["selection"] = FhirSource(cfg).capture_latest(capture)
                if report["selection"] is None:
                    report["outcome"] = "no-candidate"
                    report["findings"].append(finding("discovery", "information", "NO-CANDIDATE", "No document matches the Inspector synthetic tag and TOC profile"))
            elif request["mode"] == "selected":
                store.update(run_id, "running", "Retrieving selected TOC document version")
                snapshot = selected_snapshot(request["searchId"], request["documentId"], cfg, root=store.root)
                report["selection"] = capture_selected(cfg, snapshot, request["documentId"], capture)
            else:
                bundle, reference = generate(request["scenario"])
                save_json(capture / "bundle.json", bundle)
                save_json(capture / "document-reference.json", reference)
                report["selection"] = {"mode": "generated-local-fixture", "scenario": request["scenario"]}
            if (capture / "bundle.json").exists():
                bundle = parse_resource((capture / "bundle.json").read_bytes())
                reference = parse_resource((capture / "document-reference.json").read_bytes())
                report.setdefault("documentContext", document_context(reference, bundle.get("entry", []), cfg["fhirBase"]))
                save_json(folder / "context.json", report["documentContext"])
                store.update(run_id, "running", "Checking document graph and attribution")
                graph = inspect_document(bundle, reference)
                report.update({key: value for key, value in graph.items() if key != "findings"})
                report["findings"].extend(graph["findings"])
                report["document"] = {"bundleId": bundle.get("id"), "documentReferenceId": reference.get("id"),
                                      "status": reference.get("status"), "docStatus": reference.get("docStatus"),
                                      "indexDate": reference.get("date"), "masterIdentifier": reference.get("masterIdentifier"),
                                      "compositionDate": bundle.get("entry", [{}])[0].get("resource", {}).get("date"),
                                      "identifier": bundle.get("identifier"), "timestamp": bundle.get("timestamp"),
                                      "title": bundle.get("entry", [{}])[0].get("resource", {}).get("title")}
                report["validator"] = {}
                for kind, name in [("DocumentReference", "document-reference"), ("Bundle", "bundle")]:
                    store.update(run_id, "running", "HL7 validator: " + kind)
                    try:
                        result = validate_file(capture / (name + ".json"), kind, cfg, folder / ("validator-" + name))
                        report["validator"][kind] = {key: value for key, value in result.items() if key not in ("findings", "outcome")}
                        report["findings"].extend(result["findings"])
                    except InspectionError as error:
                        state = "failed"
                        report["validator"][kind] = {"coverage": "failed", "error": error.code}
                        report["findings"].append(finding("execution", "error", error.code, str(error), evidence={"target": kind}))
                store.update(run_id, "running", "Validating coded data with the terminology API")
                terminology = validate_terminology(bundle, cfg, folder / "terminology", document_reference=reference)
                report["terminology"] = {key: value for key, value in terminology.items() if key != "findings"}
                report["findings"].extend(terminology["findings"])
                all_profiles = all(v["coverage"] == "complete" for v in report["validator"].values())
                report["coverage"] = "failed" if state == "failed" else "complete" if all_profiles and cfg["validatorTerminology"] and terminology["coverage"] == "complete" else "incomplete"
                data_errors = any(f["severity"] in ("error", "fatal") and f["source"] in ("hl7-validator", "terminology") for f in report["findings"])
                report["conformance"] = "fail" if data_errors else "pass" if report["coverage"] == "complete" else "indeterminate"
                report["findings"].append(finding("validation-coverage", "information", "BINDING-COVERAGE",
                    "Direct terminology checks do not establish all IG value-set bindings. Java terminology is " + ("enabled." if cfg["validatorTerminology"] else "disabled; full conformance coverage remains incomplete.")))
                if report["readiness"] == "ready" and report["coverage"] != "complete":
                    report["readiness"] = "indeterminate"
            report["manifest"] = {"baselineSha256": digest(json_bytes(lock)), "configurationSha256": digest(json_bytes(cfg)),
                "java": subprocess.run(["java", "-version"], capture_output=True, text=True, check=False).stderr.strip(),
                "applicationSha256": APPLICATION_SHA256,
                "terminologyReproducibility": "Responses captured; live content is not pinned. Replay uses captured evidence.",
                "artifacts": {str(p.relative_to(folder)): digest(p.read_bytes()) for p in sorted(folder.rglob("*")) if p.is_file()}}
    except InspectionError as error:
        state = "failed"
        report["coverage"] = "failed"
        report["findings"].append(finding("execution", "error", error.code, str(error)))
    except Exception as error:
        # Worker boundary: retain diagnostics and fail the job, never hide a defect as success.
        state = "failed"
        (folder / "unexpected-error.log").write_text(traceback.format_exc())
        report["coverage"] = "failed"
        report["findings"].append(finding("execution", "error", "unexpected-error", f"Unexpected {type(error).__name__}; inspect unexpected-error.log"))
    report["finishedAt"], report["job"] = now(), state
    if "manifest" not in report:
        report["manifest"] = {"partial": True, "configurationSha256": digest(json_bytes(cfg)),
            "artifacts": {str(p.relative_to(folder)): digest(p.read_bytes()) for p in sorted(folder.rglob("*")) if p.is_file()}}
    report["counts"] = dict(Counter(f["severity"] for f in report["findings"]))
    save_json(folder / "report.json", report)
    store.update(run_id, state, "Finished", report)


def submit_example(scenario: str) -> dict:
    """Append uniquely named synthetic resources, then publish their index last."""
    cfg = config()
    bundle, reference = generate(scenario)
    client = FhirSource(cfg).client
    submission = RUNTIME / "submissions" / bundle["id"]
    submission.mkdir(parents=True)
    save_json(submission / "bundle.json", bundle)
    saved = []
    # Index references must resolve outside the embedded document as well.
    for entry in bundle["entry"]:
        resource = entry["resource"]
        if resource["resourceType"] in ("Patient", "Organization", "Practitioner", "PractitionerRole", "Encounter"):
            raw, _ = client.request(resource["resourceType"] + "/" + resource["id"], "PUT", json_bytes(resource), headers={"If-None-Match": "*"})
            save_json(submission / (resource["id"] + "-response.json"), parse_resource(raw))
            saved.append(resource["resourceType"] + "/" + resource["id"])
    raw, _ = client.request("Bundle/" + bundle["id"], "PUT", json_bytes(bundle), headers={"If-None-Match": "*"})
    stored = parse_resource(raw)
    (submission / "bundle-response.json").write_bytes(raw)
    version = stored.get("meta", {}).get("versionId")
    if not version:
        raise InspectionError("missing-version", "Source did not return stored Bundle version")
    reference["content"][0]["attachment"]["url"] += "/_history/" + version
    raw, _ = client.request("DocumentReference/" + reference["id"], "PUT", json_bytes(reference), headers={"If-None-Match": "*"})
    result = parse_resource(raw)
    save_json(submission / "document-reference.json", result)
    return {"scenario": scenario, "documentReference": result["id"], "bundle": stored["id"],
            "attachment": reference["content"][0]["attachment"]["url"], "supportResources": saved,
            "warning": "Synthetic resources published to the configured open server; HTTP storage success is not validation success"}
