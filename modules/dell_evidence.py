"""Import operator-verified Dell Support evidence without approving updates.

Evidence is explicitly user-supplied, provenance-bearing, and advisory. It never
changes a recommendation into an approved or deployable firmware update.
"""
from __future__ import annotations

import json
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
    """Load a small JSON evidence file or mapping/list; validate provenance."""
    if isinstance(source, (str, Path)):
        path = Path(source)
        if path.stat().st_size > MAX_EVIDENCE_BYTES:
            raise ValueError("Dell evidence file exceeds 1 MB limit")
        payload = json.loads(path.read_text(encoding="utf-8"))
    elif isinstance(source, bytes):
        if len(source) > MAX_EVIDENCE_BYTES:
            raise ValueError("Dell evidence file exceeds 1 MB limit")
        payload = json.loads(source.decode("utf-8-sig"))
    elif isinstance(source, str):
        payload = json.loads(source)
    else:
        payload = source

    if isinstance(payload, dict):
        if payload.get("schema_version") != 1:
            raise ValueError("Dell evidence schema_version must be 1")
        records = payload.get("evidence")
    else:
        raise ValueError("Dell evidence must be a JSON object")

    if not isinstance(records, list):
        raise ValueError("Dell evidence must contain an evidence array")

    normalized = []
    for index, item in enumerate(records):
        if not isinstance(item, dict):
            raise ValueError(f"Evidence entry {index + 1} must be an object")
        component = str(item.get("component", "")).strip()
        if not component:
            raise ValueError(f"Evidence entry {index + 1} is missing component")
        normalized.append({
            "component": component,
            "hardware_model": str(item.get("hardware_model", "")).strip(),
            "hardware_part_number": str(item.get("hardware_part_number", "")).strip(),
            "installed_version": str(item.get("installed_version", "")).strip(),
            "package_name": str(item.get("package_name", "")).strip(),
            "package_version": str(item.get("package_version", "")).strip(),
            "release_date": str(item.get("release_date", "")).strip(),
            "package_id": str(item.get("package_id", "")).strip(),
            "release_id": str(item.get("release_id", "")).strip(),
            "supported_systems": [str(x).strip() for x in item.get("supported_systems", []) if str(x).strip()],
            "prerequisites": str(item.get("prerequisites", "")).strip(),
            "release_notes_url": _official_dell_url(item.get("release_notes_url", ""), "release_notes_url"),
            "download_url": _official_dell_url(item.get("download_url", ""), "download_url"),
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
            if item["installed_version"] and item["installed_version"] != installed:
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
                "Dell Portal Verified On": item["verified_on"],
                "Dell Portal Assessment": "Evidence attached - manual verification required",
            })
            if row.get("Status") != "Already Current":
                row["Status"] = "Manual verification"
            row["Reason"] = (str(row.get("Reason", "")).rstrip() +
                             " Operator-supplied Dell Support evidence attached; verify package applicability, prerequisites and release notes before action.").strip()
        output.append(row)
    return output
