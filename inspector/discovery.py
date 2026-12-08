"""FHIR-backed TOC search snapshots and stable, user-selected document context."""
from pathlib import Path
import json
import re
from urllib.parse import urlencode
import uuid

from .common import InspectionError, RUNTIME, now, parse_resource, save_json
from .source import FhirSource, instant

AUTHOR_CHAINS = {"PractitionerRole": "author:PractitionerRole.practitioner.name",
                 "Practitioner": "author:Practitioner.name", "Organization": "author:Organization.name",
                 "Patient": "author:Patient.name", "RelatedPerson": "author:RelatedPerson.name"}


def search_parameters(filters):
    allowed = {"author", "authorType", "organization", "organizationRole", "given", "family"}
    if not isinstance(filters, dict) or set(filters) - allowed:
        raise ValueError("Use author, authorType, organization, organizationRole, given, and family filters")
    values = {}
    for key, value in filters.items():
        if not isinstance(value, str) or len(value) > 120 or any(ord(c) < 32 for c in value):
            raise ValueError("Search values must be text of at most 120 characters")
        values[key] = value.strip()
    author_type = values.get("authorType") or "PractitionerRole"
    org_role = values.get("organizationRole") or "custodian"
    if author_type not in AUTHOR_CHAINS or org_role not in ("custodian", "author"):
        raise ValueError("Unsupported author type or organization relationship")
    # Escape FHIR search separators as well as URL-encoding the query.
    def literal(text):
        return re.sub(r"([\\,$|])", r"\\\1", text)
    parameters = [("type", "18761-7"), ("status", "current"), ("_sort", "-_lastUpdated"), ("_count", "50")]
    mappings = {"author": AUTHOR_CHAINS[author_type], "given": "patient:Patient.given", "family": "patient:Patient.family",
                "organization": "custodian:Organization.name" if org_role == "custodian" else "author:PractitionerRole.organization.name"}
    parameters += [(parameter, literal(values[key])) for key, parameter in mappings.items() if values.get(key)]
    parameters += [("_include", "DocumentReference:" + field) for field in ("patient", "author", "custodian")]
    parameters += [("_include:iterate", "PractitionerRole:" + field) for field in ("practitioner", "organization")]
    return parameters


def display_name(resource):
    names = resource.get("name", [])
    if isinstance(names, str):
        return names
    name = next((n for n in names if n.get("use") == "official"), names[0] if names else {})
    return name.get("text") or " ".join(name.get("given", []) + [name.get("family", "")]).strip()


def document_context(reference, resources=(), source=None):
    lookup = {}
    for entry in resources:
        resource = entry.get("resource", entry)
        if resource.get("resourceType") and resource.get("id"):
            key = resource["resourceType"] + "/" + resource["id"]
            lookup[key] = resource
            if source:
                lookup[source.rstrip("/") + "/" + key] = resource
            if entry.get("fullUrl"):
                lookup[entry["fullUrl"]] = resource
    def describe(ref):
        resource = lookup.get(ref.get("reference", ""), {})
        name = display_name(resource)
        if resource.get("resourceType") == "PractitionerRole":
            person = resource.get("practitioner", {})
            name = display_name(lookup.get(person.get("reference", ""), {})) or person.get("display", "")
        return {"name": name or ref.get("display") or ref.get("reference") or "Not supplied", "reference": ref.get("reference")}
    authors = [describe(r) for r in reference.get("author", [])]
    author_orgs = []
    for ref in reference.get("author", []):
        role = lookup.get(ref.get("reference", ""), {})
        if role.get("organization"):
            author_orgs.append(describe(role["organization"]))
    return {"documentReferenceId": reference.get("id"), "versionId": reference.get("meta", {}).get("versionId"),
            "patient": describe(reference.get("subject", {})), "organization": describe(reference.get("custodian", {})),
            "authors": authors, "authorOrganizations": author_orgs, "status": reference.get("status"), "docStatus": reference.get("docStatus"),
            "submittedProxy": reference.get("meta", {}).get("lastUpdated"), "documentDate": reference.get("date"),
            "title": reference.get("description") or next((c.get("attachment", {}).get("title") for c in reference.get("content", []) if c.get("attachment", {}).get("title")), "TOC document"),
            "source": source, "trust": "Source assertions; sender is not authenticated",
            "profiles": reference.get("meta", {}).get("profile", []),
            "contentTypes": [c.get("attachment", {}).get("contentType") for c in reference.get("content", [])]}


def validate_candidate(resource):
    meta = resource.get("meta", {})
    if (resource.get("resourceType") != "DocumentReference" or resource.get("status") != "current"
            or not any(c.get("code") == "18761-7" for c in resource.get("type", {}).get("coding", []))):
        raise InspectionError("search-contract", "Server did not honor TOC document type/current status")
    for value in (resource.get("id"), meta.get("versionId")):
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9.-]{1,64}", value):
            raise InspectionError("missing-version", "TOC document lacks a valid ID or version")
    instant(meta.get("lastUpdated"))


