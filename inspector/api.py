"""Loopback-only HTTP service and one background inspection worker.

This uses Python's standard library to keep the POC dependency-free. It is a
workstation demo service, not an authenticated or production HTTP deployment.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
import fcntl
import signal
import threading
import uuid
from urllib.parse import urlsplit

from .common import InspectionError, ROOT, RUNTIME, config, json_bytes, save_json
from .examples import SCENARIOS
from .service import execute, submit_example
from .storage import Store
from .monitoring import monitor, validator_info, validator_text, report_archive
from .discovery import search_documents, selected_snapshot, run_context


def handler_for(store: Store, worker: ThreadPoolExecutor):
    slots = threading.BoundedSemaphore(8)

    class Handler(BaseHTTPRequestHandler):
        server_version = "FHIRInspectorPOC/0.2"

        def reply(self, status, payload, content_type="application/json", headers=None):
            body = json_bytes(payload) if not isinstance(payload, bytes) else payload
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def permitted_host(self):
            return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

        def do_GET(self):
            if not self.permitted_host():
                return self.reply(403, {"error": "Loopback Host required"})
            path = urlsplit(self.path).path
            if path == "/api/v1/health":
                return self.reply(200, {"pid": os.getpid(), "instance": getattr(self.server, "instance", None)})
            if path == "/api/v1/config":
                return self.reply(200, {"configuration": config(), "scenarios": SCENARIOS,
                                        "validator": validator_info(),
                                        "mode": "real-adapters-synthetic-data", "auth": "loopback-only"})
            if path == "/api/v1/inspections":
                return self.reply(200, store.list())
            if path.startswith("/api/v1/inspections/"):
                parts = path.split("/")
                if len(parts) not in (5, 6):
                    return self.reply(404, {"error": "Unknown endpoint"})
                try:
                    job = store.get(parts[4])
                except ValueError:
                    return self.reply(400, {"error": "Invalid run ID"})
                if not job:
                    return self.reply(404, {"error": "Run not found"})
                if len(parts) == 6:
                    folder = store.folder(job["id"])
                    if parts[5] == "context":
                        return self.reply(200, run_context(job, folder, config()["fhirBase"]))
                    if parts[5] == "monitor":
                        return self.reply(200, monitor(job, folder))
                    if parts[5] == "validator-output":
                        output = validator_text(folder)
                        if not output:
                            return self.reply(409, {"error": "Validator output is not available yet"})
                        return self.reply(200, output, "text/plain; charset=utf-8", {"Content-Disposition": f'attachment; filename="validator-{job["id"]}.txt"'})
                    if parts[5] == "report.zip":
                        if not job["result"]:
                            return self.reply(409, {"error": "Report is not ready"})
                        return self.reply(200, report_archive(job, folder), "application/zip", {"Content-Disposition": f'attachment; filename="inspection-{job["id"]}.zip"'})
                    if parts[5] in ("bundle", "document-reference"):
                        artifact = store.folder(job["id"]) / "capture" / (parts[5] + ".json")
                        if not artifact.is_file():
                            return self.reply(404, {"error": "Evidence was not captured"})
                        return self.reply(200, artifact.read_bytes(), "application/fhir+json")
                    if parts[5] == "report.html":
                        return self.reply(303, b"", headers={"Location": "/live/?run=" + job["id"]})
                    if parts[5] != "report":
                        return self.reply(404, {"error": "Unknown endpoint"})
                    if not job["result"]:
                        return self.reply(409, {"error": "Report is not ready"})
                    return self.reply(200, job["result"], headers={"Content-Disposition": f'attachment; filename="inspector-{job["id"]}.json"'})
                return self.reply(200, job)
            if path in ("/", "/live", "/live/"):
                path = "/live/index.html"
            if path == "/prototype/":
                path = "/prototype/index.html"
            allowed = {"/live/index.html", "/live/app.js", "/live/styles.css",
                       "/prototype/index.html", "/prototype/app.js", "/prototype/model.js", "/prototype/fixtures.js", "/prototype/styles.css",
                       "/docs/design/fhir-data-quality-inspector-guide.md", "/docs/design/implementation-status.md"}
            if path not in allowed:
                return self.reply(404, {"error": "Not found"})
            file = ROOT / path.lstrip("/")
            if not file.is_file():
                return self.reply(404, {"error": "Not found"})
            self.reply(200, file.read_bytes(), mimetypes.guess_type(file.name)[0] or "text/plain")

        def do_POST(self):
            if getattr(self.server, "stopping", False):
                return self.reply(503, {"error": "Service is shutting down"})
            expected_origin = "http://" + self.headers.get("Host", "")
            if not self.permitted_host() or self.headers.get("Origin", expected_origin) != expected_origin:
                return self.reply(403, {"error": "Same-origin loopback requests only"})
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.reply(415, {"error": "application/json required"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 4096:
                    return self.reply(413, {"error": "Request must be 1-4096 bytes"})
                request = json.loads(self.rfile.read(length))
                if not isinstance(request, dict):
                    raise ValueError("Expected an object")
                if self.path == "/api/v1/documents/search":
                    return self.reply(200, search_documents(config(), request, root=store.root))
                if self.path == "/api/v1/examples":
                    if set(request) != {"scenario"} or request["scenario"] not in SCENARIOS:
                        raise ValueError("Select a supported synthetic scenario")
                    return self.reply(201, submit_example(request["scenario"]))
                if self.path != "/api/v1/inspections":
                    return self.reply(404, {"error": "Unknown endpoint"})
                mode = request.get("mode")
                expected_fields = {"latest": {"mode"}, "fixture": {"mode", "scenario"}, "replay": {"mode", "replayOf"},
                                   "selected": {"mode", "searchId", "documentId"}}
                if mode not in expected_fields or set(request) != expected_fields[mode]:
                    raise ValueError("Use latest, fixture with scenario, or replay with replayOf; arbitrary URLs are forbidden")
                if mode == "fixture" and request["scenario"] not in SCENARIOS:
                    raise ValueError("Unknown scenario")
                if mode == "replay" and not store.get(request["replayOf"]):
                    raise ValueError("Original run does not exist")
                context = None
                if mode == "selected":
                    snapshot = selected_snapshot(request["searchId"], request["documentId"], config(), root=store.root)
                    context = next(c for c in snapshot["contexts"] if c["documentReferenceId"] == request["documentId"])
                if not slots.acquire(blocking=False):
                    return self.reply(429, {"error": "Inspection queue is full"})
                try:
                    run_id = store.create(request)
                    if context:
                        save_json(store.folder(run_id) / "context.json", context)
                    future = worker.submit(execute, store, run_id, request)
                except Exception:
                    slots.release()
                    raise
                future.add_done_callback(lambda _: slots.release())
                self.reply(202, {"runId": run_id}, headers={"Location": "/api/v1/inspections/" + run_id})
            except (ValueError, KeyError, TypeError) as error:
                self.reply(400, {"error": str(error)})
            except InspectionError as error:
                self.reply(502, {"error": str(error), "code": error.code})

        def log_message(self, format, *args):
            # Do not log request bodies, resource contents, or URL query strings.
            print(f"HTTP {self.command} {self.path.split('?')[0]}", flush=True)

    return Handler


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--instance-token", default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()
    RUNTIME.mkdir(parents=True, exist_ok=True)
    # One service per evidence store. A second process must not mark live jobs interrupted.
    with (RUNTIME / "service.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, "Inspector is already running for this workspace.\n")
        run_server(args.port, args.instance_token or uuid.uuid4().hex)


def run_server(port, instance):
    # Non-daemon request threads allow in-flight synthetic submissions to finish.
    class Server(ThreadingHTTPServer):
        daemon_threads = False

    state_file = RUNTIME / "service.json"
    with ThreadPoolExecutor(max_workers=1) as worker:
        server = Server(("127.0.0.1", port), BaseHTTPRequestHandler)
        server.instance, server.stopping = instance, False
        old_handlers = {}

        def stop(signum, frame):
            if not server.stopping:
                server.stopping = True
                print("Stopping HTTP intake; waiting for accepted requests and inspections...", flush=True)
                # shutdown must run outside the serve_forever thread.
                threading.Thread(target=server.shutdown, daemon=True).start()

        try:
            server.RequestHandlerClass = handler_for(Store(), worker)
            state_file.write_bytes(json_bytes({"pid": os.getpid(), "port": server.server_port, "instance": instance}))
            for sig in (signal.SIGTERM, signal.SIGINT):
                old_handlers[sig] = signal.signal(sig, stop)
            print(f"FHIR Inspector: http://127.0.0.1:{server.server_port}/live/", flush=True)
            server.serve_forever()
        finally:
            server.server_close()
            worker.shutdown(wait=True)
            state_file.unlink(missing_ok=True)
            for sig, previous in old_handlers.items():
                signal.signal(sig, previous)
            print("Inspector stopped; accepted work has finished.", flush=True)


if __name__ == "__main__":
    main()
