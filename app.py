from pathlib import Path
import json
import re
import tempfile

import pandas as pd
import streamlit as st

from modules.dell_evidence import attach_dell_evidence, load_dell_evidence
from modules.dell_support import support_home_url
from modules.firmware_engine import (
    compare_firmware,
    download_catalog,
    download_matched_packages,
    enrich_missing_package_hashes,
    parse_catalog,
)
from modules.tsr_parser import parse_tsr


def _safe_dataframe(frame):
    def safe(value):
        if isinstance(value, str) and value.lstrip()[:1] in "=+@-":
            return "'" + value
        return value

    return frame.map(safe)


st.set_page_config(page_title="Dell Firmware Analyzer", page_icon="🖥️", layout="wide")
st.title("Dell Firmware Analyzer")
st.caption("Analyze Dell TSR inventory and retrieve matching Dell firmware packages. Packages are never installed or flashed.")

with st.sidebar:
    st.subheader("Dell firmware catalog")
    refresh = st.button("Refresh Dell catalog now", use_container_width=True)
    local_catalog = ""
    with st.expander("Use a local catalog"):
        local_catalog = st.text_input("Local catalog XML or XML.GZ path", value="")
    st.caption("Catalogs refresh automatically when missing or older than seven days. Downloads are limited to Dell's HTTPS host; checksum verification is shown when Dell publishes a SHA-256.")

if refresh:
    with st.spinner("Downloading the Dell catalog..."):
        try:
            path = download_catalog(force=True)
            st.success(f"Dell catalog refreshed: {path}")
        except Exception as exc:
            st.error(f"Catalog refresh failed: {exc}")

upload = st.file_uploader("Upload Dell TSR ZIP", type=["zip"])
evidence_upload = st.file_uploader(
    "Optional: import Dell Support evidence (JSON)",
    type=["json"],
    help="Evidence is attached for review only and cannot approve or deploy firmware.",
)

if not upload:
    st.info("Upload a TSR ZIP to begin. The TSR is analyzed locally and is not sent to Dell.")
else:
    with tempfile.TemporaryDirectory() as tmp:
        tsr_path = Path(tmp) / "upload.zip"
        tsr_path.write_bytes(upload.getvalue())
        try:
            metadata, inventory, warnings = parse_tsr(tsr_path)
            model = str(metadata.get("Model") or "")
            col_model, col_tag, col_rows = st.columns(3)
            col_model.metric("Server model", model or "Unknown")
            col_tag.metric("Service Tag", metadata.get("ServiceTag") or "Unknown")
            col_rows.metric("Firmware records", len(inventory))

            with st.expander("Server details"):
                st.json({key: value for key, value in metadata.items() if value})
            st.link_button(
                "Open Dell Support",
                support_home_url("in"),
                help="Opens Dell Support in your browser. DFA does not send the Service Tag or handle your login.",
            )
            st.caption("The TSR stays on this PC. DFA does not collect Dell credentials or upload inventory data.")

            st.subheader("Firmware inventory")
            inventory_frame = pd.DataFrame(inventory)
            st.dataframe(inventory_frame, use_container_width=True, hide_index=True)

            catalog_path = Path(local_catalog) if local_catalog.strip() else Path("catalogs/Dell_Lifecycle_Catalog.xml.gz")
            if not local_catalog.strip():
                with st.spinner("Checking for a current Dell catalog..."):
                    catalog_path = download_catalog()

            catalog_info = {"status": "failed", "source": "Dell Lifecycle Controller Catalog"}
            recommendations = []
            try:
                manifest, items = parse_catalog(catalog_path)
                recommendations = enrich_missing_package_hashes(
                    compare_firmware(model, inventory, manifest, items)
                )
                catalog_info = {
                    "status": "parsed",
                    "source": "Dell Lifecycle Controller Catalog",
                    "catalog_file": str(catalog_path),
                    "catalog_version": manifest.get("version", ""),
                    "catalog_components": len(items),
                }
                if evidence_upload is not None:
                    portal_evidence = load_dell_evidence(evidence_upload.getvalue())
                    recommendations = attach_dell_evidence(recommendations, portal_evidence, model)
                    attached = sum(bool(row.get("Dell Portal Evidence")) for row in recommendations)
                    st.info(f"Attached {attached} evidence record(s). Update candidates remain unapproved.")

                st.subheader("Firmware recommendations")
                st.warning("A matched package is not approval to install it. Review prerequisites and release notes before deployment. DFA never installs or flashes firmware.")
                recommendations_frame = pd.DataFrame(recommendations)
                st.dataframe(recommendations_frame, use_container_width=True, hide_index=True)

                candidates = [
                    {**row, "Download Source": row.get("Package SHA256 Source", "Dell Lifecycle Controller Catalog")}
                    for row in recommendations
                    if row.get("Download URL")
                ]
                candidates.extend(
                    {
                        "Download URL": row["Dell Portal Download"],
                        "Package SHA256": row["Dell Portal SHA256"],
                        "Download Source": "Operator-verified Dell Support portal",
                    }
                    for row in recommendations
                    if row.get("Status") != "Already Current"
                    and row.get("Dell Portal Download")
                    and row.get("Dell Portal SHA256")
                )
                if candidates:
                    if st.button("Download matched Dell packages", type="primary"):
                        safe_model = re.sub(r"[^A-Za-z0-9_.-]+", "_", model or "Unknown_Server")[:80]
                        with st.spinner("Downloading Dell packages..."):
                            results = download_matched_packages(candidates, Path("downloads") / safe_model)
                        st.dataframe(pd.DataFrame(results), use_container_width=True, hide_index=True)
                        verified = sum(result["status"] in ("Downloaded and SHA-256 verified", "Already verified") for result in results)
                        unverified = sum(result["status"] in ("Downloaded; SHA-256 unavailable", "Already present; SHA-256 unavailable") for result in results)
                        if verified:
                            st.success(f"{verified} package(s) downloaded or already present with matching SHA-256.")
                        if unverified:
                            st.warning(f"{unverified} package(s) downloaded from Dell without a published SHA-256. Their local hashes are shown in the results, but the files are not checksum-verified.")
                        failed = len(results) - verified - unverified
                        if failed:
                            st.warning(f"{failed} package(s) were rejected or failed to download. Check each result's status and detail; failed files were removed.")

                st.download_button(
                    "Download recommendations CSV",
                    _safe_dataframe(recommendations_frame).to_csv(index=False).encode("utf-8-sig"),
                    file_name="dell_firmware_recommendations.csv",
                    mime="text/csv",
                )
            except Exception as exc:
                catalog_info = {"status": "failed", "error": str(exc)}
                st.error(f"Dell catalog comparison failed: {exc}")

            for warning in warnings:
                st.warning(warning)
            st.download_button(
                "Download inventory CSV",
                _safe_dataframe(inventory_frame).to_csv(index=False).encode("utf-8-sig"),
                file_name="dell_firmware_inventory.csv",
                mime="text/csv",
            )
            payload = {
                "metadata": metadata,
                "firmware_inventory": inventory,
                "firmware_recommendations": recommendations,
                "catalog": catalog_info,
                "warnings": warnings,
            }
            st.download_button(
                "Download analysis JSON",
                json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"),
                file_name="dell_firmware_analysis.json",
                mime="application/json",
            )
        except Exception as exc:
            st.error(f"TSR analysis failed: {exc}")
