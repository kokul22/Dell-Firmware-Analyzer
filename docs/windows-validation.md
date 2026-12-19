# Windows end-to-end validation

This checklist is for the operator's local Windows workstation. Use a real TSR and Dell catalog already stored locally. Do not upload TSR archives, analysis JSON, Excel reports, Service Tags, serial numbers, or hostnames to GitHub issues or pull requests.

## 1. Update the branch

Open PowerShell:

```powershell
cd "C:\Users\Kokul\Documents\Github\Dell-Firmware-Analyzer"
git fetch origin
git checkout feature/import-v2.1-source
git pull --ff-only
git rev-parse --short HEAD
```

Confirm the checked-out commit matches the latest commit shown for the branch before testing.

## 2. Prepare the Python environment

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

If the virtual environment already exists, activate it and install the requirements rather than recreating it.

## 3. Run automated tests locally

```powershell
python -m compileall -q .
python -m unittest discover -s tests -v
```

Expected: compilation succeeds and the full test suite reports `OK`.

## 4. Run the real TSR and catalog through the CLI

Replace the two example paths with the locations of the existing local TSR ZIP and Dell Lifecycle Controller catalog XML/XML.GZ:

```powershell
$Tsr = "D:\Dell\TSR\your-server-tsr.zip"
$Catalog = "D:\Dell\Catalog\Dell_Lifecycle_Catalog.xml.gz"
$Output = Join-Path (Get-Location) "reports\real-tsr-validation"

python main.py $Tsr --catalog $Catalog --output $Output
$LASTEXITCODE
```

Expected:
- The server model is identified from TSR metadata.
- Firmware inventory rows are parsed from the Redfish inventory.
- The local Dell catalog is parsed and its component count is displayed.
- An Excel compliance report and a JSON analysis report are created under the output directory.
- The process exits with code `0` when both TSR and catalog processing succeed.
- Candidate firmware remains research-only / Manual verification unless all compatibility evidence is established. DFA does not flash or install firmware.

The exact recommendation count can vary with the catalog and stricter matching rules. Do not treat a candidate count as a pass/fail criterion.

## 5. Inspect the generated report locally

Check these workbook sheets:
- `Server Summary`
- `Firmware Inventory`
- `Firmware Recommendations`
- `Parser Notes`

The recommendation sheet includes TSR source and related-resource references, sanitized hardware identity evidence, Dell catalog source and version field, and the supported-server evidence used for the match. BMC/Lifecycle Controller rows that resolve to the same iDRAC package appear as one recommendation with both inventory sources retained.

Compare the inventory against the server's iDRAC inventory. Pay particular attention to BIOS, iDRAC, PERC, Broadcom NICs, drives, and any devices whose TSR RelatedItem identity is incomplete. Confirm the Broadcom version format selects the correct Dell or Industry package family. A missing or ambiguous identity should remain unverified rather than receiving a guessed firmware match. `Already Current` applies only to a matched catalog entry; `Not found in catalog` is not evidence that a component is up to date.

Confirm that the Excel and JSON files contain the expected local data. Keep these outputs private because they can include Service Tags, serial numbers, hostnames, and hardware inventory.

## 6. Optional browser UI smoke test

```powershell
python -m streamlit run app.py
```

Open `http://localhost:8501`, upload the TSR locally, select the local catalog path in the sidebar, and confirm inventory and candidate assessment render. Check that the inventory CSV, recommendations CSV, and analysis JSON download buttons work. Do not share the downloaded files publicly.

## Report back

Share only:
- the short commit SHA tested;
- whether unit tests passed;
- CLI exit code;
- whether the four Excel sheets were created;
- any sanitized error text.

Do not send the TSR, Service Tag, hostname, serial numbers, or generated reports. If there is an error, include the relevant sanitized console message and the step where it occurred.
