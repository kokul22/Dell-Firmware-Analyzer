import unittest

from modules.dell_support import support_drivers_url, support_home_url


class DellSupportPortalLinkTests(unittest.TestCase):
    def test_default_region_is_india(self):
        self.assertEqual(
            support_home_url(),
            "https://www.dell.com/support/home/en-in",
        )

    def test_country_code_is_normalized(self):
        self.assertEqual(
            support_drivers_url("US"),
            "https://www.dell.com/support/home/en-us",
        )

    def test_invalid_country_code_is_rejected(self):
        for value in ("", "india", "en-in", "../us", "i1"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    support_home_url(value)


if __name__ == "__main__":
    unittest.main()
