from __future__ import annotations
import gzip,hashlib,html,json,re,urllib.request,xml.etree.ElementTree as ET
from datetime import datetime,timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote,urlencode,urlsplit
DEFAULT_CATALOG_URL="https://downloads.dell.com/catalog/Catalog.xml.gz"
DEFAULT_DOWNLOAD_BASE="https://downloads.dell.com/"
BROADCOM_17G_GUIDANCE_URL="https://www.dell.com/support/kbdoc/en-us/000365648/poweredge-choosing-the-right-broadcom-firmware-update-for-17g-servers"
MAX_CATALOG_BYTES=600*1024*1024
MAX_CATALOG_UNCOMPRESSED_BYTES=2*1024*1024*1024
MAX_PACKAGE_BYTES=4*1024*1024*1024
CATALOG_MAX_AGE_SECONDS=7*24*60*60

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
    metadata_path=target.with_suffix(target.suffix+".json")
    if target.exists() and target.stat().st_size and not force:
        try:
            metadata=json.loads(metadata_path.read_text(encoding="utf-8"))
            downloaded=datetime.fromisoformat(metadata.get("downloaded_utc","").replace("Z","+00:00"))
            if downloaded.tzinfo is None:downloaded=downloaded.replace(tzinfo=timezone.utc)
            age=(datetime.now(timezone.utc)-downloaded.astimezone(timezone.utc)).total_seconds()
            if 0<=age<CATALOG_MAX_AGE_SECONDS:return target
        except (OSError,ValueError,TypeError):
            pass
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
        # Parse the complete temporary catalog before replacing a previously
        # usable cache. This validates gzip CRC and XML structure up front.
        parse_catalog(tmp)
        tmp.replace(target)
        metadata_path.write_text(json.dumps({"catalog_file":target.name,"downloaded_utc":datetime.now(timezone.utc).isoformat()},indent=2),encoding="utf-8")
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
            sha256=""
            for crypto in e.iter():
                if _local(crypto.tag)=="hash" and str(crypto.attrib.get("algorithm","" )).replace("-","").lower()=="sha256":
                    sha256=(crypto.text or "").strip().lower()
                    break
            rows.append({"name":_display(e,"Name"),"description":_display(e,"Description"),"supported_devices":_display(e,"SupportedDevices"),"component_type":_display(e,"ComponentType"),"category":_display(e,"Category"),"criticality":_display(e,"Criticality"),"vendor_version":a.get("vendorversion",""),"dell_version":a.get("dellversion",""),"release_date":a.get("releasedate",a.get("datetime","")),"package_id":a.get("packageid",""),"release_id":a.get("releaseid",""),"path":a.get("path",""),"reboot_required":a.get("rebootrequired",""),"sha256":sha256,"supported_systems":list(dict.fromkeys(ss))})
            e.clear()
    return manifest,rows
def _model_supported(item,model):
    target=re.sub(r"\s+"," ",model.lower().strip())
    aliases=[target]+re.findall(r"\b(?:r|t|mx|xe)\d{3,4}[a-z0-9-]*\b",target)
    return any(re.search(r"(?<![a-z0-9])"+re.escape(a)+r"(?![a-z0-9])",re.sub(r"\s+"," ",s.lower())) for s in item.get("supported_systems",[]) for a in aliases if a)
