# 周报/月报生成模块 - 支持深度分析和日程表
from datetime import datetime, timedelta
from pathlib import Path
from collections import defaultdict


def get_week_range(target_date):
    """获取指定日期所在周的日期范围（周一到周日）"""
    dt = datetime.strptime(target_date, "%Y-%m-%d")
    weekday = dt.weekday()
    monday = dt - timedelta(days=weekday)
    sunday = monday + timedelta(days=6)
    return monday.strftime("%Y-%m-%d"), sunday.strftime("%Y-%m-%d")


def get_week_number(target_date):
    """获取ISO周数"""
    dt = datetime.strptime(target_date, "%Y-%m-%d")
    iso = dt.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def get_month_range(target_date):
    """获取指定日期所在月份的日期范围"""
    dt = datetime.strptime(target_date, "%Y-%m-%d")
    first_day = dt.replace(day=1)
    if dt.month == 12:
        last_day = dt.replace(day=31)
    else:
        next_month = dt.replace(month=dt.month + 1, day=1)
        last_day = next_month - timedelta(days=1)
    return first_day.strftime("%Y-%m-%d"), last_day.strftime("%Y-%m-%d")


def build_weekly_schedule(week_logs, config):
    """构建每周日程表：显示各方向在哪几天进行"""
    directions_config = config.get("directions", {})
    # 方向 -> 日期列表
    direction_dates = defaultdict(list)

    for log in week_logs:
        log_date = log["date"]
        weekday = datetime.strptime(log_date, "%Y-%m-%d").weekday()
        weekday_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        weekday_str = weekday_names[weekday]

        for dir_name in log.get("directions", {}):
            direction_dates[dir_name].append({
                "date": log_date,
                "weekday": weekday_str,
            })

    return direction_dates


def generate_weekly_schedule_md(direction_dates, config):
    """生成日程表的Markdown表格"""
    directions_config = config.get("directions", {})

    md = "| 研究方向 | 涉及天数 | 具体日期 |\n"
    md += "|---------|---------|----------|\n"

    # 按涉及天数排序
    sorted_dirs = sorted(direction_dates.items(), key=lambda x: len(x[1]), reverse=True)

    for dir_name, dates in sorted_dirs:
        icon = directions_config.get(dir_name, {}).get("icon", "📌")
        days = len(dates)
        date_strs = "、".join([f"{d['weekday']}({d['date'][5:]})" for d in dates])
        md += f"| {icon} {dir_name} | {days}天 | {date_strs} |\n"

    return md


def generate_weekly_report_default(week_logs, config, target_date):
    """默认周报生成：深度整理分析（非简单累加）"""
    start_date, end_date = get_week_range(target_date)
    week_num = get_week_number(target_date)

    # 汇总各方向要点
    all_directions = defaultdict(list)
    all_optimization = []
    all_plans = []
    main_lines_count = defaultdict(int)

    for log in week_logs:
        ml = log.get("main_line", "其他")
        main_lines_count[ml] += 1

        for dir_name, dir_data in log.get("directions", {}).items():
            for point in dir_data.get("points", []):
                all_directions[dir_name].append({
                    "date": log["date"],
                    "point": point,
                })

        all_optimization.extend(log.get("optimization_points", log.get("problems", [])))
        all_plans.extend(log.get("next_plan", []))

    # 构建日程表
    direction_dates = build_weekly_schedule(week_logs, config)
    schedule_md = generate_weekly_schedule_md(direction_dates, config)

    # 主要主线
    top_main_line = max(main_lines_count, key=main_lines_count.get) if main_lines_count else "其他"

    # 整体评估
    total_dirs = len(all_directions)
    total_points = sum(len(v) for v in all_directions.values())
    overall = f"本周工作围绕「{top_main_line}」主线展开，覆盖{total_dirs}个研究方向，共推进{total_points}项具体工作。"

    md = f"""# 周报：{week_num}

**时间范围：** {start_date} 至 {end_date}
**记录天数：** {len(week_logs)} 天

---

## 📝 本周整体评估

{overall}

---

## 🎯 研究主线分布

"""
    for ml, count in main_lines_count.items():
        md += f"- **{ml}**：{count} 天\n"

    md += f"""

---

## 📅 本周日程表

{schedule_md}

---

## 📋 各方向工作进展

"""
    if all_directions:
        for dir_name, entries in all_directions.items():
            md += f"### {dir_name}\n\n"
            # 合并同类要点，按日期排序
            seen = set()
            for entry in sorted(entries, key=lambda x: x["date"]):
                if entry["point"] not in seen:
                    md += f"- [{entry['date']}] {entry['point']}\n"
                    seen.add(entry["point"])
            md += "\n"
    else:
        md += "本周未记录具体工作内容。\n\n"

    md += """---

## 💡 待优化之处

"""
    if all_optimization:
        seen = set()
        for opt in all_optimization:
            if opt not in seen:
                md += f"- {opt}\n"
                seen.add(opt)
    else:
        md += "- 本周无明显待优化项\n"

    md += """

---

## 📅 下周计划

"""
    if all_plans:
        seen = set()
        for plan in all_plans:
            if plan not in seen:
                md += f"- {plan}\n"
                seen.add(plan)
    else:
        md += "- 待规划\n"

    md += f"""

---

## 📊 本周统计

- 记录天数：{len(week_logs)} 天
- 涉及方向：{total_dirs} 个
- 提炼要点：{total_points} 条
- 主要主线：{top_main_line}

---

*本报告由 ResearchFlow 研途自动生成（本地可解释分析）*
"""

    return md


