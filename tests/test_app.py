import unittest
from pathlib import Path
from streamlit.testing.v1 import AppTest


class StreamlitAppSmokeTests(unittest.TestCase):
    def test_app_starts_without_uploaded_tsr(self):
        app=AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
        self.assertEqual(len(app.exception),0)
        self.assertTrue(any(item.value=="Dell Firmware Analyzer" for item in app.title))
        self.assertTrue(any("Upload a TSR ZIP" in item.value for item in app.info))


if __name__=="__main__":
    unittest.main()
