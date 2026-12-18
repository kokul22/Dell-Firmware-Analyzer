from pathlib import Path
import tempfile
import pandas as pd
import streamlit as st
from modules.tsr_parser import parse_tsr

st.set_page_config(page_title="Dell Firmware Analyzer", page_icon="🖥️", layout="wide")
st.title("Dell Firmware Analyzer")
st.caption("Read-only Dell TSR inventory analysis. Firmware recommendations are not yet enabled in this repository build.")
uploaded = st.file_uploader("Upload a Dell TSR ZIP", type=["zip"])
if uploaded:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / uploaded.name
        path.write_bytes(uploaded.getvalue())
        try:
            metadata, rows, warnings = parse_tsr(path)
            a, b, c = st.columns(3)
            a.metric("Server model", metadata.get("Model") or "Unknown")
            b.metric("Service Tag", metadata.get("ServiceTag") or "Unknown")
            c.metric("Firmware records", len(rows))
            st.subheader("Server metadata")
            st.json(metadata)
            st.subheader("Firmware inventory")
            st.dataframe(pd.DataFrame(rows), use_container_width=True)
            st.download_button("Download inventory CSV", pd.DataFrame(rows).to_csv(index=False), file_name=f"{path.stem}_inventory.csv", mime="text/csv")
            if warnings:
                st.warning("\n".join(warnings))
        except Exception as exc:
            st.error(f"Unable to analyse TSR: {exc}")
