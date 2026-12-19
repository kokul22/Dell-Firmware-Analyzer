import gzip
import io
import json
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook
from main import analyze


class CLIPipelineTests(unittest.TestCase):
    def _make_tsr(self, root):
        redfish = io.BytesIO()
        with tarfile.open(fileobj=redfish, mode="w:gz") as archive:
            objects = {
                "redfish/v1/Systems/System.Embedded.1/Storage/RAID.Integrated.1-1/index.json": {
                    "@odata.id": "/redfish/v1/Systems/System.Embedded.1/Storage/RAID.Integrated.1-1",
                    "Id": "RAID.Integrated.1-1", "Name": "PERC H965i Front",
                    "Manufacturer": "Dell", "Model": "PERC H965i Front"
                },
                "redfish/v1/UpdateService/FirmwareInventory/Installed-1/index.json": {
                    "Id": "Installed-1", "Name": "=HYPERLINK(\\\"https://example.invalid\\\",\\\"click\\\")",
                    "Version": "8.14.0.0.18-14",
                    "RelatedItem": [{"@odata.id": "/redfish/v1/Systems/System.Embedded.1/Storage/RAID.Integrated.1-1"}]
                }
            }
            for name, obj in objects.items():
                data = json.dumps(obj).encode("utf-8")
                info = tarfile.TarInfo(name)
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("tsr/metadata.json", json.dumps({
                "Make": "Dell Inc.", "Model": "PowerEdge R570",
                "ServiceTag": "SANITIZED", "OSName": "Test OS",
                "HostName": "synthetic-host"
            }))
            archive.writestr("tsr/hardware/sysinfo/inventory/redfishidracwalk.tar.gz", redfish.getvalue())
        outer = root / "synthetic_tsr.zip"
        with zipfile.ZipFile(outer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("synthetic_tsr.zip", inner.getvalue())
        return outer

    def _make_catalog(self, root):
        xml = b'''<?xml version="1.0" encoding="UTF-8"?>
<Catalog version="test-1" baseLocation="downloads.dell.com">
  <SoftwareComponent vendorVersion="1.0.0" path="FOLDER/test.exe">
    <Name>Dell Test Firmware</Name><Description>Synthetic test package</Description>
    <ComponentType>Firmware</ComponentType><Category>Storage</Category>
    <SupportedSystems><Display>PowerEdge R570</Display></SupportedSystems>
  </SoftwareComponent>
</Catalog>'''
        path = root / "catalog.xml.gz"
        with path.open("wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb") as compressed:
                compressed.write(xml)
        return path

    def test_inventory_only_report_keeps_empty_recommendations_sheet(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tsr = self._make_tsr(root)
            report = analyze(tsr, root / "reports")
            workbook = load_workbook(report, read_only=True)
            self.assertEqual(workbook.sheetnames, [
                "Server Summary", "Firmware Inventory",
                "Firmware Recommendations", "Parser Notes"
            ])
            sheet = workbook["Firmware Recommendations"]
            self.assertEqual(sheet.max_row, 1)
            self.assertIn("Component", [cell.value for cell in next(sheet.iter_rows())])
            workbook.close()

    def test_cli_returns_nonzero_when_catalog_processing_fails_but_keeps_report(self):
        from unittest.mock import patch
        import sys
        from main import main

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tsr = self._make_tsr(root)
            catalog = root / "invalid-catalog.xml"
            catalog.write_text("<Catalog", encoding="utf-8")
            output = root / "reports"
            with patch.object(sys, "argv", [
                "main.py", str(tsr), "--catalog", str(catalog),
                "--output", str(output)
            ]):
                self.assertEqual(main(), 2)
            self.assertTrue((output / "synthetic_tsr_firmware_compliance.xlsx").is_file())
            payload = json.loads((output / "synthetic_tsr_analysis.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["catalog"]["status"], "failed")

    def test_cli_returns_zero_when_catalog_processing_succeeds(self):
        import sys
        from unittest.mock import patch
        from main import main

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tsr = self._make_tsr(root)
            catalog = self._make_catalog(root)
            output = root / "reports"
            with patch.object(sys, "argv", [
                "main.py", str(tsr), "--catalog", str(catalog),
                "--output", str(output)
            ]):
                self.assertEqual(main(), 0)
            payload = json.loads((output / "synthetic_tsr_analysis.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["catalog"]["status"], "parsed")

    def test_analyze_creates_excel_and_json_from_tsr_and_catalog(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tsr = self._make_tsr(root)
            catalog = self._make_catalog(root)
            outdir = root / "reports"
            report = analyze(tsr, outdir, catalog_path=catalog)
            json_report = outdir / "synthetic_tsr_analysis.json"
            self.assertTrue(report.is_file())
            self.assertTrue(json_report.is_file())
            payload = json.loads(json_report.read_text(encoding="utf-8"))
            self.assertEqual(payload["catalog"]["status"], "parsed")
            self.assertEqual(payload["catalog"]["catalog_components"], 1)
            self.assertEqual(payload["metadata"]["ServiceTag"], "SANITIZED")
            workbook = load_workbook(report, read_only=True)
            self.assertEqual(workbook.sheetnames, ["Server Summary", "Firmware Inventory", "Firmware Recommendations", "Parser Notes"])
            workbook.close()

    def test_provenance_is_exported_to_json_and_excel_recommendations(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);catalog=root/"catalog.xml";catalog.write_text("<Catalog/>",encoding="utf-8")
            tsr=root/"synthetic.zip"
            recommendation={"Component":"RAID.SL Firmware Inventory","Status":"Manual verification",
                            "TSR Source":"redfish/FirmwareInventory/Installed-1/index.json",
                            "TSR Related Hardware":"/redfish/v1/Systems/System.Embedded.1/Storage/RAID.Integrated.1",
                            "TSR Hardware Identity Evidence":"[]","Catalog Source":"Dell Lifecycle Controller Catalog",
                            "Catalog Version Field":"VendorVersion","Catalog Server Applicability":"R570",
                            "Catalog Supported Devices":"Model Number: HUH721212ALE600"}
            with patch("main.parse_tsr",return_value=({"Model":"PowerEdge R570"},[],[])), \
                 patch("main.parse_catalog",return_value=({"version":"test-1"},[])), \
                 patch("main.compare_firmware",return_value=[recommendation]):
                report=analyze(tsr,root/"reports",catalog_path=catalog)
            payload=json.loads((root/"reports"/"synthetic_analysis.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["firmware_recommendations"][0]["TSR Source"],recommendation["TSR Source"])
            self.assertEqual(payload["catalog"]["source"],"Dell Lifecycle Controller Catalog")
            workbook=load_workbook(report,read_only=True)
            headers=[cell.value for cell in next(workbook["Firmware Recommendations"].iter_rows())]
            self.assertIn("TSR Source",headers)
            self.assertIn("Catalog Source",headers)
            self.assertIn("Catalog Supported Devices",headers)
            workbook.close()


if __name__ == "__main__":
    unittest.main()
