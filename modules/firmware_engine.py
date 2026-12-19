from __future__ import annotations
import gzip,json,re,urllib.request,xml.etree.ElementTree as ET
from datetime import datetime,timezone
from pathlib import Path
DEFAULT_CATALOG_URL="https://downloads.dell.com/catalog/Catalog.xml.gz"
DEFAULT_DOWNLOAD_BASE="https://downloads.dell.com/"
MAX_CATALOG_BYTES=600*1024*1024
MAX_CATALOG_UNCOMPRESSED_BYTES=2*1024*1024*1024

class _LimitedReader:
    """Bound bytes consumed from a catalog, including decompressed gzip data."""
    def __init__(self, stream, limit):
        self.stream=stream
        self.limit=limit
        self.total=0
    def read(self, size=-1):
        remaining=self.limit-self.total
        data=self.stream.read(remaining+1 if size<0 else min(size,remaining+1))
        self.total+=len(data)
        if self.total>self.limit:
            raise ValueError(f"Catalog exceeds {self.limit} byte uncompressed-size limit")
        return data
def _local(tag):return tag.rsplit("}",1)[-1].lower()
def _texts(node,names):
    out=[]
    for e in node.iter():
        if _local(e.tag) in names:
            if e.text and e.text.strip():out.append(e.text.strip())
            out.extend(v.strip() for v in e.attrib.values() if v.strip())
    return out
def _display(node,name):
    for e in node.iter():
        if _local(e.tag)==name.lower():
            v=[x.strip() for x in e.itertext() if x and x.strip()]
            if v:return " ".join(dict.fromkeys(v))
    return ""
def download_catalog(url=DEFAULT_CATALOG_URL,cache_dir="catalogs",force=False):
    d=Path(cache_dir);d.mkdir(parents=True,exist_ok=True);target=d/"Dell_Lifecycle_Catalog.xml.gz"
    if target.exists() and target.stat().st_size and not force:return target
    tmp=target.with_suffix(".download");total=0
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"Dell-Firmware-Analyzer/3.0 read-only"})
        with urllib.request.urlopen(req,timeout=90) as r,tmp.open("wb") as f:
            while True:
                b=r.read(1024*1024)
                if not b:break
                total+=len(b)
                if total>MAX_CATALOG_BYTES:raise ValueError("Catalog exceeds 600 MB limit")
                f.write(b)
        with gzip.open(tmp,"rb") as g:g.read(1024)
        tmp.replace(target)
    except Exception:
        tmp.unlink(missing_ok=True);raise
    return target
def parse_catalog(path):
    p=Path(path)
    if p.stat().st_size>MAX_CATALOG_BYTES:
        raise ValueError(f"Catalog exceeds {MAX_CATALOG_BYTES} byte compressed/file-size limit")
    with p.open("rb") as f:magic=f.read(2)
    opener=gzip.open if magic==b"\x1f\x8b" else open
    rows=[];manifest={}
    with opener(p,"rb") as f:
        bounded=_LimitedReader(f,MAX_CATALOG_UNCOMPRESSED_BYTES)
        it=ET.iterparse(bounded,events=("start","end"));_,root=next(it);manifest=dict(root.attrib)
        for event,e in it:
            if event!="end" or _local(e.tag)!="softwarecomponent":continue
            a={k.lower():v for k,v in e.attrib.items()};ss=[]
            for child in e:
                if _local(child.tag)=="supportedsystems":ss+=_texts(child,{"display","name","model"})
            rows.append({"name":_display(e,"Name"),"description":_display(e,"Description"),"component_type":_display(e,"ComponentType"),"category":_display(e,"Category"),"criticality":_display(e,"Criticality"),"vendor_version":a.get("vendorversion",""),"dell_version":a.get("dellversion",""),"release_date":a.get("releasedate",a.get("datetime","")),"package_id":a.get("packageid",""),"release_id":a.get("releaseid",""),"path":a.get("path",""),"reboot_required":a.get("rebootrequired",""),"supported_systems":list(dict.fromkeys(ss))})
            e.clear()
    return manifest,rows
def _model_supported(item,model):
    target=re.sub(r"\s+"," ",model.lower().strip())
    aliases=[target]+re.findall(r"\b(?:r|t|mx|xe)\d{3,4}[a-z0-9-]*\b",target)
    return any(re.search(r"(?<![a-z0-9])"+re.escape(a)+r"(?![a-z0-9])",re.sub(r"\s+"," ",s.lower())) for s in item.get("supported_systems",[]) for a in aliases if a)
FAMILIES={"BIOS":(r"\bbios\b",),"iDRAC":(r"\bidrac\b","remote access controller",r"\bbmc\b","lifecycle controller"),"PERC/RAID":(r"\bperc\b",r"\braid\b","raid controller"),"NIC/Network":(r"\bnic\b","network adapter","ethernet","network controller"),"Backplane":("backplane","expander"),"CPLD/FPGA":(r"\bcpld\b",r"\bfpga\b"),"Drive":(r"\bdrive\b","hard drive","solid state",r"\bssd\b",r"\bhdd\b"),"TPM":(r"\btpm\b",)}
def _family(text):
    for fam,pats in FAMILIES.items():
        if any(re.search(p,text,re.I) for p in pats):return fam
    return None

