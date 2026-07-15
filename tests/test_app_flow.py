import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]


class WelcomeAndQuickstartFlowTests(unittest.TestCase):
    def _app(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25)
        app.session_state["workspace_id"] = "FLOWTEST20260715ABCDEF"
        return app

    def test_default_page_is_poster_home_and_settings_can_close(self):
        app = self._app().run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(app.session_state["active_page"], "home")
        self.assertTrue(any("welcome-poster" in str(item.value) for item in app.markdown))

        app.session_state["active_page"] = "settings"
        app.run()
        app.button(key="settings_close").click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(app.session_state["active_page"], "home")

    def test_quickstart_import_does_not_analyze_until_confirmation(self):
        app = self._app()
        app.session_state["active_page"] = "dashboard"
        app.run()
        app.button(key="quickstart_import_demo").click().run()

        self.assertEqual(len(app.exception), 0)
        self.assertEqual(app.session_state["quickstart_daily_results"], {})
        self.assertEqual(app.session_state["quickstart_weekly_results"], {})

        app.button(key="quickstart_confirm_daily").click().run()
        results = app.session_state["quickstart_daily_results"]
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(len(results), 1)
        self.assertTrue(next(iter(results)).endswith("|local"))

        app.button(key="quickstart_confirm_weekly").click().run()
        weekly = app.session_state["quickstart_weekly_results"]
        self.assertEqual(len(app.exception), 0)
        self.assertIn("local", weekly)
        self.assertGreater(len(weekly["local"]["ppt"]), 20_000)


if __name__ == "__main__":
    unittest.main()
