# Dell Firmware Analyzer (DFA)

Read-only Python application for Dell TSR inventory extraction and Dell Lifecycle Controller catalog research.

## Windows setup
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## CLI
Inventory only:
```powershell
python main.py "C:\Path\To\TSR.zip"
```
Use a local catalog or refresh Dell's catalog:
```powershell
python main.py "C:\Path\To\TSR.zip" --catalog "C:\Path\To\Catalog.xml.gz"
python main.py "C:\Path\To\TSR.zip" --refresh-catalog
```

## CLI exit codes

- `0`: TSR analysis completed; if a catalog was requested, it was parsed successfully.
- `1`: TSR parsing or report generation failed.
- `2`: The TSR inventory report was generated, but the requested catalog could not be processed. Check the warning in the console and the `catalog` section of the JSON report.

A catalog failure does not discard the TSR inventory report. The Windows `run_cli.bat` launcher preserves the Python exit code so it can be detected by scripts and scheduled tasks.

## Browser UI
```powershell
python -m streamlit run app.py
```
Open http://localhost:8501.

## Matching safety model
DFA resolves Redfish RelatedItem links to hardware inventory where available, including Dell OEM NIC FQDD records. It extracts manufacturer, model, part number, and related-resource identity. Catalog candidates are filtered by supported server model and component family. Device-level components require an exact hardware-model or part-number text match; platform-level BIOS and iDRAC packages instead require explicit catalog applicability to the server model and the correct firmware family.

A text match is still **not** proof of compatibility. Every result remains **Manual verification** until package applicability, exact device/revision, prerequisites, intermediate versions, release notes, and deployment path have been checked. Broad family-only candidates are counted but deliberately not presented as recommended packages. "Not found" is not proof no update exists. The tool never stages, installs, or flashes firmware.

## Outputs and privacy
CLI exports Excel and JSON; browser UI exports inventory/recommendation CSV files and a complete analysis JSON file. TSR files can contain service tags, serials, hostnames, and configuration. Do not commit TSR archives, catalogs, reports, or credentials.

## Dell Support integration

See [Regular Dell account workflow](docs/regular-dell-account-workflow.md) for the browser-assisted Support lookup and [operator-supplied Dell portal evidence](docs/dell-portal-evidence.md) for importing verified package details into recommendation reports. The Streamlit app opens Dell Support so the operator can sign in and enter the Service Tag directly on Dell's site; DFA does not collect credentials or scrape the portal. See [Dell Support and TechDirect enrichment](docs/dell-support-integration.md) for documented API capabilities and the boundary for future authorized API integration.
