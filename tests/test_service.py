"""HTTP and worker contracts with isolated storage and no external services."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from inspector.api import handler_for
from inspector.common import InspectionError, ROOT, json_bytes, config, save_json
from inspector.service import execute
from inspector.storage import Store


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name))
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(self.store, self.pool))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()
        self.pool.shutdown(); self.temp.cleanup()

    def request(self, path, body=None, headers=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port)
        connection.request("POST" if body is not None else "GET", path,
                           json.dumps(body) if body is not None else None,
                           {"Content-Type": "application/json", **(headers or {})})
        response = connection.getresponse()
        status, data = response.status, response.read()
        connection.close()
        return status, data

    def test_configuration_is_the_requested_endpoint(self):
        status, data = self.request("/api/v1/config")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["configuration"]["fhirBase"], "https://gw.interop.community/pacior4test/open")

    def test_monitor_and_export_lifecycle(self):
        run_id = self.store.create({"mode": "fixture", "scenario": "baseline"})
        base = "/api/v1/inspections/" + run_id
        status, body = self.request(base + "/monitor")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["estimatedPercent"], 0)
        self.assertEqual(self.request(base + "/validator-output")[0], 409)
        self.assertEqual(self.request(base + "/report.zip")[0], 409)
        folder = self.store.folder(run_id) / "validator-bundle"
        folder.mkdir()
        (folder / "process.log").write_text("Loading packages\n")
        self.assertIn(b"Loading packages", self.request(base + "/validator-output")[1])
        self.store.update(run_id, "completed", "Finished", {"manifest": {"artifacts": {}}, "findings": []})
        self.assertEqual(self.request(base + "/report.zip")[0], 200)

    def test_selected_run_captures_search_context_before_worker(self):
        search_id = "a" * 32
        context = {"documentReferenceId": "chosen", "patient": {"name": "Selected patient"}, "versionId": "2"}
        save_json(self.store.root / "searches" / (search_id + ".json"),
                  {"source": config()["fhirBase"], "documents": {"chosen": {}}, "contexts": [context]})
        with patch("inspector.api.execute"):
            status, data = self.request("/api/v1/inspections", {"mode": "selected", "searchId": search_id, "documentId": "chosen"})
            self.assertEqual(status, 202)
            run_id = json.loads(data)["runId"]
            status, data = self.request(f"/api/v1/inspections/{run_id}/context")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(data), context)
        status, _ = self.request("/api/v1/inspections", {"mode": "selected", "searchId": search_id, "documentId": "not-in-search"})
        self.assertEqual(status, 400)

    def test_runtime_files_not_publicly_served(self):
        self.assertEqual(self.request("/.runtime/inspections.sqlite3")[0], 404)

    def test_cross_origin_post_rejected(self):
        self.assertEqual(self.request("/api/v1/inspections", {"mode": "latest"}, {"Origin": "https://other.example"})[0], 403)

    def test_arbitrary_remote_url_rejected(self):
        self.assertEqual(self.request("/api/v1/inspections", {"mode": "latest", "url": "https://other.example"})[0], 400)

    def test_unknown_scenario_rejected(self):
        self.assertEqual(self.request("/api/v1/inspections", {"mode": "fixture", "scenario": "invented"})[0], 400)

    def test_report_not_ready_is_conflict(self):
        run_id = self.store.create({"mode": "latest"})
        self.assertEqual(self.request(f"/api/v1/inspections/{run_id}/report")[0], 409)

    def test_wrong_host_rejected(self):
        self.assertEqual(self.request("/api/v1/config", headers={"Host": "malicious.example"})[0], 403)


class WorkerTests(unittest.TestCase):
    def run_with(self, validation_error=None, terminology_unknown=False):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = Store(Path(folder.name))
        request = {"mode": "fixture", "scenario": "baseline"}
        run_id = store.create(request)
        bundle = json.loads((ROOT / "examples/baseline/Bundle.json").read_text())
        reference = json.loads((ROOT / "examples/baseline/DocumentReference.json").read_text())
        validator = {"coverage": "complete", "findings": [], "outcome": {}}
        terms = {"coverage": "incomplete" if terminology_unknown else "complete", "findings": [], "checks": []}
        with patch("inspector.service.baseline_lock", return_value={"testDouble": True}), \
             patch("inspector.service.generate", return_value=(bundle, reference)), \
             patch("inspector.service.validate_file", side_effect=validation_error, return_value=validator), \
             patch("inspector.service.validate_terminology", return_value=terms):
            execute(store, run_id, request)
        return store, store.get(run_id)

    def test_no_complete_pass_without_full_ig_terminology(self):
        _, job = self.run_with()
        self.assertEqual(job["state"], "completed")
        self.assertEqual(job["result"]["conformance"], "indeterminate")
        self.assertEqual(job["result"]["coverage"], "incomplete")
        self.assertEqual(job["result"]["measureCalculation"], "not-evaluated")

    def test_timeout_is_execution_failure_not_invalid_data(self):
        _, job = self.run_with(InspectionError("validator-timeout", "Timed out"))
        self.assertEqual(job["state"], "failed")
        self.assertEqual(job["result"]["conformance"], "indeterminate")
        self.assertEqual(job["result"]["coverage"], "failed")

    def test_capture_replay_preserves_observations_and_detects_tampering(self):
        store, original = self.run_with()
        request = {"mode": "replay", "replayOf": original["id"]}
        new_id = store.create(request)
        with patch("inspector.service.baseline_lock", return_value={"testDouble": True}):
            execute(store, new_id, request)
        replay = store.get(new_id)
        self.assertTrue(replay["result"]["replay"]["matched"])
        self.assertEqual(replay["result"]["findings"], original["result"]["findings"])
        (store.folder(original["id"]) / "capture/bundle.json").write_text("{}")
        tampered_id = store.create(request)
        with patch("inspector.service.baseline_lock", return_value={"testDouble": True}):
            execute(store, tampered_id, request)
        self.assertEqual(store.get(tampered_id)["state"], "failed")
        self.assertEqual(store.get(tampered_id)["result"]["findings"][-1]["ruleId"], "replay-evidence-changed")


if __name__ == "__main__": unittest.main()
