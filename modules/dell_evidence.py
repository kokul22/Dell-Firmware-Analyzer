"""Import operator-verified Dell Support evidence without approving updates.

Evidence is explicitly user-supplied, provenance-bearing, and advisory. It never
changes a recommendation into an approved or deployable firmware update.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

MAX_EVIDENCE_BYTES = 1_000_000
_ALLOWED_HOSTS = {"dell.com", "www.dell.com", "downloads.dell.com"}


def _official_dell_url(value: str, field: str) -> str:
    value = str(value or "").strip()
    if not value:
        return ""
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(
        host == allowed or host.endswith("." + allowed)
        for allowed in _ALLOWED_HOSTS
    ):
        raise ValueError(f"{field} must be an HTTPS Dell URL")
    return value


def load_dell_evidence(source) -> list[dict]:
    """Load a bounded JSON file, JSON text/bytes, or a mapping."""
    if isinstance(source, Path):
        if source.stat().st_size > MAX_EVIDENCE_BYTES:
            raise ValueError("Dell evidence file exceeds 1 MB limit")
        payload = json.loads(source.read_text(encoding="utf-8"))
    elif isinstance(source, str):
        encoded = source.encode("utf-8")
        if len(encoded) > MAX_EVIDENCE_BYTES:
            raise ValueError("Dell evidence exceeds 1 MB limit")
        try:
            payload = json.loads(source)
        except json.JSONDecodeError:
            path = Path(source)
            if not path.is_file():
                raise ValueError("Dell evidence string must be JSON text or an existing file path")
            if path.stat().st_size > MAX_EVIDENCE_BYTES:
                raise ValueError("Dell evidence file exceeds 1 MB limit")
            payload = json.loads(path.read_text(encoding="utf-8"))
    elif isinstance(source, bytes):
        if len(source) > MAX_EVIDENCE_BYTES:
            raise ValueError("Dell evidence file exceeds 1 MB limit")
        payload = json.loads(source.decode("utf-8-sig"))
    else:
        payload = source

    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("Dell evidence schema_version must be 1")
    records = payload.get("evidence")
    if not isinstance(records, list):
        raise ValueError("Dell evidence must contain an evidence array")

    normalized = []
    for index, item in enumerate(records):
        if not isinstance(item, dict):
            raise ValueError(f"Evidence entry {index + 1} must be an object")
        component = str(item.get("component", "")).strip()
        installed_version = str(item.get("installed_version", "")).strip()
        hardware_model = str(item.get("hardware_model", "")).strip()
        hardware_part_number = str(item.get("hardware_part_number", "")).strip()
        supported_systems = item.get("supported_systems", [])
        if not component:
            raise ValueError(f"Evidence entry {index + 1} is missing component")
        if not installed_version:
            raise ValueError(f"Evidence entry {index + 1} is missing installed_version")
        if not isinstance(supported_systems, list) or any(not isinstance(x, str) for x in supported_systems):
            raise ValueError(f"Evidence entry {index + 1} supported_systems must be an array of strings")
        if not (hardware_model or hardware_part_number or supported_systems):
            raise ValueError(
                f"Evidence entry {index + 1} needs hardware_model, hardware_part_number, or supported_systems"
            )
        package_sha256 = str(item.get("package_sha256", "")).strip().lower()
        download_url = _official_dell_url(item.get("download_url", ""), "download_url")
        if package_sha256 and not re.fullmatch(r"[a-f0-9]{64}", package_sha256):
            raise ValueError(f"Evidence entry {index + 1} package_sha256 must be a 64-character SHA-256 hex digest")
        if package_sha256 and not download_url:
            raise ValueError(f"Evidence entry {index + 1} package_sha256 requires download_url")
        if package_sha256 and urlparse(download_url).hostname != "downloads.dell.com":
            raise ValueError(f"Evidence entry {index + 1} hashed download_url must use downloads.dell.com")
        normalized.append({
            "component": component,
            "hardware_model": hardware_model,
            "hardware_part_number": hardware_part_number,
            "installed_version": installed_version,
            "package_name": str(item.get("package_name", "")).strip(),
            "package_version": str(item.get("package_version", "")).strip(),
            "release_date": str(item.get("release_date", "")).strip(),
            "package_id": str(item.get("package_id", "")).strip(),
            "release_id": str(item.get("release_id", "")).strip(),
            "supported_systems": [x.strip() for x in supported_systems if x.strip()],
            "prerequisites": str(item.get("prerequisites", "")).strip(),
            "release_notes_url": _official_dell_url(item.get("release_notes_url", ""), "release_notes_url"),
            "download_url": download_url,
            "package_sha256": package_sha256,
            "verified_on": str(item.get("verified_on", "")).strip(),
            "source": "Operator-verified Dell Support portal",
        })
    return normalized


def attach_dell_evidence(recommendations: list[dict], evidence: list[dict], server_model: str) -> list[dict]:
    """Attach exact component evidence; never promote status beyond Manual verification."""
    output = []
    server_model_norm = " ".join(str(server_model or "").lower().split())
    for recommendation in recommendations:
        row = dict(recommendation)
        component = " ".join(str(row.get("Component", "")).lower().split())
        installed = str(row.get("Installed Version", "")).strip()
        row_model = str(row.get("Hardware Model", "")).strip().lower()
        row_part = str(row.get("Hardware Part Number", "")).strip().lower()
        matches = []
        for item in evidence:
            if " ".join(item["component"].lower().split()) != component:
                continue
            if item["installed_version"] != installed:
                continue
            if item["hardware_model"] and item["hardware_model"].lower() != row_model:
                continue
            if item["hardware_part_number"] and item["hardware_part_number"].lower() != row_part:
                continue
            supported = [" ".join(x.lower().split()) for x in item["supported_systems"]]
            if supported and server_model_norm not in supported:
                continue
            matches.append(item)
        if matches:
            item = matches[0]
            row.update({
                "Dell Portal Evidence": item["source"],
                "Dell Portal Package": item["package_name"],
                "Dell Portal Version": item["package_version"],
                "Dell Portal Release Date": item["release_date"],
                "Dell Portal Package ID": item["package_id"],
                "Dell Portal Release ID": item["release_id"],
                "Dell Portal Supported Systems": "; ".join(item["supported_systems"]),
                "Dell Portal Prerequisites": item["prerequisites"],
                "Dell Portal Release Notes": item["release_notes_url"],
                "Dell Portal Download": item["download_url"],
                "Dell Portal SHA256": item["package_sha256"],
                "Dell Portal Verified On": item["verified_on"],
                "Dell Portal Assessment": "Evidence attached - manual verification required",
            })
            if row.get("Status") != "Already Current":
                row["Status"] = "Manual verification"
            row["Reason"] = (str(row.get("Reason", "")).rstrip() +
                             " Operator-supplied Dell Support evidence attached; verify package applicability, prerequisites and release notes before action.").strip()
        output.append(row)
    return output
