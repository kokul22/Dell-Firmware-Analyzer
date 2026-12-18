from __future__ import annotations
import gzip,json,re,urllib.request,xml.etree.ElementTree as ET
from datetime import datetime,timezone
from pathlib import Path
DEFAULT_CATALOG_URL="https://downloads.dell.com/catalog/Catalog.xml.gz"
DEFAULT_DOWNLOAD_BASE="https://downloads.dell.com/"
MAX_CATALOG_BYTES=600*1024*1024
def _local(tag): return tag.rsplit("}",1)[-1].lower()
def _display(node,name):
    for el in node.iter():
        if _local(el.tag)==name.lower():
            parts=[x.strip() for x in el.itertext() if x and x.strip()]
            if parts:return " ".join(dict.fromkeys(parts))
    return ""
def _texts(node,names):
    out=[]
    for el in node.iter():
        if _local(el.tag) in names:
            if el.text and el.text.strip():out.append(el.text.strip())
            out.extend(v.strip() for v in el.attrib.values() if v.strip())
    return out
def download_catalog(url=DEFAULT_CATALOG_URL,cache_dir="catalogs",force=False):
    cache=Path(cache_dir);cache.mkdir(parents=True,exist_ok=True);target=cache/"Dell_Lifecycle_Catalog.xml.gz"
    if target.exists() and target.stat().st_size and not force:return target
    req=urllib.request.Request(url,headers={"User-Agent":"Dell-Firmware-Analyzer/2.1 read-only"});tmp=target.with_suffix(".download");total=0
    try:
        with urllib.request.urlopen(req,timeout=90) as response,tmp.open("wb") as out:
            while True:
                chunk=response.read(1024*1024)
                if not chunk:break
                total+=len(chunk)
                if total>MAX_CATALOG_BYTES:raise ValueError("Dell catalog exceeded 600 MB safety limit")
                out.write(chunk)
        with gzip.open(tmp,"rb") as gz:gz.read(1024)
        tmp.replace(target)
    except Exception:
        tmp.unlink(missing_ok=True);raise
    return target
def parse_catalog(path):
    p=Path(path)
    with p.open("rb") as f:magic=f.read(2)
    opener=gzip.open if magic==b"\x1f\x8b" else open
    rows=[];manifest={}
    with opener(p,"rb") as stream:
        it=ET.iterparse(stream,events=("start","end"));_,root=next(it);manifest=dict(root.attrib)
        for event,el in it:
            if event!="end" or _local(el.tag)!="softwarecomponent":continue
            a={k.lower():v for k,v in el.attrib.items()};supported=[]
            for child in el:
                if _local(child.tag)=="supportedsystems":supported+=_texts(child,{"display","name","model"})
            if not supported:
                for child in el.iter():
                    if _local(child.tag)=="supportedsystems":supported+=_texts(child,{"display","name","model"})
            item={"name":_display(el,"Name"),"description":_display(el,"Description"),"component_type":_display(el,"ComponentType"),"category":_display(el,"Category"),"criticality":_display(el,"Criticality"),"vendor_version":a.get("vendorversion",""),"dell_version":a.get("dellversion",""),"release_date":a.get("releasedate",a.get("datetime","")),"package_id":a.get("packageid",""),"release_id":a.get("releaseid",""),"path":a.get("path",""),"reboot_required":a.get("rebootrequired",""),"supported_systems":list(dict.fromkeys(supported))}
            if item["path"] or item["name"]:rows.append(item)
            el.clear()
    return manifest,rows
def _model_supported(item,model):
    target=re.sub(r"\s+"," ",model.strip().lower())
    tokens=re.findall(r"\b(?:r|t|mx|xe)\d{3,4}[a-z0-9-]*\b",target)
    for cand in item.get("supported_systems",[]):
        c=re.sub(r"\s+"," ",cand.strip().lower())
        for alias in dict.fromkeys([target]+tokens):
            if alias and re.search(r"(?<![a-z0-9])"+re.escape(alias)+r"(?![a-z0-9])",c):return True
    return False
