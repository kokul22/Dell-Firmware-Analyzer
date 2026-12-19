from pathlib import Path
import json
import tempfile
import pandas as pd
import streamlit as st

def _safe_dataframe(frame):
    def safe(value):
        if isinstance(value, str) and value.lstrip()[:1] in "=+@-":
            return "'" + value
        return value
    return frame.map(safe)
from modules.tsr_parser import parse_tsr
from modules.dell_support import support_home_url
from modules.dell_evidence import load_dell_evidence, attach_dell_evidence
from modules.firmware_engine import download_catalog,parse_catalog,compare_firmware
st.set_page_config(page_title="Dell Firmware Analyzer",page_icon="🖥️",layout="wide")
st.title("Dell Firmware Analyzer")
st.caption("Dell TSR inventory and Lifecycle Controller catalog comparison • Read-only; no firmware flashing")
with st.sidebar:
    st.subheader("Dell firmware catalog");refresh=st.button("Download / refresh catalog",use_container_width=True);local_catalog=st.text_input("Optional local catalog path",value="")
    st.caption("Catalog download requires internet access. Candidate matches are not installation approvals.")
if refresh:
    with st.spinner("Downloading Dell catalog..."):
        try:st.success(f"Catalog ready: {download_catalog(force=True)}")
        except Exception as e:st.error(f"Catalog download failed: {e}")
upload=st.file_uploader("Upload Dell TSR ZIP",type=["zip"])
evidence_upload=st.file_uploader("Optional: import operator-verified Dell Support evidence (JSON)",type=["json"],help="Evidence is attached for review only. It cannot approve or deploy firmware.")
if upload:
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"upload.zip";path.write_bytes(upload.getvalue())
        catalog_info={"status":"not run"}
        try:
            meta,rows,warnings=parse_tsr(path);a,b,c=st.columns(3);a.metric("Server model",meta.get("Model") or "Unknown");b.metric("Service Tag",meta.get("ServiceTag") or "Unknown");c.metric("Firmware records",len(rows))
            st.subheader("Server details");st.json({k:v for k,v in meta.items() if v});st.link_button("Open Dell Support", support_home_url("in"), help="Opens Dell Support in your browser. Sign in there if needed and enter the Service Tag manually. DFA does not send the Service Tag or handle your login.");st.caption("Dell portal lookup is operator-assisted. No password, OTP, browser session, or Service Tag is sent to DFA or an undocumented Dell endpoint.");st.subheader("Firmware inventory");df=pd.DataFrame(rows);st.dataframe(df,use_container_width=True,hide_index=True)
            cp=Path(local_catalog) if local_catalog.strip() else Path("catalogs/Dell_Lifecycle_Catalog.xml.gz")
            if cp.is_file():
                try:
                    manifest,items=parse_catalog(cp)
                    recommendations=compare_firmware(str(meta.get("Model","")),rows,manifest,items)
                    catalog_info={"status":"parsed","source":"Dell Lifecycle Controller Catalog","catalog_file":str(cp),"catalog_version":manifest.get("version",""),"catalog_components":len(items)}
                    if evidence_upload is not None:
                        try:
                            portal_evidence=load_dell_evidence(evidence_upload.getvalue())
                            recommendations=attach_dell_evidence(recommendations,portal_evidence,str(meta.get("Model","")))
                            attached=sum(1 for row in recommendations if row.get("Dell Portal Evidence"))
                            st.success(f"Attached {attached} operator-verified Dell evidence record(s). All update candidates remain manual verification.")
                        except Exception as evidence_error:
                            st.error(f"Dell evidence import failed: {evidence_error}")
                    rdf=pd.DataFrame(recommendations)
                    st.subheader("Catalog candidate assessment")
                    st.warning("A catalog match is a research result, not deployment approval. “Already Current” means the installed version matches the catalog entry; all update candidates still require applicability, prerequisites, release notes and deployment-path verification.")
                    st.dataframe(rdf,use_container_width=True,hide_index=True);st.download_button("Download recommendations CSV",_safe_dataframe(rdf).to_csv(index=False).encode("utf-8-sig"),file_name="dell_firmware_recommendations.csv",mime="text/csv")
                except Exception as e:catalog_info={"status":"failed","error":str(e)};st.error(f"Catalog comparison failed: {e}")
            else:catalog_info={"status":"not run","source":"Dell Lifecycle Controller Catalog"};st.info("No local catalog found. Use Download / refresh catalog or enter a local catalog path.")
            for w in warnings:st.warning(w)
            st.download_button("Download inventory CSV",_safe_dataframe(df).to_csv(index=False).encode("utf-8-sig"),file_name="dell_firmware_inventory.csv",mime="text/csv")
            analysis_payload={"metadata":meta,"firmware_inventory":rows,"firmware_recommendations":rdf.to_dict(orient="records") if "rdf" in locals() else [],"catalog":catalog_info,"warnings":warnings}
            st.download_button("Download analysis JSON",json.dumps(analysis_payload,indent=2,ensure_ascii=False).encode("utf-8"),file_name="dell_firmware_analysis.json",mime="application/json")
        except Exception as e:st.error(f"TSR analysis failed: {e}")
else:st.info("Upload a TSR ZIP to begin. This tool never flashes firmware.")