def search_documents(cfg, filters, root=RUNTIME, client=None):
    parameters = search_parameters(filters)
    source = FhirSource(cfg)
    client = client or source.client
    target = "DocumentReference?" + urlencode(parameters)
    documents, resources, pages, visited = {}, [], [], set()
    for _ in range(min(cfg["maxPages"], 20)):
        if target in visited:
            raise InspectionError("pagination-cycle", "Document search repeated a page")
        visited.add(target)
        raw, _ = client.request(target, headers={"Prefer": "handling=strict"})
        bundle = parse_resource(raw)
        if bundle.get("resourceType") != "Bundle" or bundle.get("type") != "searchset":
            raise InspectionError("invalid-search", "Expected a FHIR searchset Bundle")
        pages.append(bundle)
        for entry in bundle.get("entry", []):
            resource = entry.get("resource", {})
            if resource.get("resourceType") == "OperationOutcome":
                if any(i.get("severity") in ("warning", "error", "fatal") for i in resource.get("issue", [])):
                    raise InspectionError("search-warning", "Server reported unsupported or incomplete search; filters were not relaxed")
                continue
            resources.append(entry)
            if entry.get("search", {}).get("mode", "match") != "match":
                continue
            validate_candidate(resource)
            if resource["id"] in documents:
                raise InspectionError("unstable-search", "Duplicate document across pages; repeat the search")
            documents[resource["id"]] = resource
        if len(documents) > 1000 or len(resources) > 10000:
            raise InspectionError("search-limit", "Search too broad; narrow the filters")
        links = [link["url"] for link in bundle.get("link", []) if link.get("relation") == "next"]
        if not links:
            break
        if len(links) != 1:
            raise InspectionError("ambiguous-pagination", "Server supplied multiple next pages")
        target = links[0]
    else:
        raise InspectionError("search-limit", "Search page limit reached; narrow the filters")
    ordered = sorted(documents.values(), key=lambda r: (instant(r["meta"]["lastUpdated"]), r["id"]), reverse=True)
    search_id = uuid.uuid4().hex
    contexts = [document_context(r, resources, cfg["fhirBase"]) for r in ordered]
    snapshot = {"searchId": search_id, "searchedAt": now(), "source": cfg["fhirBase"], "filters": filters,
                "parameters": parameters, "documents": documents, "contexts": contexts, "pages": pages}
    save_json(root / "searches" / (search_id + ".json"), snapshot)
    return {k: snapshot[k] for k in ("searchId", "searchedAt", "source", "parameters", "contexts")}


def selected_snapshot(search_id, document_id, cfg, root=RUNTIME):
    if not isinstance(search_id, str) or not re.fullmatch(r"[a-f0-9]{32}", search_id):
        raise ValueError("Invalid search identifier")
    path = root / "searches" / (search_id + ".json")
    if not path.is_file():
        raise ValueError("Search has expired or is unavailable; search again")
    snapshot = json.loads(path.read_text())
    if snapshot["source"] != cfg["fhirBase"] or document_id not in snapshot["documents"]:
        raise ValueError("Select a document from the current configured source search")
    return snapshot


def capture_selected(cfg, snapshot, document_id, folder):
    selected = snapshot["documents"][document_id]
    validate_candidate(selected)
    folder.mkdir(parents=True, exist_ok=True)
    source = FhirSource(cfg)
    save_json(folder / "search-snapshot.json", snapshot)
    try:
        save_json(folder / "capability.json", source.capabilities())
        details = source._capture_reference(selected, folder)
        captured = json.loads((folder / "document-reference.json").read_text())
        if captured != selected:
            raise InspectionError("selection-changed", "Historical read differs from the selected search version; search again")
        return {"selectionMode": "user-selected-version", "searchId": snapshot["searchId"],
                "selected": {"id": selected["id"], **selected["meta"]}, "parameters": snapshot["parameters"], **details}
    finally:
        save_json(folder / "network-events.json", source.client.events)


def run_context(job, folder, source):
    saved = folder / "context.json"
    if saved.is_file():
        return json.loads(saved.read_text())
    result = job.get("result") or {}
    if result.get("documentContext"):
        return result["documentContext"]
    source = result.get("configuration", {}).get("fhirBase", source)
    reference = folder / "capture/document-reference.json"
    bundle = folder / "capture/bundle.json"
    if reference.is_file() and job["state"] not in ("running", "queued"):
        resources = json.loads(bundle.read_text()).get("entry", []) if bundle.is_file() else []
        return document_context(json.loads(reference.read_text()), resources, source)
    return None
