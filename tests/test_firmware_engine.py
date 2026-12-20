import gzip
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from modules.firmware_engine import _model_supported, _identity_match, _ver, _date, _catalog_family, compare_firmware, parse_catalog, download_matched_packages, enrich_missing_package_hashes, _dell_support_package_sha256


class FakeDownloadResponse(io.BytesIO):
    def geturl(self):
        return "https://downloads.dell.com/FOLDER/package.exe"

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class FakeDellDetailsResponse(io.BytesIO):
    def geturl(self):
        return "https://www.dell.com/support/home/en-us/drivers/driversdetails?driverid=VTDD9"

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class FirmwareMatchingTests(unittest.TestCase):
    def setUp(self):
        _dell_support_package_sha256.cache_clear()

    def test_catalog_sha256_is_extracted(self):
        expected="a"*64
        xml=f'''<Catalog><SoftwareComponent packageID="X" path="FOLDER/file.exe">
        <Name>Firmware</Name><Cryptography><Hash algorithm="SHA256">{expected}</Hash></Cryptography>
        </SoftwareComponent></Catalog>'''
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"catalog.xml";path.write_text(xml,encoding="utf-8")
            _,items=parse_catalog(path)
        self.assertEqual(items[0]["sha256"],expected)

    def test_downloaded_package_must_match_dell_catalog_sha256(self):
        payload=b"signed Dell package bytes"
        expected=hashlib.sha256(payload).hexdigest()
        response=FakeDownloadResponse(payload)
        recommendation={"Download URL":"https://downloads.dell.com/FOLDER/package.exe","Package SHA256":expected}
        with tempfile.TemporaryDirectory() as td, patch("modules.firmware_engine.urllib.request.urlopen",return_value=response):
            result=download_matched_packages([recommendation],td)
            self.assertEqual(result[0]["status"],"Downloaded and SHA-256 verified")
            self.assertEqual(Path(result[0]["path"]).read_bytes(),payload)

    def test_download_prefers_hash_bearing_portal_evidence_for_duplicate_url(self):
        payload=b"signed Dell package bytes"
        expected=hashlib.sha256(payload).hexdigest()
        url="https://downloads.dell.com/FOLDER/package.exe"
        rows=[
            {"Download URL":url,"Download Source":"Dell Lifecycle Controller Catalog"},
            {"Download URL":url,"Package SHA256":expected,"Download Source":"Operator-verified Dell Support portal"},
        ]
        with tempfile.TemporaryDirectory() as td, patch("modules.firmware_engine.urllib.request.urlopen",return_value=FakeDownloadResponse(payload)):
            result=download_matched_packages(rows,td)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["source"],"Operator-verified Dell Support portal")
        self.assertEqual(result[0]["status"],"Downloaded and SHA-256 verified")

    def test_public_dell_details_lookup_uses_exact_filename_checksum(self):
        expected="de1d2479fafd400b8bb1cc3e0a25fc4297faeacf74677642a36fff9d611b3162"
        page=("<html><body><b>File Name:</b> BIOS_VTDD9_WN64_2.12.2.EXE "
              "File size: 43 MB SHA-256: "+expected+
              " <b>File Name:</b> BIOS_VTDD9_LN64_2.12.2.BIN "
              "SHA-256: "+"a"*64+"</body></html>").encode()
        row={"Package ID":"VTDD9","Download URL":"https://downloads.dell.com/FOLDER/BIOS_VTDD9_WN64_2.12.2.EXE"}
        with patch("modules.firmware_engine.urllib.request.urlopen",return_value=FakeDellDetailsResponse(page)):
            result=enrich_missing_package_hashes([row])
        self.assertEqual(result[0]["Package SHA256"],expected)
        self.assertEqual(result[0]["Package SHA256 Source"],"Dell Support public driver details")

    def test_public_dell_details_lookup_does_not_use_another_file_hash(self):
        page=("<html><body>File Name: BIOS_VTDD9_LN64_2.12.2.BIN "
              "SHA-256: "+"a"*64+"</body></html>").encode()
        row={"Package ID":"VTDD9","Download URL":"https://downloads.dell.com/FOLDER/BIOS_VTDD9_WN64_2.12.2.EXE"}
        with patch("modules.firmware_engine.urllib.request.urlopen",return_value=FakeDellDetailsResponse(page)):
            result=enrich_missing_package_hashes([row])
        self.assertNotIn("Package SHA256",result[0])

    def test_package_download_allows_dell_without_digest_but_rejects_other_hosts(self):
        rows=[
            {"Download URL":"https://downloads.dell.com/FOLDER/nohash.exe"},
            {"Download URL":"https://example.com/FOLDER/unknown.exe","Package SHA256":"a"*64},
        ]
        payload=b"Dell package without a published checksum"
        with tempfile.TemporaryDirectory() as td, patch("modules.firmware_engine.urllib.request.urlopen",return_value=FakeDownloadResponse(payload)):
            result=download_matched_packages(rows,td)
            self.assertEqual([row["status"] for row in result],["Downloaded; SHA-256 unavailable","Rejected"])
            self.assertEqual(Path(result[0]["path"]).read_bytes(),payload)
            self.assertEqual(result[0]["sha256"],hashlib.sha256(payload).hexdigest())

    def test_hash_mismatch_removes_partial_package(self):
        payload=b"wrong package contents"
        response=FakeDownloadResponse(payload)
        row={"Download URL":"https://downloads.dell.com/FOLDER/package.exe","Package SHA256":"0"*64}
        with tempfile.TemporaryDirectory() as td, patch("modules.firmware_engine.urllib.request.urlopen",return_value=response):
            result=download_matched_packages([row],td)
            self.assertEqual(result[0]["status"],"Failed verification/download")
            self.assertEqual(list(Path(td).iterdir()),[])

    def test_poweredge_model_alias(self):
        item={"supported_systems":["R570"]}
        self.assertTrue(_model_supported(item,"PowerEdge R570"))
        self.assertFalse(_model_supported(item,"PowerEdge R670"))

    def test_exact_hardware_model_required(self):
        candidate={"name":"PERC H965i Front Controller firmware","description":"Firmware for PERC H965i Front Controller"}
        self.assertTrue(_identity_match("RAID","PERC H965i Front","","DELL",candidate).startswith("Exact"))
        generic={"name":"PERC12 H965e Adapter RAID Controller firmware","description":"H965e Adapter"}
        self.assertEqual(_identity_match("RAID","PERC H965i Front","","DELL",generic),"Not established")

    def test_hardware_model_identifier_matches_package_without_slot_suffix(self):
        package={"name":"PERC H755 RAID Controller Firmware","component_type":"Firmware","category":"Storage"}
        self.assertTrue(_identity_match("PERC H755 Front","PERC H755 Front","","Dell",package).startswith("Exact hardware model identifier"))
        wrong={"name":"PERC H755N RAID Controller Firmware","component_type":"Firmware","category":"Storage"}
        self.assertEqual(_identity_match("PERC H755 Front","PERC H755 Front","","Dell",wrong),"Not established")

    def test_exact_part_number_required(self):
        candidate={"name":"NIC firmware","description":"Broadcom BCM957414-N225GI0S adapter"}
        self.assertTrue(_identity_match("NIC","Broadcom BCM57414","BCM957414-N225GI0S","Broadcom",candidate).startswith("Exact"))

    def test_supported_devices_metadata_can_establish_exact_drive_identity(self):
        row={"Inventory State":"Installed","Component":"Drive Firmware Inventory","Version":"1.0",
             "Hardware Identity":json.dumps([{"Manufacturer":"HGST","Model":"HUH721212ALE600"}])}
        package={"name":"HGST Drive Firmware Update","description":"Firmware update",
                 "supported_devices":"Model Number: HUH721212ALE600; Regulatory Model Number: ABC123",
                 "component_type":"Firmware","category":"Serial ATA","vendor_version":"2.0",
                 "path":"FOLDER/drive.exe","supported_systems":["R570"]}
        result=compare_firmware("PowerEdge R570",[row],{},[package])[0]
        self.assertEqual(result["Status"],"Manual verification")
        self.assertIn("HUH721212ALE600",result["Identity Assessment"])
        self.assertEqual(result["Catalog Supported Devices"],package["supported_devices"])
        self.assertTrue(result["Download URL"].endswith("FOLDER/drive.exe"))
        wrong=dict(package,supported_devices="Model Number: HUH721010ALE600")
        mismatch=compare_firmware("PowerEdge R570",[row],{},[wrong])[0]
        self.assertEqual(mismatch["Status"],"Manual verification")
        self.assertEqual(mismatch["Download URL"],"")

    def test_vendor_and_product_line_identity_matches_generic_network_package(self):
        candidate={"name":"Broadcom NetXtreme network device firmware (Dell)"}
        proof=_identity_match("NIC","NetXtreme BCM5720 Gigabit Ethernet PCIe","","Broadcom",candidate)
        self.assertTrue(proof.startswith("Exact vendor and hardware product-family match"))
        different_family={"name":"Broadcom NetXtreme-E Network Device Firmware (Dell)"}
        self.assertEqual(_identity_match("NIC","NetXtreme BCM5720 Gigabit Ethernet PCIe","","Broadcom",different_family),"Not established")

    def test_disk_bay_inventory_is_classified_as_drive(self):
        from modules.firmware_engine import _family
        self.assertEqual(_family("Disk 0 in Backplane 1 of RAID Controller in SL 5"),"Drive")
        self.assertEqual(_family("Power Supply.Slot.1"),"Power Supply")

    def test_dell_catalog_interface_categories_map_to_firmware_families(self):
        from modules.firmware_engine import _catalog_family
        for category in ("SAS Drive","Serial ATA","Express Flash PCIe SSD"):
            self.assertEqual(_catalog_family({"name":"Firmware package","category":category}),"Drive")
        self.assertEqual(_catalog_family({"name":"RAID firmware","category":"SAS RAID"}),"PERC/RAID")
        self.assertEqual(_catalog_family({"name":"Adapter firmware","category":"SAS Non-RAID"}),"SAS HBA")
        self.assertEqual(_catalog_family({"name":"Adapter firmware","category":"Fibre Channel"}),"Fibre Channel")
        self.assertEqual(_catalog_family({"name":"BOSS firmware","category":"BOSS"}),"BOSS")

    def test_passive_backplane_fqdd_selects_only_passive_backplane_package(self):
        row={"Inventory State":"Installed","Component":"Backplane.Firmware Firmware Inventory","Version":"1.50",
             "Hardware Identity":json.dumps([{"Manufacturer":"DELL","Model":"BP_PSV 0:1"}])}
        passive={"name":"Passive Backplane Firmware for 17th Generation PowerEdge 2U Servers","component_type":"Firmware",
                 "category":"Firmware","vendor_version":"1.92","path":"FOLDER/passive.exe","supported_systems":["R570"]}
        expander={"name":"SAS Expander Backplane Firmware for 17th Generation PowerEdge Servers","component_type":"Firmware",
                  "category":"Firmware","vendor_version":"1.22","path":"FOLDER/expander.exe","supported_systems":["R570"]}
        result=compare_firmware("PowerEdge R570",[row],{},[passive,expander])[0]
        self.assertEqual(result["Status"],"Manual verification")
        self.assertIn("passive backplane",result["Identity Assessment"].lower())
        self.assertTrue(result["Download URL"].endswith("FOLDER/passive.exe"))

    def test_unique_server_backplane_candidate_is_linked_but_ambiguous_candidates_are_not(self):
        row={"Inventory State":"Installed","Component":"Backplane 1","Version":"7.10",
             "Hardware Identity":json.dumps([{"Model":"Backplane 1","FQDD":"RAID.Backplane.Firmware.1"}])}
        package={"name":"Non-Expander Storage Backplane Firmware","component_type":"Firmware",
                 "category":"Firmware","vendor_version":"7.20","path":"FOLDER/backplane.exe",
                 "supported_systems":["R660xs"]}
        result=compare_firmware("PowerEdge R660xs",[row],{},[package])[0]
        self.assertEqual(result["Status"],"Manual verification")
        self.assertIn("verify physical subtype",result["Identity Assessment"])
        self.assertIn("does not identify the physical backplane subtype",result["Reason"])
        self.assertTrue(result["Download URL"].endswith("FOLDER/backplane.exe"))
        alternate=dict(package,name="SAS Expander Backplane Firmware",path="FOLDER/expander.exe")
        ambiguous=compare_firmware("PowerEdge R660xs",[row],{},[package,alternate])[0]
        self.assertEqual(ambiguous["Status"],"Manual verification")
        self.assertEqual(ambiguous["Download URL"],"")

    def test_broadcom_17g_industry_family_match_uses_server_applicability(self):
        row={"Inventory State":"Installed","Component":"NIC.Slot.Controller.0 Firmware Inventory","Version":"236.1.155.0",
             "Hardware Identity":json.dumps([{"Manufacturer":"Broadcom","Model":"Broadcom BCM57414 2x25G OCP Ethernet NIC","PartNumber":"BCM957414-N225GI0S"}])}
        package={"name":"Broadcom 5741X, 57502, 57608 Network Device Firmware (Industry) 23.8.1",
                 "description":"Broadcom network controller firmware","component_type":"Firmware","category":"Network",
                 "vendor_version":"238.1.191.0","package_id":"TEST1","path":"FOLDER/nic.exe","supported_systems":["R570"]}
        result=compare_firmware("PowerEdge R570",[row],{},[package])[0]
        self.assertEqual(result["Catalog Version Candidate"],"238.1.191.0")
        self.assertIn("BCM57414",result["Identity Assessment"])
        self.assertEqual(result["Status"],"Manual verification")
        self.assertTrue(result["Download URL"].endswith("FOLDER/nic.exe"))

    def test_broadcom_industry_identity_never_matches_dell_custom_package(self):
        row={"Inventory State":"Installed","Component":"NIC.Slot.Controller.0 Firmware Inventory","Version":"236.1.155.0",
             "Hardware Identity":json.dumps([{"Manufacturer":"Broadcom","Model":"Broadcom BCM57414 2x25G PCIe Ethernet NIC"}])}
        package={"name":"Broadcom NetXtreme-E Network Device Firmware (Dell) 23.8.1",
                 "description":"Broadcom network controller firmware","component_type":"Firmware","category":"Network",
                 "vendor_version":"38.11.91.00","package_id":"TEST2","path":"FOLDER/wrong-nic.exe","supported_systems":["R570"]}
        result=compare_firmware("PowerEdge R570",[row],{},[package])[0]
        self.assertEqual(result["Status"],"Manual verification")
        self.assertEqual(result["Download URL"],"")

    def test_broadcom_industry_match_uses_catalog_applicability_across_generations(self):
        row={"Inventory State":"Installed","Component":"NIC Firmware Inventory","Version":"236.1.155.0",
             "Hardware Identity":json.dumps([{"Manufacturer":"Broadcom","Model":"Broadcom BCM57414 PCIe NIC"}])}
        package={"name":"Broadcom 5741X Network Device Firmware (Industry)","component_type":"Firmware",
                 "category":"Network","vendor_version":"238.1.191.0","path":"FOLDER/nic.exe","supported_systems":["R750"]}
        result=compare_firmware("PowerEdge R750",[row],{},[package])[0]
        self.assertEqual(result["Status"],"Manual verification")
        self.assertTrue(result["Download URL"].endswith("FOLDER/nic.exe"))
        self.assertEqual(result["Catalog Server Applicability"],"R750")

    def test_idrac_and_bmc_duplicate_package_is_consolidated(self):
        rows=[{"Inventory State":"Installed","Component":"BMC Firmware Inventory","Version":"1.30.40.51","Hardware Identity":"[]","Source":"redfish/BMC.json"},
              {"Inventory State":"Installed","Component":"Lifecycle Controller Firmware Inventory","Version":"1.30.40.51","Hardware Identity":"[]","Source":"redfish/LC.json"}]
        package={"name":"iDRAC with Lifecycle Controller 1.30.65.51","component_type":"Firmware",
                 "category":"iDRAC with Lifecycle Controller","vendor_version":"1.30.65.51","package_id":"IDRAC1",
                 "path":"FOLDER/idrac.exe","supported_systems":["R570"]}
        result=compare_firmware("PowerEdge R570",rows,{},[package])
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["Component"],"iDRAC/BMC Firmware Inventory")
        self.assertEqual(result[0]["Duplicate Inventory Records Consolidated"],2)
        self.assertIn("redfish/BMC.json",result[0]["TSR Source"])
        self.assertIn("redfish/LC.json",result[0]["TSR Source"])

    def test_recommendation_includes_sanitized_tsr_and_catalog_provenance(self):
        row={"Inventory State":"Installed","Component":"RAID.SL Firmware Inventory","Version":"8.14.0.0.18-14",
             "Hardware Identity":json.dumps([{"Manufacturer":"DELL","Model":"PERC H965i Front","SerialNumber":"SECRET-SERIAL"}]),
             "Source":"redfish/FirmwareInventory/Installed-1/index.json","Related Hardware":"/redfish/v1/Systems/System.Embedded.1/Storage/RAID.Integrated.1"}
        package={"name":"PERC H965i Front Controller firmware","description":"PERC H965i Front","component_type":"Firmware",
                 "category":"Storage","vendor_version":"8.19.0.0.18-65","package_id":"PERC1","release_id":"PERC1",
                 "path":"FOLDER/perc.exe","supported_systems":["PowerEdge R570"]}
        result=compare_firmware("PowerEdge R570",[row],{},[package])[0]
        self.assertEqual(result["TSR Source"],row["Source"])
        self.assertEqual(result["TSR Related Hardware"],row["Related Hardware"])
        self.assertNotIn("SECRET-SERIAL",result["TSR Hardware Identity Evidence"])
        self.assertEqual(result["Catalog Source"],"Dell Lifecycle Controller Catalog")
        self.assertEqual(result["Catalog Server Applicability"],"PowerEdge R570")
        self.assertEqual(result["Catalog Version Field"],"VendorVersion")

    def test_non_firmware_inventory_entries_are_not_applicable(self):
        rows=[{"Inventory State":"Installed","Component":"Diagnostics, version 4303A57 Firmware Inventory","Version":"4303A57"},
              {"Inventory State":"Installed","Component":"Dell iDRAC Service Module Embedded Package v5.4.0.0, A00","Version":"5.4.0.0"}]
        results=compare_firmware("PowerEdge R660xs",rows,{},[])
        self.assertEqual([result["Status"] for result in results],["Not applicable","Not applicable"])
        self.assertEqual([result["Download URL"] for result in results],["",""])

    def test_version_comparison_supports_numeric_dell_suffix(self):
        self.assertEqual(_ver("1.2.3"),(1,2,3))
        self.assertEqual(_ver("8.14.0.0.18-14"),(8,14,0,0,18,14))
        self.assertIsNone(_ver("DZ04"))
        self.assertIsNone(_ver("SBSA"))

    def test_numeric_versions_ignore_trailing_zero_components(self):
        self.assertEqual(_ver("1.2"), _ver("1.2.0"))
        self.assertEqual(_ver("8.14.0.0.18-14"), (8, 14, 0, 0, 18, 14))

    def test_catalog_dates_are_normalized_to_utc(self):
        from datetime import timezone
        self.assertEqual(_date("2025-01-01").tzinfo, timezone.utc)
        self.assertLess(_date("2025-01-01"), _date("2025-01-02T00:00:00Z"))

    def test_candidate_sort_handles_date_only_and_missing_release_dates(self):
        row={"Inventory State":"Installed","Component":"RAID.SL Firmware Inventory","Version":"8.14.0.0.18-14",
             "Hardware Identity":json.dumps([{"Manufacturer":"DELL","Model":"PERC H965i Front"}])}
        dated={"name":"PERC H965i Front Controller firmware","description":"PERC H965i Front",
               "component_type":"Firmware","category":"Storage","vendor_version":"8.19.0.0.18-65",
               "path":"FOLDER/dated.exe","supported_systems":["R570"],"release_date":"2025-01-01"}
        undated=dict(dated, name="PERC H965i Front Controller firmware alternate", path="FOLDER/undated.exe", release_date="")
        result=compare_firmware("PowerEdge R570",[row],{},[dated,undated])[0]
        self.assertEqual(result["Status"],"Manual verification")
        self.assertTrue(result["Package"].startswith("PERC H965i Front"))

    def test_equal_drive_version_is_already_current_without_download(self):
        row={"Inventory State":"Installed","Component":"Drive Firmware Inventory","Version":"SBSA",
             "Hardware Identity":json.dumps([{"Manufacturer":"SEAGATE","Model":"BL2400MM0159","PartNumber":"TH-01D0F5-SGT00-64H-008R-A03"}])}
        package={"name":"Seagate SBSA for model BL2400MM0159","description":"BL2400MM0159","component_type":"Firmware","category":"Storage","vendor_version":"SBSA",
                 "path":"FOLDER/example.exe","supported_systems":["R570"],"release_date":"2025-04-14"}
        result=compare_firmware("PowerEdge R570",[row],{},[package])[0]
        self.assertEqual(result["Status"],"Already Current")
        self.assertEqual(result["Download URL"],"")

    def test_newer_perc_candidate_stays_manual_and_is_exact_model(self):
        row={"Inventory State":"Installed","Component":"RAID.SL Firmware Inventory","Version":"8.14.0.0.18-14",
             "Hardware Identity":json.dumps([{"Manufacturer":"DELL","Model":"PERC H965i Front"}])}
        package={"name":"PERC H965i Front Controller firmware","description":"PERC H965i Front","component_type":"Firmware","category":"Storage",
                 "vendor_version":"8.19.0.0.18-65","path":"FOLDER/perc.exe","supported_systems":["R570"]}
        wrong={"name":"PERC H965e Adapter firmware","description":"PERC H965e Adapter","component_type":"Firmware","category":"Storage",
               "vendor_version":"9.0.0.0","path":"FOLDER/wrong.exe","supported_systems":["R570"]}
        result=compare_firmware("PowerEdge R570",[row],{},[package,wrong])[0]
        self.assertEqual(result["Status"],"Manual verification")
        self.assertEqual(result["Catalog Version Candidate"],"8.19.0.0.18-65")
        self.assertIn("PERC H965i Front",result["Identity Assessment"])
        self.assertTrue(result["Download URL"].endswith("FOLDER/perc.exe"))


    def test_tpm_prerequisite_text_cannot_match_bios(self):
        tpm={"name":"Dell PowerEdge 17G Trusted Platform Module 2.0 Firmware 7.2.4.1",
             "description":"TPM firmware. BIOS version 1.0 or later",
             "component_type":"Firmware","category":"Security","vendor_version":"7.2.4.1",
             "path":"FOLDER/tpm.exe","supported_systems":["R570"]}
        self.assertEqual(_catalog_family(tpm),"TPM")
        row={"Inventory State":"Installed","Component":"BIOS Firmware Inventory","Version":"1.9.5","Hardware Identity":"[]"}
        result=compare_firmware("PowerEdge R570",[row],{},[tpm])[0]
        self.assertEqual(result["Status"],"Not found in catalog")
        self.assertEqual(result["Download URL"],"")

    def test_tpm_candidate_requires_matching_server_and_stays_manual(self):
        package={"name":"Dell PowerEdge Trusted Platform Module 2.0 Firmware",
                 "description":"TPM firmware","component_type":"Firmware","category":"Security",
                 "vendor_version":"7.2.4.1","path":"FOLDER/tpm.exe","supported_systems":["R570"]}
        row={"Inventory State":"Installed","Component":"TPM Firmware Inventory","Version":"7.1.0.0","Hardware Identity":"[]"}
        result=compare_firmware("PowerEdge R570",[row],{},[package])[0]
        self.assertEqual(result["Status"],"Manual verification")
        self.assertTrue(result["Download URL"].endswith("FOLDER/tpm.exe"))
        wrong=compare_firmware("PowerEdge R660xs",[row],{},[package])[0]
        self.assertEqual(wrong["Status"],"Not found in catalog")
        self.assertEqual(wrong["Download URL"],"")

    def test_connectivity_client_is_not_a_firmware_candidate(self):
        row={"Inventory State":"Installed","Component":"Dell Connectivity Client","Version":"1.2.3"}
        result=compare_firmware("PowerEdge R660xs",[row],{},[])[0]
        self.assertEqual(result["Status"],"Not applicable")
        self.assertEqual(result["Download URL"],"")

    def test_driver_pack_cannot_match_idrac(self):
        driver={"name":"Dell OS Driver Pack",
                "description":"OS Driver Pack for PowerEdge 17G servers. Contains applicable storage drivers.",
                "component_type":"Application","category":"Drivers for OS Deployment",
                "vendor_version":"26.10.01","path":"FOLDER/driverpack.exe","supported_systems":["R570"]}
        self.assertIsNone(_catalog_family(driver))
        row={"Inventory State":"Installed","Component":"BMC Firmware Inventory","Version":"1.30.40.51",
             "Hardware Identity":json.dumps([{"Model":"17G Monolithic","PartNumber":"0GVY91"}])}
        result=compare_firmware("PowerEdge R570",[row],{},[driver])[0]
        self.assertEqual(result["Status"],"Not found in catalog")
        self.assertEqual(result["Download URL"],"")

    def test_idrac_service_module_is_not_idrac_firmware(self):
        ism={"name":"Dell EMC iDRAC Service Module Installer for OS DUP, v6.2.0.0",
             "description":"iDRAC Service Module integrates OS features with iDRAC.",
             "component_type":"Application","category":"Systems Management",
             "vendor_version":"6.2.0.0","path":"FOLDER/ism.exe","supported_systems":["R570"]}
        self.assertIsNone(_catalog_family(ism))

    def test_real_idrac_firmware_metadata_classifies_as_idrac(self):
        item={"name":"iDRAC 1.30.65.51","description":"iDRAC 1.30.65.51",
              "component_type":"Firmware","category":"iDRAC with Lifecycle Controller",
              "vendor_version":"1.30.65.51","path":"FOLDER/idrac.exe","supported_systems":["R570"]}
        self.assertEqual(_catalog_family(item),"iDRAC")

    def test_bios_uses_explicit_server_applicability(self):
        row={"Inventory State":"Installed","Component":"BIOS Firmware Inventory","Version":"1.9.5","Hardware Identity":"[]"}
        package={"name":"Dell Server PowerEdge BIOS update","description":"BIOS for PowerEdge R570","component_type":"Firmware","category":"BIOS","vendor_version":"1.10.5",
                 "path":"FOLDER/bios.exe","supported_systems":["R570"]}
        result=compare_firmware("PowerEdge R570",[row],{},[package])[0]
        self.assertEqual(result["Identity Assessment"],"Server model + component-family applicability match")
        self.assertEqual(result["Status"],"Manual verification")

    def test_bios_candidate_uses_dell_version_when_vendor_version_missing(self):
        row={"Inventory State":"Installed","Component":"BIOS Firmware Inventory","Version":"1.9.5","Hardware Identity":"[]"}
        package={"name":"Dell Server PowerEdge BIOS update","description":"BIOS for PowerEdge R570",
                 "component_type":"BIOS","category":"BIOS","dell_version":"1.10.5",
                 "path":"FOLDER/bios.exe","supported_systems":["PowerEdge R570"]}
        result=compare_firmware("PowerEdge R570",[row],{},[package])[0]
        self.assertEqual(result["Catalog Version Candidate"],"1.10.5")
        self.assertEqual(result["Identity Assessment"],"Server model + component-family applicability match")
        self.assertEqual(result["Status"],"Manual verification")
        self.assertTrue(result["Download URL"].endswith("FOLDER/bios.exe"))

    def test_catalog_file_size_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"catalog.xml"
            path.write_text("<Catalog/>",encoding="utf-8")
            with patch("modules.firmware_engine.MAX_CATALOG_BYTES",4):
                with self.assertRaisesRegex(ValueError,"compressed/file-size limit"):
                    parse_catalog(path)

    def test_catalog_decompressed_size_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"catalog.xml.gz"
            with gzip.open(path,"wb") as stream:
                stream.write(b"<Catalog>" + b" " * 256 + b"</Catalog>")
            with patch("modules.firmware_engine.MAX_CATALOG_UNCOMPRESSED_BYTES",64):
                with self.assertRaisesRegex(ValueError,"uncompressed-size limit"):
                    parse_catalog(path)


if __name__=="__main__":
    unittest.main()
