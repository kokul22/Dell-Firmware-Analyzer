import unittest

from modules.dell_evidence import attach_dell_evidence, load_dell_evidence


class DellEvidenceTests(unittest.TestCase):
    def test_loads_and_normalizes_operator_evidence(self):
        evidence = load_dell_evidence({
            "schema_version": 1,
            "evidence": [{
                "component": "PERC H965i Front",
                "installed_version": "8.14.0.0.18-14",
                "package_name": "Dell PERC firmware",
                "package_version": "8.19.0.0.18-65",
                "supported_systems": ["PowerEdge R570"],
                "release_notes_url": "https://www.dell.com/support/home/en-in",
                "download_url": "https://downloads.dell.com/FOLDER/file.exe",
            }],
        })
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["source"], "Operator-verified Dell Support portal")

    def test_rejects_non_dell_or_non_https_urls(self):
        for url in ("http://www.dell.com/file", "https://example.com/file", "javascript:alert(1)"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                load_dell_evidence({
                    "schema_version": 1,
                    "evidence": [{"component": "BIOS", "installed_version": "1.0", "supported_systems": ["PowerEdge R570"], "download_url": url}],
                })

    def test_download_digest_requires_direct_dell_download_and_sha256(self):
        valid = {"schema_version": 1, "evidence": [{
            "component": "BIOS", "installed_version": "1.0",
            "supported_systems": ["PowerEdge R570"],
            "download_url": "https://downloads.dell.com/FOLDER/bios.exe",
            "package_sha256": "a" * 64,
        }]}
        self.assertEqual(load_dell_evidence(valid)[0]["package_sha256"], "a" * 64)
        for url, digest in (
            ("https://www.dell.com/support/file.exe", "a" * 64),
            ("https://downloads.dell.com/FOLDER/bios.exe", "not-a-hash"),
            ("", "a" * 64),
        ):
            invalid = {"schema_version": 1, "evidence": [{
                "component": "BIOS", "installed_version": "1.0",
                "supported_systems": ["PowerEdge R570"],
                "download_url": url, "package_sha256": digest,
            }]}
            with self.subTest(url=url, digest=digest), self.assertRaises(ValueError):
                load_dell_evidence(invalid)

    def test_accepts_json_text_and_rejects_unscoped_evidence(self):
        evidence = load_dell_evidence('{"schema_version":1,"evidence":[{"component":"BIOS","installed_version":"1.0","supported_systems":["PowerEdge R570"]}]}')
        self.assertEqual(evidence[0]["component"], "BIOS")
        with self.assertRaises(ValueError):
            load_dell_evidence({"schema_version": 1, "evidence": [{"component": "BIOS", "installed_version": "1.0"}]})

    def test_requires_supported_schema(self):
        with self.assertRaises(ValueError):
            load_dell_evidence({"schema_version": 2, "evidence": []})

    def test_attaches_exact_match_without_approving_update(self):
        recommendations = [{
            "Component": "PERC H965i Front",
            "Installed Version": "8.14.0.0.18-14",
            "Hardware Model": "PERC H965i Front",
            "Hardware Part Number": "",
            "Status": "Manual verification",
            "Reason": "Candidate needs review.",
        }]
        evidence = load_dell_evidence({
            "schema_version": 1,
            "evidence": [{
                "component": "PERC H965i Front",
                "installed_version": "8.14.0.0.18-14",
                "hardware_model": "PERC H965i Front",
                "package_version": "8.19.0.0.18-65",
                "download_url": "https://downloads.dell.com/FOLDER/perc.exe",
                "package_sha256": "a" * 64,
                "supported_systems": ["PowerEdge R570"],
                "verified_on": "2026-12-19",
            }],
        })
        result = attach_dell_evidence(recommendations, evidence, "PowerEdge R570")
        self.assertEqual(result[0]["Dell Portal Version"], "8.19.0.0.18-65")
        self.assertEqual(result[0]["Dell Portal SHA256"], "a" * 64)
        self.assertEqual(result[0]["Dell Portal Download"], "https://downloads.dell.com/FOLDER/perc.exe")
        self.assertEqual(result[0]["Status"], "Manual verification")
        self.assertEqual(
            result[0]["Dell Portal Assessment"],
            "Evidence attached - manual verification required",
        )

    def test_does_not_attach_evidence_for_other_server_or_installed_version(self):
        recommendations = [{
            "Component": "BIOS",
            "Installed Version": "1.9.5",
            "Status": "Not found in catalog",
        }]
        evidence = load_dell_evidence({
            "schema_version": 1,
            "evidence": [{
                "component": "BIOS",
                "installed_version": "1.9.5",
                "package_version": "1.10.5",
                "supported_systems": ["PowerEdge R760"],
            }],
        })
        result = attach_dell_evidence(recommendations, evidence, "PowerEdge R570")
        self.assertNotIn("Dell Portal Version", result[0])
        self.assertEqual(result[0]["Status"], "Not found in catalog")


if __name__ == "__main__":
    unittest.main()
