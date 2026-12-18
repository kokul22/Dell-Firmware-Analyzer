# Dell Firmware Analyzer (DFA)

Cross-platform, read-only Python application for extracting firmware inventory from Dell TSR ZIP collections.

## Windows setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## CLI

```powershell
python main.py "C:\Path\To\TSR.zip"
```

## Browser UI

```powershell
python -m streamlit run app.py
```

Open http://localhost:8501.

## Current repository scope

- Reads the outer TSR ZIP and nested TSR ZIP.
- Reads metadata.json and Redfish FirmwareInventory index.json records in redfishidracwalk.tar.gz.
- Preserves inventory state labels such as Installed, Current, and Previous.
- Exports Excel and JSON from the CLI; CSV from the browser UI.
- Does not install or flash firmware.

## Firmware catalog matching

Catalog-based matching is intentionally not enabled in this repository baseline. A catalog package match is not proof of hardware compatibility. The next implementation step is exact component identification and evidence-based Dell supported-system/prerequisite validation. Ambiguous matches must remain Manual verification.

## Data protection

TSR archives can contain Service Tags, hostnames, network configuration, and other sensitive infrastructure information. Do not commit TSR archives, catalog dumps, or generated reports. These paths are ignored by Git.
