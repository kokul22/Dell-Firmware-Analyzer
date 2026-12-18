from __future__ import annotations
import io, json, tarfile, zipfile
from pathlib import Path
from typing import Any

MAX_MEMBER_SIZE = 512 * 1024 * 1024

def _json(data: bytes) -> dict[str, Any] | None:
    try:
        value = json.loads(data.decode("utf-8-sig", errors="replace"))
        return value if isinstance(value, dict) else None
    except (ValueError, UnicodeError):
        return None

def parse_tsr(path: str | Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    """Read nested Dell TSR ZIPs without extracting archive paths to disk."""
    warnings: list[str] = []
    metadata: dict[str, Any] = {}
    firmware: list[dict[str, Any]] = []
    try:
        with zipfile.ZipFile(path) as outer:
            nested = next((n for n in outer.namelist() if n.lower().endswith(".zip")), None)
            if not nested:
                raise ValueError("No nested TSR ZIP archive found.")
            info = outer.getinfo(nested)
            if info.file_size > MAX_MEMBER_SIZE:
                raise ValueError("Nested TSR archive exceeds the configured size limit.")
            inner_bytes = outer.read(nested)
        with zipfile.ZipFile(io.BytesIO(inner_bytes)) as inner:
            meta_name = next((n for n in inner.namelist() if n.lower().endswith("tsr/metadata.json")), None)
            if meta_name:
                metadata = _json(inner.read(meta_name)) or {}
            else:
                warnings.append("metadata.json was not found.")
            tar_name = next((n for n in inner.namelist() if n.lower().endswith("redfishidracwalk.tar.gz")), None)
            if not tar_name:
                warnings.append("Redfish inventory archive was not found.")
            else:
                raw = inner.read(tar_name)
                with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
                    for member in archive:
                        if not member.isfile() or not member.name.lower().endswith("/index.json"):
                            continue
                        if "/updateservice/firmwareinventory/" not in member.name.lower() or member.size > 2_000_000:
                            continue
                        stream = archive.extractfile(member)
                        if stream is None:
                            continue
                        obj = _json(stream.read())
                        if not obj or not obj.get("Version"):
                            continue
                        rid = str(obj.get("Id", ""))
                        state = rid.split("-", 1)[0] if "-" in rid else "Unknown"
                        status = obj.get("Status") if isinstance(obj.get("Status"), dict) else {}
                        related = obj.get("RelatedItem") if isinstance(obj.get("RelatedItem"), list) else []
                        firmware.append({
                            "Inventory State": state,
                            "Component": str(obj.get("Name") or rid or "Unknown"),
                            "Version": str(obj.get("Version", "")),
                            "Software ID": str(obj.get("SoftwareId", "")),
                            "Release Date": str(obj.get("ReleaseDate") or ""),
                            "Release Type": str(obj.get("ReleaseType") or ""),
                            "Updateable": obj.get("Updateable", ""),
                            "Health": str(status.get("Health", "")),
                            "Related Hardware": "; ".join(str(x.get("@odata.id", "")) for x in related if isinstance(x, dict)),
                            "Source": member.name,
                        })
    except zipfile.BadZipFile as exc:
        raise ValueError("The uploaded file is not a valid TSR ZIP archive.") from exc
    except (OSError, tarfile.TarError) as exc:
        raise ValueError(f"Unable to read TSR archive: {exc}") from exc
    if not firmware:
        warnings.append("No Redfish FirmwareInventory records were parsed; this TSR may use another layout.")
    firmware.sort(key=lambda x: (x["Component"].casefold(), x["Inventory State"], x["Version"]))
    return metadata, firmware, warnings
