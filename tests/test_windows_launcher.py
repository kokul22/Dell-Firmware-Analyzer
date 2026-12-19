import unittest
from pathlib import Path


class WindowsLauncherTests(unittest.TestCase):
    def test_cli_launcher_preserves_process_exit_code(self):
        launcher = (Path(__file__).resolve().parents[1] / "run_cli.bat").read_text(encoding="utf-8")
        self.assertIn('set "EXIT_CODE=%ERRORLEVEL%"', launcher)
        self.assertIn("pause", launcher)
        self.assertIn("exit /b %EXIT_CODE%", launcher)
        self.assertLess(launcher.index('set "EXIT_CODE=%ERRORLEVEL%"'), launcher.index("pause"))
        self.assertLess(launcher.index("pause"), launcher.index("exit /b %EXIT_CODE%"))


if __name__ == "__main__":
    unittest.main()
