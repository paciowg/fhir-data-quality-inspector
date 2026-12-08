"""Read-only monitoring and exports of a run's captured validator evidence."""
from datetime import datetime, timezone
from io import BytesIO
import json
import re
import zipfile

from .common import RUNTIME, config, json_bytes

TARGETS = ("validator-document-reference", "validator-bundle")


def validator_info(folder=None):
    path = (folder / "baseline-lock.json") if folder else RUNTIME / "baseline/lock.json"
    if path.is_file():
        validator = json.loads(path.read_text())["validator"]
        return {**validator, "source": "captured baseline" if folder else "installed baseline"}
    return {"version": config()["validatorVersion"], "source": "configured; baseline not yet captured"}


def monitor(job, folder):
    sections = []
    for target in TARGETS:
        path = folder / target / "process.log"
        if not path.is_file():
            continue
        # Bound polling responses without altering the complete retained logs.
        with path.open("rb") as stream:
            size = path.stat().st_size
            stream.seek(max(0, size - 65536))
            text = stream.read(65536).decode("utf-8", errors="replace")
        if size > 65536:
            text = text.partition("\n")[2]
        lines = []
        for line in text.splitlines():
            level = "error" if re.search(r"\b(error|fatal|exception)\b", line, re.I) else "warning" if re.search(r"\b(warning|warn)\b", line, re.I) else "information"
            lines.append({"text": line, "level": level})
        sections.append({"target": target, "lines": lines, "truncated": size > 65536})
    terminal = job["state"] not in ("running", "queued")
    started = folder / "started.json"
    start = (job.get("result") or {}).get("startedAt") or (json.loads(started.read_text())["startedAt"] if started.exists() else job["created"])
    end = (job.get("result") or {}).get("finishedAt") if terminal else None
    finished = datetime.fromisoformat(end.replace("Z", "+00:00")) if end else datetime.now(timezone.utc)
    elapsed = max(0, finished.timestamp() - datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp())
    # Stage floors prevent the estimate from understating work already completed.
    floor = 90 if "terminology API" in job["stage"] else 48 if job["stage"] == "HL7 validator: Bundle" else 8 if "DocumentReference" in job["stage"] else 0
    ceiling = 97 if floor == 90 else 88 if floor == 48 else 46 if floor == 8 else 7
    percent = 100 if job["state"] == "completed" else 0 if job["state"] == "queued" else min(ceiling, max(floor, int(elapsed / 420 * 100)))
    return {"validator": validator_info(folder), "elapsedSeconds": int(elapsed), "estimatedPercent": percent,
            "estimateNote": "Stage/time estimate using a 7-minute planning baseline; not measured validator completion. Quiet periods are normal.",
            "state": job["state"], "stage": job["stage"], "sections": sections,
            "levelNote": "Display filter classifies unstructured console lines by error/warning keywords; all output is retained."}


def validator_text(folder):
    chunks = []
    for target in TARGETS:
        for name in ("process.log", "operation-outcome.json", "command.json"):
            path = folder / target / name
            if path.is_file():
                chunks.append(f"===== {target}/{name} =====\n" + path.read_text(errors="replace"))
    return "\n\n".join(chunks).encode()


def report_archive(job, folder):
    """Export the report and only the captured files listed in its manifest."""
    output = BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("report.json", json_bytes(job["result"]))
        for name in job["result"].get("manifest", {}).get("artifacts", {}):
            path = (folder / name).resolve()
            if path.is_relative_to(folder.resolve()) and path.is_file():
                archive.write(path, "evidence/" + name)
    return output.getvalue()
