from __future__ import annotations
import io,json,re,tarfile,zipfile,xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
MAX_MEMBER_SIZE=512*1024*1024
MAX_ZIP_ENTRIES=100_000
MAX_REDFISH_ARCHIVE_SIZE=512*1024*1024
MAX_JSON_SIZE=3_000_000
MAX_TAR_MEMBERS=100_000
MAX_TAR_TOTAL_SIZE=1024*1024*1024
MAX_CIM_XML_SIZE=50*1024*1024
def _json(data):
    try:
        v=json.loads(data.decode("utf-8-sig",errors="replace"));return v if isinstance(v,dict) else None
    except (ValueError,UnicodeError):return None
def _identity(uri,obj,kind="RelatedItem"):
    keys=("Manufacturer","Model","Name","PartNumber","SerialNumber","Revision","FirmwareVersion","MediaType","Protocol","ProductName","VendorName","FQDD","FamilyVersion","DeviceID","VendorID","SubVendorID","SubDeviceID","RevisionID","Description")
    d={k:str(obj.get(k) or "") for k in keys};d["Resource URI"]=uri;d["Identity Type"]=kind
    if d.get("ProductName") and not d.get("Model"):d["Model"]=d["ProductName"]
    if d.get("VendorName") and not d.get("Manufacturer"):d["Manufacturer"]=d["VendorName"]
    return [d] if any(d[k] for k in keys) else []
def _cim_hardware_identity_by_fqdd(archive):
    hardware_by_fqdd={}
    # DCIM_View provides the physical model/part identity that SoftwareIdentity
    # often omits. Join on Dell's stable FQDD so this works across component
    # types and server generations without model-specific lookup tables.
    for view_info in archive.infolist():
        if not view_info.filename.lower().endswith("sysinfo_dcim_view.xml"):continue
        if view_info.file_size>MAX_CIM_XML_SIZE:
            raise ValueError(f"CIM DCIM_View XML exceeds the {MAX_CIM_XML_SIZE // (1024*1024)} MB size limit.")
        view_root=ET.fromstring(archive.read(view_info))
        for instance in view_root.iter():
            if instance.tag.rsplit("}",1)[-1].upper()!="INSTANCE":continue
            values={}
            for prop in instance:
                name=prop.attrib.get("NAME","").strip().upper()
                if not name:continue
                value=next((child.text.strip() for child in prop.iter() if child is not prop and child.tag.rsplit("}",1)[-1].upper()=="VALUE" and child.text and child.text.strip()),"")
                if value:values[name]=value
            fqdd=(values.get("FQDD") or values.get("INSTANCEID") or "").strip()
            if not fqdd:continue
            evidence={"Identity Type":"CIM DCIM_View","FQDD":fqdd}
            for source,target in (("MANUFACTURER","Manufacturer"),("MODEL","Model"),
                                  ("PRODUCTNAME","ProductName"),("PARTNUMBER","PartNumber"),
                                  ("REVISION","Revision")):
                value=values.get(source," ").strip()
                if value:
                    if target=="ProductName":value=re.sub(r"\s+-\s+(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\s*$","",value,flags=re.I).strip()
                    evidence[target]=value
            description=values.get("DESCRIPTION","").strip()
            if description:
                description=re.sub(r"\s+-\s+(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\s*$","",description,flags=re.I).strip()
                evidence["Description"]=description
            hardware_by_fqdd.setdefault(fqdd,{}).update(evidence)
    return hardware_by_fqdd

