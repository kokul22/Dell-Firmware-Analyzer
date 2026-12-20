# Windows client validation

Use a real TSR on a Windows client PC. DFA downloads or refreshes the Dell catalog itself. TSR archives and generated reports can contain Service Tags, serial numbers, hostnames, and configuration; keep them private and do not attach them to GitHub issues or pull requests.

## Launch the app

Install Python 3.12, 3.13, or 3.14, then double-click `run_web.bat` in File Explorer. The launcher creates a local virtual environment, installs Python dependencies, and opens the browser UI. The first launch requires internet access.

Alternatively, from PowerShell:

```powershell
cd "C:\Path\To\Dell-Firmware-Analyzer"
.\run_web.bat
```

## Analyze a real server

1. Open `http://localhost:8501`.
2. Upload the TSR ZIP from the client PC.
3. Check that the detected server model and firmware inventory look correct.
4. Let DFA retrieve the current Dell Lifecycle Controller catalog and display recommendations.
5. Select **Download and verify matched Dell packages** to retrieve exact update candidates.
6. Confirm each retrieved file reports **Downloaded and SHA-256 verified**. Files are saved under `downloads/<server-model>/`.
7. Download and inspect the inventory CSV, recommendations CSV, and analysis JSON locally.

The downloader accepts only HTTPS package URLs from `downloads.dell.com`. DFA uses the catalog SHA-256 when available, then checks Dell's public driver-details page for a matching checksum by package ID and exact filename. It removes partial or mismatched files. Candidates without a Dell checksum are skipped; this does not mean no update exists. DFA does not execute or install firmware.

## Optional CLI validation

```powershell
$Tsr = "D:\Dell\TSR\your-server-tsr.zip"
$Output = Join-Path (Get-Location) "reports\real-tsr-validation"
python main.py $Tsr --refresh-catalog --output $Output
$LASTEXITCODE
```

Expected: exit code `0`; an Excel report and JSON report are created. The workbook contains `Server Summary`, `Firmware Inventory`, `Firmware Recommendations`, and `Parser Notes` sheets. A failed catalog fetch still preserves the inventory report and returns exit code `2`.

## Report results safely

Share only the short commit SHA, test result, CLI exit code, whether the workbook sheets were created, and sanitized error text. Do not share the TSR, Service Tag, hostname, serial numbers, or generated reports.
