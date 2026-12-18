from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import pandas as pd
from modules.tsr_parser import parse_tsr

def analyze(tsr: Path, outdir: Path) -> Path:
    metadata, rows, warnings = parse_tsr(tsr)
    outdir.mkdir(parents=True, exist_ok=True)
    base = tsr.stem
    report = outdir / f"{base}_firmware_inventory.xlsx"
    summary = pd.DataFrame([{
        "Manufacturer": metadata.get("Make", ""),
        "Model": metadata.get("Model", ""),
        "Service Tag": metadata.get("ServiceTag", ""),
        "Operating System": metadata.get("OSName", ""),
        "iDRAC Firmware": metadata.get("FirmwareVersion", ""),
        "Collection Date": metadata.get("CollectionDateTime", ""),
        "Hostname": metadata.get("HostName", ""),
        "System Generation": metadata.get("System Generation", ""),
        "Firmware records parsed": len(rows),
    }])
    with pd.ExcelWriter(report, engine="openpyxl") as writer:
        summary.to_excel(writer, sheet_name="Server Summary", index=False)
        pd.DataFrame(rows).to_excel(writer, sheet_name="Firmware Inventory", index=False)
        pd.DataFrame({"Warnings": warnings or ["None"]}).to_excel(writer, sheet_name="Parser Notes", index=False)
        for sheet in writer.book.worksheets:
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
            for col in sheet.columns:
                width = min(max(max(len(str(c.value or "")) for c in col) + 2, 12), 65)
                sheet.column_dimensions[col[0].column_letter].width = width
    (outdir / f"{base}_analysis.json").write_text(
        json.dumps({"metadata": metadata, "firmware_inventory": rows, "warnings": warnings}, indent=2),
        encoding="utf-8")
    print(f"Server: {metadata.get('Model', 'Unknown')} | Service Tag: {metadata.get('ServiceTag', 'Unknown')}")
    print(f"Firmware inventory records: {len(rows)}")
    print(f"Report: {report}")
    for warning in warnings:
        print(f"WARNING: {warning}")
    return report

def main() -> int:
    parser = argparse.ArgumentParser(description="Dell Firmware Analyzer - read-only TSR inventory")
    parser.add_argument("tsr", type=Path, help="Path to Dell TSR ZIP")
    parser.add_argument("-o", "--output", type=Path, default=Path("reports"))
    args = parser.parse_args()
    if not args.tsr.is_file():
        parser.error(f"TSR file not found: {args.tsr}")
    try:
        analyze(args.tsr, args.output)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