def generate_weekly_report(week_logs, config, target_date, api_config=None, return_data=False):
    """生成周报；return_data=True 时同时返回供 PPT 使用的结构化 AI 结果。"""
    start_date, end_date = get_week_range(target_date)
    week_num = get_week_number(target_date)

    # 尝试使用大模型
    if api_config and api_config.get("enabled") and api_config.get("api_key"):
        from src.llm_analyzer import analyze_weekly_with_llm

        result = analyze_weekly_with_llm(week_logs, config, api_config)
        if result and "error" not in result:
            package = (_format_weekly_from_llm(result, week_logs, config, target_date), "AI 语义分析", result)
            return package if return_data else package[:2]
        elif result and "error" in result:
            # 回退到默认
            package = (
                generate_weekly_report_default(week_logs, config, target_date),
                f"本地分析（AI 失败：{result['error']}）",
                None,
            )
            return package if return_data else package[:2]

    # 默认分析
    package = (generate_weekly_report_default(week_logs, config, target_date), "本地可解释分析", None)
    return package if return_data else package[:2]


def _format_weekly_from_llm(summary_data, week_logs, config, target_date):
    """将大模型分析的周报结果格式化为Markdown"""
    start_date, end_date = get_week_range(target_date)
    week_num = get_week_number(target_date)

    # 构建日程表
    direction_dates = build_weekly_schedule(week_logs, config)
    schedule_md = generate_weekly_schedule_md(direction_dates, config)

    main_lines_str = "、".join(summary_data.get("main_lines", [summary_data.get("main_line", "其他")]))

    md = f"""# 周报：{week_num}

**时间范围：** {start_date} 至 {end_date}
**记录天数：** {len(week_logs)} 天

---

## 📝 本周整体评估

{summary_data.get('overall', '')}

---

## 🎯 研究主线

**{main_lines_str}**

---

## 📅 本周日程表

{schedule_md}

---

## 📋 各方向工作进展

"""
    if summary_data.get("directions"):
        for dir_name, dir_data in summary_data["directions"].items():
            md += f"### {dir_name}\n\n"
            md += "**核心要点：**\n"
            for point in dir_data.get("points", []):
                md += f"- {point}\n"
            if dir_data.get("notes"):
                md += "\n**注意事项：**\n"
                for note in dir_data["notes"]:
                    md += f"- {note}\n"
            md += "\n"
    else:
        md += "本周未记录具体工作内容。\n\n"

    md += """---

## 💡 待优化之处

"""
    if summary_data.get("optimization_points"):
        for opt in summary_data["optimization_points"]:
            md += f"- {opt}\n"
    else:
        md += "- 本周无明显待优化项\n"

    md += """

---

## 📅 下周计划

"""
    if summary_data.get("next_plan"):
        for plan in summary_data["next_plan"]:
            md += f"- {plan}\n"
    else:
        md += "- 待规划\n"

    md += f"""

---

## 📊 本周统计

- 记录天数：{len(week_logs)} 天
- 涉及方向：{summary_data.get('stats', {}).get('total_directions', 0)} 个
- 提炼要点：{summary_data.get('stats', {}).get('total_points', 0)} 条

---

*本报告由 ResearchFlow 研途自动生成（AI 语义分析）*
"""

    return md


