import io
import json
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from pathlib import Path

from modules.tsr_parser import parse_tsr


class TSRParserTests(unittest.TestCase):
    def _make_tsr(self, include_firmware=True, prepend_unrelated_zip=False, unrelated_entry_count=1):
        redfish = io.BytesIO()
        with tarfile.open(fileobj=redfish, mode="w:gz") as tf:
            objects = {
                "redfish/v1/Systems/System.Embedded.1/Storage/RAID.Integrated.1-1/index.json": {
                    "@odata.id": "/redfish/v1/Systems/System.Embedded.1/Storage/RAID.Integrated.1-1",
                    "Id": "RAID.Integrated.1-1", "Name": "PERC H965i Front",
                    "Manufacturer": "Dell", "Model": "PERC H965i Front", "FQDD": "RAID.Integrated.1-1"
                },
                "redfish/v1/UpdateService/FirmwareInventory/Installed-1/index.json": {
                    "Id": "Installed-1", "Name": "RAID.SL Firmware Inventory",
                    "Version": "8.14.0.0.18-14",
                    "RelatedItem": [{"@odata.id": "/redfish/v1/Systems/System.Embedded.1/Storage/RAID.Integrated.1-1"}]
                } if include_firmware else {}
            }
            for name, obj in objects.items():
                data = json.dumps(obj).encode()
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("tsr/metadata.json", json.dumps({
                "Model": "PowerEdge R570", "ServiceTag": "SANITIZED"
            }))
            z.writestr("tsr/hardware/sysinfo/inventory/redfishidracwalk.tar.gz", redfish.getvalue())
            z.writestr("tsr/hardware/sysinfo/inventory/sysinfo_DCIM_View.xml", """<CIM><INSTANCE CLASSNAME="DCIM_StorageView">
              <PROPERTY NAME="FQDD"><VALUE>RAID.Integrated.1-1</VALUE></PROPERTY>
              <PROPERTY NAME="PartNumber"><VALUE>0ABC12</VALUE></PROPERTY>
              <PROPERTY NAME="Revision"><VALUE>A01</VALUE></PROPERTY>
            </INSTANCE></CIM>""")
        outer = io.BytesIO()
        with zipfile.ZipFile(outer, "w", zipfile.ZIP_DEFLATED) as z:
            if prepend_unrelated_zip:
                unrelated = io.BytesIO()
                with zipfile.ZipFile(unrelated, "w", zipfile.ZIP_DEFLATED) as junk:
                    for index in range(unrelated_entry_count):
                        junk.writestr(f"readme-{index}.txt", "not a TSR archive")
                z.writestr("unrelated.zip", unrelated.getvalue())
            z.writestr("sample_tsr.zip", inner.getvalue())
        return outer.getvalue()

    def _make_cim_tsr(self):
        software_identity = """<CIM><MESSAGE><SIMPLEREQ><VALUE.NAMEDINSTANCE>
          <INSTANCE CLASSNAME="DCIM_SoftwareIdentity">
            <PROPERTY NAME="ElementName"><VALUE>Broadcom NetXtreme Ethernet (BCM5720) - AA:BB:CC:DD:EE:FF</VALUE></PROPERTY>
            <PROPERTY NAME="ComponentID"><VALUE>110420</VALUE></PROPERTY>
            <PROPERTY NAME="FQDD"><VALUE>NIC.Embedded.1-1-1</VALUE></PROPERTY>
            <PROPERTY NAME="VendorID"><VALUE>14E4</VALUE></PROPERTY>
            <PROPERTY NAME="DeviceID"><VALUE>165F</VALUE></PROPERTY>
            <PROPERTY NAME="SubVendorID"><VALUE>1028</VALUE></PROPERTY>
            <PROPERTY NAME="VersionString"><VALUE>23.11.4</VALUE></PROPERTY>
            <PROPERTY NAME="Status"><VALUE>Installed</VALUE></PROPERTY>
            <PROPERTY NAME="Updateable"><VALUE>1</VALUE></PROPERTY>
          </INSTANCE>
          <INSTANCE CLASSNAME="DCIM_SoftwareIdentity">
            <PROPERTY NAME="ElementName"><VALUE>BIOS</VALUE></PROPERTY>
            <PROPERTY NAME="ComponentID"><VALUE>15987</VALUE></PROPERTY>
            <PROPERTY NAME="FQDD"><VALUE>BIOS.Setup.1-1</VALUE></PROPERTY>
            <PROPERTY NAME="VersionString"><VALUE>2.10.1</VALUE></PROPERTY>
            <PROPERTY NAME="Status"><VALUE>Available</VALUE></PROPERTY>
          </INSTANCE>
        </VALUE.NAMEDINSTANCE></SIMPLEREQ></MESSAGE></CIM>"""
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("tsr/metadata.json", json.dumps({"Model": "PowerEdge R660xs"}))
            archive.writestr("tsr/hardware/sysinfo/inventory/sysinfo_DCIM_SoftwareIdentity.xml", software_identity)
            archive.writestr("tsr/hardware/sysinfo/inventory/sysinfo_DCIM_View.xml", """<CIM><MESSAGE><SIMPLEREQ><VALUE.NAMEDINSTANCE>
              <INSTANCE CLASSNAME="DCIM_NICView">
                <PROPERTY NAME="FQDD"><VALUE>NIC.Embedded.1-1-1</VALUE></PROPERTY>
                <PROPERTY NAME="ProductName"><VALUE>Broadcom NetXtreme Ethernet (BCM5720) - AA:BB:CC:DD:EE:FF</VALUE></PROPERTY>
                <PROPERTY NAME="PartNumber"><VALUE>0VJWVJ</VALUE></PROPERTY>
              </INSTANCE>
              <INSTANCE CLASSNAME="DCIM_PCIDeviceView">
                <PROPERTY NAME="FQDD"><VALUE>NIC.Embedded.1-1-1</VALUE></PROPERTY>
                <PROPERTY NAME="Description"><VALUE>NetXtreme BCM5720 Gigabit Ethernet PCIe</VALUE></PROPERTY>
              </INSTANCE>
            </VALUE.NAMEDINSTANCE></SIMPLEREQ></MESSAGE></CIM>""")
        outer = io.BytesIO()
        with zipfile.ZipFile(outer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("sample_tsr.zip", inner.getvalue())
        return outer.getvalue()

    def test_nested_tsr_extracts_metadata_firmware_and_related_hardware(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sample.zip"
            path.write_bytes(self._make_tsr())
            metadata, rows, warnings = parse_tsr(path)
        self.assertEqual(metadata["Model"], "PowerEdge R570")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Inventory State"], "Installed")
        self.assertEqual(rows[0]["Hardware Model"], "PERC H965i Front")
        identity = json.loads(rows[0]["Hardware Identity"])[0]
        self.assertEqual(identity["PartNumber"], "0ABC12")
        self.assertEqual(rows[0]["Hardware Part Number"], "0ABC12")
        self.assertEqual(rows[0]["Version"], "8.14.0.0.18-14")
        self.assertEqual(warnings, [])

    def test_cim_software_identity_fallback_extracts_installed_and_available_records(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sample.zip"
            path.write_bytes(self._make_cim_tsr())
            metadata, rows, warnings = parse_tsr(path)
        installed = next(row for row in rows if row["Inventory State"] == "Installed")
        available = next(row for row in rows if row["Inventory State"] == "Available")
        self.assertEqual(metadata["Model"], "PowerEdge R660xs")
        self.assertEqual(len(rows), 2)
        self.assertEqual(installed["Version"], "23.11.4")
        self.assertEqual(installed["Hardware Manufacturer"], "Broadcom")
        self.assertEqual(installed["Hardware Model"], "BCM5720")
        evidence = json.loads(installed["Hardware Identity"])[0]
        self.assertEqual(evidence["DeviceID"], "165F")
        self.assertEqual(evidence["SubVendorID"], "1028")
        self.assertEqual(evidence["PartNumber"], "0VJWVJ")
        self.assertEqual(evidence["Model"], "NetXtreme BCM5720 Gigabit Ethernet PCIe")
        self.assertEqual(evidence["Description"], "NetXtreme BCM5720 Gigabit Ethernet PCIe")
        self.assertNotIn("AA:BB:CC:DD:EE:FF", json.dumps(evidence))
        self.assertNotIn("AA:BB:CC:DD:EE:FF", json.dumps(installed))
        self.assertEqual(available["Component"], "BIOS")
        self.assertTrue(any("CIM SoftwareIdentity fallback was used" in warning for warning in warnings))

    def test_cim_software_identity_size_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sample.zip"
            path.write_bytes(self._make_cim_tsr())
            with patch("modules.tsr_parser.MAX_CIM_XML_SIZE", 1):
                with self.assertRaisesRegex(ValueError, "CIM (?:DCIM_View|SoftwareIdentity) XML exceeds"):
                    parse_tsr(path)


    def test_skips_unrelated_nested_zip_and_finds_tsr_archive(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sample.zip"
            path.write_bytes(self._make_tsr(prepend_unrelated_zip=True))
            metadata, rows, warnings = parse_tsr(path)
        self.assertEqual(metadata["Model"], "PowerEdge R570")
        self.assertEqual(len(rows), 1)
        self.assertEqual(warnings, [])

    def test_skips_nested_zip_exceeding_entry_limit_and_continues(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sample.zip"
            path.write_bytes(self._make_tsr(
                prepend_unrelated_zip=True, unrelated_entry_count=4
            ))
            with patch("modules.tsr_parser.MAX_ZIP_ENTRIES", 3):
                metadata, rows, warnings = parse_tsr(path)
        self.assertEqual(metadata["Model"], "PowerEdge R570")
        self.assertEqual(len(rows), 1)
        self.assertTrue(any("Skipped nested archive unrelated.zip" in w for w in warnings))

    def test_missing_firmware_inventory_returns_warning(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sample.zip"
            path.write_bytes(self._make_tsr(include_firmware=False))
            metadata, rows, warnings = parse_tsr(path)
        self.assertEqual(rows, [])
        self.assertTrue(any("No Redfish FirmwareInventory" in w for w in warnings))


    def test_outer_zip_entry_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sample.zip"
            path.write_bytes(self._make_tsr())
            with patch("modules.tsr_parser.MAX_ZIP_ENTRIES", 0):
                with self.assertRaisesRegex(ValueError, "Outer TSR ZIP contains too many entries"):
                    parse_tsr(path)

    def test_nested_zip_entry_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sample.zip"
            path.write_bytes(self._make_tsr())
            with patch("modules.tsr_parser.MAX_ZIP_ENTRIES", 1):
                with self.assertRaisesRegex(ValueError, "Nested TSR ZIP contains too many entries"):
                    parse_tsr(path)

    def test_redfish_archive_member_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sample.zip"
            path.write_bytes(self._make_tsr())
            with patch("modules.tsr_parser.MAX_TAR_MEMBERS", 1):
                with self.assertRaisesRegex(ValueError, "too many members"):
                    parse_tsr(path)

    def test_redfish_archive_declared_size_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sample.zip"
            path.write_bytes(self._make_tsr())
            with patch("modules.tsr_parser.MAX_TAR_TOTAL_SIZE", 1):
                with self.assertRaisesRegex(ValueError, "uncompressed-size limit"):
                    parse_tsr(path)

    def test_redfish_compressed_archive_size_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sample.zip"
            path.write_bytes(self._make_tsr())
            with patch("modules.tsr_parser.MAX_REDFISH_ARCHIVE_SIZE", 10):
                with self.assertRaisesRegex(ValueError, "compressed-size limit"):
                    parse_tsr(path)

    def test_metadata_json_size_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sample.zip"
            path.write_bytes(self._make_tsr())
            with patch("modules.tsr_parser.MAX_JSON_SIZE", 10):
                with self.assertRaisesRegex(ValueError, "metadata JSON exceeds"):
                    parse_tsr(path)

    def test_invalid_outer_zip_has_clear_error(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "bad.zip"
            path.write_bytes(b"not a zip")
            with self.assertRaisesRegex(ValueError, "valid TSR ZIP"):
                parse_tsr(path)


if __name__ == "__main__":
    unittest.main()
