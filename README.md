# Dell Firmware Analyzer (DFA)

Cross-platform, read-only Python tool for parsing Dell TSR archives and comparing installed firmware inventory with Dell's public Lifecycle Controller catalog.

## Windows setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## CLI

Inventory only (no network access required):
```powershell
python main.py "C:\Path\To\TSR.zip"
```

Use a local Dell catalog:
```powershell
python main.py "C:\Path\To\TSR.zip" --catalog "C:\Path\To\Catalog.xml.gz"
```

Download/refresh Dell's catalog:
```powershell
python main.py "C:\Path\To\TSR.zip" --refresh-catalog
```

Reports are written to `reports\` by default. Use `-o` to change the output directory.

## Browser UI

```powershell
python -m streamlit run app.py
```

Open `http://localhost:8501`. Upload a TSR ZIP and use the sidebar to download/refresh the catalog or select a local catalog path.

## Current capabilities

- Reads the outer TSR ZIP and nested TSR ZIP without extracting archive paths to disk.
- Reads TSR metadata and Redfish FirmwareInventory records from the embedded tar.gz.
- Preserves Installed, Current, and Previous inventory states.
- Parses Dell Lifecycle Controller catalog SoftwareComponent records.
- Filters catalog candidates by Dell supported-system model and broad component family.
- Exports server summary, firmware inventory, catalog candidate assessment, warnings, and JSON/CSV reports.
- Does not install, stage, or flash firmware.

## Important compatibility limitation

Catalog matches are research leads, **not confirmed compatible updates**. The current matcher uses server-model and broad component-family matching; it does not yet prove exact adapter/controller identity, hardware revision, package applicability, prerequisites, minimum intermediate versions, or the correct update path. All candidate matches therefore remain **Manual verification**. A "Not found in catalog" result is not proof that no update exists.

Before deployment, verify the exact component against Dell's package support details, release notes, prerequisites, and update instructions. Never use this tool as an automatic firmware deployment mechanism.

## Data protection

TSR archives may contain Service Tags, hostnames, network configuration, and other sensitive infrastructure data. Do not commit TSR archives, catalog dumps, generated reports, or credentials. Local data/report/catalog paths are excluded by `.gitignore`.
