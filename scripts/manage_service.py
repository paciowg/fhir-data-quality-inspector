"""Local macOS/Linux service lifecycle, invoked by the shell entry points."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener
import uuid

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / ".runtime"
STATE = RUNTIME / "service.json"


def owned_process(state):
    """Avoid signalling unrelated processes when an old PID has been reused."""
    result = subprocess.run(["ps", "-p", str(state["pid"]), "-o", "args="], capture_output=True, text=True)
    if result.returncode not in (0, 1):
        raise RuntimeError("Cannot inspect service process identity: " + result.stderr.strip())
    args = result.stdout.split()
    return result.returncode == 0 and "inspector" in args and "--instance-token" in args and state["instance"] in args


def ready(state):
    try:
        with build_opener(ProxyHandler({})).open(f"http://127.0.0.1:{state['port']}/api/v1/health", timeout=1) as response:
            return json.load(response) == {"pid": state["pid"], "instance": state["instance"]}
    except (URLError, TimeoutError, ValueError, ConnectionError):
        return False


def start(port):
    if STATE.exists():
        state = json.loads(STATE.read_text())
        if owned_process(state):
            if not ready(state):
                raise RuntimeError("Existing service is starting or draining. Wait for it to finish.")
            if state["port"] != port:
                raise RuntimeError(f"Already running on port {state['port']}; stop it before changing ports.")
            print(f"Already running: http://127.0.0.1:{port}/live/")
            return
    token = uuid.uuid4().hex
    log_path = RUNTIME / "service.log"
    with log_path.open("ab") as log:
        process = subprocess.Popen([sys.executable, "-u", "-m", "inspector", "--port", str(port),
                                    "--instance-token", token], cwd=ROOT, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    expected = {"pid": process.pid, "port": port, "instance": token}
    for _ in range(100):
        if process.poll() is not None:
            raise RuntimeError(f"Service exited during startup. See {log_path}")
        if ready(expected):
            print(f"Started: http://127.0.0.1:{port}/live/\nLog: {log_path}")
            return
        time.sleep(0.1)
    process.terminate()
    raise RuntimeError(f"Startup timed out; graceful shutdown requested. See {log_path}")


def stop(timeout):
    if not STATE.exists():
        print("No managed service is running.")
        return
    state = json.loads(STATE.read_text())
    if not owned_process(state):
        raise RuntimeError("Service metadata does not identify a managed Inspector process. No signal sent.")
    try:
        os.kill(state["pid"], signal.SIGTERM)
    except ProcessLookupError:
        print("Service already exited.")
        return
    print("Shutdown requested; waiting for accepted work to finish...", flush=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not owned_process(state):
            print("Inspector stopped gracefully.")
            return
        time.sleep(0.25)
    raise RuntimeError("Shutdown is still draining work. No forced kill was sent. Check .runtime/service.log and rerun stop.sh.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start").add_argument("--port", type=int, default=8766)
    commands.add_parser("stop").add_argument("--timeout", type=float, default=60,
                                            help="Seconds to wait; a timeout never force-kills work (default 60)")
    args = parser.parse_args()
    if args.command == "start" and not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535")
    if args.command == "stop" and args.timeout <= 0:
        parser.error("Timeout must be positive")
    os.umask(0o077)
    RUNTIME.mkdir(parents=True, exist_ok=True)
    # Serialize concurrent start/stop commands; the service has a separate lifetime lock.
    with (RUNTIME / "service-control.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            start(args.port) if args.command == "start" else stop(args.timeout)
        except (RuntimeError, OSError, ValueError, KeyError) as error:
            parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