def _cim_software_identity_rows(archive):
    rows=[]
    hardware_by_fqdd=_cim_hardware_identity_by_fqdd(archive)
    for info in archive.infolist():
        if not info.filename.lower().endswith("sysinfo_dcim_softwareidentity.xml"):continue
        if info.file_size>MAX_CIM_XML_SIZE:
            raise ValueError(f"CIM SoftwareIdentity XML exceeds the {MAX_CIM_XML_SIZE // (1024*1024)} MB size limit.")
        root=ET.fromstring(archive.read(info))
        for instance in root.iter():
            if instance.tag.rsplit("}",1)[-1].upper()!="INSTANCE":continue
            values={}
            for prop in instance:
                name=prop.attrib.get("NAME","").strip()
                if not name:continue
                value=next((child.text.strip() for child in prop.iter() if child is not prop and child.tag.rsplit("}",1)[-1].upper()=="VALUE" and child.text and child.text.strip()),"")
                if value:values[name.upper()]=value
            state=values.get("STATUS","").strip()
            version=values.get("VERSIONSTRING","").strip()
            if state.lower() not in ("installed","available") or not version:continue
            element=values.get("ELEMENTNAME") or values.get("INSTANCEID") or "Unknown firmware component"
            # Dell appends each NIC's MAC address to ElementName. It is not part
            # of the model and should not flow into exported recommendation data.
            component=re.sub(r"\s+-\s+(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\s*$","",element,flags=re.I).strip()
            model_match=re.search(r"\((BCM\d{4,5})\)",component,re.I)
            model=model_match.group(1).upper() if model_match else component
            vendor=values.get("VENDORID","").strip().lower()
            manufacturer={"14e4":"Broadcom","1028":"Dell"}.get(vendor,"")
            fqdd=values.get("FQDD","").strip()
            identity={"Model":model,"ProductName":component,"Identity Type":"CIM SoftwareIdentity"}
            if manufacturer:identity["Manufacturer"]=manufacturer
            if fqdd:identity["FQDD"]=fqdd
            hardware=hardware_by_fqdd.get(fqdd,{})
            # Keep the firmware inventory name when no physical model was
            # reported, but let explicit CIM hardware fields refine it.
            for key in ("Manufacturer","Model","ProductName","PartNumber","Revision"):
                if hardware.get(key):identity[key]=hardware[key]
            # PCI inventory often provides the chipset/product family where
            # SoftwareIdentity exposes only a short marketing name.
            if hardware.get("Description"):identity["Model"]=hardware["Description"]
            if hardware.get("Description"):identity["Description"]=hardware["Description"]
            # Keep stable hardware identifiers from CIM. They are useful for
            # distinguishing adapter/controller variants across PowerEdge
            # generations; omit serials, MAC addresses, and other secrets.
            for source,target in (("COMPONENTID","ComponentID"),("VENDORID","VendorID"),
                                  ("DEVICEID","DeviceID"),("SUBVENDORID","SubVendorID"),
                                  ("SUBDEVICEID","SubDeviceID"),("REVISIONID","RevisionID")):
                if values.get(source):identity[target]=values[source]
            rows.append({"Inventory State":state.title(),"Component":component,"Version":version,"Software ID":values.get("COMPONENTID", ""),"Release Date":"","Release Type":"","Updateable":values.get("UPDATEABLE", ""),"Health":"","Related Hardware":fqdd,"Hardware Manufacturer":manufacturer,"Hardware Model":model,"Hardware Part Number":"","Hardware Identity":json.dumps([identity],ensure_ascii=False),"Source":info.filename})
    return rows

def _enrich_with_cim_hardware(rows,archive):
    hardware_by_fqdd=_cim_hardware_identity_by_fqdd(archive)
    if not hardware_by_fqdd:return
    for row in rows:
        try:identities=json.loads(row.get("Hardware Identity") or "[]")
        except (TypeError,ValueError):identities=[]
        if not isinstance(identities,list):identities=[]
        related=str(row.get("Related Hardware") or "")
        related_fqdds={related} if related in hardware_by_fqdd else set()
        for identity in identities:
            if isinstance(identity,dict) and identity.get("FQDD") in hardware_by_fqdd:
                related_fqdds.add(identity["FQDD"])
        for fqdd in related_fqdds:
            hardware=hardware_by_fqdd[fqdd]
            match=next((item for item in identities if isinstance(item,dict) and item.get("FQDD")==fqdd),None)
            if match is None:
                match={"Identity Type":"CIM DCIM_View","FQDD":fqdd};identities.append(match)
            for key in ("Manufacturer","Model","ProductName","PartNumber","Revision","Description"):
                if hardware.get(key) and not match.get(key):match[key]=hardware[key]
            match.update({k:v for k,v in hardware.items() if k in ("ComponentID","VendorID","DeviceID","SubVendorID","SubDeviceID","RevisionID") and v})
        row["Hardware Manufacturer"]="; ".join(dict.fromkeys(x.get("Manufacturer","") for x in identities if isinstance(x,dict) and x.get("Manufacturer")))
        row["Hardware Model"]="; ".join(dict.fromkeys(x.get("Model","") for x in identities if isinstance(x,dict) and x.get("Model")))
        row["Hardware Part Number"]="; ".join(dict.fromkeys(x.get("PartNumber","") for x in identities if isinstance(x,dict) and x.get("PartNumber")))
        row["Hardware Identity"]=json.dumps(identities,ensure_ascii=False)
