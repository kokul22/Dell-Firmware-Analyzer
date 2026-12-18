import json
import unittest
from modules.firmware_engine import _model_supported, _identity_match, _ver, compare_firmware


class FirmwareMatchingTests(unittest.TestCase):
    def test_poweredge_model_alias(self):
        item={"supported_systems":["R570"]}
        self.assertTrue(_model_supported(item,"PowerEdge R570"))
        self.assertFalse(_model_supported(item,"PowerEdge R670"))

    def test_exact_hardware_model_required(self):
        candidate={"name":"PERC H965i Front Controller firmware","description":"Firmware for PERC H965i Front Controller"}
        self.assertTrue(_identity_match("RAID","PERC H965i Front","","DELL",candidate).startswith("Exact"))
        generic={"name":"PERC12 H965e Adapter RAID Controller firmware","description":"H965e Adapter"}
        self.assertEqual(_identity_match("RAID","PERC H965i Front","","DELL",generic),"Not established")

    def test_exact_part_number_required(self):
        candidate={"name":"NIC firmware","description":"Broadcom BCM957414-N225GI0S adapter"}
        self.assertTrue(_identity_match("NIC","Broadcom BCM57414","BCM957414-N225GI0S","Broadcom",candidate).startswith("Exact"))

    def test_version_comparison_supports_numeric_dell_suffix(self):
        self.assertEqual(_ver("1.2.3"),(1,2,3))
        self.assertEqual(_ver("8.14.0.0.18-14"),(8,14,0,0,18,14))
        self.assertIsNone(_ver("DZ04"))
        self.assertIsNone(_ver("SBSA"))

    def test_equal_drive_version_is_already_current_without_download(self):
        row={"Inventory State":"Installed","Component":"Drive Firmware Inventory","Version":"SBSA",
             "Hardware Identity":json.dumps([{"Manufacturer":"SEAGATE","Model":"BL2400MM0159","PartNumber":"TH-01D0F5-SGT00-64H-008R-A03"}])}
        package={"name":"Seagate SBSA for model BL2400MM0159","description":"BL2400MM0159","vendor_version":"SBSA",
                 "path":"FOLDER/example.exe","supported_systems":["R570"],"release_date":"2025-04-14"}
        result=compare_firmware("PowerEdge R570",[row],{},[package])[0]
        self.assertEqual(result["Status"],"Already Current")
        self.assertEqual(result["Download URL"],"")

    def test_newer_perc_candidate_stays_manual_and_is_exact_model(self):
        row={"Inventory State":"Installed","Component":"RAID.SL Firmware Inventory","Version":"8.14.0.0.18-14",
             "Hardware Identity":json.dumps([{"Manufacturer":"DELL","Model":"PERC H965i Front"}])}
        package={"name":"PERC H965i Front Controller firmware","description":"PERC H965i Front",
                 "vendor_version":"8.19.0.0.18-65","path":"FOLDER/perc.exe","supported_systems":["R570"]}
        wrong={"name":"PERC H965e Adapter firmware","description":"PERC H965e Adapter",
               "vendor_version":"9.0.0.0","path":"FOLDER/wrong.exe","supported_systems":["R570"]}
        result=compare_firmware("PowerEdge R570",[row],{},[package,wrong])[0]
        self.assertEqual(result["Status"],"Manual verification")
        self.assertEqual(result["Catalog Version Candidate"],"8.19.0.0.18-65")
        self.assertIn("PERC H965i Front",result["Identity Assessment"])
        self.assertTrue(result["Download URL"].endswith("FOLDER/perc.exe"))

    def test_bios_uses_explicit_server_applicability(self):
        row={"Inventory State":"Installed","Component":"BIOS Firmware Inventory","Version":"1.9.5","Hardware Identity":"[]"}
        package={"name":"Dell BIOS update","description":"BIOS for PowerEdge R570","vendor_version":"1.10.5",
                 "path":"FOLDER/bios.exe","supported_systems":["R570"]}
        result=compare_firmware("PowerEdge R570",[row],{},[package])[0]
        self.assertEqual(result["Identity Assessment"],"Server model + component-family applicability match")
        self.assertEqual(result["Status"],"Manual verification")


if __name__=="__main__":
    unittest.main()