FAMILIES={"BIOS":(r"\bbios\b",),"iDRAC":(r"\bidrac\b","remote access controller",r"\bbmc\b","lifecycle controller"),"PERC/RAID":(r"\bperc\b",r"\braid\b","raid controller"),"SAS HBA":(r"\bhba\b","sas non-raid"),"Fibre Channel":("fibre channel",r"\bfibre\b"),"NIC/Network":(r"\bnic\b","network adapter","ethernet","network controller"),"Backplane":("backplane","expander"),"CPLD/FPGA":(r"\bcpld\b",r"\bfpga\b"),"Drive":(r"\bdrive\b","hard drive","solid state",r"\bssd\b",r"\bhdd\b",r"\bnvme\b"),"BOSS":(r"\bboss\b",),"Accelerator":(r"\baccelerator\b",r"\bgpu\b"),"Power Supply":(r"\bpower supply\b",r"\bpsu\b"),"TPM":(r"\btpm\b",)}
def _family(text):
    if re.search(r"\b(?:disk|drive)[. ]+(?:bay[. ]*)?\d+\b",text,re.I):return "Drive"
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
    # Dell's Lifecycle Catalog uses interface/component categories for many
    # storage and adapter DUPs instead of putting the component family in the
    # package title. Interpret those category labels before the looser title
    # heuristics so supported packages are discoverable across server models.
    if category in ("sas drive","serial ata","express flash pcie ssd"): return "Drive"
    if category=="sas raid": return "PERC/RAID"
    if category=="sas non-raid": return "SAS HBA"
    if category=="fibre channel": return "Fibre Channel"
    if category=="boss": return "BOSS"
    if category in ("accelerators","accelerator"): return "Accelerator"
    if "trusted platform module" in n or re.search(r"\btpm\b",category): return "TPM"
    if category=="bios" or component_type=="bios" or re.match(r"^dell server poweredge bios\b",n): return "BIOS"
    if "idrac with lifecycle controller" in category or re.match(r"^idrac(?:\s|$)",n) or "remote access controller firmware" in n: return "iDRAC"
    if re.search(r"\bperc\b|\braid controller\b",n) or "raid controller" in category: return "PERC/RAID"
    if re.search(r"\b(backplane|expander)\b",n) or "backplane" in category: return "Backplane"
    if re.search(r"\b(power supply|psu)\b",n) or "power supply" in category: return "Power Supply"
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
def _candidate_version_field(candidate):
    return "VendorVersion" if candidate.get("vendor_version") else "DellVersion"
def _broadcom_industry_identity(model,manufacturer,candidate,installed_version,server_model=""):
    """Match a BCM57xx adapter to an Industry DUP when chipset evidence agrees.

    Dell's 17G guidance distinguishes Industry from Dell-customized Broadcom
    firmware by package title and version shape. Do not use this chipset-family
    match unless both identify the Industry firmware family.
    """
    if "broadcom" not in str(manufacturer).lower():return None
    text=" ".join(str(candidate.get(k,"")) for k in ("name","description","component_type","category"))
    if not re.search(r"\(\s*industry\s*\)",text,re.I):return None
    if not re.fullmatch(r"\d{3}\.\d\.\d{3}\.\d+",str(installed_version).strip()):return None
    chipsets=re.findall(r"\b(?:BCM)?(57\d{3,4})\b",str(model),re.I)
    package_families=re.findall(r"\b(57\d{2})X\b",text,re.I)
    for chip in chipsets:
        for family in package_families:
            if len(chip)==len(family)+1 and chip.startswith(family):
                return f"Broadcom BCM{chip} to Industry package family {family}X; supported-system catalog entry"
    return None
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

def _sha256_for_filename(page_text,filename):
    """Find a Dell-published SHA-256 in the download block for one exact file."""
    text=re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1\s*>"," ",str(page_text or ""))
    text=html.unescape(re.sub(r"(?s)<[^>]+>"," ",text))
    text=re.sub(r"\s+"," ",text).strip()
    target=re.escape(filename)
    name_pattern=re.compile(r"File\s*Name\s*:\s*"+target+r"(?=\s|$)",re.I)
    for match in name_pattern.finditer(text):
        next_file=re.search(r"File\s*Name\s*:",text[match.end():],re.I)
        section=text[match.start():match.end()+next_file.start() if next_file else len(text)]
        digest=re.search(r"SHA\s*[- ]?\s*256\s*:\s*([a-f0-9]{64})\b",section,re.I)
        if digest:return digest.group(1).lower()
    return ""

@lru_cache(maxsize=512)
def _dell_support_package_sha256(package_id,filename):
    """Read a checksum from Dell's public driver-details page, when available."""
    package_id=str(package_id or "").strip()
    filename=str(filename or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9]{4,12}",package_id) or not filename:
        return ""
    url="https://www.dell.com/support/home/en-us/drivers/driversdetails?"+urlencode({"driverid":package_id})
    try:
        request=urllib.request.Request(url,headers={"User-Agent":"Dell-Firmware-Analyzer/3.0 read-only"})
        with urllib.request.urlopen(request,timeout=20) as response:
            final=urlsplit(response.geturl())
            if final.scheme!="https" or final.hostname not in ("dell.com","www.dell.com"):
                return ""
            page=response.read(10*1024*1024+1)
        if len(page)>10*1024*1024:return ""
        return _sha256_for_filename(page.decode("utf-8","replace"),filename)
    except Exception:
        return ""