def generate_monthly_report(month_logs, config, target_date):
    """根据一个月的日志生成月报"""
    start_date, end_date = get_month_range(target_date)
    month_str = datetime.strptime(target_date, "%Y-%m-%d").strftime("%Y-%m")

    # 汇总
    all_directions = defaultdict(list)
    all_optimization = []
    all_plans = []
    main_lines_count = defaultdict(int)

    for log in month_logs:
        ml = log.get("main_line", "其他")
        main_lines_count[ml] += 1

        for dir_name, dir_data in log.get("directions", {}).items():
            for point in dir_data.get("points", []):
                all_directions[dir_name].append({
                    "date": log["date"],
                    "point": point,
                })

        all_optimization.extend(log.get("optimization_points", log.get("problems", [])))
        all_plans.extend(log.get("next_plan", []))

    # 按周分组
    weeks = defaultdict(list)
    for log in month_logs:
        week_num = get_week_number(log["date"])
        weeks[week_num].append(log)

    top_main_line = max(main_lines_count, key=main_lines_count.get) if main_lines_count else "其他"
    total_dirs = len(all_directions)
    total_points = sum(len(v) for v in all_directions.values())

    md = f"""# 月报：{month_str}

**时间范围：** {start_date} 至 {end_date}
**记录天数：** {len(month_logs)} 天

---

## 📝 本月整体评估

本月工作围绕「{top_main_line}」主线展开，覆盖{total_dirs}个研究方向，共推进{total_points}项具体工作。

---

## 🎯 研究主线分布

"""
    for ml, count in main_lines_count.items():
        md += f"- **{ml}**：{count} 天\n"

    md += """

---

## 📋 各周推进时间线

"""
    for week_num in sorted(weeks.keys()):
        week_logs = weeks[week_num]
        md += f"### {week_num}（{len(week_logs)}天）\n\n"
        for log in week_logs:
            md += f"**{log['date']}**（主线：{log.get('main_line', '其他')}）\n"
            for dir_name, dir_data in log.get("directions", {}).items():
                for point in dir_data.get("points", []):
                    md += f"  - [{dir_name}] {point}\n"
        md += "\n"

    md += """---

## 📋 各方向工作汇总

"""
    if all_directions:
        for dir_name, entries in all_directions.items():
            md += f"### {dir_name}\n\n"
            seen = set()
            for entry in sorted(entries, key=lambda x: x["date"]):
                if entry["point"] not in seen:
                    md += f"- [{entry['date']}] {entry['point']}\n"
                    seen.add(entry["point"])
            md += "\n"
    else:
        md += "本月未记录具体工作内容。\n\n"

    md += """---

## 💡 待优化之处

"""
    if all_optimization:
        seen = set()
        for opt in all_optimization:
            if opt not in seen:
                md += f"- {opt}\n"
                seen.add(opt)
    else:
        md += "- 本月无明显待优化项\n"

    md += """

---

## 📅 下月行动建议

"""
    if all_plans:
        seen = set()
        for plan in all_plans:
            if plan not in seen:
                md += f"- {plan}\n"
                seen.add(plan)
    else:
        md += "- 待结合本月复盘制定\n"

    md += f"""

---

## 📊 本月统计

- 记录天数：{len(month_logs)} 天
- 涉及方向：{total_dirs} 个
- 提炼要点：{total_points} 条
- 主要主线：{top_main_line}

---

*本报告由 ResearchFlow 研途自动生成（本地可解释分析）*
"""

    return md


