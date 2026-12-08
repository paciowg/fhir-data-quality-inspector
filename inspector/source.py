"""Scoped discovery and immutable document capture from the configured R4 server."""
from __future__ import annotations

import base64
import binascii
import hashlib
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

from .common import InspectionError, now, parse_resource, save_json
from .network import Client

DEMO_SCOPE = "inspector-poc-v1"


def instant(value: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            raise ValueError("Offset required")
        return result
    except (ValueError, AttributeError) as error:
        raise InspectionError("invalid-timestamp", "Candidate timestamp is not a timezone-aware instant") from error


class FhirSource:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.client = Client(cfg["fhirBase"], cfg["requestTimeoutSeconds"], cfg["maxBytes"])

    def capabilities(self) -> dict:
        raw, _ = self.client.request("metadata")
        resource = parse_resource(raw)
        if resource.get("fhirVersion") != "4.0.1":
            raise InspectionError("unsupported-fhir", "Source must support FHIR R4 4.0.1")
        return resource

    def scan(self, cutoff: str, folder: Path, pass_number: int) -> list[dict]:
        cfg = self.cfg
        parameters = {"_profile": cfg["profiles"]["DocumentReference"], "status": "current",
                      "_tag": cfg["demoTagSystem"] + "|" + DEMO_SCOPE,
                      "_lastUpdated": "le" + cutoff, "_count": "50", "_sort": "-_lastUpdated"}
        target = "DocumentReference?" + urlencode(parameters)
        seen, resources = set(), {}
        for page in range(cfg["maxPages"]):
            if target in seen:
                raise InspectionError("pagination-cycle", "Search repeated a pagination link")
            seen.add(target)
            raw, _ = self.client.request(target, headers={"Prefer": "handling=strict"})
            (folder / f"search-{pass_number}-{page}.json").write_bytes(raw)
            bundle = parse_resource(raw)
            if bundle.get("type") != "searchset":
                raise InspectionError("invalid-search", "Expected a searchset Bundle")
            for entry in bundle.get("entry", []):
                resource = entry.get("resource", {})
                if resource.get("resourceType") == "OperationOutcome":
                    if any(i.get("severity") in ("error", "fatal", "warning") for i in resource.get("issue", [])):
                        raise InspectionError("search-warning", "Server reported incomplete or unsupported search behavior")
                    continue
                if entry.get("search", {}).get("mode", "match") != "match":
                    continue
                meta = resource.get("meta", {})
                scoped = any(t.get("system") == cfg["demoTagSystem"] and t.get("code") == DEMO_SCOPE
                             for t in meta.get("tag", []))
                if (resource.get("resourceType") != "DocumentReference" or not scoped
                        or cfg["profiles"]["DocumentReference"] not in meta.get("profile", [])
                        or resource.get("status") != "current"):
                    raise InspectionError("search-contract", "Source did not honor the configured synthetic scope/profile/status")
                if not all((resource.get("id"), meta.get("versionId"), meta.get("lastUpdated"))):
                    raise InspectionError("missing-version", "Search match lacks stable identity/version/timestamp")
                if any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9.-]{1,64}", value)
                       for value in (resource["id"], meta["versionId"])):
                    raise InspectionError("invalid-id", "Candidate ID/version cannot safely form a FHIR read URL")
                if instant(meta["lastUpdated"]) > instant(cutoff):
                    raise InspectionError("cutoff-ignored", "Search returned a candidate after the fixed cutoff")
                if resource["id"] in resources:
                    raise InspectionError("unstable-search", "Duplicate resource across search pages")
                resources[resource["id"]] = resource
            links = [link["url"] for link in bundle.get("link", []) if link.get("relation") == "next"]
            if not links:
                return list(resources.values())
            if len(links) != 1:
                raise InspectionError("ambiguous-pagination", "Search supplied multiple next links")
            target = links[0]
        raise InspectionError("search-limit", "Search page limit reached; latest cannot be established")

    def capture_latest(self, folder: Path) -> dict | None:
        folder.mkdir(parents=True, exist_ok=True)
        try:
            return self._capture_latest(folder)
        finally:
            save_json(folder / "network-events.json", self.client.events)

    def _capture_latest(self, folder: Path) -> dict | None:
        save_json(folder / "capability.json", self.capabilities())
        cutoff = now()
        first = self.scan(cutoff, folder, 1)
        second = self.scan(cutoff, folder, 2)
        signature = lambda values: sorted((r["id"], r["meta"]["versionId"], r["meta"]["lastUpdated"]) for r in values)
        if signature(first) != signature(second):
            raise InspectionError("unstable-search", "Candidate set changed across verification scans")
        if not first:
            return None
        # Parse actual instants, rather than sorting timestamps with different offsets as strings.
        selected = sorted(first, key=lambda r: (instant(r["meta"]["lastUpdated"]),
                                                r["id"], r["meta"]["versionId"]))[-1]
        details = self._capture_reference(selected, folder)
        return {"cutoff": cutoff, "selectionMode": "last-updated-proxy", "candidateCount": len(first),
                "selected": {"id": selected["id"], **selected["meta"]}, **details, "scope": DEMO_SCOPE,
                "snapshotGuarantee": "Two scans agreed; server does not provide a transactional search snapshot"}

    def _capture_reference(self, selected: dict, folder: Path) -> dict:
        target = f"DocumentReference/{selected['id']}/_history/{selected['meta']['versionId']}"
        raw, _ = self.client.request(target)
        reference = parse_resource(raw)
        if (reference.get("id"), reference.get("meta", {}).get("versionId")) != (selected["id"], selected["meta"]["versionId"]):
            raise InspectionError("version-mismatch", "Historical read did not return the selected version")
        (folder / "document-reference.json").write_bytes(raw)
        attachments = [(i, item.get("attachment", {})) for i, item in enumerate(reference.get("content", []))
                       if item.get("attachment", {}).get("contentType", "").split(";")[0] in ("application/fhir+json", "application/json")]
        if len(attachments) != 1 or not attachments[0][1].get("url"):
            raise InspectionError("attachment-ambiguous", "Expected exactly one FHIR JSON attachment URL")
        index, attachment = attachments[0]
        payload, _ = self.client.request(attachment["url"])
        (folder / "attachment-response.json").write_bytes(payload)
        resource = parse_resource(payload)
        if resource["resourceType"] == "Binary":
            if resource.get("contentType", "").split(";")[0] not in ("application/fhir+json", "application/json"):
                raise InspectionError("unsupported-binary", "Binary does not contain FHIR JSON")
            try:
                payload = base64.b64decode(resource.get("data", ""), validate=True)
            except (ValueError, binascii.Error) as error:
                raise InspectionError("invalid-binary", "Binary.data is not valid base64") from error
        if len(payload) > self.cfg["maxBytes"]:
            raise InspectionError("payload-limit", "Decoded attachment exceeds the byte limit")
        (folder / "bundle.json").write_bytes(payload)
        if attachment.get("size") is not None and attachment["size"] != len(payload):
            raise InspectionError("attachment-size", "Attachment size does not match captured bytes")
        if attachment.get("hash") and attachment["hash"] != base64.b64encode(hashlib.sha1(payload).digest()).decode():
            raise InspectionError("attachment-hash", "FHIR SHA-1 attachment hash does not match captured bytes")
        return {"attachmentIndex": index, "attachmentUrl": attachment["url"]}
