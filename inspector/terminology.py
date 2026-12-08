"""Real R4 terminology checks, retaining requests, responses, and source paths.

CodeSystem validation checks code/display validity. Selected explicit ValueSet
checks demonstrate binding membership. This is not all IG binding validation.
"""
from __future__ import annotations

from pathlib import Path
import re

from .common import InspectionError, RUNTIME, json_bytes, parse_resource, save_json
from .documents import walk, finding
from .network import Client

BINDINGS = {
    "AllergyIntolerance.clinicalStatus": "http://hl7.org/fhir/ValueSet/allergyintolerance-clinical",
    "AllergyIntolerance.verificationStatus": "http://hl7.org/fhir/ValueSet/allergyintolerance-verification",
    "Condition.clinicalStatus": "http://hl7.org/fhir/ValueSet/condition-clinical",
    "Condition.verificationStatus": "http://hl7.org/fhir/ValueSet/condition-ver-status",
}


def element_fhirpath(resource_type: str, pointer: str) -> str:
    """Convert generated JSON locations, including FHIR choice elements, to FHIRPath."""
    result = resource_type
    for token in pointer.strip("/").split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if token.isdigit():
            result += f"[{token}]"
        else:
            choice = re.fullmatch(r"(value|effective|onset|abatement|performed|occurrence)([A-Z].*)", token)
            result += f".{choice[1]}.ofType({choice[2]})" if choice else "." + token
    return result


def requests_for(bundle: dict) -> list[dict]:
    requests = []
    for path, value in walk(bundle):
        if not isinstance(value, dict):
            continue
        codings = value.get("coding", [])
        if value.get("system") and value.get("code") and (path.endswith("/class") or "Quantity" in path):
            codings = [{key: value[key] for key in ("system", "code") if key in value}]
        for index, coding in enumerate(codings):
            if not coding.get("system") or not coding.get("code"):
                continue
            requests.append({"operation": "CodeSystem", "path": path + (f"/coding/{index}" if "coding" in value else ""),
                             "parameters": {"resourceType": "Parameters", "parameter": [
                                 {"name": "url", "valueUri": coding["system"]}, {"name": "coding", "valueCoding": coding}]}})
    for index, entry in enumerate(bundle.get("entry", [])):
        resource = entry.get("resource", {})
        for field in ("clinicalStatus", "verificationStatus"):
            binding = BINDINGS.get(resource.get("resourceType", "") + "." + field)
            if binding and resource.get(field):
                requests.append({"operation": "ValueSet", "path": f"/entry/{index}/resource/{field}",
                    "parameters": {"resourceType": "Parameters", "parameter": [
                        {"name": "url", "valueUri": binding}, {"name": "codeableConcept", "valueCodeableConcept": resource[field]}]}})
    for request in requests:
        request["fhirPath"] = element_fhirpath(bundle["resourceType"], request["path"])
        parameters = request["parameters"]["parameter"]
        request["codings"] = [p["valueCoding"] for p in parameters if "valueCoding" in p]
        request["codings"] += [c for p in parameters for c in p.get("valueCodeableConcept", {}).get("coding", [])]
    return requests


def interpret(response: dict) -> tuple[str, str]:
    if response.get("resourceType") != "Parameters":
        return "unknown", "Terminology service returned no validation Parameters"
    parameters = response.get("parameter", [])
    result = [p.get("valueBoolean") for p in parameters if p.get("name") == "result"]
    message = "; ".join(p.get("valueString", "") for p in parameters if p.get("name") == "message")
    if len(result) != 1 or type(result[0]) is not bool:
        return "unknown", "Terminology response lacks one boolean result"
    unavailable = ("unknown code system", "unknown system", "not supported", "unable to find", "could not resolve", "not known", "not available", "could not be found, so the code cannot be validated")
    if any(phrase in message.lower() for phrase in unavailable):
        return "unknown", message
    return ("pass" if result[0] else "fail"), message or ("Coded value accepted" if result[0] else "Coded value rejected")


def package_response(request: dict) -> dict | None:
    """Resolve the TOC temporary codes from their frozen complete CodeSystem."""
    import json
    parameters = request["parameters"]["parameter"]
    canonical = next((p.get("valueUri") for p in parameters if p["name"] == "url"), None)
    if canonical != "http://hl7.org/fhir/us/pacio-toc/CodeSystem/toc-temp-cs" or request["operation"] != "CodeSystem":
        return None
    path = RUNTIME / "baseline/home/.fhir/packages/hl7.fhir.us.pacio-toc#1.0.0/package/CodeSystem-toc-temp-cs.json"
    system = json.loads(path.read_text())
    if system.get("content") != "complete":
        return None
    supplied = next(p["valueCoding"] for p in parameters if p["name"] == "coding")
    concepts = [v for _, v in walk(system.get("concept", [])) if isinstance(v, dict) and v.get("code") == supplied["code"]]
    valid = len(concepts) == 1 and (not supplied.get("display") or supplied["display"] == concepts[0].get("display"))
    return {"resourceType": "Parameters", "parameter": [
        {"name": "result", "valueBoolean": valid}, {"name": "version", "valueString": system["version"]},
        {"name": "message", "valueString": "Checked against frozen TOC complete CodeSystem"}]}


def validate_terminology(bundle: dict, cfg: dict, folder: Path, client=None, document_reference=None) -> dict:
    client = client or Client(cfg["terminologyBase"], cfg["requestTimeoutSeconds"], cfg["maxBytes"])
    folder.mkdir(parents=True, exist_ok=True)
    checks, findings, cache = [], [], {}
    requests = [{**r, "target": "Bundle"} for r in requests_for(bundle)]
    if document_reference:
        requests += [{**r, "target": "DocumentReference"} for r in requests_for(document_reference)]
    if len(requests) > 1000:
        raise InspectionError("terminology-limit", "More than 1,000 coding checks requested")
    for request in requests:
        key = json_bytes([request["operation"], request["parameters"]])
        if key not in cache:
            number = len(cache)
            save_json(folder / f"{number:03d}-request.json", request)
            try:
                local = package_response(request)
                if local:
                    raw = json_bytes(local)
                else:
                    raw, _ = client.request(request["operation"] + "/$validate-code", "POST", json_bytes(request["parameters"]))
                (folder / f"{number:03d}-response.json").write_bytes(raw)
                response = parse_resource(raw)
                status, message = interpret(response)
            except InspectionError as error:
                status, message, response = "unknown", str(error), {"error": error.code}
                save_json(folder / f"{number:03d}-failure.json", response)
            cache[key] = {"status": status, "message": message, "response": response, "capture": number,
                          "provider": "frozen-TOC-CodeSystem" if request["parameters"]["parameter"][0].get("valueUri", "").endswith("/toc-temp-cs") else cfg["terminologyBase"]}
        check = {**request, **cache[key]}
        checks.append(check)
        if check["status"] != "pass":
            findings.append(finding("terminology", "error" if check["status"] == "fail" else "warning",
                                    "TX-" + check["status"].upper(), check["message"], request["path"], request["parameters"]))
            findings[-1]["target"] = request["target"]
    counts = {state: sum(c["status"] == state for c in checks) for state in ("pass", "fail", "unknown")}
    return {"coverage": "complete" if checks and not counts["unknown"] else "incomplete",
            "scope": "All discovered Coding values plus four explicit status bindings; not all IG bindings",
            "server": cfg["terminologyBase"], "contentFrozen": False, "counts": counts,
            "checks": checks, "findings": findings}
