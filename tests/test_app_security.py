import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]


class ApiCredentialSecurityTests(unittest.TestCase):
    def _open_ai_settings(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20)
        app.session_state["active_page"] = "settings"
        app.session_state["settings_section"] = "ai"
        app.run()
        self.assertEqual(len(app.exception), 0)
        return app

    def test_fresh_session_has_no_api_key(self):
        app = self._open_ai_settings()
        self.assertFalse(app.toggle(key="settings_api_enabled").value)
        self.assertEqual(app.text_input(key="settings_api_key").value, "")

    def test_clear_api_credentials_removes_session_and_legacy_file(self):
        legacy_path = ROOT / "api_config.json"
        app = self._open_ai_settings()
        app.session_state["api_config"] = {
            "enabled": True,
            "provider": "custom",
            "api_key": "test-only-not-a-real-key",
            "base_url": "https://example.com/v1",
            "model": "test-model",
        }
        app.session_state["_api_security_version"] = 2
        app.run()
        app.checkbox(key="confirm_clear_api").check().run()
        app.button(key="settings_clear_api").click().run()

        self.assertEqual(len(app.exception), 0)
        self.assertFalse(app.toggle(key="settings_api_enabled").value)
        self.assertEqual(app.text_input(key="settings_api_key").value, "")
        self.assertFalse(legacy_path.exists())

    def test_restore_all_defaults_also_clears_api_credentials(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20)
        app.session_state["active_page"] = "settings"
        app.session_state["settings_section"] = "reset"
        app.session_state["_api_security_version"] = 2
        app.session_state["api_config"] = {
            "enabled": True,
            "provider": "custom",
            "api_key": "test-only-not-a-real-key",
            "base_url": "https://example.com/v1",
            "model": "test-model",
        }
        app.session_state["user_config"] = {"main_lines": {"测试主线": {}}}
        app.run()
        app.checkbox(key="new_confirm_reset").check().run()
        app.button(key="new_reset_defaults").click().run()

        self.assertEqual(len(app.exception), 0)
        self.assertEqual(app.session_state["api_config"]["api_key"], "")
        self.assertFalse(app.session_state["api_config"]["enabled"])
        with self.assertRaises(KeyError):
            _ = app.session_state["user_config"]


if __name__ == "__main__":
    unittest.main()
