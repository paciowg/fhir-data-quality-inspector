"""Freeze CI packages and their closure in an isolated validator home.

Run once before serving. Re-running reuses the snapshot; delete the baseline only
when intentionally adopting a new CI build. No user-wide FHIR cache is modified.
"""
from __future__ import annotations

import io
import argparse
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from inspector.common import PACKAGE_HASH_EXCLUDES, RUNTIME, ROOT, config, digest, now, package_tree_hash, save_json

CURRENT_URLS = {
    "hl7.fhir.us.pacio-adi": "https://build.fhir.org/ig/HL7/fhir-pacio-adi/package.tgz",
    "hl7.fhir.us.pacio-pfe": "https://build.fhir.org/ig/HL7/fhir-pacio-pfe/package.tgz",
    "hl7.fhir.us.smp": "https://build.fhir.org/ig/HL7/smp-ig/package.tgz",
}


def download(url: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "180", url,
                    "-o", str(path)], check=True)


def unpack(data: bytes, destination: Path) -> None:
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive.getmembers():
            if not member.isfile():
                continue
            target = (destination / member.name).resolve()
            if not target.is_relative_to(destination.resolve()):
                raise ValueError("Unsafe package path")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.extractfile(member).read())


def tree_hash(folder: Path) -> str:
    return package_tree_hash(folder)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accept-new-snapshot", action="store_true",
                        help="Explicitly adopt different CI/package bytes when preparing a fresh runtime baseline")
    args = parser.parse_args()
    cfg = config()
    baseline = RUNTIME / "baseline"
    cache = baseline / "home/.fhir/packages"
    archives = baseline / "archives"
    archives.mkdir(parents=True, exist_ok=True)
    lock_path = ROOT / "config/baseline-lock.json"
    expected = json.loads(lock_path.read_text()) if lock_path.exists() and not args.accept_new_snapshot else None
    if (baseline / "lock.json").exists():
        print("Existing baseline retained. See .runtime/baseline/lock.json")
        return
    root_archive = archives / "toc-ci.tgz"
    if not root_archive.exists():
        download(cfg["ciPackageUrl"], root_archive)
    if expected and digest(root_archive.read_bytes()) != expected["rootArchiveSha256"]:
        raise ValueError("CI has moved. Restore the archived baseline or explicitly accept a new snapshot.")
    pending = [("hl7.fhir.us.pacio-toc", "1.0.0", cfg["ciPackageUrl"], root_archive)]
    # CI profiles explicitly target 9.0.0 even though TOC's direct dependency is 8.0.1.
    pending.append(("hl7.fhir.us.core", "9.0.0", None, None))
    pending.append(("hl7.fhir.xver-extensions", "0.1.0", None, None))
    seen, records = set(), []
    overrides = []
    while pending:
        name, version, url, archive = pending.pop(0)
        if not re.fullmatch(r"[A-Za-z0-9._-]+", name) or not re.fullmatch(r"[A-Za-z0-9._-]+", version):
            raise ValueError("Unsafe package identifier or version")
        key = f"{name}#{version}"
        if key in seen:
            continue
        seen.add(key)
        destination = cache / key
        origin = url
        if not (destination / "package/package.json").exists():
            local = Path.home() / ".fhir/packages" / key
            if archive:
                unpack(archive.read_bytes(), destination)
            elif version not in ("current", "dev") and (local / "package/package.json").exists():
                shutil.copytree(local / "package", destination / "package", dirs_exist_ok=True)
                origin = "local-package-cache (content fingerprinted)"
            else:
                origin = CURRENT_URLS.get(name) if version == "current" else f"https://packages.fhir.org/{name}/{version}"
                if not origin:
                    raise ValueError(f"No approved CI URL for {key}")
                archive = archives / f"{key}.tgz"
                download(origin, archive)
                unpack(archive.read_bytes(), destination)
        manifest = json.loads((destination / "package/package.json").read_text())
        if manifest["name"] != name:
            raise ValueError(f"Unexpected package identity for {key}")
        record = {"id": name, "requestedVersion": version, "version": manifest["version"],
                        "buildDate": manifest.get("date"), "source": origin or "resumed snapshot",
                        "treeSha256": tree_hash(destination / "package"),
                        "archiveSha256": digest(archive.read_bytes()) if archive else None}
        if expected:
            previous = next((p for p in expected["packages"] if p["id"] == name and p["requestedVersion"] == version), None)
            if not previous or previous["treeSha256"] != record["treeSha256"]:
                raise ValueError(f"Package content changed for {key}; baseline adoption must be explicit")
        records.append(record)
        for dependency, required in manifest.get("dependencies", {}).items():
            if dependency == "hl7.fhir.r4.core" and required == "4.0.0":
                overrides.append({"fromPackage": key, "dependency": dependency,
                                  "requested": required, "selected": "4.0.1",
                                  "reason": "Use the configured R4 technical correction core"})
                continue
            pending.append((dependency, required, None, None))
        print(f"Captured {key}", flush=True)
    validator = RUNTIME / "validator/validator_cli.jar"
    if not validator.exists():
        download(f"https://github.com/hapifhir/org.hl7.fhir.core/releases/download/{cfg['validatorVersion']}/validator_cli.jar", validator)
    if expected and digest(validator.read_bytes()) != expected["validator"]["sha256"]:
        raise ValueError("Validator differs from the committed lock")
    lock = {"capturedAt": now(), "ciUrl": cfg["ciPackageUrl"],
            "packageHashExcludes": sorted(PACKAGE_HASH_EXCLUDES),
            "rootArchiveSha256": digest(root_archive.read_bytes()),
            "validator": {"version": cfg["validatorVersion"], "sha256": digest(validator.read_bytes())},
            "packages": sorted(records, key=lambda record: (record["id"], record["requestedVersion"])),
            "dependencyOverrides": overrides,
            "limitations": ["CI snapshot, not an authorized publication",
                            "Live terminology content is not frozen; fresh runs may differ",
                            "CI mixes US Core 8.0.1 and 9.0.0 targets; both are retained"]}
    save_json(baseline / "lock.json", lock)
    save_json(lock_path, lock)
    print(f"Locked {len(records)} packages and validator SHA-256")


if __name__ == "__main__":
    main()