def parse_tsr(path: str|Path)->tuple[dict[str,Any],list[dict[str,Any]],list[str]]:
    warnings=[];metadata={};firmware=[]
    try:
        with zipfile.ZipFile(path) as outer:
            outer_entries=outer.infolist()
            if len(outer_entries)>MAX_ZIP_ENTRIES:
                raise ValueError(f"Outer TSR ZIP contains too many entries (limit {MAX_ZIP_ENTRIES}).")
            candidates=[x for x in outer_entries if x.filename.lower().endswith(".zip")]
            if not candidates:raise ValueError("No nested TSR ZIP archive found.")
            inner_bytes=None
            for candidate in candidates:
                if candidate.file_size>MAX_MEMBER_SIZE:
                    warnings.append(f"Skipped nested archive {Path(candidate.filename).name}: exceeds size limit.")
                    continue
                try:
                    payload=outer.read(candidate)
                    with zipfile.ZipFile(io.BytesIO(payload)) as probe:
                        probe_entries=probe.infolist()
                        probe_names=[x.filename.lower() for x in probe_entries]
                        contains_tsr=any(n.endswith("tsr/metadata.json") for n in probe_names) or any(n.endswith("redfishidracwalk.tar.gz") for n in probe_names)
                        if len(probe_entries)>MAX_ZIP_ENTRIES:
                            if contains_tsr:
                                raise ValueError(f"Nested TSR ZIP contains too many entries (limit {MAX_ZIP_ENTRIES}).")
                            warnings.append(f"Skipped nested archive {Path(candidate.filename).name}: contains too many entries (limit {MAX_ZIP_ENTRIES}).")
                            continue
                        if contains_tsr:
                            inner_bytes=payload
                            break
                except (zipfile.BadZipFile, OSError):
                    continue
            if inner_bytes is None:
                raise ValueError("No valid nested TSR archive containing metadata.json or Redfish inventory was found.")
        with zipfile.ZipFile(io.BytesIO(inner_bytes)) as inner:
            inner_entries=inner.infolist()
            if len(inner_entries)>MAX_ZIP_ENTRIES:
                raise ValueError(f"Nested TSR ZIP contains too many entries (limit {MAX_ZIP_ENTRIES}).")
            names=[x.filename for x in inner_entries if x.filename.lower().endswith("tsr/metadata.json")]
            if names:
                if inner.getinfo(names[0]).file_size>MAX_JSON_SIZE:
                    raise ValueError("TSR metadata JSON exceeds the 3 MB size limit.")
                metadata=_json(inner.read(names[0])) or {}
            else:warnings.append("metadata.json was not found.")
            names=[x.filename for x in inner_entries if x.filename.lower().endswith("redfishidracwalk.tar.gz")]
            redfish_missing=not names
            if names:
                archive_info=inner.getinfo(names[0])
                if archive_info.file_size>MAX_REDFISH_ARCHIVE_SIZE:
                    raise ValueError("Redfish inventory archive exceeds the 512 MB compressed-size limit.")
                with tarfile.open(fileobj=io.BytesIO(inner.read(names[0])),mode="r|gz") as tf:
                    parsed={}
                    member_count=0
                    declared_total=0
                    for m in tf:
                        member_count+=1
                        if member_count>MAX_TAR_MEMBERS:
                            raise ValueError(f"Redfish archive contains too many members (limit {MAX_TAR_MEMBERS}).")
                        if m.isfile():
                            declared_total+=m.size
                            if declared_total>MAX_TAR_TOTAL_SIZE:
                                raise ValueError("Redfish archive exceeds the 1 GB declared uncompressed-size limit.")
                        if not m.isfile() or not m.name.lower().endswith("/index.json") or m.size>MAX_JSON_SIZE:continue
                        f=tf.extractfile(m)
                        if f is None:continue
                        obj=_json(f.read(MAX_JSON_SIZE+1))
                        if obj:parsed[m.name]=obj
                    resources={o.get("@odata.id"):o for o in parsed.values() if isinstance(o.get("@odata.id"),str)}
                    # Dell OEM NIC inventory is keyed by FQDD rather than the standard Redfish RelatedItem URI.
                    dell_nics=[o for o in parsed.values() if str(o.get("FQDD","")).startswith("NIC.")]
                    for name,obj in parsed.items():
                        if "/updateservice/firmwareinventory/" not in name.lower() or not obj.get("Version"):continue
                        rid=str(obj.get("Id",""));state=rid.split("-",1)[0] if "-" in rid else "Unknown"
                        related=obj.get("RelatedItem") if isinstance(obj.get("RelatedItem"),list) else []
                        identities=[]
                        for ref in related:
                            if not isinstance(ref,dict):continue
                            uri=str(ref.get("@odata.id",""));target=resources.get(uri)
                            if target:
                                identities+=_identity(uri,target)
                                slot=str(target.get("Id",""))
                                if slot.startswith("NIC."):
                                    for nic in dell_nics:
                                        if str(nic.get("FQDD","")).startswith(slot+"-"):
                                            identities+=_identity(str(nic.get("@odata.id","")),nic,"Dell OEM NIC")
                                for key in ("StorageControllers","Controllers"):
                                    for child in target.get(key,[]) if isinstance(target.get(key),list) else []:
                                        if isinstance(child,dict):identities+=_identity(uri,child,key)
                        manufacturers=list(dict.fromkeys(x["Manufacturer"] for x in identities if x.get("Manufacturer")))
                        models=list(dict.fromkeys(x["Model"] for x in identities if x.get("Model")))
                        parts=list(dict.fromkeys(x["PartNumber"] for x in identities if x.get("PartNumber")))
                        status=obj.get("Status") if isinstance(obj.get("Status"),dict) else {}
                        firmware.append({"Inventory State":state,"Component":str(obj.get("Name") or rid),"Version":str(obj.get("Version","")),"Software ID":str(obj.get("SoftwareId","")),"Release Date":str(obj.get("ReleaseDate") or ""),"Release Type":str(obj.get("ReleaseType") or ""),"Updateable":obj.get("Updateable",""),"Health":str(status.get("Health","")),"Related Hardware":"; ".join(str(x.get("@odata.id","")) for x in related if isinstance(x,dict)),"Hardware Manufacturer":"; ".join(manufacturers),"Hardware Model":"; ".join(models),"Hardware Part Number":"; ".join(parts),"Hardware Identity":json.dumps(identities,ensure_ascii=False),"Source":name})
            if not firmware:
                firmware.extend(_cim_software_identity_rows(inner))
            else:
                _enrich_with_cim_hardware(firmware,inner)
            if redfish_missing:
                warnings.append("Redfish inventory archive was not found; CIM SoftwareIdentity fallback was used." if firmware else "Redfish inventory archive was not found.")
    except zipfile.BadZipFile as e:raise ValueError("The uploaded file is not a valid TSR ZIP archive.") from e
    except (OSError,tarfile.TarError) as e:raise ValueError(f"Unable to read TSR archive: {e}") from e
    if not firmware:warnings.append("No Redfish FirmwareInventory records were parsed; TSR layout may differ.")
    firmware.sort(key=lambda x:(x["Component"].lower(),x["Inventory State"],x["Version"]))
    return metadata,firmware,warnings
