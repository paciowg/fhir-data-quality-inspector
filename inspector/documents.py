"""Document integrity and small, explicitly illustrative readiness checks."""
from __future__ import annotations

from urllib.parse import urlsplit


def walk(value, path=""):
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            escaped = key.replace("~", "~0").replace("/", "~1")
            yield from walk(child, path + "/" + escaped)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk(child, path + "/" + str(index))


def finding(source, severity, code, message, path="", evidence=None):
    return {"source": source, "severity": severity, "ruleId": code,
            "message": message, "jsonPointer": path, "evidence": evidence}


class DocumentGraph:
    """Resolve within one Bundle only; do not repair documents with remote data."""

    def __init__(self, bundle: dict):
        self.entries = bundle.get("entry", [])
        self.full = {}
        for index, entry in enumerate(self.entries):
            self.full.setdefault(entry.get("fullUrl"), []).append(index)

    def resolve(self, reference: str, origin: int = 0, owner: dict | None = None) -> list[dict]:
        if reference.startswith("#"):
            resource = owner if owner is not None else self.entries[origin].get("resource", {})
            return [r for r in resource.get("contained", []) if r.get("id") == reference[1:]]
        target, _, version = reference.partition("/_history/")
        candidates = self.full.get(target, [])
        if not urlsplit(target).scheme and not candidates:
            origin_url = self.entries[origin].get("fullUrl", "")
            if origin_url.startswith("https://") or origin_url.startswith("http://"):
                base = origin_url.rsplit("/", 2)[0]
                candidates = self.full.get(base + "/" + target, [])
        return [self.entries[i]["resource"] for i in candidates
                if "resource" in self.entries[i] and (not version or self.entries[i]["resource"].get("meta", {}).get("versionId") == version)]


def inspect_document(bundle: dict, reference: dict) -> dict:
    issues = []
    def error(code, message, path="", evidence=None):
        issues.append(finding("document-integrity", "error", code, message, path, evidence))
    if bundle.get("resourceType") != "Bundle" or bundle.get("type") != "document":
        error("DOCUMENT-TYPE", "The Inspector requires a document Bundle", "/type", bundle.get("type"))
        return {"integrity": "fail", "readiness": "not-evaluated", "findings": issues, "inventory": []}
    entries = bundle.get("entry", [])
    if not entries or len(entries) > 10000 or entries[0].get("resource", {}).get("resourceType") != "Composition":
        error("DOCUMENT-COMPOSITION", "Expected first-entry Composition and at most 10,000 entries", "/entry")
        return {"integrity": "fail", "readiness": "not-evaluated", "findings": issues, "inventory": []}
    graph = DocumentGraph(bundle)
    for full_url, indexes in graph.full.items():
        if not full_url or len(indexes) > 1:
            error("FULLURL-AMBIGUOUS", "Missing or duplicate fullUrl", "/entry", full_url)
    inventory = []
    for i, entry in enumerate(entries):
        resource = entry.get("resource", {})
        inventory.append({"type": resource.get("resourceType"), "id": resource.get("id"), "fullUrl": entry.get("fullUrl"), "path": f"/entry/{i}/resource"})
        for path, value in walk(resource):
            if isinstance(value, dict) and isinstance(value.get("reference"), str):
                # Contained resources have their own reference context.
                owner = resource
                if path.startswith("/contained/"):
                    owner = resource.get("contained", [])[int(path.split("/")[2])]
                matches = graph.resolve(value["reference"], i, owner)
                if len(matches) != 1:
                    error("REFERENCE-UNRESOLVED", "Reference has no unique target inside the captured document",
                          f"/entry/{i}/resource{path}/reference", value["reference"])
    composition = entries[0]["resource"]
    patients = graph.resolve(composition.get("subject", {}).get("reference", ""))
    indexed_patients = graph.resolve(reference.get("subject", {}).get("reference", ""))
    identity_ok = len(patients) == len(indexed_patients) == 1 and patients[0] == indexed_patients[0]
    if not identity_ok:
        error("IDENTITY-UNKNOWN", "DocumentReference and Composition do not resolve to the same captured patient", "/entry/0/resource/subject")
    for i, entry in enumerate(entries):
        resource = entry.get("resource", {})
        subject = resource.get("subject", resource.get("patient"))
        if isinstance(subject, dict) and subject.get("reference"):
            matches = graph.resolve(subject["reference"], i)
            if len(matches) == 1 and matches[0].get("resourceType") == "Patient" and (not patients or matches[0] != patients[0]):
                identity_ok = False
                error("PATIENT-CONFLICT", "Clinical resource points to a different patient", f"/entry/{i}/resource")
    medication_sections = [s for s in composition.get("section", []) if any(c.get("system") == "http://loinc.org" and c.get("code") == "10160-0" for c in s.get("code", {}).get("coding", []))]
    usable_medication = any(len(graph.resolve(e.get("reference", ""))) == 1 for s in medication_sections for e in s.get("entry", []))
    readiness = "indeterminate" if not identity_ok or issues else "ready" if usable_medication else "not-ready"
    issues.append(finding("demo-readiness", "information" if usable_medication else "warning", "DEMO-MEDICATION-EVIDENCE",
                          "Illustrative check: medication section has a resolvable entry" if usable_medication else "Illustrative check: no resolvable medication section entry", "/entry/0/resource/section"))
    def describe(ref):
        matches = graph.resolve(ref.get("reference", ""))
        return {"reference": ref.get("reference"), "resources": matches, "trust": "asserted"}
    attribution = {"submitter": {"trust": "unverified", "reason": "Open endpoint supplies no authenticated sender receipt"},
                   "authors": [describe(r) for r in composition.get("author", [])],
                   "custodian": describe(composition.get("custodian", {})), "patients": patients,
                   "providers": [e.get("resource") for e in entries if e.get("resource", {}).get("resourceType") in ("Practitioner", "PractitionerRole")],
                   "provenance": [e.get("resource") for e in entries if e.get("resource", {}).get("resourceType") == "Provenance"]}
    return {"integrity": "fail" if any(i["severity"] == "error" for i in issues) else "pass",
            "readiness": readiness, "findings": issues, "inventory": inventory, "attribution": attribution}
