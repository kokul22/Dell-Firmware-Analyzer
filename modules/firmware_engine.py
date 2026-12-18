from __future__ import annotations
import gzip,json,re,urllib.request,xml.etree.ElementTree as ET
from datetime import datetime,timezone
from pathlib import Path
DEFAULT_CATALOG_URL="https://downloads.dell.com/catalog/Catalog.xml.gz"
DEFAULT_DOWNLOAD_BASE="https://downloads.dell.com/"
MAX_CATALOG_BYTES=600*1024*1024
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
    with p.open("rb") as f:magic=f.read(2)
    opener=gzip.open if magic==b"\x1f\x8b" else open
    rows=[];manifest={}
    with opener(p,"rb") as f:
        it=ET.iterparse(f,events=("start","end"));_,root=next(it);manifest=dict(root.attrib)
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
def _date(s):
    try:return datetime.fromisoformat(s.replace("Z","+00:00"))
    except Exception:return datetime.min.replace(tzinfo=timezone.utc)
def _ver(s):
    return tuple(map(int,s.lstrip("vV").split("."))) if re.fullmatch(r"[vV]?\d+(?:\.\d+){1,5}",s.strip()) else None
def _url(base,path):
    if path.startswith(("http://","https://")):return path
    return "https://"+base.strip("/")+"/"+path.lstrip("/") if not base.startswith("http") else base.rstrip("/")+"/"+path.lstrip("/")
def _identity_match(component,model,part,manufacturer,candidate):
    text=" ".join(str(candidate.get(k,"")) for k in ("name","description","component_type","category")).lower()
    model=model.strip().lower();part=part.strip().lower();manufacturer=manufacturer.strip().lower()
    if part and len(part)>=5 and part in text:return "Exact part-number text match"
    if model and len(model)>=6 and model in text:return "Exact hardware-model text match"
    # Never infer identity from manufacturer or broad family alone.
    return "Not established"
def compare_firmware(model,firmware_rows,catalog_manifest,catalog_rows):
    base=catalog_manifest.get("baseLocation") or "downloads.dell.com";model_rows=[x for x in catalog_rows if _model_supported(x,model)]
    out=[];seen=set()
    for row in firmware_rows:
        if str(row.get("Inventory State","")).lower()!="installed":continue
        key=(row.get("Component"),row.get("Version"),row.get("Software ID"),row.get("Related Hardware"))
        if key in seen:continue
        seen.add(key)
        comp=str(row.get("Component","Unknown"));family=_family(comp)
        if not family:out.append({"Component":comp,"Installed Version":row.get("Version",""),"Hardware Model":row.get("Hardware Model",""),"Status":"Manual verification","Identity Assessment":"Not established","Reason":"Component family could not be classified."});continue
        broad=[x for x in model_rows if _family(" ".join(str(x.get(k,"")) for k in ("name","description","component_type","category")))==family and x.get("path") and x.get("vendor_version")]
        identity=json.loads(row.get("Hardware Identity") or "[]")
        device_models=list(dict.fromkeys(x.get("Model","") for x in identity if x.get("Model")))
        part_numbers=list(dict.fromkeys(x.get("PartNumber","") for x in identity if x.get("PartNumber")))
        manufacturers=list(dict.fromkeys(x.get("Manufacturer","") for x in identity if x.get("Manufacturer")))
        exact=[]
        for candidate in broad:
            assessments=[_identity_match(comp,m,p,man,candidate) for m in device_models for p in part_numbers or [""] for man in manufacturers or [""]]
            if any(x.startswith("Exact") for x in assessments):exact.append((candidate,next(x for x in assessments if x.startswith("Exact"))))
        pool=exact
        if not pool:
            out.append({"Component":comp,"Installed Version":row.get("Version",""),"Family":family,"Hardware Manufacturer":"; ".join(manufacturers),"Hardware Model":"; ".join(device_models),"Hardware Part Number":"; ".join(part_numbers),"Potential Catalog Candidates":len(broad),"Catalog Version Candidate":"","Identity Assessment":"Not established","Version Assessment":"Not assessed","Status":"Manual verification" if broad else "Not found in catalog","Reason":"No catalog package contained the exact Redfish hardware model or part number. Broad family candidates are deliberately withheld as recommendations.","Download URL":"","Package":""})
            continue
        pool.sort(key=lambda pair:_date(pair[0].get("release_date","")),reverse=True);best,proof=pool[0]
        iv,cv=_ver(str(row.get("Version",""))),_ver(str(best.get("vendor_version","")))
        va="Not safely comparable" if iv is None or cv is None else ("Catalog version numerically newer" if cv>iv else "Numeric versions match" if cv==iv else "Installed version numerically newer or scheme differs")
        out.append({"Component":comp,"Installed Version":row.get("Version",""),"Family":family,"Hardware Manufacturer":"; ".join(manufacturers),"Hardware Model":"; ".join(device_models),"Hardware Part Number":"; ".join(part_numbers),"Potential Catalog Candidates":len(broad),"Catalog Version Candidate":best.get("vendor_version",""),"Identity Assessment":proof,"Version Assessment":va,"Status":"Manual verification","Reason":"Exact model/part text appears in the catalog package metadata. Still verify supported-system entry, OS/firmware prerequisites, minimum intermediate versions, release notes and deployment path; this tool does not approve or deploy updates.","Release Date":best.get("release_date",""),"Download URL":_url(base,best.get("path","")),"Package":best.get("name") or best.get("path"),"Criticality":best.get("criticality",""),"Reboot Required":best.get("reboot_required",""),"Package ID":best.get("package_id",""),"Release ID":best.get("release_id","")})
    return out
def save_catalog_metadata(path,manifest,count):
    p=Path(path);p.with_suffix(p.suffix+".json").write_text(json.dumps({"catalog_file":p.name,"downloaded_utc":datetime.now(timezone.utc).isoformat(),"catalog_version":manifest.get("version",""),"base_location":manifest.get("baseLocation",""),"software_components":count},indent=2),encoding="utf-8")