def generate_monthly_report_smart(month_logs, config, target_date, api_config=None):
    """生成月报，并在用户明确选择时调用大模型；失败时安全回退到本地分析。"""
    if api_config and api_config.get("enabled") and api_config.get("api_key"):
        from src.llm_analyzer import analyze_monthly_with_llm

        result = analyze_monthly_with_llm(month_logs, config, api_config)
        if result and "error" not in result:
            return _format_monthly_from_llm(result, month_logs, target_date), "AI 语义分析", result
        if result and "error" in result:
            return (
                generate_monthly_report(month_logs, config, target_date),
                f"本地分析（AI 失败：{result['error']}）",
                None,
            )
    return generate_monthly_report(month_logs, config, target_date), "本地可解释分析", None


def _format_monthly_from_llm(summary_data, month_logs, target_date):
    """将结构化 AI 月度分析转换为可下载、可追溯的 Markdown。"""
    start_date, end_date = get_month_range(target_date)
    month_str = datetime.strptime(target_date, "%Y-%m-%d").strftime("%Y-%m")
    main_lines = summary_data.get("main_lines") or [summary_data.get("main_line", "其他")]
    directions = summary_data.get("directions", {})

    md = f"""# 月报：{month_str}

**时间范围：** {start_date} 至 {end_date}
**记录天数：** {len(month_logs)} 天
**分析引擎：** AI 语义分析

---

## 📝 本月整体评估

{summary_data.get('overall', '本月日志已完成结构化汇总。')}

---

## 🎯 研究主线

{chr(10).join(f'- {item}' for item in main_lines)}

---

## 🏁 阶段性里程碑

"""
    milestones = summary_data.get("milestones", [])
    md += "\n".join(f"- {item}" for item in milestones) if milestones else "- 暂未识别到明确的可验证里程碑"
    md += "\n\n---\n\n## 📋 各方向月度进展\n\n"
    if directions:
        for name, data in directions.items():
            md += f"### {name}\n\n"
            for point in data.get("points", []):
                md += f"- {point}\n"
            notes = data.get("notes", [])
            if notes:
                md += "\n**证据与记录建议**\n"
                for note in notes:
                    md += f"- {note}\n"
            md += "\n"
    else:
        md += "本月未识别到明确的研究方向。\n"

    md += "\n---\n\n## ⚠️ 风险与待优化项\n\n"
    risks = summary_data.get("optimization_points", [])
    md += "\n".join(f"- {item}" for item in risks) if risks else "- 暂无明确风险记录"
    md += "\n\n---\n\n## 📅 下月行动计划\n\n"
    plans = summary_data.get("next_plan", [])
    md += "\n".join(f"- {item}" for item in plans) if plans else "- 待结合月度复盘制定"
    md += "\n\n---\n\n*本报告由 ResearchFlow 研途生成（AI 语义分析，结论请人工复核）*\n"
    return md


def save_report_file(config, content, report_type, period):
    """将报告保存到文件"""
    reports_dir = Path(config["data"]["reports_dir"])

    if report_type == "weekly":
        save_dir = reports_dir / "weekly"
        filename = f"{period}_weekly.md"
    elif report_type == "monthly":
        save_dir = reports_dir / "monthly"
        filename = f"{period}_monthly.md"
    else:
        save_dir = reports_dir
        filename = f"{period}_{report_type}.md"

    save_dir.mkdir(parents=True, exist_ok=True)
    file_path = save_dir / filename

    with open(file_path, "w", encoding="utf-8") as f:
        f.write(content)

    return str(file_path)


def save_daily_log_file(config, content, log_date):
    """将日报保存到文件"""
    logs_dir = Path(config["data"]["logs_dir"])
    dt = datetime.strptime(log_date, "%Y-%m-%d")
    year = dt.strftime("%Y")
    month = dt.strftime("%m")

    save_dir = logs_dir / year / month
    save_dir.mkdir(parents=True, exist_ok=True)

    file_path = save_dir / f"{log_date}_daily.md"

    with open(file_path, "w", encoding="utf-8") as f:
        f.write(content)

    return str(file_path)
