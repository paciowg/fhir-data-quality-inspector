"""Real signal/HTTP shutdown regression using an isolated store and short job."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.error import URLError
from urllib.request import Request, urlopen

from inspector.common import ROOT


class LifecycleTests(unittest.TestCase):
    def test_sigterm_drains_accepted_job_and_removes_state(self):
        with tempfile.TemporaryDirectory() as directory:
            script = '''
import sys,time
from pathlib import Path
from inspector import api
from inspector.storage import Store
api.RUNTIME = Path(sys.argv[1])
api.Store = lambda: Store(api.RUNTIME)
def execute(store, run_id, request):
    time.sleep(1)
    store.update(run_id, "completed", "Finished", {"drained": True})
    (api.RUNTIME / "finished").touch()
api.execute = execute
api.run_server(0, "test-instance")
'''
            process = subprocess.Popen([sys.executable, "-c", script, directory], cwd=ROOT,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                state_path = Path(directory) / "service.json"
                deadline = time.monotonic() + 10
                while not state_path.exists():
                    if process.poll() is not None or time.monotonic() > deadline:
                        self.fail("Test service did not start")
                    time.sleep(0.05)
                state = json.loads(state_path.read_text())
                base = f"http://127.0.0.1:{state['port']}"
                with urlopen(base + "/api/v1/health", timeout=3) as response:
                    self.assertEqual(json.load(response)["instance"], "test-instance")
                body = json.dumps({"mode": "fixture", "scenario": "baseline"}).encode()
                with urlopen(Request(base + "/api/v1/inspections", body,
                                     {"Content-Type": "application/json"}), timeout=3) as response:
                    self.assertEqual(response.status, 202)
                os.kill(process.pid, signal.SIGTERM)
                stdout, stderr = process.communicate(timeout=10)
                self.assertEqual(process.returncode, 0, stderr)
                self.assertTrue((Path(directory) / "finished").exists())
                self.assertFalse(state_path.exists())
                self.assertIn("accepted work has finished", stdout)
                with self.assertRaises(URLError):
                    urlopen(base + "/api/v1/health", timeout=1)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()


if __name__ == "__main__":
    unittest.main()