def _catalog_family(candidate):
    """Classify from primary package metadata, not incidental prerequisite text."""
    name=str(candidate.get("name","")).strip()
    category=str(candidate.get("category","")).strip().lower()
    component_type=str(candidate.get("component_type","")).strip().lower()
    n=name.lower()
    if re.search(r"\b(idrac service module|ism)\b",n): return None
    if "drivers for os deployment" in category or "driver pack" in n: return None
    if "diagnostic" in category or "diagnostic" in n: return None
    if "trusted platform module" in n or re.search(r"\btpm\b",category): return "TPM"
    if category=="bios" or component_type=="bios" or re.match(r"^dell server poweredge bios\b",n): return "BIOS"
    if "idrac with lifecycle controller" in category or re.match(r"^idrac(?:\s|$)",n) or "remote access controller firmware" in n: return "iDRAC"
    if re.search(r"\bperc\b|\braid controller\b",n) or "raid controller" in category: return "PERC/RAID"
    if re.search(r"\b(backplane|expander)\b",n) or "backplane" in category: return "Backplane"
    if re.search(r"\b(cpld|fpga)\b",n): return "CPLD/FPGA"
    if re.search(r"\b(network adapter|ethernet controller|nic firmware)\b",n) or "network" in category: return "NIC/Network"
    if any(x in category for x in ("sas drive","sata drive","hard drive","solid state drive")) or re.search(r"\b(drive|ssd|hdd)\b",n): return "Drive"
    return None

def _is_firmware_package(candidate):
    # Dell labels BIOS DUPs with ComponentType="BIOS" in the catalog even
    # though they are firmware packages. Keep those eligible for matching.
    return str(candidate.get("component_type","")).strip().lower() in ("firmware","bios")
def _candidate_version(candidate):
    """Return Dell's version field, preferring vendor version when present."""
    return str(candidate.get("vendor_version") or candidate.get("dell_version") or "").strip()
def _date(s):
    """Return a UTC-aware timestamp so mixed catalog date formats sort safely."""
    try:
        value=datetime.fromisoformat(str(s or "").strip().replace("Z","+00:00"))
        if value.tzinfo is None:
            value=value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    except (TypeError,ValueError,OverflowError):
        return datetime.min.replace(tzinfo=timezone.utc)
def _ver(s):
    """Parse strictly numeric firmware versions, including Dell numeric hyphen suffixes."""
    value=str(s or "").strip().lstrip("vV")
    if not re.fullmatch(r"\d+(?:\.\d+){1,5}(?:-\d+)?",value):return None
    parts=[int(x) for x in re.split(r"[.-]",value)]
    while len(parts)>1 and parts[-1]==0:parts.pop()
    return tuple(parts)
def _url(base,path):
    if path.startswith(("http://","https://")):return path
    return "https://"+base.strip("/")+"/"+path.lstrip("/") if not base.startswith("http") else base.rstrip("/")+"/"+path.lstrip("/")
def _identity_match(component,model,part,manufacturer,candidate):
    text=" ".join(str(candidate.get(k,"")) for k in ("name","description","component_type","category")).lower()
    model_display=model.strip()
    model=model_display.lower();part=part.strip().lower();manufacturer=manufacturer.strip().lower()
    if part and len(part)>=5 and re.search(r"(?<![a-z0-9])"+re.escape(part)+r"(?![a-z0-9])",text):return "Exact part-number text match: "+part.upper()
    if model and len(model)>=6 and re.search(r"(?<![a-z0-9])"+re.escape(model)+r"(?![a-z0-9])",text):return "Exact hardware-model text match: "+model_display
    # Never infer identity from manufacturer or broad family alone.
    return "Not established"
