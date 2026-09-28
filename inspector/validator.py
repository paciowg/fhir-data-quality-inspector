"""Local HL7 validator adapter with frozen packages and explicit failure states."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import time

from .common import InspectionError, RUNTIME, digest, package_tree_hash, parse_resource, save_json
from .documents import finding

_verified_packages = {}


def verify_packages(lock: dict) -> None:
    """Verify package bytes; reuse the result only while file metadata is unchanged."""
    for record in lock["packages"]:
        folder = RUNTIME / "baseline/home/.fhir/packages" / f"{record['id']}#{record['requestedVersion']}" / "package"
        files = sorted(p for p in folder.rglob("*") if p.is_file() and p.name not in lock.get("packageHashExcludes", []))
        signature = tuple((str(p.relative_to(folder)), p.stat().st_size, p.stat().st_mtime_ns) for p in files)
        if _verified_packages.get(str(folder)) == (record["treeSha256"], signature):
            continue
        fingerprint = package_tree_hash(folder, lock.get("packageHashExcludes", []))
        if fingerprint != record["treeSha256"]:
            raise InspectionError("dependency-changed", f"Locked package content differs: {record['id']}#{record['requestedVersion']}")
        _verified_packages[str(folder)] = (fingerprint, signature)


def baseline_lock() -> dict:
    path = RUNTIME / "baseline/lock.json"
    if not path.exists():
        raise InspectionError("baseline-not-prepared", "Run python3 scripts/prepare_baseline.py first")
    lock = json.loads(path.read_text())
    jar = RUNTIME / "validator/validator_cli.jar"
    archive = RUNTIME / "baseline/archives/toc-ci.tgz"
    if not jar.exists() or digest(jar.read_bytes()) != lock["validator"]["sha256"]:
        raise InspectionError("validator-changed", "Validator JAR differs from the locked baseline")
    if digest(archive.read_bytes()) != lock["rootArchiveSha256"]:
        raise InspectionError("package-changed", "TOC archive differs from the locked baseline")
    verify_packages(lock)
    return lock


def normalize(outcome: dict, target: str) -> tuple[list[dict], bool]:
    issues = outcome.get("issue")
    if outcome.get("resourceType") != "OperationOutcome" or not isinstance(issues, list) or not issues:
        raise InspectionError("malformed-validator-output", "Validator did not return a populated OperationOutcome")
    findings, complete = [], True
    for issue in issues:
        if issue.get("severity") not in ("fatal", "error", "warning", "information") or not issue.get("code"):
            raise InspectionError("malformed-validator-issue", "Validator issue has no valid severity/code")
        message = issue.get("diagnostics") or issue.get("details", {}).get("text") or issue["code"]
        message_lower = message.lower()
        infrastructure = (issue["code"] in ("exception", "timeout", "not-supported") or any(
            marker in message_lower for marker in ("unable to resolve profile", "unknown profile", "cannot resolve profile",
            "unable to find base", "could not resolve profile", "unable to resolve reference to", "terminology server is not available",
            "unable to resolve value set", "could not confirm that", "not been checked", "not checked",
            "has not been validated", "unable to validate code")))
        if infrastructure:
            complete = False
        paths = issue.get("expression", issue.get("location", []))
        item = finding("validation-coverage" if infrastructure else "hl7-validator", issue["severity"],
                       issue["code"], message, evidence={"target": target, "locations": paths})
        # Validator expressions are FHIRPath, not JSON pointers.
        item["expressions"] = paths
        item["target"] = target
        findings.append(item)
    return findings, complete


def validate_file(path: Path, resource_type: str, cfg: dict, folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / "operation-outcome.json"
    command = ["java", "-Xmx3g", f"-Duser.home={RUNTIME / 'baseline/home'}", "-jar",
               str(RUNTIME / "validator/validator_cli.jar"), str(path), "-version", "4.0.1",
               "-ig", str(RUNTIME / "baseline/archives/toc-ci.tgz"),
               "-profile", cfg["profiles"][resource_type], "-disable-default-resource-fetcher",
               "-allow-example-urls", "true",
               "-tx", cfg["terminologyBase"] if cfg["validatorTerminology"] else "n/a",
               "-txCache", str(folder / "tx-cache"), "-output", str(output)]
    if not cfg["validatorTerminology"]:
        command.append("-no-http-access")
    if resource_type == "Bundle":
        command += ["-bundle", "Composition:0", cfg["profiles"]["Composition"]]
    save_json(folder / "command.json", command)
    start = time.monotonic()
    try:
        with (folder / "process.log").open("wb") as log:
            process = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
                                     timeout=cfg["validatorTimeoutSeconds"], check=False)
    except subprocess.TimeoutExpired as error:
        raise InspectionError("validator-timeout", "Local validator exceeded its execution limit") from error
    except OSError as error:
        raise InspectionError("validator-unavailable", "Cannot start Java validator") from error
    elapsed = round(time.monotonic() - start, 2)
    if not output.exists():
        raise InspectionError("validator-no-outcome", "Local validator returned no OperationOutcome; inspect process.log")
    outcome = parse_resource(output.read_bytes())
    findings, complete = normalize(outcome, resource_type)
    if process.returncode not in (0, 1):
        raise InspectionError("validator-process-failure", f"Validator exited with code {process.returncode}")
    return {"coverage": "complete" if complete else "incomplete", "exitCode": process.returncode,
            "seconds": elapsed, "profile": cfg["profiles"][resource_type], "findings": findings,
            "terminologyMode": "live" if cfg["validatorTerminology"] else "disabled-in-java; separate API checks",
            "outcome": outcome}
