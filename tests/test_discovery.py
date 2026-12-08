"""Search contracts and immutable user selection, without external services."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from inspector.common import config, InspectionError, json_bytes
from inspector.discovery import search_documents, search_parameters, selected_snapshot, capture_selected, document_context, run_context


def reference(id="first", updated="2026-01-01T00:00:00Z"):
    return {"resourceType": "DocumentReference", "id": id, "meta": {"versionId": "2", "lastUpdated": updated},
            "type": {"coding": [{"code": "18761-7"}]}, "status": "current", "subject": {"reference": "Patient/p"},
            "custodian": {"reference": "Organization/o"}, "author": [{"reference": "PractitionerRole/r"}],
            "content": [{"attachment": {"contentType": "application/fhir+json", "url": "Bundle/b/_history/1"}}]}


class Client:
    def __init__(self, pages):
        self.pages, self.targets, self.events = pages, [], []

    def request(self, target, **kwargs):
        self.targets.append(target)
        return json_bytes(self.pages.pop(0)), {}


class DiscoveryTests(unittest.TestCase):
    def test_filters_are_fhir_chains_and_literals(self):
        values = dict(search_parameters({"author": "A,B", "given": "Alex", "family": "Morgan", "organization": "Cedar", "organizationRole": "author"}))
        self.assertEqual(values["type"], "18761-7")
        self.assertEqual(values["author:PractitionerRole.practitioner.name"], "A\\,B")
        self.assertEqual(values["author:PractitionerRole.organization.name"], "Cedar")
        self.assertEqual(values["patient:Patient.family"], "Morgan")
        self.assertNotIn("_tag", values)
        for invalid in [{"url": "https://elsewhere"}, {"given": []}, {"authorType": "Unknown"}]:
            with self.assertRaises(ValueError): search_parameters(invalid)

    def test_pages_sorted_and_includes_resolve_context(self):
        entries = [{"resource": r, "search": {"mode": "include"}} for r in [
            {"resourceType": "Patient", "id": "p", "name": [{"given": ["Alex"], "family": "Morgan"}]},
            {"resourceType": "Organization", "id": "o", "name": "Cedar"},
            {"resourceType": "PractitionerRole", "id": "r", "practitioner": {"reference": "Practitioner/c"}},
            {"resourceType": "Practitioner", "id": "c", "name": [{"given": ["Jamie"], "family": "Reed"}]}]]
        client = Client([
            {"resourceType": "Bundle", "type": "searchset", "entry": [{"resource": reference()}], "link": [{"relation": "next", "url": "DocumentReference?page=2"}]},
            {"resourceType": "Bundle", "type": "searchset", "entry": [{"resource": reference("newer", "2026-02-01T00:00:00Z")}] + entries}])
        with tempfile.TemporaryDirectory() as root:
            result = search_documents(config(), {"given": "Alex"}, Path(root), client)
            self.assertEqual([c["documentReferenceId"] for c in result["contexts"]], ["newer", "first"])
            self.assertEqual(result["contexts"][0]["authors"][0]["name"], "Jamie Reed")
            self.assertEqual(result["contexts"][0]["organization"]["name"], "Cedar")
            snapshot = selected_snapshot(result["searchId"], "first", config(), Path(root))
            self.assertEqual(snapshot["documents"]["first"]["meta"]["versionId"], "2")
            with self.assertRaises(ValueError): selected_snapshot(result["searchId"], "not-a-result", config(), Path(root))
            self.assertEqual(parse_qs(urlsplit(client.targets[0]).query)["patient:Patient.given"], ["Alex"])

    def test_wrong_type_and_warning_are_not_silently_accepted(self):
        wrong = reference(); wrong["type"]["coding"][0]["code"] = "other"
        for resource in [wrong, {"resourceType": "OperationOutcome", "issue": [{"severity": "warning"}]}]:
            with tempfile.TemporaryDirectory() as root, self.assertRaises(InspectionError):
                search_documents(config(), {}, Path(root), Client([{"resourceType": "Bundle", "type": "searchset", "entry": [{"resource": resource}]}]))

    def test_selected_capture_reads_chosen_history_not_latest(self):
        selected = reference()
        client = Client([{"resourceType": "CapabilityStatement", "fhirVersion": "4.0.1"}, selected, {"resourceType": "Bundle", "type": "document"}])
        snapshot = {"searchId": "a" * 32, "documents": {"first": selected}, "parameters": [["type", "18761-7"]]}
        with tempfile.TemporaryDirectory() as root, patch("inspector.source.Client", return_value=client):
            result = capture_selected(config(), snapshot, "first", Path(root))
            self.assertEqual(client.targets[1], "DocumentReference/first/_history/2")
            self.assertEqual(result["selectionMode"], "user-selected-version")

    def test_historical_identity_change_is_rejected(self):
        changed = reference(); changed["meta"]["versionId"] = "3"
        client = Client([{"resourceType": "CapabilityStatement", "fhirVersion": "4.0.1"}, changed])
        with tempfile.TemporaryDirectory() as root, patch("inspector.source.Client", return_value=client), self.assertRaises(InspectionError):
            capture_selected(config(), {"documents": {"first": reference()}}, "first", Path(root))

    def test_run_context_is_saved_not_current_search(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            context = document_context(reference())
            (folder / "context.json").write_text(json.dumps(context))
            self.assertEqual(run_context({"state": "queued"}, folder, "https://source"), context)
