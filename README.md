# Dell Firmware Analyzer (DFA)

Read-only Python application for Dell TSR inventory extraction and Dell Lifecycle Controller catalog research. It reads both Redfish firmware inventory exports and TSR CIM `SoftwareIdentity` XML when the Redfish archive is absent.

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
DFA resolves Redfish RelatedItem links to hardware inventory where available, including Dell OEM NIC FQDD records. When Redfish inventory is absent, it reads CIM `SoftwareIdentity` records and joins CIM hardware views by FQDD to recover model, part-number, and PCI product descriptions. It maps Dell catalog interface categories such as SAS RAID, SAS non-RAID, Serial ATA, NVMe, Fibre Channel, and BOSS to component families so their packages can be considered for installed components. For device-level matching, it uses Dell's `SupportedDevices` model and part-number details as well as package titles and descriptions. Catalog candidates are filtered by the TSR server model's explicit Dell supported-system entries and component family. Device-level components require hardware identity evidence, including exact model or part-number tokens when package titles omit slot/location suffixes; platform-level BIOS and iDRAC packages require explicit catalog applicability to the server and the correct firmware family. Backplane packages use FQDD subtype evidence when available. When the TSR lacks the physical subtype but Dell lists exactly one backplane package for that server, DFA exposes it as a manual candidate and states the missing verification. Ambiguous backplane candidates have no download link. The matcher has no server-generation allowlist: the same rules apply to any PowerEdge model present in both the TSR and Dell catalog.

Broadcom Industry firmware matching uses the installed version format, `(Industry)` package label, and chipset-to-family correspondence (for example BCM57414 and 5741X). The actual server applicability is determined by Dell's catalog entry, so a matching chipset rule is not tied to a hardcoded server generation. Dell-customized and Industry packages are kept distinct.

Recommendation statuses have different meanings:

- **Already Current**: the installed version text matches the catalog version for a matched component. No update link is shown.
- **Manual verification** with a URL: a package candidate matched the hardware or platform and a newer version was found; verify revision, prerequisites, release notes, and update path before use.
- **Manual verification** without a URL: inventory exists, but DFA could not establish an exact component match or classify the row safely. Broad candidates are counted but their links are withheld.
- **Not found in catalog**: no package in the parsed catalog matched the server and component family. A vendor package that does not list the server is not presented as applicable. This does not prove that no update exists or that the component is current.
- **Not applicable**: the TSR record is diagnostic, driver-pack, bootstrap, or service-tooling information, rather than an installed hardware firmware component.

The recommendations include TSR source and related-hardware references, sanitized component identity evidence, Dell catalog source, package/version fields, and server applicability evidence. Duplicate BMC and Lifecycle Controller rows for the same iDRAC package are consolidated while retaining both inventory sources. A catalog match is still **not** proof of installation compatibility. DFA never stages, installs, or flashes firmware.

## Outputs and privacy
CLI exports Excel and JSON; browser UI exports inventory/recommendation CSV files and a complete analysis JSON file. TSR files can contain service tags, serials, hostnames, and configuration. Do not commit TSR archives, catalogs, reports, or credentials.

## Dell Support integration

See [Regular Dell account workflow](docs/regular-dell-account-workflow.md) for the browser-assisted Support lookup and [operator-supplied Dell portal evidence](docs/dell-portal-evidence.md) for importing verified package details into recommendation reports. The Streamlit app opens Dell Support so the operator can sign in and enter the Service Tag directly on Dell's site; DFA does not collect credentials or scrape the portal. See [Dell Support and TechDirect enrichment](docs/dell-support-integration.md) for documented API capabilities and the boundary for future authorized API integration.