def compare_firmware(model,firmware_rows,catalog_manifest,catalog_rows):
    """Compare Installed TSR rows with server-applicable catalog packages.

    A package match is a research candidate only. This function never approves or
    deploys firmware; unresolved applicability and prerequisites remain manual.
    """
    base=catalog_manifest.get("baseLocation") or "downloads.dell.com"
    model_rows=[x for x in catalog_rows if _model_supported(x,model)]
    out=[];seen=set()
    for row in firmware_rows:
        if str(row.get("Inventory State","")).lower()!="installed":continue
        key=(row.get("Component"),row.get("Version"),row.get("Software ID"),row.get("Related Hardware"))
        if key in seen:continue
        seen.add(key)
        comp=str(row.get("Component","Unknown"));family=_family(comp)
        if re.search(r"service module installer|driver pack|diagnostics|bootstrap os",comp,re.I):
            family=None
        if not family:
            out.append({"Component":comp,"Installed Version":row.get("Version",""),"Hardware Model":row.get("Hardware Model",""),"Status":"Manual verification","Identity Assessment":"Not established","Version Assessment":"Not assessed","Reason":"Component family could not be classified."})
            continue
        try:identity=json.loads(row.get("Hardware Identity") or "[]")
        except (TypeError,ValueError):identity=[]
        device_models=list(dict.fromkeys(x.get("Model","") for x in identity if x.get("Model")))
        part_numbers=list(dict.fromkeys(x.get("PartNumber","") for x in identity if x.get("PartNumber")))
        manufacturers=list(dict.fromkeys(x.get("Manufacturer","") for x in identity if x.get("Manufacturer")))
        def candidate_family(candidate):
            return _catalog_family(candidate)
        # Keep same-family packages as research candidates. Also allow a package
        # with an exact device model/part match even when Dell's catalog labels
        # its component family opaquely (common with drive firmware packages).
        broad=[x for x in model_rows if x.get("path") and _candidate_version(x) and
               _is_firmware_package(x) and
               (candidate_family(x)==family or (candidate_family(x) is None and family not in ("BIOS","iDRAC","TPM") and any(
                   _identity_match(comp,m,p,man,x).startswith("Exact")
                   for m in device_models for p in (part_numbers or [""])
                   for man in (manufacturers or [""])))) ]
        exact=[]
        for candidate in broad:
            proof=next((_identity_match(comp,m,p,man,candidate) for m in device_models for p in (part_numbers or [""]) for man in (manufacturers or [""]) if _identity_match(comp,m,p,man,candidate).startswith("Exact")),None)
            # BIOS and iDRAC packages are platform firmware: a catalog package
            # explicitly supporting this server model is the relevant identity.
            if proof:exact.append((candidate,proof))
            elif family in ("BIOS","iDRAC") and model and _model_supported(candidate,model):
                exact.append((candidate,"Server model + component-family applicability match"))
        if not exact:
            out.append({"Component":comp,"Installed Version":row.get("Version",""),"Family":family,"Hardware Manufacturer":"; ".join(manufacturers),"Hardware Model":"; ".join(device_models),"Hardware Part Number":"; ".join(part_numbers),"Potential Catalog Candidates":len(broad),"Catalog Version Candidate":"","Identity Assessment":"Not established","Version Assessment":"Not assessed","Status":"Manual verification" if broad else "Not found in catalog","Reason":"No exact hardware identity match was established. BIOS/iDRAC require a catalog package explicitly supporting this server model; broad family matches are withheld.","Download URL":"","Package":""})
            continue
        installed=str(row.get("Version","")).strip()
        # Prefer the highest parseable vendor version, not simply the newest
        # release date. If versions are opaque, retain newest-date ordering.
        def candidate_order(pair):
            version=_ver(_candidate_version(pair[0]))
            return (version is not None,version or (),_date(pair[0].get("release_date","")))
        exact.sort(key=candidate_order,reverse=True)
        best,proof=exact[0]
        candidate_version=_candidate_version(best)
        iv,cv=_ver(installed),_ver(candidate_version)
        if installed and installed.casefold()==candidate_version.casefold():
            va="Installed version exactly matches catalog version text"
            status="Already Current"
            reason="Installed firmware version text exactly matches the exact-identity catalog package. No update link is presented."
            download_url=""
        elif iv is not None and cv is not None and cv==iv:
            va="Installed version matches catalog version"
            status="Already Current"
            reason="Installed firmware version matches the exact-identity catalog package. No update link is presented."
            download_url=""
        elif iv is not None and cv is not None and cv>iv:
            va="Catalog version numerically newer"
            status="Manual verification"
            reason="A newer catalog candidate was found for the matched hardware. Validate supported-system applicability, prerequisites, minimum intermediate versions, release notes and deployment path before any change."
            download_url=_url(base,best.get("path",""))
        elif iv is not None and cv is not None and cv<iv:
            va="Installed version is newer than catalog entry"
            status="Manual verification"
            reason="The matching catalog entry is older than the installed version; no downgrade is recommended. Check for a newer catalog revision."
            download_url=""
        else:
            va="Not safely comparable"
            status="Manual verification"
            reason="Hardware identity matched, but firmware version formats cannot be safely compared. Verify the release notes and installed version manually."
            download_url=_url(base,best.get("path","")) if installed.lower()!=candidate_version.lower() else ""
        out.append({"Component":comp,"Installed Version":installed,"Family":family,"Hardware Manufacturer":"; ".join(manufacturers),"Hardware Model":"; ".join(device_models),"Hardware Part Number":"; ".join(part_numbers),"Potential Catalog Candidates":len(broad),"Catalog Version Candidate":candidate_version,"Identity Assessment":proof,"Version Assessment":va,"Status":status,"Reason":reason,"Release Date":best.get("release_date",""),"Download URL":download_url,"Package":best.get("name") or best.get("path"),"Criticality":best.get("criticality",""),"Reboot Required":best.get("reboot_required",""),"Package ID":best.get("package_id",""),"Release ID":best.get("release_id","")})
    return out
def save_catalog_metadata(path,manifest,count):
    p=Path(path);p.with_suffix(p.suffix+".json").write_text(json.dumps({"catalog_file":p.name,"downloaded_utc":datetime.now(timezone.utc).isoformat(),"catalog_version":manifest.get("version",""),"base_location":manifest.get("baseLocation",""),"software_components":count},indent=2),encoding="utf-8")
