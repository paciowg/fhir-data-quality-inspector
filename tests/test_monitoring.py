"""Monitoring bounds, progress semantics, exports, and terminology locations."""
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from inspector.monitoring import monitor, report_archive, validator_text
from inspector.terminology import element_fhirpath, requests_for


class MonitoringTests(unittest.TestCase):
    def test_live_tail_is_bounded_but_download_is_complete(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            target = folder / "validator-bundle"
            target.mkdir()
            content = "old output\n" + "Loading package\n" * 7000 + "Warning: example\nError: invalid code\n"
            (target / "process.log").write_text(content)
            (folder / "baseline-lock.json").write_text(json.dumps({"validator": {"version": "captured-version"}}))
            job = {"state": "running", "stage": "HL7 validator: Bundle", "created": "2026-01-01T00:00:00Z"}
            result = monitor(job, folder)
            self.assertEqual(result["validator"]["version"], "captured-version")
            self.assertTrue(result["sections"][0]["truncated"])
            self.assertLess(result["estimatedPercent"], 100)
            self.assertEqual(result["sections"][0]["lines"][-1]["level"], "error")
            self.assertIn(content.encode(), validator_text(folder))

    def test_terminal_elapsed_stops_and_failure_never_shows_complete(self):
        with tempfile.TemporaryDirectory() as root:
            job = {"state": "failed", "stage": "Finished", "created": "2026-01-01T00:00:00Z",
                   "result": {"startedAt": "2026-01-01T00:00:01Z", "finishedAt": "2026-01-01T00:00:11Z"}}
            result = monitor(job, Path(root))
            self.assertEqual(result["elapsedSeconds"], 10)
            self.assertLess(result["estimatedPercent"], 100)

    def test_archive_contains_report_and_manifest_evidence_only(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            (folder / "evidence.json").write_text('{"captured": true}')
            (folder / "private.txt").write_text("not in manifest")
            report = {"findings": [{"severity": "error"}], "manifest": {"artifacts": {"evidence.json": "hash", "../outside": "hash"}}}
            with zipfile.ZipFile(BytesIO(report_archive({"result": report}, folder))) as archive:
                self.assertEqual(set(archive.namelist()), {"report.json", "evidence/evidence.json"})
                self.assertEqual(json.loads(archive.read("report.json")), report)

    def test_coding_identity_and_choice_fhirpath_are_retained(self):
        resource = {"resourceType": "Observation", "valueCodeableConcept": {"coding": [{"system": "urn:test", "code": "accepted"}]}}
        check = requests_for(resource)[0]
        self.assertEqual(check["fhirPath"], "Observation.value.ofType(CodeableConcept).coding[0]")
        self.assertEqual(check["codings"][0]["code"], "accepted")
        self.assertEqual(element_fhirpath("Bundle", "/entry/9/resource/code/coding/0"), "Bundle.entry[9].resource.code.coding[0]")