def enrich_missing_package_hashes(recommendations):
    """Fill missing catalog hashes from matching files on public Dell detail pages."""
    enriched=[]
    for recommendation in recommendations:
        row=dict(recommendation)
        if not str(row.get("Package SHA256") or "").strip():
            url=urlsplit(str(row.get("Download URL") or ""))
            filename=Path(unquote(url.path)).name
            package_id=row.get("Package ID") or row.get("Release ID") or ""
            digest=_dell_support_package_sha256(str(package_id),filename)
            if digest:
                row["Package SHA256"]=digest
                row["Package SHA256 Source"]="Dell Support public driver details"
        enriched.append(row)
    return enriched

def download_matched_packages(recommendations,destination="downloads",max_bytes=MAX_PACKAGE_BYTES):
    """Download exact Dell candidates, verifying SHA-256 when supplied.

    No package is executed. Downloads must use Dell's HTTPS download host. If
    Dell supplies no digest, the file is downloaded but labeled unverified.
    """
    folder=Path(destination);folder.mkdir(parents=True,exist_ok=True)
    results=[];unique={}
    # Prefer a digest-bearing source if the same package URL appears in both
    # the catalog and imported portal evidence, while preserving URL order.
    for row in recommendations:
        url=str(row.get("Download URL") or "").strip()
        if not url:continue
        current=unique.get(url)
        if current is None or (not current.get("Package SHA256") and row.get("Package SHA256")):
            unique[url]=row
    for url,row in unique.items():
        source=str(row.get("Download Source") or "Dell Lifecycle Controller Catalog")
        expected=str(row.get("Package SHA256") or "").strip().lower()
        parsed=urlsplit(url)
        if parsed.scheme!="https" or parsed.hostname!="downloads.dell.com" or parsed.username or parsed.password:
            results.append({"url":url,"source":source,"status":"Rejected","detail":"Package URL is not on Dell's HTTPS download host."});continue
        if expected and not re.fullmatch(r"[a-f0-9]{64}",expected):
            results.append({"url":url,"source":source,"status":"Rejected","detail":"The supplied SHA-256 digest is not valid hexadecimal."});continue
        basename=Path(unquote(parsed.path)).name
        if not basename or basename in (".",".."):
            results.append({"url":url,"source":source,"status":"Rejected","detail":"Package URL does not contain a safe filename."});continue
        file_key=expected or hashlib.sha256(url.encode("utf-8")).hexdigest()
        target=folder/f"{file_key[:12]}_{basename}"
        if target.is_file():
            existing_hash=hashlib.sha256()
            with target.open("rb") as existing:
                for block in iter(lambda:existing.read(1024*1024),b""):
                    existing_hash.update(block)
            digest=existing_hash.hexdigest()
            if digest==expected:
                results.append({"url":url,"source":source,"status":"Already verified","path":str(target),"sha256":digest});continue
            if not expected:
                results.append({"url":url,"source":source,"status":"Already present; SHA-256 unavailable","path":str(target),"sha256":digest});continue
            target.unlink(missing_ok=True)
        temporary=target.with_suffix(target.suffix+".part")
        digest=hashlib.sha256();total=0
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"Dell-Firmware-Analyzer/3.0 read-only"})
            with urllib.request.urlopen(req,timeout=120) as response:
                final=urlsplit(response.geturl())
                if final.scheme!="https" or final.hostname!="downloads.dell.com":
                    raise ValueError("Dell download redirected outside downloads.dell.com")
                with temporary.open("wb") as stream:
                    while True:
                        block=response.read(1024*1024)
                        if not block:break
                        total+=len(block)
                        if total>max_bytes:raise ValueError(f"Package exceeds {max_bytes} byte size limit")
                        digest.update(block);stream.write(block)
            actual=digest.hexdigest()
            if expected and actual!=expected:raise ValueError("Downloaded package SHA-256 does not match the supplied digest")
            temporary.replace(target)
            status="Downloaded and SHA-256 verified" if expected else "Downloaded; SHA-256 unavailable"
            results.append({"url":url,"source":source,"status":status,"path":str(target),"sha256":actual})
        except Exception as exc:
            temporary.unlink(missing_ok=True)
            results.append({"url":url,"source":source,"status":"Failed verification/download","detail":str(exc)})
    return results
