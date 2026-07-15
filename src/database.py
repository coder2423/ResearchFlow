# 数据库操作模块
import sqlite3
import json
import shutil
from datetime import datetime
from pathlib import Path


def get_db_path(config):
    """根据配置获取数据库路径"""
    return Path(config["data"]["database_path"])


def init_db(config):
    """初始化数据库，创建所需表结构"""
    db_path = get_db_path(config)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()

    # 每日日志表（新版，适配层次化分析）
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS daily_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL UNIQUE,
            raw_text TEXT NOT NULL,
            main_line TEXT,
            directions TEXT,
            problems TEXT,
            next_plan TEXT,
            stats TEXT,
            attachments TEXT,
            created_at TEXT NOT NULL
        )
    """)

    existing_columns = {row[1] for row in cursor.execute("PRAGMA table_info(daily_logs)").fetchall()}
    if "attachments" not in existing_columns:
        cursor.execute("ALTER TABLE daily_logs ADD COLUMN attachments TEXT")

    # 报告表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_type TEXT NOT NULL,
            period TEXT NOT NULL,
            file_path TEXT,
            content TEXT,
            created_at TEXT NOT NULL
        )
    """)

    # 兼容早期版本：曾将 Markdown 正文与 .md 文件路径写反。
    cursor.execute(
        """
        UPDATE reports
        SET file_path = content, content = file_path
        WHERE file_path LIKE '#%' AND content LIKE '%.md'
        """
    )

    conn.commit()
    conn.close()


def save_daily_log(config, log_date, raw_text, summary_data, attachments=None):
    """保存或更新每日日志"""
    db_path = get_db_path(config)
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()

    cursor.execute(
        """
        INSERT INTO daily_logs (date, raw_text, main_line, directions, problems, next_plan, stats, attachments, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(date) DO UPDATE SET
            raw_text=excluded.raw_text,
            main_line=excluded.main_line,
            directions=excluded.directions,
            problems=excluded.problems,
            next_plan=excluded.next_plan,
            stats=excluded.stats,
            attachments=COALESCE(excluded.attachments, daily_logs.attachments),
            created_at=excluded.created_at
        """,
        (
            log_date,
            raw_text,
            summary_data.get("main_line", ""),
            json.dumps(summary_data.get("directions", {}), ensure_ascii=False),
            json.dumps(summary_data.get("optimization_points", summary_data.get("problems", [])), ensure_ascii=False),
            json.dumps(summary_data.get("next_plan", []), ensure_ascii=False),
            json.dumps(summary_data.get("stats", {}), ensure_ascii=False),
            json.dumps(attachments, ensure_ascii=False) if attachments is not None else None,
            datetime.now().isoformat(),
        ),
    )

    conn.commit()
    conn.close()


def get_daily_log(config, log_date):
    """获取指定日期的日志"""
    db_path = get_db_path(config)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM daily_logs WHERE date = ?", (log_date,))
    row = cursor.fetchone()
    conn.close()

    if row is None:
        return None

    return {
        "date": row["date"],
        "raw_text": row["raw_text"],
        "main_line": row["main_line"],
        "directions": json.loads(row["directions"]) if row["directions"] else {},
        "problems": json.loads(row["problems"]) if row["problems"] else [],
        "next_plan": json.loads(row["next_plan"]) if row["next_plan"] else [],
        "stats": json.loads(row["stats"]) if row["stats"] else {},
        "attachments": json.loads(row["attachments"]) if row["attachments"] else [],
        "created_at": row["created_at"],
    }


def get_daily_logs_by_date_range(config, start_date, end_date):
    """获取日期范围内的所有日志"""
    db_path = get_db_path(config)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute(
        "SELECT * FROM daily_logs WHERE date >= ? AND date <= ? ORDER BY date",
        (start_date, end_date),
    )
    rows = cursor.fetchall()
    conn.close()

    logs = []
    for row in rows:
        logs.append(
            {
                "date": row["date"],
                "raw_text": row["raw_text"],
                "main_line": row["main_line"],
                "directions": json.loads(row["directions"]) if row["directions"] else {},
                "problems": json.loads(row["problems"]) if row["problems"] else [],
                "next_plan": json.loads(row["next_plan"]) if row["next_plan"] else [],
                "stats": json.loads(row["stats"]) if row["stats"] else {},
                "attachments": json.loads(row["attachments"]) if row["attachments"] else [],
            }
        )

    return logs