FAMILIES={"BIOS":(r"\bbios\b","system bios"),"iDRAC":(r"\bidrac\b","remote access controller",r"\bbmc\b","lifecycle controller"),"PERC/RAID":(r"\bperc\b",r"\braid\b","raid controller","poweredge raid"),"NIC/Network":(r"\bnic\b","network adapter","ethernet","network controller"),"Backplane":("backplane","expander"),"CPLD/FPGA":(r"\bcpld\b",r"\bfpga\b"),"Drive":(r"\bdrive\b","hard drive","solid state",r"\bssd\b",r"\bhdd\b"),"PSU":("power supply",r"\bpsu\b"),"TPM":(r"\btpm\b",)}
def _family(text):
    for family,patterns in FAMILIES.items():
        if any(re.search(p,text,re.I) for p in patterns):return family
    return None
def _date(s):
    try:return datetime.fromisoformat(s.replace("Z","+00:00"))
    except Exception:return datetime.min.replace(tzinfo=timezone.utc)
def _version(s):
    if not re.fullmatch(r"[vV]?\d+(?:\.\d+){1,5}",s.strip()):return None
    return tuple(map(int,s.strip().lstrip("vV").split(".")))
def compare_firmware(model,firmware_rows,catalog_manifest,catalog_rows):
    base=catalog_manifest.get("baseLocation") or catalog_manifest.get("baselocation") or DEFAULT_DOWNLOAD_BASE
    model_rows=[x for x in catalog_rows if _model_supported(x,model)];output=[];seen=set()
    for row in firmware_rows:
        if str(row.get("Inventory State","")).lower()!="installed":continue
        component=str(row.get("Component","Unknown"));version=str(row.get("Version",""));key=(component,version,str(row.get("Software ID","")))
        if key in seen:continue
        seen.add(key);family=_family(component)
        if re.search(r"service module installer|driver pack|diagnostics|bootstrap os",component,re.I):family=None
        result={"Component":component,"Installed Version":version,"Family":family or "Unclassified","Catalog Version Candidate":"","Version Assessment":"Not safely comparable","Status":"Manual verification","Reason":"","Release Date":"","Download URL":"","Package":"","Catalog Match":""}
        if not family:
            result["Reason"]="Component family could not be classified safely.";output.append(result);continue
        candidates=[x for x in model_rows if _family(" ".join(str(x.get(k,"")) for k in ("name","description","component_type","category")))==family and x.get("path") and x.get("vendor_version")]
        if not candidates:
            result.update(Status="Not found in catalog",Reason="No catalog entry matched this model and broad component family. This does not prove no update exists.");output.append(result);continue
        candidates.sort(key=lambda x:_date(x.get("release_date","")),reverse=True);best=candidates[0];iv,cv=_version(version),_version(best.get("vendor_version",""))
        assessment="Not safely comparable" if iv is None or cv is None else ("Catalog version numerically newer (verify exact device)" if cv>iv else "Numeric versions match" if cv==iv else "Installed version numerically newer or scheme differs")
        path=best.get("path","");url=path if path.startswith(("http://","https://")) else base.rstrip("/")+"/"+path.lstrip("/")
        result.update({"Catalog Version Candidate":best.get("vendor_version",""),"Version Assessment":assessment,"Reason":"Model and broad family matched only. Verify exact adapter/controller identity, package applicability, prerequisites and Dell update path before deployment." if len(candidates)==1 else "Multiple model/family candidates exist; newest by release date is a research lead only. Verify exact device/package.","Release Date":best.get("release_date",""),"Download URL":url,"Package":best.get("name") or path,"Catalog Match":"Single model/family candidate" if len(candidates)==1 else f"{len(candidates)} candidates; newest release shown","Dell Version":best.get("dell_version",""),"Criticality":best.get("criticality",""),"Reboot Required":best.get("reboot_required",""),"Package ID":best.get("package_id",""),"Release ID":best.get("release_id","")});output.append(result)
    return output
def save_catalog_metadata(path,manifest,count):
    p=Path(path);p.with_suffix(p.suffix+".json").write_text(json.dumps({"catalog_file":p.name,"downloaded_utc":datetime.now(timezone.utc).isoformat(),"catalog_version":manifest.get("version",""),"base_location":manifest.get("baseLocation",""),"software_components":count},indent=2),encoding="utf-8")