def _identity_match(component,model,part,manufacturer,candidate,installed_version="",server_model=""):
    text=" ".join(str(candidate.get(k,"")) for k in ("name","description","supported_devices","component_type","category")).lower()
    model_display=model.strip()
    model=model_display.lower();part=part.strip().lower();manufacturer=manufacturer.strip().lower()
    # Dell's FQDD model marker identifies the physical backplane design even
    # when the inventory omits a marketing model or part number.
    if _family(component)=="Backplane":
        passive=bool(re.search(r"\bbp[_ .-]*psv\b",model))
        expander=bool(re.search(r"\bbp[_ .-]*exp\b",model))
        if passive and re.search(r"\bpassive\b",text):return "Exact passive backplane FQDD identity match"
        if expander and re.search(r"\bexpander\b",text):return "Exact expander backplane FQDD identity match"
    if part and len(part)>=5 and re.search(r"(?<![a-z0-9])"+re.escape(part)+r"(?![a-z0-9])",text):return "Exact part-number text match: "+part.upper()
    if model and len(model)>=6 and re.search(r"(?<![a-z0-9])"+re.escape(model)+r"(?![a-z0-9])",text):return "Exact hardware-model text match: "+model_display
    # TSRs often add a slot/location suffix that Dell omits from the package
    # title (for example, "PERC H755 Front" vs "PERC H755 RAID Controller").
    # Match an exact alphanumeric hardware model token only; this avoids
    # treating H755 as H755N or relying on vendor/family alone.
    model_tokens=re.findall(r"(?<![a-z0-9])[a-z]{1,8}\d[a-z0-9]*(?![a-z0-9])",model)
    for token in model_tokens:
        if len(token)>=4 and re.search(r"(?<![a-z0-9])"+re.escape(token)+r"(?![a-z0-9])",text):
            return "Exact hardware model identifier match: "+token.upper()
    # Preserve exact hyphenated product family names such as NetXtreme-E.
    # These names distinguish adapter families even when Dell omits the PCI
    # chipset code from the package title.
    family_tokens=re.findall(r"(?<![a-z0-9])[a-z][a-z0-9]*(?:-[a-z0-9]+)+(?![a-z0-9])",model)
    for token in family_tokens:
        if re.search(r"(?<![a-z0-9-])"+re.escape(token)+r"(?![a-z0-9-])",text):
            return "Exact hardware product-family match: "+token
    if manufacturer:
        # Some vendor packages use a product-line name while the TSR reports a
        # more detailed chipset description. Require both vendor and the exact
        # distinctive product token in the catalog text.
        model_words=re.findall(r"[a-z][a-z0-9-]{4,}",model)
        generic={"ethernet","controller","adapter","network","gigabit","device","broadcom","incorporated","systems"}
        brand=next((word for word in re.findall(r"[a-z0-9]+",manufacturer) if word not in {"inc","incorporated","and","subsidiaries","limited","ltd","company","co"}),"")
        for token in model_words:
            if token not in generic and brand and re.search(r"(?<![a-z0-9-])"+re.escape(token)+r"(?![a-z0-9-])",text) and re.search(r"(?<![a-z0-9])"+re.escape(brand)+r"(?![a-z0-9])",text):
                return "Exact vendor and hardware product-family match: "+brand.title()+" "+token
    broadcom_proof=_broadcom_industry_identity(model_display,manufacturer,candidate,installed_version,server_model)
    if broadcom_proof:return broadcom_proof
    # Never infer identity from manufacturer or broad family alone.
    return "Not established"
