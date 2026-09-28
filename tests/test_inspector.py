"""Focused domain and adapter tests. All network/Java responses here are doubles."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from inspector.common import PACKAGE_HASH_EXCLUDES, InspectionError, ROOT, config, json_bytes, package_tree_hash
from inspector.documents import DocumentGraph, inspect_document
from inspector.network import allowed_url
from inspector.source import FhirSource, DEMO_SCOPE, instant
from inspector.storage import Store
from inspector.terminology import interpret, requests_for, validate_terminology
from inspector.validator import normalize, verify_packages


def bundle_fixture():
    return json.loads((ROOT / "examples/baseline/Bundle.json").read_text())


def reference_fixture():
    return json.loads((ROOT / "examples/baseline/DocumentReference.json").read_text())


class UrlTests(unittest.TestCase):
    def test_relative_attachment(self):
        self.assertEqual(allowed_url("https://server.example/fhir", "Bundle/a"), "https://server.example/fhir/Bundle/a")

    def test_escape_and_redirect_targets(self):
        for target in ["https://evil.example/fhir/Bundle/a", "http://server.example/fhir/Bundle/a", "/admin",
                       "https://user@server.example/fhir/Bundle/a", "/fhir/%2e%2e/admin", "/fhir/%252e%252e/admin", "/fhir/Bundle/a#fragment"]:
            with self.subTest(target=target), self.assertRaises(InspectionError):
                allowed_url("https://server.example/fhir", target)

    def test_offset_times_are_compared_as_instants(self):
        self.assertEqual(instant("2026-09-21T10:00:00-04:00"), instant("2026-09-21T14:00:00Z"))

    def test_naive_time_rejected(self):
        with self.assertRaises(InspectionError): instant("2026-09-21T10:00:00")


class GraphTests(unittest.TestCase):
    def test_baseline_has_resolvable_graph(self):
        result = inspect_document(bundle_fixture(), reference_fixture())
        self.assertEqual(result["integrity"], "pass")
        self.assertEqual(result["readiness"], "ready")
        self.assertEqual(result["attribution"]["submitter"]["trust"], "unverified")

    def test_broken_reference_blocks_readiness(self):
        bundle = bundle_fixture()
        bundle["entry"][0]["resource"]["section"][7]["entry"][0]["reference"] += "-missing"
        result = inspect_document(bundle, reference_fixture())
        self.assertEqual(result["integrity"], "fail")
        self.assertNotEqual(result["readiness"], "ready")

    def test_duplicate_full_url_not_arbitrarily_resolved(self):
        bundle = bundle_fixture()
        bundle["entry"].append(deepcopy(bundle["entry"][1]))
        self.assertEqual(len(DocumentGraph(bundle).resolve(bundle["entry"][1]["fullUrl"])), 2)
        self.assertEqual(inspect_document(bundle, reference_fixture())["integrity"], "fail")

    def test_subject_conflict(self):
        reference = reference_fixture()
        reference["subject"]["reference"] += "-other"
        self.assertEqual(inspect_document(bundle_fixture(), reference)["readiness"], "indeterminate")

    def test_document_contract(self):
        for bundle in [{"resourceType": "Bundle", "type": "transaction"}, {"resourceType": "Bundle", "type": "document", "entry": []}]:
            result = inspect_document(bundle, {})
            self.assertEqual(result["integrity"], "fail")
            self.assertEqual(result["readiness"], "not-evaluated")

    def test_relative_and_versioned_references(self):
        bundle = bundle_fixture()
        patient = bundle["entry"][1]["resource"]
        patient["meta"] = {"versionId": "2"}
        graph = DocumentGraph(bundle)
        target = "Patient/" + patient["id"]
        self.assertEqual(graph.resolve(target), [patient])
        self.assertEqual(graph.resolve(target + "/_history/2"), [patient])
        self.assertEqual(graph.resolve(target + "/_history/1"), [])

    def test_contained_context_is_local(self):
        bundle = bundle_fixture()
        local = {"resourceType": "Organization", "id": "local"}
        bundle["entry"][1]["resource"]["contained"] = [local]
        graph = DocumentGraph(bundle)
        self.assertEqual(graph.resolve("#local", 1), [local])
        self.assertEqual(graph.resolve("#local", 0), [])

    def test_does_not_mutate_inputs(self):
        bundle = bundle_fixture()
        original = deepcopy(bundle)
        inspect_document(bundle, reference_fixture())
        self.assertEqual(bundle, original)


class TerminologyTests(unittest.TestCase):
    def test_boolean_false_is_invalid(self):
        self.assertEqual(interpret({"resourceType": "Parameters", "parameter": [{"name": "result", "valueBoolean": False}]})[0], "fail")

    def test_unknown_system_is_incomplete_not_invalid(self):
        response = {"resourceType": "Parameters", "parameter": [{"name": "result", "valueBoolean": False}, {"name": "message", "valueString": "A definition could not be found, so the code cannot be validated"}]}
        self.assertEqual(interpret(response)[0], "unknown")

    def test_malformed_result_is_unknown(self):
        for response in [{"resourceType": "OperationOutcome"}, {"resourceType": "Parameters", "parameter": [{"name": "result", "valueBoolean": "true"}]}]:
            self.assertEqual(interpret(response)[0], "unknown")

    def test_rich_coding_and_binding_coverage(self):
        requests = requests_for(bundle_fixture())
        self.assertGreaterEqual(len(requests), 50)
        self.assertEqual(sum(r["operation"] == "ValueSet" for r in requests), 4)
        self.assertTrue(any("Quantity" in r["path"] for r in requests))

    def test_outage_never_passes(self):
        class Offline:
            def request(self, *args): raise InspectionError("network-unavailable", "offline")
        with tempfile.TemporaryDirectory() as folder, patch("inspector.terminology.package_response", return_value=None):
            result = validate_terminology(bundle_fixture(), config(), Path(folder), Offline())
        self.assertEqual(result["coverage"], "incomplete")
        self.assertGreater(result["counts"]["unknown"], 0)
        self.assertEqual(result["counts"]["fail"], 0)

    def test_negative_fixtures_preserve_intended_difference(self):
        invalid = json.loads((ROOT / "examples/invalid-code/Bundle.json").read_text())
        display = json.loads((ROOT / "examples/wrong-display/Bundle.json").read_text())
        self.assertEqual(invalid["entry"][9]["resource"]["code"]["coding"][0]["code"], "NOT-A-LOINC-CODE")
        self.assertEqual(display["entry"][9]["resource"]["code"]["coding"][0]["display"], "Body weight")


class ValidatorTests(unittest.TestCase):
    def test_package_hash_ignores_generated_metadata_but_detects_resource_change(self):
        with tempfile.TemporaryDirectory() as temporary:
            runtime = Path(temporary)
            package = runtime / "baseline/home/.fhir/packages/example#1/package"
            package.mkdir(parents=True)
            resource = package / "StructureDefinition-example.json"
            resource.write_text('{"id":"original"}')
            lock = {"packageHashExcludes": sorted(PACKAGE_HASH_EXCLUDES), "packages": [
                {"id": "example", "requestedVersion": "1", "treeSha256": package_tree_hash(package)}]}
            with patch("inspector.validator.RUNTIME", runtime):
                verify_packages(lock)
                for name in PACKAGE_HASH_EXCLUDES:
                    (package / name).write_text("generated")
                verify_packages(lock)
                resource.write_text('{"id":"changed"}')
                with self.assertRaisesRegex(InspectionError, "Locked package content differs"):
                    verify_packages(lock)

    def test_malformed_outcome_is_not_success(self):
        for outcome in [{}, {"resourceType": "OperationOutcome", "issue": []}, {"resourceType": "OperationOutcome", "issue": [{"severity": "fake", "code": "invalid"}]}]:
            with self.assertRaises(InspectionError): normalize(outcome, "Bundle")

    def test_fhirpath_is_not_misrepresented_as_json_pointer(self):
        result, complete = normalize({"resourceType": "OperationOutcome", "issue": [{"severity": "error", "code": "required", "expression": ["Bundle.entry[0].resource.status"], "diagnostics": "Missing status"}]}, "Bundle")
        self.assertTrue(complete)
        self.assertEqual(result[0]["jsonPointer"], "")
        self.assertEqual(result[0]["expressions"], ["Bundle.entry[0].resource.status"])

    def test_unresolved_profile_is_coverage_failure(self):
        result, complete = normalize({"resourceType": "OperationOutcome", "issue": [{"severity": "error", "code": "not-found", "diagnostics": "Unable to resolve profile X"}]}, "Bundle")
        self.assertFalse(complete)
        self.assertEqual(result[0]["source"], "validation-coverage")


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.source = FhirSource(config())
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

    def source_with_pages(self, pages):
        class FakeClient:
            def request(self, *args, **kwargs): return json_bytes(pages.pop(0)), {}
        self.source.client = FakeClient()

    def candidate(self):
        reference = reference_fixture()
        reference["meta"].update({"versionId": "1", "lastUpdated": "2026-09-20T14:00:00Z"})
        return reference

    def test_ignored_scope_is_rejected(self):
        reference = self.candidate()
        reference["meta"]["tag"] = []
        self.source_with_pages([{"resourceType": "Bundle", "type": "searchset", "entry": [{"resource": reference}]}])
        with self.assertRaisesRegex(InspectionError, "scope"): self.source.scan("2026-09-21T15:00:00Z", self.folder, 1)

    def test_page_limit_does_not_claim_latest(self):
        self.source.cfg = {**self.source.cfg, "maxPages": 1}
        self.source_with_pages([{"resourceType": "Bundle", "type": "searchset", "link": [{"relation": "next", "url": config()["fhirBase"] + "?_getpages=x"}]}])
        with self.assertRaisesRegex(InspectionError, "limit"): self.source.scan("2026-09-21T15:00:00Z", self.folder, 1)

    def test_equal_timestamp_group_across_pages_retained(self):
        a = self.candidate()
        b = deepcopy(a); b["id"] += "-b"
        self.source_with_pages([{"resourceType": "Bundle", "type": "searchset", "entry": [{"resource": a}], "link": [{"relation": "next", "url": "DocumentReference?page=2"}]}, {"resourceType": "Bundle", "type": "searchset", "entry": [{"resource": b}]}])
        self.assertEqual(len(self.source.scan("2026-09-21T15:00:00Z", self.folder, 1)), 2)

    def test_cutoff_ignored_is_rejected(self):
        self.source_with_pages([{"resourceType": "Bundle", "type": "searchset", "entry": [{"resource": self.candidate()}]}])
        with self.assertRaisesRegex(InspectionError, "cutoff"): self.source.scan("2026-09-19T15:00:00Z", self.folder, 1)


class StorageTests(unittest.TestCase):
    def test_restart_marks_unfinished_job_failed(self):
        with tempfile.TemporaryDirectory() as path:
            first = Store(Path(path)); run_id = first.create({"mode": "latest"})
            restarted = Store(Path(path))
            self.assertEqual(restarted.get(run_id)["state"], "failed")

    def test_invalid_run_paths_rejected(self):
        with tempfile.TemporaryDirectory() as path:
            store = Store(Path(path))
            with self.assertRaises(ValueError): store.get("../../etc/passwd")


if __name__ == "__main__": unittest.main()