def get_all_log_dates(config):
    """获取所有已记录日志的日期列表"""
    db_path = get_db_path(config)
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()

    cursor.execute("SELECT date FROM daily_logs ORDER BY date DESC")
    dates = [row[0] for row in cursor.fetchall()]
    conn.close()

    return dates


def get_all_daily_logs(config):
    """获取工作区全部日志，供驾驶舱统计与备份使用。"""
    dates = get_all_log_dates(config)
    return [log for log_date in reversed(dates) if (log := get_daily_log(config, log_date))]


def delete_daily_log(config, log_date):
    """删除指定日期的数据库记录和对应 Markdown 文件。"""
    db_path = get_db_path(config)
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()

    cursor.execute("DELETE FROM daily_logs WHERE date = ?", (log_date,))
    conn.commit()
    conn.close()

    try:
        dt = datetime.strptime(log_date, "%Y-%m-%d")
        markdown_path = (
            Path(config["data"]["logs_dir"])
            / dt.strftime("%Y")
            / dt.strftime("%m")
            / f"{log_date}_daily.md"
        )
        markdown_path.unlink(missing_ok=True)
        image_dir = markdown_path.parent / "images" / log_date
        if image_dir.is_dir():
            shutil.rmtree(image_dir)
    except (KeyError, TypeError, ValueError, OSError):
        # 数据库删除已完成；文件清理失败不应恢复已删除记录。
        pass


def save_report(config, report_type, period, content, file_path=None):
    """保存生成的报告记录"""
    db_path = get_db_path(config)
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()

    cursor.execute(
        """
        INSERT INTO reports (report_type, period, file_path, content, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (report_type, period, file_path, content, datetime.now().isoformat()),
    )

    conn.commit()
    conn.close()


def get_all_reports(config):
    """获取全部已生成报告。"""
    db_path = get_db_path(config)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT report_type, period, file_path, content, created_at FROM reports ORDER BY created_at"
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def export_workspace(config):
    """导出不含 API Key 的可移植工作区数据。"""
    return {
        "format": "researchflow-workspace",
        "version": 1,
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "daily_logs": get_all_daily_logs(config),
        "reports": get_all_reports(config),
    }


def import_workspace(config, payload):
    """校验并合并导入备份；同日期日志会被备份内容覆盖。"""
    if not isinstance(payload, dict) or payload.get("format") != "researchflow-workspace":
        raise ValueError("不是有效的 ResearchFlow 工作区备份")
    if payload.get("version") != 1:
        raise ValueError("暂不支持该备份版本")

    logs = payload.get("daily_logs", [])
    reports = payload.get("reports", [])
    if not isinstance(logs, list) or not isinstance(reports, list):
        raise ValueError("备份数据结构无效")
    if len(logs) > 5000 or len(reports) > 5000:
        raise ValueError("备份记录数量超出限制")

    imported_logs = 0
    for log in logs:
        if not isinstance(log, dict):
            raise ValueError("日志记录格式无效")
        log_date = log.get("date", "")
        try:
            datetime.strptime(log_date, "%Y-%m-%d")
        except (TypeError, ValueError) as exc:
            raise ValueError(f"日志日期无效：{log_date}") from exc
        raw_text = log.get("raw_text", "")
        if not isinstance(raw_text, str) or len(raw_text) > 20_000:
            raise ValueError(f"{log_date} 的日志内容无效或过长")
        summary = {
            "main_line": str(log.get("main_line", "其他"))[:100],
            "directions": log.get("directions", {}) if isinstance(log.get("directions", {}), dict) else {},
            "optimization_points": log.get("problems", []) if isinstance(log.get("problems", []), list) else [],
            "next_plan": log.get("next_plan", []) if isinstance(log.get("next_plan", []), list) else [],
            "stats": log.get("stats", {}) if isinstance(log.get("stats", {}), dict) else {},
        }
        imported_attachments = log.get("attachments", []) if isinstance(log.get("attachments", []), list) else []
        save_daily_log(config, log_date, raw_text, summary, imported_attachments)
        imported_logs += 1

    imported_reports = 0
    for report in reports:
        if not isinstance(report, dict):
            continue
        content = report.get("content", "")
        if not isinstance(content, str) or len(content) > 2_000_000:
            continue
        save_report(
            config,
            str(report.get("report_type", "unknown"))[:30],
            str(report.get("period", "unknown"))[:30],
            content,
            None,
        )
        imported_reports += 1

    return imported_logs, imported_reports
