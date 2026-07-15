import sqlite3
import tempfile
import unittest
from datetime import date
from io import BytesIO
from pathlib import Path

from pptx import Presentation
from PIL import Image

from src.database import (
    export_workspace,
    get_daily_log,
    import_workspace,
    init_db,
    save_daily_log,
    save_report,
)
from src.demo_data import DEMO_LOGS, load_demo_logs
from src.attachments import save_log_images
from src.ppt_generator import generate_weekly_ppt
from src.report_generator import (
    generate_monthly_report,
    generate_monthly_report_smart,
    generate_weekly_report,
    generate_weekly_report_default,
)
from src.security import generate_workspace_id, normalize_workspace_id, safe_hex_color, validate_api_endpoint
from src.summarize import summarize_daily


ROOT = Path(__file__).resolve().parents[1]


class ResearchFlowCoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.config = {
            "main_lines": {
                "小论文撰写": {"description": "论文", "color": "#2563eb"},
                "毕业论文": {"description": "学位论文", "color": "#7c3aed"},
                "其他": {"description": "其他", "color": "#64748b"},
            },
            "main_line_keywords": {"小论文撰写": ["小论文", "论文"], "毕业论文": ["毕业论文"]},
            "directions": {
                "论文阅读": {"keywords": ["论文", "文献", "阅读"], "icon": "📖", "color": "#3b82f6"},
                "算法仿真": {"keywords": ["算法", "模型", "参数"], "icon": "🔬", "color": "#8b5cf6"},
                "实验验证": {"keywords": ["实验", "验证", "结果"], "icon": "🧪", "color": "#10b981"},
                "论文撰写": {"keywords": ["论文", "撰写", "初稿"], "icon": "✍️", "color": "#f59e0b"},
                "数据处理": {"keywords": ["数据", "预处理", "绘图"], "icon": "📊", "color": "#06b6d4"},
                "代码开发": {"keywords": ["代码", "Python", "脚本"], "icon": "💻", "color": "#ec4899"},
                "问题讨论": {"keywords": ["导师", "讨论", "反馈"], "icon": "💬", "color": "#ef4444"},
            },
            "problem_keywords": ["问题", "困难", "偏差", "失败", "待解决"],
            "plan_keywords": ["计划", "下一步", "明日", "下周"],
        }
        base = Path(self.temp_dir.name)
        self.config["data"] = {
            "database_path": str(base / "research.sqlite"),
            "logs_dir": str(base / "logs"),
            "reports_dir": str(base / "reports"),
        }
        init_db(self.config)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_workspace_tokens_and_css_color_validation(self):
        token = generate_workspace_id()
        self.assertEqual(len(token), 32)
        self.assertEqual(normalize_workspace_id(token.lower()), token)
        self.assertEqual(normalize_workspace_id("A1B2C3"), "A1B2C3")
        self.assertIsNone(normalize_workspace_id("../../escape"))
        self.assertEqual(safe_hex_color("red; background:url(x)"), "#64748b")
        self.assertFalse(validate_api_endpoint("http://example.com/v1", "model")[0])
        self.assertFalse(validate_api_endpoint("https://localhost/v1", "model")[0])
        self.assertFalse(validate_api_endpoint("https://127.0.0.1/v1", "model")[0])

    def test_local_analysis_uses_latest_custom_taxonomy(self):
        self.config["main_lines"]["定制课题"] = {"description": "测试", "color": "#0ea5e9"}
        self.config["main_line_keywords"]["定制课题"] = ["光谱校准"]
        self.config["directions"]["仪器标定"] = {
            "keywords": ["光谱校准", "标定曲线", "仪器"],
            "icon": "📐",
            "color": "#0ea5e9",
        }
        result = summarize_daily(
            "今天完成光谱校准，用 Python 脚本生成标定曲线，并进行了实验验证。",
            self.config,
            "2026-07-15",
        )
        self.assertEqual(result["main_line"], "定制课题")
        self.assertIn("仪器标定", result["directions"])
        self.assertGreater(result["stats"]["classification_coverage"], 0)

    def test_report_database_column_order_and_backup_roundtrip(self):
        summary = {
            "main_line": "毕业论文",
            "directions": {},
            "optimization_points": [],
            "next_plan": ["继续推进"],
            "stats": {"total_directions": 0, "total_points": 0},
        }
        save_daily_log(self.config, "2026-07-14", "完成日志记录", summary, ["figures/result.png"])
        save_report(self.config, "weekly", "2026-W29", "# 周报正文", "reports/week.md")
        conn = sqlite3.connect(self.config["data"]["database_path"])
        row = conn.execute("SELECT file_path, content FROM reports").fetchone()
        conn.execute(
            "INSERT INTO reports (report_type, period, file_path, content, created_at) VALUES (?, ?, ?, ?, ?)",
            ("weekly", "legacy", "# 旧周报", "reports/legacy.md", "2026-01-01"),
        )
        conn.commit()
        conn.close()
        self.assertEqual(row, ("reports/week.md", "# 周报正文"))

        init_db(self.config)
        conn = sqlite3.connect(self.config["data"]["database_path"])
        migrated = conn.execute("SELECT file_path, content FROM reports WHERE period = 'legacy'").fetchone()
        conn.close()
        self.assertEqual(migrated, ("reports/legacy.md", "# 旧周报"))

        backup = export_workspace(self.config)
        other = dict(self.config)
        other["data"] = dict(self.config["data"])
        other["data"]["database_path"] = str(Path(self.temp_dir.name) / "imported.sqlite")
        init_db(other)
        counts = import_workspace(other, backup)
        self.assertEqual(counts, (1, 2))
        self.assertEqual(get_daily_log(other, "2026-07-14")["raw_text"], "完成日志记录")
        self.assertEqual(get_daily_log(other, "2026-07-14")["attachments"], ["figures/result.png"])

    def test_demo_week_generates_reports_and_editable_ppt(self):
        explicit_problem_days = sum(
            any(marker in text for marker in ("遇到的问题", "目前的问题")) for text in DEMO_LOGS
        )
        explicit_plan_days = sum(any(marker in text for marker in ("下一步", "明天计划", "下周准备")) for text in DEMO_LOGS)
        self.assertEqual(explicit_problem_days, 2)
        self.assertEqual(explicit_plan_days, 2)

        demo_dates = load_demo_logs(self.config, date(2026, 7, 14), analyze=True)
        self.assertEqual(len(demo_dates), 6)
        logs = [get_daily_log(self.config, item) for item in demo_dates]
        self.assertGreater(sum(bool(log["problems"]) for log in logs), 0)
        self.assertGreater(sum(bool(log["next_plan"]) for log in logs), 0)
        weekly = generate_weekly_report_default(logs, self.config, "2026-07-14")
        monthly = generate_monthly_report(logs, self.config, "2026-07-14")
        self.assertIn("本周整体评估", weekly)
        self.assertIn("下月行动建议", monthly)

        report, mode, analysis_data = generate_weekly_report(
            logs, self.config, "2026-07-14", return_data=True
        )
        self.assertEqual(mode, "本地可解释分析")
        self.assertIsNone(analysis_data)
        monthly_smart, monthly_mode, _ = generate_monthly_report_smart(
            logs, self.config, "2026-07-14"
        )
        self.assertIn("本月整体评估", monthly_smart)
        self.assertEqual(monthly_mode, "本地可解释分析")

        ppt_bytes = generate_weekly_ppt(logs, "2026-07-14", analysis_data, mode)
        deck = Presentation(BytesIO(ppt_bytes))
        self.assertGreaterEqual(len(deck.slides), 5)
        self.assertGreater(len(ppt_bytes), 20_000)
        self.assertIn("成果、证据与可复现性", " ".join(
            shape.text for slide in deck.slides for shape in slide.shapes if hasattr(shape, "text")
        ))

    def test_experiment_image_attachment_is_validated_and_saved(self):
        payload = BytesIO()
        Image.new("RGB", (40, 30), "#2563eb").save(payload, format="PNG")

        class Upload:
            name = "实验结果 图.png"

            @staticmethod
            def getvalue():
                return payload.getvalue()

        paths = save_log_images(self.config, "2026-07-14", [Upload()])
        self.assertEqual(len(paths), 1)
        self.assertTrue(Path(paths[0]).is_file())
        self.assertEqual(Path(paths[0]).suffix, ".png")


if __name__ == "__main__":
    unittest.main()