def _tsr_provenance(row):
    try:raw=json.loads(row.get("Hardware Identity") or "[]")
    except (TypeError,ValueError):raw=[]
    allowed=("Manufacturer","Model","PartNumber","Revision","ProductName","Description","FQDD","Resource URI","Identity Type",
             "ComponentID","VendorID","DeviceID","SubVendorID","SubDeviceID","RevisionID")
    evidence=[]
    for item in raw if isinstance(raw,list) else []:
        if not isinstance(item,dict):continue
        safe={k:str(item.get(k) or "") for k in allowed if item.get(k)}
        if safe and safe not in evidence:evidence.append(safe)
    return {"TSR Source":str(row.get("Source","")),
            "TSR Related Hardware":str(row.get("Related Hardware","")),
            "TSR Hardware Identity Evidence":json.dumps(evidence,ensure_ascii=False,separators=(",",":")),
            "Inventory Components":str(row.get("Component",""))}
def _catalog_applicability_evidence(candidate,model):
    target=re.sub(r"\s+"," ",str(model or "").lower().strip())
    aliases=[target]+re.findall(r"\b(?:r|t|mx|xe)\d{3,4}[a-z0-9-]*\b",target)
    matches=[]
    for supported in candidate.get("supported_systems",[]):
        normalized=re.sub(r"\s+"," ",str(supported).lower().strip())
        if any(alias and re.search(r"(?<![a-z0-9])"+re.escape(alias)+r"(?![a-z0-9])",normalized) for alias in aliases):
            if supported not in matches:matches.append(supported)
    return "; ".join(matches)
