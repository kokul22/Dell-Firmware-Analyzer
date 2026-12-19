import unittest
from pathlib import Path
from streamlit.testing.v1 import AppTest
from main import _safe_dataframe
import pandas as pd


class StreamlitAppSmokeTests(unittest.TestCase):
    def test_formula_like_csv_values_are_neutralized(self):
        source = pd.DataFrame({"value": ["=1+1", "+SUM(A1:A2)", "-1+2", "@SUM(A1:A2)", "  =1+1", "8.14.0.0.18-14"]})
        safe = _safe_dataframe(source)
        self.assertTrue(all(value.startswith("'") for value in safe["value"][:5]))
        self.assertEqual(safe["value"].iloc[5], "8.14.0.0.18-14")

    def test_app_starts_without_uploaded_tsr(self):
        app=AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
        self.assertEqual(len(app.exception),0)
        self.assertTrue(any(item.value=="Dell Firmware Analyzer" for item in app.title))
        self.assertTrue(any("Upload a TSR ZIP" in item.value for item in app.info))


if __name__=="__main__":
    unittest.main()
