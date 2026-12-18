from __future__ import annotations
import io,json,tarfile,zipfile
from pathlib import Path
from typing import Any
MAX_MEMBER_SIZE=512*1024*1024
MAX_JSON_SIZE=3_000_000
def _json(data):
    try:
        v=json.loads(data.decode("utf-8-sig",errors="replace"));return v if isinstance(v,dict) else None
    except (ValueError,UnicodeError):return None
def _identity(uri,obj):
    keys=("Manufacturer","Model","Name","PartNumber","SerialNumber","Revision","FirmwareVersion","MediaType","Protocol")
    rows=[]
    def add(v,kind=""):
        d={k:str(v.get(k) or "") for k in keys};d["Resource URI"]=uri;d["Identity Type"]=kind
        if any(d[k] for k in keys):rows.append(d)
    add(obj)
    for k in ("StorageControllers","Controllers"):
        if isinstance(obj.get(k),list):
            for child in obj[k]:
                if isinstance(child,dict):add(child,k)
    return rows
def parse_tsr(path: str|Path)->tuple[dict[str,Any],list[dict[str,Any]],list[str]]:
    warnings=[];metadata={};firmware=[]
    try:
        with zipfile.ZipFile(path) as outer:
            names=[n for n in outer.namelist() if n.lower().endswith(".zip")]
            if not names:raise ValueError("No nested TSR ZIP archive found.")
            info=outer.getinfo(names[0])
            if info.file_size>MAX_MEMBER_SIZE:raise ValueError("Nested TSR ZIP exceeds size limit.")
            inner_bytes=outer.read(names[0])
        with zipfile.ZipFile(io.BytesIO(inner_bytes)) as inner:
            names=[n for n in inner.namelist() if n.lower().endswith("tsr/metadata.json")]
            if names:metadata=_json(inner.read(names[0])) or {}
            else:warnings.append("metadata.json was not found.")
            names=[n for n in inner.namelist() if n.lower().endswith("redfishidracwalk.tar.gz")]
            if not names:warnings.append("Redfish inventory archive was not found.")
            else:
                with tarfile.open(fileobj=io.BytesIO(inner.read(names[0])),mode="r:gz") as tf:
                    parsed={};resources={}
                    for m in tf.getmembers():
                        if not m.isfile() or not m.name.lower().endswith("/index.json") or m.size>MAX_JSON_SIZE:continue
                        f=tf.extractfile(m)
                        if f is None:continue
                        obj=_json(f.read())
                        if not obj:continue
                        parsed[m.name]=obj
                        uri=obj.get("@odata.id")
                        if isinstance(uri,str):resources[uri]=obj
                    for name,obj in parsed.items():
                        if "/updateservice/firmwareinventory/" not in name.lower() or not obj.get("Version"):continue
                        rid=str(obj.get("Id",""));state=rid.split("-",1)[0] if "-" in rid else "Unknown"
                        related=obj.get("RelatedItem") if isinstance(obj.get("RelatedItem"),list) else []
                        identities=[]
                        for ref in related:
                            if isinstance(ref,dict):
                                uri=str(ref.get("@odata.id",""))
                                if uri in resources:identities.extend(_identity(uri,resources[uri]))
                        manufacturers=list(dict.fromkeys(x["Manufacturer"] for x in identities if x["Manufacturer"]))
                        models=list(dict.fromkeys(x["Model"] for x in identities if x["Model"]))
                        parts=list(dict.fromkeys(x["PartNumber"] for x in identities if x["PartNumber"]))
                        status=obj.get("Status") if isinstance(obj.get("Status"),dict) else {}
                        firmware.append({"Inventory State":state,"Component":str(obj.get("Name") or rid),"Version":str(obj.get("Version","")),"Software ID":str(obj.get("SoftwareId","")),"Release Date":str(obj.get("ReleaseDate") or ""),"Release Type":str(obj.get("ReleaseType") or ""),"Updateable":obj.get("Updateable",""),"Health":str(status.get("Health","")),"Related Hardware":"; ".join(str(x.get("@odata.id","")) for x in related if isinstance(x,dict)),"Hardware Manufacturer":"; ".join(manufacturers),"Hardware Model":"; ".join(models),"Hardware Part Number":"; ".join(parts),"Hardware Identity":json.dumps(identities,ensure_ascii=False),"Source":name})
    except zipfile.BadZipFile as e:raise ValueError("The uploaded file is not a valid TSR ZIP archive.") from e
    except (OSError,tarfile.TarError) as e:raise ValueError(f"Unable to read TSR archive: {e}") from e
    if not firmware:warnings.append("No Redfish FirmwareInventory records were parsed; TSR layout may differ.")
    firmware.sort(key=lambda x:(x["Component"].lower(),x["Inventory State"],x["Version"]))
    return metadata,firmware,warnings