def _merge_idrac_recommendations(rows):
    result=[];indexes={}
    for item in rows:
        package_key=item.get("Package ID") or item.get("Release ID") or item.get("Download URL")
        if item.get("Family")!="iDRAC" or not package_key:
            result.append(item);continue
        key=(package_key,item.get("Catalog Version Candidate"),item.get("Installed Version"),item.get("Status"),item.get("Download URL"))
        if key not in indexes:
            indexes[key]=len(result);result.append(item);continue
        existing=result[indexes[key]]
        for field in ("Inventory Components","TSR Source","TSR Related Hardware"):
            values=list(dict.fromkeys(x for x in (existing.get(field,""),item.get(field,"")) if x))
            existing[field]="; ".join(values)
        try:a=json.loads(existing.get("TSR Hardware Identity Evidence") or "[]")
        except ValueError:a=[]
        try:b=json.loads(item.get("TSR Hardware Identity Evidence") or "[]")
        except ValueError:b=[]
        evidence={json.dumps(x,sort_keys=True):x for x in a+b}
        existing["TSR Hardware Identity Evidence"]=json.dumps(list(evidence.values()),ensure_ascii=False,separators=(",",":"))
        existing["Component"]="iDRAC/BMC Firmware Inventory"
        existing["Duplicate Inventory Records Consolidated"]=int(existing.get("Duplicate Inventory Records Consolidated",1))+1
    return result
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
        comp=str(row.get("Component","Unknown"));family=_family(comp);provenance=_tsr_provenance(row)
        non_firmware_entry=bool(re.search(r"service module|driver pack|diagnostics|bootstrap os|connectivity client",comp,re.I))
        if non_firmware_entry:
            family=None
        if not family:
            reason="Inventory entry is diagnostic, OS software, or service tooling rather than a firmware-update candidate." if non_firmware_entry else "Component family could not be classified."
            out.append({"Component":comp,"Inventory Components":comp,"Installed Version":row.get("Version",""),"Family":"","Hardware Manufacturer":row.get("Hardware Manufacturer",""),"Hardware Model":row.get("Hardware Model",""),"Hardware Part Number":row.get("Hardware Part Number",""),"Potential Catalog Candidates":0,"Catalog Version Candidate":"","Status":"Not applicable" if reason.startswith("Inventory entry") else "Manual verification","Identity Assessment":"Not established","Version Assessment":"Not assessed","Reason":reason,"Download URL":"","Package":"","Catalog Source":"Dell Lifecycle Controller Catalog","Catalog Version":catalog_manifest.get("version", ""),**provenance})
            continue
        try:identity=json.loads(row.get("Hardware Identity") or "[]")
        except (TypeError,ValueError):identity=[]
        installed=str(row.get("Version"," ")).strip()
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
                   _identity_match(comp,m,p,man,x,installed,model).startswith(("Exact","Broadcom BCM"))
                   for m in device_models for p in (part_numbers or [""])
                   for man in (manufacturers or [""])))) ]
        exact=[]
        for candidate in broad:
            proof=next((_identity_match(comp,m,p,man,candidate,installed,model) for m in device_models for p in (part_numbers or [""]) for man in (manufacturers or [""]) if _identity_match(comp,m,p,man,candidate,installed,model).startswith(("Exact","Broadcom BCM"))),None)
            # BIOS and iDRAC packages are platform firmware: a catalog package
            # explicitly supporting this server model is the relevant identity.
            if proof:exact.append((candidate,proof))
            elif family in ("BIOS","iDRAC","TPM") and model and _model_supported(candidate,model):
                exact.append((candidate,"Server model + component-family applicability match"))
            elif family=="Backplane" and len(broad)==1 and model and _model_supported(candidate,model):
                # Some Redfish/CIM inventories expose only a generic backplane
                # FQDD. Offer a sole Dell-listed server/family package as a
                # manual candidate, while naming the missing subtype check.
                exact.append((candidate,"Server model + unique backplane-family package; verify physical subtype"))
        if not exact:
            out.append({"Component":comp,"Inventory Components":comp,"Installed Version":row.get("Version",""),"Family":family,"Hardware Manufacturer":"; ".join(manufacturers),"Hardware Model":"; ".join(device_models),"Hardware Part Number":"; ".join(part_numbers),"Potential Catalog Candidates":len(broad),"Catalog Version Candidate":"","Identity Assessment":"Not established","Version Assessment":"Not assessed","Status":"Manual verification" if broad else "Not found in catalog","Reason":"Dell catalog candidates exist for this server and component family, but exact hardware applicability was not established; no download URL is shown." if broad else "No package for this component family was found in the server-applicable Dell catalog.","Download URL":"","Package":"","Catalog Source":"Dell Lifecycle Controller Catalog","Catalog Version":catalog_manifest.get("version", ""),**provenance})
            continue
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
            reason=("Dell lists one backplane-family package for this server, but the TSR does not identify the physical backplane subtype. Confirm the installed subtype, prerequisites, release notes and deployment path before using this candidate." if proof.startswith("Server model + unique backplane-family") else "A newer catalog candidate was found for the matched hardware. Validate supported-system applicability, prerequisites, minimum intermediate versions, release notes and deployment path before any change.")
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
        out.append({"Component":comp,"Inventory Components":comp,"Installed Version":installed,"Family":family,"Hardware Manufacturer":"; ".join(manufacturers),"Hardware Model":"; ".join(device_models),"Hardware Part Number":"; ".join(part_numbers),"Potential Catalog Candidates":len(broad),"Catalog Version Candidate":candidate_version,"Identity Assessment":proof,"Version Assessment":va,"Status":status,"Reason":reason,"Release Date":best.get("release_date",""),"Download URL":download_url,"Package":best.get("name") or best.get("path"),"Package SHA256":best.get("sha256",""),"Criticality":best.get("criticality",""),"Reboot Required":best.get("reboot_required",""),"Package ID":best.get("package_id",""),"Release ID":best.get("release_id",""),"Catalog Source":"Dell Lifecycle Controller Catalog","Catalog Version":catalog_manifest.get("version", ""),"Catalog Component Type":best.get("component_type",""),"Catalog Category":best.get("category",""),"Catalog Supported Devices":best.get("supported_devices",""),"Catalog Version Field":_candidate_version_field(best),"Catalog Server Applicability":_catalog_applicability_evidence(best,model),"Identity Evidence Reference":"",**provenance})
    return _merge_idrac_recommendations(out)
def save_catalog_metadata(path,manifest,count):
    p=Path(path);metadata_path=p.with_suffix(p.suffix+".json")
    try:metadata=json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError,ValueError):metadata={}
    metadata.update({"catalog_file":p.name,"downloaded_utc":metadata.get("downloaded_utc",""),"processed_utc":datetime.now(timezone.utc).isoformat(),"catalog_version":manifest.get("version",""),"base_location":manifest.get("baseLocation",""),"software_components":count})
    metadata_path.write_text(json.dumps(metadata,indent=2),encoding="utf-8")
    return metadata
