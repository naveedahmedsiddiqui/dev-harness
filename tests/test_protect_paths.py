import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / "plugins/harness/hooks/protect_paths.py"
spec = importlib.util.spec_from_file_location("protect_paths", path)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

class GuardrailTests(unittest.TestCase):
    def test_secret_paths_blocked(self):
        for value in (".env", ".env.local", "/tmp/repo/secrets/key", "secrets/key"):
            with self.subTest(value=value):
                self.assertTrue(hook.protected(value))

    def test_regular_source_allowed(self):
        self.assertFalse(hook.protected("services/api/src/app.py"))
