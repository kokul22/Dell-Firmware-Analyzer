import unittest
from modules.firmware_engine import _model_supported, _identity_match, _ver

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

    def test_version_comparison_rejects_non_numeric(self):
        self.assertEqual(_ver("1.2.3"),(1,2,3))
        self.assertIsNone(_ver("DZ04"))
        self.assertIsNone(_ver("8.14.0.0.18-14"))

if __name__=="__main__": unittest.main()
