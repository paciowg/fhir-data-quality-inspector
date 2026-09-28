"""Shared configuration, evidence serialization, and explicit operational errors."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / ".runtime"
PACKAGE_HASH_EXCLUDES = frozenset({".index.cache", ".index.json", ".index.db", ".DS_Store"})


def package_tree_hash(folder: Path, excludes=PACKAGE_HASH_EXCLUDES) -> str:
    records = {str(path.relative_to(folder)): digest(path.read_bytes())
               for path in folder.rglob("*") if path.is_file() and path.name not in excludes}
    return digest(json.dumps(records, sort_keys=True).encode())


class InspectionError(Exception):
    """An expected operational failure, never a successful empty result."""

    def __init__(self, code: str, message: str, http_status: int | None = None):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def config() -> dict:
    return json.loads((ROOT / "config/inspector.json").read_text())


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def json_bytes(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True).encode()


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json_bytes(value))


def parse_resource(data: bytes) -> dict:
    try:
        result = json.loads(data)
    except (ValueError, UnicodeDecodeError) as error:
        raise InspectionError("invalid-json", "Response is not valid JSON") from error
    if not isinstance(result, dict) or not isinstance(result.get("resourceType"), str):
        raise InspectionError("invalid-resource", "Response is not a FHIR resource object")
    return result
