# 数据库操作模块
import sqlite3
import json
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
            created_at TEXT NOT NULL
        )
    """)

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

    conn.commit()
    conn.close()


def save_daily_log(config, log_date, raw_text, summary_data):
    """保存或更新每日日志"""
    db_path = get_db_path(config)
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()

    cursor.execute(
        """
        INSERT INTO daily_logs (date, raw_text, main_line, directions, problems, next_plan, stats, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(date) DO UPDATE SET
            raw_text=excluded.raw_text,
            main_line=excluded.main_line,
            directions=excluded.directions,
            problems=excluded.problems,
            next_plan=excluded.next_plan,
            stats=excluded.stats,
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


def delete_daily_log(config, log_date):
    """删除指定日期的日志"""
    db_path = get_db_path(config)
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()

    cursor.execute("DELETE FROM daily_logs WHERE date = ?", (log_date,))
    conn.commit()
    conn.close()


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
        (report_type, period, content, file_path, datetime.now().isoformat()),
    )

    conn.commit()
    conn.close()
