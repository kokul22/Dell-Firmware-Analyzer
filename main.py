from __future__ import annotations
import argparse,json,sys
from pathlib import Path
import pandas as pd
from modules.tsr_parser import parse_tsr
from modules.firmware_engine import compare_firmware,download_catalog,enrich_missing_package_hashes,parse_catalog,save_catalog_metadata

def _safe_spreadsheet_value(value):
    """Neutralize formula prefixes in untrusted TSR/catalog text."""
    if isinstance(value, str) and value.lstrip()[:1] in "=+@-":
        return "'" + value
    return value


def _safe_dataframe(frame):
    """Return a copy safe for CSV/Excel consumers."""
    return frame.map(_safe_spreadsheet_value)



def analyze(tsr,outdir,catalog_path=None,refresh_catalog=False):
    meta,rows,warnings=parse_tsr(tsr);outdir.mkdir(parents=True,exist_ok=True);base=tsr.stem;comparison=[];catalog_info={"status":"not run"}
    if catalog_path or refresh_catalog:
        try:
            if refresh_catalog or not catalog_path:catalog_path=download_catalog(force=refresh_catalog)
            manifest,items=parse_catalog(catalog_path);catalog_metadata=save_catalog_metadata(catalog_path,manifest,len(items));comparison=enrich_missing_package_hashes(compare_firmware(str(meta.get("Model","")),rows,manifest,items))
            catalog_info={"status":"parsed","source":"Dell Lifecycle Controller Catalog","catalog_file":str(catalog_path),"catalog_version":manifest.get("version",""),"catalog_components":len(items),"catalog_downloaded_utc":catalog_metadata.get("downloaded_utc"),"catalog_processed_utc":catalog_metadata.get("processed_utc")}
        except Exception as exc:warnings.append(f"Catalog processing failed: {exc}");catalog_info={"status":"failed","error":str(exc)}
    report=outdir/f"{base}_firmware_compliance.xlsx"
    with pd.ExcelWriter(report,engine="openpyxl") as writer:
        _safe_dataframe(pd.DataFrame([{"Manufacturer":meta.get("Make",""),"Model":meta.get("Model",""),"Service Tag":meta.get("ServiceTag",""),"Operating System":meta.get("OSName",""),"iDRAC Firmware":meta.get("FirmwareVersion",""),"Collection Date":meta.get("CollectionDateTime",""),"Hostname":meta.get("HostName",""),"Firmware records parsed":len(rows),"Catalog Source":catalog_info.get("source",""),"Catalog Version":catalog_info.get("catalog_version",""),"Catalog Downloaded UTC":catalog_info.get("catalog_downloaded_utc",""),"Catalog Processed UTC":catalog_info.get("catalog_processed_utc","")}])).to_excel(writer,sheet_name="Server Summary",index=False)
        _safe_dataframe(pd.DataFrame(rows)).to_excel(writer,sheet_name="Firmware Inventory",index=False)
        recommendation_columns=["Component","Inventory Components","Installed Version","Family","Hardware Manufacturer","Hardware Model","Hardware Part Number","Potential Catalog Candidates","Catalog Version Candidate","Identity Assessment","Version Assessment","Status","Reason","TSR Source","TSR Related Hardware","TSR Hardware Identity Evidence","Catalog Source","Catalog Version","Catalog Component Type","Catalog Category","Catalog Supported Devices","Catalog Version Field","Catalog Server Applicability","Identity Evidence Reference","Release Date","Download URL","Package","Criticality","Reboot Required","Package ID","Release ID"]
        _safe_dataframe(pd.DataFrame(comparison,columns=(list(dict.fromkeys([key for item in comparison for key in item])) if comparison else recommendation_columns))).to_excel(writer,sheet_name="Firmware Recommendations",index=False)
        _safe_dataframe(pd.DataFrame({"Warnings":warnings or ["None"]})).to_excel(writer,sheet_name="Parser Notes",index=False)
        for ws in writer.book.worksheets:
            ws.freeze_panes="A2";ws.auto_filter.ref=ws.dimensions
            for col in ws.columns:ws.column_dimensions[col[0].column_letter].width=min(max(max(len(str(c.value or "")) for c in col)+2,12),65)
    (outdir/f"{base}_analysis.json").write_text(json.dumps({"metadata":meta,"firmware_inventory":rows,"firmware_recommendations":comparison,"catalog":catalog_info,"warnings":warnings},indent=2),encoding="utf-8")
    print(f"Server: {meta.get('Model','Unknown')} | Service Tag: {meta.get('ServiceTag','Unknown')}");print(f"Firmware inventory records: {len(rows)}");print(f"Catalog status: {catalog_info.get('status')} | Recommendation rows: {len(comparison)}");print(f"Report: {report}")
    for w in warnings:print(f"WARNING: {w}")
    return report
def main():
    p=argparse.ArgumentParser(description="Dell Firmware Analyzer - read-only TSR and Dell catalog analysis");p.add_argument("tsr",type=Path);p.add_argument("-o","--output",type=Path,default=Path("reports"));p.add_argument("--catalog",type=Path,help="Use a local Dell Catalog.xml or .gz");p.add_argument("--refresh-catalog",action="store_true",help="Download latest Dell Lifecycle Controller catalog");a=p.parse_args()
    if not a.tsr.is_file():p.error(f"TSR not found: {a.tsr}")
    if a.catalog and not a.catalog.is_file():p.error(f"Catalog not found: {a.catalog}")
    try:
        report=analyze(a.tsr,a.output,a.catalog,a.refresh_catalog)
        if a.catalog or a.refresh_catalog:
            analysis_path=report.with_name(f"{a.tsr.stem}_analysis.json")
            payload=json.loads(analysis_path.read_text(encoding="utf-8"))
            if payload.get("catalog",{}).get("status")!="parsed":
                print("ERROR: TSR report was created, but catalog processing failed.",file=sys.stderr)
                return 2
    except Exception as e:
        print(f"ERROR: {e}",file=sys.stderr)
        return 1
    return 0
if __name__=="__main__":raise SystemExit(main())
