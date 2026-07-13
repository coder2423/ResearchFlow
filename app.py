# ResearchFlow - 科研日志与汇报自动生成系统
# Streamlit 主应用（左侧栏布局 + 美化排版 + API配置提示 + 多用户工作区隔离）
import sys
import json
import secrets
from pathlib import Path
from datetime import datetime, date

import streamlit as st
import yaml

ROOT_DIR = Path(__file__).parent
sys.path.insert(0, str(ROOT_DIR))

from src.database import (
    init_db,
    save_daily_log,
    get_daily_log,
    get_daily_logs_by_date_range,
    get_all_log_dates,
    delete_daily_log,
    save_report,
)
from src.summarize import summarize_daily, format_daily_summary_md
from src.report_generator import (
    generate_weekly_report,
    generate_monthly_report,
    save_report_file,
    save_daily_log_file,
    get_week_range,
    get_month_range,
    get_week_number,
)

CONFIG_PATH = ROOT_DIR / "config.yaml"
USER_CONFIG_PATH = ROOT_DIR / "user_config.json"
API_CONFIG_PATH = ROOT_DIR / "api_config.json"


def get_workspace_id():
    """
    获取当前工作区 ID（用于多用户数据隔离）。
    优先级：URL query param > session_state > 新生成。
    通过 URL ?workspace=xxxx 可以恢复或分享工作区。
    """
    # 1. 从 URL query param 读取（防御性处理，兼容不同 Streamlit 版本）
    try:
        query_params = st.query_params
        if "workspace" in query_params:
            ws_id = query_params["workspace"]
            if ws_id:
                st.session_state["workspace_id"] = ws_id
                return ws_id
    except Exception:
        pass

    # 2. 从 session_state 读取
    if "workspace_id" in st.session_state:
        return st.session_state["workspace_id"]

    # 3. 新生成一个 6 位工作区码
    new_id = secrets.token_hex(3).upper()  # 如 "A3F2B1"
    st.session_state["workspace_id"] = new_id
    return new_id


def load_config():
    """加载配置，合并用户自定义配置（优先从 session_state 读取，实现多用户隔离）"""
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        base_config = yaml.safe_load(f)

    # 多用户环境：用户自定义配置保存在 session_state，不写入文件
    if "user_config" in st.session_state:
        user_config = st.session_state["user_config"]
        if user_config.get("main_lines"):
            base_config["main_lines"] = user_config["main_lines"]
        if user_config.get("directions"):
            base_config["directions"] = user_config["directions"]
        if user_config.get("main_line_keywords"):
            base_config["main_line_keywords"] = user_config["main_line_keywords"]
    else:
        # 本地开发兼容：读取本地 user_config.json
        if USER_CONFIG_PATH.exists():
            with open(USER_CONFIG_PATH, "r", encoding="utf-8") as f:
                user_config = json.load(f)
            if user_config.get("main_lines"):
                base_config["main_lines"] = user_config["main_lines"]
            if user_config.get("directions"):
                base_config["directions"] = user_config["directions"]
            if user_config.get("main_line_keywords"):
                base_config["main_line_keywords"] = user_config["main_line_keywords"]

    return base_config


def load_api_config():
    """加载API配置（优先从 session_state 读取，保护用户 API Key 隐私）"""
    if "api_config" in st.session_state:
        return st.session_state["api_config"]
    # 本地开发兼容
    if API_CONFIG_PATH.exists():
        with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"enabled": False, "provider": "agnes", "api_key": "", "base_url": "https://apihub.agnes-ai.com/v1", "model": "agnes-2.0-flash"}


def save_api_config(api_config):
    """保存API配置到 session_state（多用户隔离，不写文件）"""
    st.session_state["api_config"] = api_config


def save_user_config(user_config):
    """保存用户自定义配置到 session_state（多用户隔离）"""
    st.session_state["user_config"] = user_config


# ==================== 渲染辅助函数 ====================

def render_direction_card(dir_name, dir_data, dir_config):
    """渲染单个工作方向的卡片"""
    icon = dir_config.get("icon", "📌")
    color = dir_config.get("color", "#64748b")
    points = dir_data.get("points", [])
    notes = dir_data.get("notes", [])

    st.markdown(
        f"""
        <div style="background: linear-gradient(135deg, {color}15 0%, {color}05 100%);
                    border-left: 4px solid {color};
                    border-radius: 8px;
                    padding: 16px;
                    margin-bottom: 12px;">
            <h4 style="color: {color}; margin: 0 0 8px 0;">{icon} {dir_name}</h4>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if points:
        st.markdown("**核心要点：**")
        for point in points:
            st.markdown(f"- {point}")

    if notes:
        st.markdown(
            f'<p style="color: #64748b; font-size: 0.85em; margin-top: 8px;">💡 <b>注意事项：</b></p>',
            unsafe_allow_html=True,
        )
        for note in notes:
            st.markdown(
                f'<p style="color: #64748b; font-size: 0.85em; margin-left: 16px;">• {note}</p>',
                unsafe_allow_html=True,
            )


def render_main_line_badge(main_line, config):
    """渲染主线标签"""
    main_lines = config.get("main_lines", {})
    info = main_lines.get(main_line, {"description": "", "color": "#64748b"})
    color = info.get("color", "#64748b")
    desc = info.get("description", "")

    st.markdown(
        f"""
        <div style="background: {color}20;
                    border: 2px solid {color};
                    border-radius: 12px;
                    padding: 16px;
                    text-align: center;
                    margin-bottom: 16px;">
            <h2 style="color: {color}; margin: 0;">🎯 {main_line}</h2>
            <p style="color: #64748b; margin: 8px 0 0 0;">{desc}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_stats_cards(stats):
    """渲染统计卡片"""
    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric("涉及方向", f"{stats['total_directions']} 个")
    with col2:
        st.metric("提炼要点", f"{stats['total_points']} 条")
    with col3:
        ratio = stats.get("direction_ratio", {})
        top_dir = max(ratio, key=ratio.get) if ratio else "无"
        top_pct = f"{int(ratio[top_dir] * 100)}%" if ratio else "0%"
        st.metric("主要方向", top_dir, top_pct)


def render_analysis_result(summary_data, config, log_date_str, raw_text, button_key_suffix=""):
    """渲染分析结果"""
    st.markdown("---")
    st.subheader("📊 分析结果")

    if "overall" in summary_data:
        st.markdown(
            f"""
            <div style="background: #f0f9ff;
                        border-left: 4px solid #0ea5e9;
                        border-radius: 8px;
                        padding: 12px 16px;
                        margin-bottom: 16px;">
                <p style="color: #0369a1; margin: 0;"><b>📝 整体评估：</b>{summary_data['overall']}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    main_line = summary_data.get("main_line", "其他")
    render_main_line_badge(main_line, config)
    render_stats_cards(summary_data["stats"])

    st.markdown("---")
    st.subheader("📋 工作方向详情")
    directions_config = config.get("directions", {})

    if summary_data["directions"]:
        for dir_name, dir_data in summary_data["directions"].items():
            dir_config = directions_config.get(dir_name, {})
            with st.container():
                render_direction_card(dir_name, dir_data, dir_config)
    else:
        st.info("未识别到明确的工作方向，请尝试在日志中加入更多关键词")

    st.markdown("---")
    st.subheader("💡 待优化之处")
    opt_points = summary_data.get("optimization_points", summary_data.get("problems", []))
    if opt_points:
        for point in opt_points:
            st.warning(point)
    else:
        st.success("今日无明显待优化项")

    st.markdown("---")
    st.subheader("📅 明日计划")
    if summary_data["next_plan"]:
        for i, plan in enumerate(summary_data["next_plan"], 1):
            st.markdown(f"**{i}.** {plan}")

    st.markdown("---")
    summary_md = format_daily_summary_md(summary_data, log_date_str, raw_text)
    st.download_button(
        label="📥 下载日报 Markdown",
        data=summary_md,
        file_name=f"{log_date_str}_daily.md",
        mime="text/markdown",
        key=f"download_daily_{log_date_str}_{button_key_suffix}",
    )


def do_analysis(raw_text, config, log_date_str):
    """执行分析（根据API配置选择大模型或默认）"""
    api_config = load_api_config()

    if api_config.get("enabled") and api_config.get("api_key"):
        from src.llm_analyzer import analyze_with_llm

        with st.spinner("🤖 正在使用大模型分析..."):
            result = analyze_with_llm(raw_text, config, api_config)
            if result and "error" not in result:
                return result, "大模型API"
            elif result and "error" in result:
                st.warning(f"大模型API调用失败：{result['error']}，已回退到默认分析")
            else:
                st.warning("大模型API未返回结果，已回退到默认分析")

    with st.spinner("正在分析日志..."):
        result = summarize_daily(raw_text, config, log_date_str)
        return result, "默认分析"


# ==================== 主函数 ====================

def main():
    st.set_page_config(
        page_title="ResearchFlow 科研日志系统",
        page_icon="📋",
        layout="wide",
    )

    st.markdown(
        """
        <style>
        .main-header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            padding: 20px;
            border-radius: 12px;
            margin-bottom: 20px;
        }
        .main-header h1 { color: white; margin: 0; }
        .main-header p { color: rgba(255,255,255,0.9); margin: 8px 0 0 0; }
        .stTextArea textarea { border-radius: 8px; }
        .nav-card {
            background: white;
            border: 2px solid #e2e8f0;
            border-radius: 12px;
            padding: 20px;
            text-align: center;
            cursor: pointer;
            transition: all 0.3s;
        }
        .nav-card:hover {
            border-color: #667eea;
            box-shadow: 0 4px 12px rgba(102, 126, 234, 0.15);
        }
        .nav-card.active {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border-color: #667eea;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    config = load_config()

    # 多用户工作区隔离：每个工作区独立的 SQLite 数据库文件和目录
    # 通过 URL ?workspace=xxxx 分享或恢复工作区
    workspace_id = get_workspace_id()
    base_db_path = Path(config["data"]["database_path"])
    ws_db_path = base_db_path.parent / f"{base_db_path.stem}_{workspace_id}{base_db_path.suffix}"
    config["data"]["database_path"] = str(ws_db_path)
    config["data"]["logs_dir"] = f"data/logs_{workspace_id}"
    config["data"]["reports_dir"] = f"data/reports_{workspace_id}"

    # 初始化数据库（防御性处理，避免云端环境目录权限问题导致崩溃）
    try:
        init_db(config)
    except Exception as e:
        st.error(f"数据库初始化失败：{e}")
        st.stop()

    st.markdown(
        """
        <div class="main-header">
            <h1>📋 ResearchFlow 科研日志与汇报系统</h1>
            <p>把零散的科研活动，转化为结构化、可追踪的科研资产</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ==================== 左侧栏：设置 + 历史记录 ====================
    with st.sidebar:
        st.markdown("## 👤 当前工作区")
        st.markdown(f"**ID：** `{workspace_id}`")
        st.caption("💡 记住此 ID 可恢复你的工作区")
        st.code(f"workspace={workspace_id}", language="text")

        col_ws1, col_ws2 = st.columns(2)
        with col_ws1:
            if st.button("🔗 固定到URL", use_container_width=True, help="将工作区写入网址，方便收藏"):
                try:
                    st.query_params["workspace"] = workspace_id
                    st.success("已固定，可收藏网址")
                except Exception:
                    st.warning("当前环境不支持URL固定，请记住工作区ID")
        with col_ws2:
            if st.button("🆕 新建工作区", use_container_width=True, help="创建全新的空白工作区"):
                new_id = secrets.token_hex(3).upper()
                st.session_state["workspace_id"] = new_id
                try:
                    st.query_params["workspace"] = new_id
                except Exception:
                    pass
                st.rerun()
        st.markdown("---")

        # 当前分析模式
        api_config = load_api_config()
        if api_config.get("enabled") and api_config.get("api_key"):
            st.success(f"🤖 大模型已启用\n\n模型：{api_config.get('model', '未知')}")
        else:
            st.info("🔧 默认规则分析")

        st.markdown("---")

        # 历史记录快捷入口
        st.markdown("## 📚 历史记录")
        all_dates = get_all_log_dates(config)
        if all_dates:
            st.write(f"共 **{len(all_dates)}** 条记录")
            selected_hist_date = st.selectbox(
                "选择日期查看",
                all_dates,
                format_func=lambda x: x,
                key="sidebar_hist_date",
            )
            if selected_hist_date:
                log_data = get_daily_log(config, selected_hist_date)
                if log_data:
                    with st.expander(f"📖 {selected_hist_date} 详情"):
                        st.markdown(f"**主线：** {log_data.get('main_line', '其他')}")
                        stats = log_data.get("stats", {})
                        st.metric("涉及方向", stats.get("total_directions", 0))
                        st.metric("提炼要点", stats.get("total_points", 0))
                        if st.button("✏️ 编辑", key="sidebar_edit_btn"):
                            st.session_state["editing_date"] = selected_hist_date
                            st.session_state["edit_mode"] = True
                            st.session_state["active_page"] = "history"
                            st.rerun()
                        if st.button("🗑️ 删除", key="sidebar_del_btn"):
                            delete_daily_log(config, selected_hist_date)
                            st.success("已删除")
                            st.rerun()
        else:
            st.info("暂无历史记录")

        st.markdown("---")

        # 设置入口
        st.markdown("## ⚙️ 设置")
        if st.button("🔧 打开设置页面", use_container_width=True):
            st.session_state["active_page"] = "settings"
            st.rerun()

    # ==================== 主区域：卡片式导航 ====================
    if "active_page" not in st.session_state:
        st.session_state["active_page"] = "daily"

    # 卡片式导航
    st.markdown("### 📑 功能导航")
    nav_cols = st.columns(4)

    nav_items = [
        ("daily", "📝", "每日日志", "记录并分析今日科研工作"),
        ("weekly", "📊", "周报生成", "汇总本周工作并深度分析"),
        ("monthly", "📅", "月报生成", "按月汇总科研进展"),
        ("history", "📚", "历史记录", "查询与编辑历史日志"),
    ]

    for i, (page_key, icon, title, desc) in enumerate(nav_items):
        with nav_cols[i]:
            is_active = st.session_state["active_page"] == page_key
            btn_label = f"{icon} {title}"
            if is_active:
                if st.button(btn_label, key=f"nav_{page_key}", type="primary", use_container_width=True):
                    st.session_state["active_page"] = page_key
                    st.rerun()
            else:
                if st.button(btn_label, key=f"nav_{page_key}", use_container_width=True):
                    st.session_state["active_page"] = page_key
                    st.rerun()
            st.caption(desc)

    st.markdown("---")

    active_page = st.session_state["active_page"]

    # ==================== 每日日志 ====================
    if active_page == "daily":
        st.header("📝 每日科研日志")

        api_config = load_api_config()
        if api_config.get("enabled") and api_config.get("api_key"):
            st.caption(f"🤖 当前分析模式：大模型API（{api_config.get('model', '未知')}）")
        else:
            st.caption("🔧 当前分析模式：默认规则分析（可在「设置」中开启大模型API）")

        col_input, col_output = st.columns([1, 1.2])

        with col_input:
            st.subheader("✏️ 输入区")

            log_date = st.date_input("选择日期", value=date.today(), key="daily_date")
            log_date_str = log_date.strftime("%Y-%m-%d")

            existing_log = get_daily_log(config, log_date_str)
            if existing_log:
                st.info("📅 该日期已有记录（可在「历史记录」页面编辑）")

            col_btn1, col_btn2 = st.columns(2)
            with col_btn1:
                if st.button("📝 插入模板", use_container_width=True):
                    st.session_state["daily_input"] = """今日完成的工作：
- 

今日阅读的文献：
- 论文题目：
- 主要观点：
- 对我研究的启发：

今日代码/算法/实验进展：
- 

今日遇到的问题：
- 

明日计划：
- 
"""
                    st.rerun()
            with col_btn2:
                if st.button("🗑️ 清除输入", use_container_width=True):
                    st.session_state["daily_input"] = ""
                    st.rerun()

            daily_text = st.text_area(
                "输入今日科研小结",
                height=350,
                placeholder="在此输入今天的科研工作小结...",
                key="daily_input",
            )

            col_gen, col_save = st.columns(2)
            with col_gen:
                generate_btn = st.button("🔍 生成分析", type="primary", use_container_width=True)
            with col_save:
                save_btn = st.button("💾 保存", use_container_width=True)

        with col_output:
            st.subheader("📊 输出区")

            col_out_btn1, col_out_btn2 = st.columns(2)
            with col_out_btn1:
                if st.button("🧹 清除输出", use_container_width=True):
                    if "last_summary" in st.session_state:
                        del st.session_state["last_summary"]
                    st.rerun()
            with col_out_btn2:
                if st.button("🔄 重新分析", use_container_width=True):
                    if daily_text.strip():
                        result, mode = do_analysis(daily_text, config, log_date_str)
                        st.session_state["last_summary"] = result
                        st.session_state["last_analysis_mode"] = mode
                        st.rerun()
                    else:
                        st.warning("请先输入日志内容")

            if generate_btn or save_btn:
                if not daily_text.strip():
                    st.warning("⚠️ 请先输入日志内容")
                else:
                    result, mode = do_analysis(daily_text, config, log_date_str)
                    save_daily_log(config, log_date_str, daily_text, result)
                    summary_md = format_daily_summary_md(result, log_date_str, daily_text)
                    file_path = save_daily_log_file(config, summary_md, log_date_str)
                    st.session_state["last_summary"] = result
                    st.session_state["last_analysis_mode"] = mode
                    if save_btn:
                        st.success(f"💾 已保存到：{file_path}")
                    else:
                        st.success(f"✅ 分析完成（{mode}）！已保存。")

            if "last_summary" in st.session_state:
                if "last_analysis_mode" in st.session_state:
                    st.caption(f"分析方式：{st.session_state['last_analysis_mode']}")
                render_analysis_result(
                    st.session_state["last_summary"],
                    config,
                    log_date_str,
                    daily_text,
                    button_key_suffix="daily",
                )
            elif existing_log:
                with st.expander("📖 查看已有记录"):
                    summary_data = {
                        "main_line": existing_log["main_line"],
                        "main_line_info": config["main_lines"].get(existing_log["main_line"], {}),
                        "overall": f"该日期已有记录，主线为{existing_log['main_line']}",
                        "directions": existing_log["directions"],
                        "optimization_points": existing_log.get("problems", []),
                        "next_plan": existing_log["next_plan"],
                        "stats": existing_log["stats"],
                    }
                    render_analysis_result(
                        summary_data, config, log_date_str, existing_log["raw_text"],
                        button_key_suffix="existing",
                    )

    # ==================== 周报生成 ====================
    elif active_page == "weekly":
        st.header("📊 周报生成")

        api_config = load_api_config()
        if api_config.get("enabled") and api_config.get("api_key"):
            st.caption(f"🤖 当前分析模式：大模型API（{api_config.get('model', '未知')}）")
        else:
            st.caption("🔧 当前分析模式：默认规则分析")

        col1, col2 = st.columns([1, 2])

        with col1:
            st.subheader("⚙️ 设置")
            week_date = st.date_input("选择一周中的某天", value=date.today(), key="week_date")
            week_date_str = week_date.strftime("%Y-%m-%d")
            week_start, week_end = get_week_range(week_date_str)
            week_num = get_week_number(week_date_str)
            st.info(f"**{week_num}**\n\n📅 {week_start} 至 {week_end}")

            week_logs = get_daily_logs_by_date_range(config, week_start, week_end)
            st.metric("本周日志数", f"{len(week_logs)} 天")

            if week_logs:
                st.markdown("**已记录日期：**")
                for log in week_logs:
                    st.markdown(f"- {log['date']}（{log.get('main_line', '其他')}）")

            if st.button("📊 生成周报", type="primary", use_container_width=True):
                if not week_logs:
                    st.warning("⚠️ 本周没有日志记录")
                else:
                    with st.spinner("正在生成周报..."):
                        report_md, mode = generate_weekly_report(week_logs, config, week_date_str, api_config)
                        file_path = save_report_file(config, report_md, "weekly", week_num)
                        save_report(config, "weekly", week_num, report_md, file_path)
                        st.session_state["last_weekly"] = report_md
                        st.session_state["last_weekly_mode"] = mode
                        st.success(f"✅ 周报已保存：{file_path}")

        with col2:
            st.subheader("📄 周报内容")
            if "last_weekly" in st.session_state:
                if "last_weekly_mode" in st.session_state:
                    st.caption(f"分析方式：{st.session_state['last_weekly_mode']}")
                st.markdown(st.session_state["last_weekly"])
                st.download_button(
                    label="📥 下载周报",
                    data=st.session_state["last_weekly"],
                    file_name=f"{week_num}_weekly.md",
                    mime="text/markdown",
                    key="download_weekly",
                )
            else:
                st.info("👈 选择日期并点击「生成周报」按钮")

    # ==================== 月报生成 ====================
    elif active_page == "monthly":
        st.header("📅 月报生成")

        col1, col2 = st.columns([1, 2])

        with col1:
            st.subheader("⚙️ 设置")
            month_date = st.date_input("选择月份中的某天", value=date.today(), key="month_date")
            month_date_str = month_date.strftime("%Y-%m-%d")
            month_start, month_end = get_month_range(month_date_str)
            month_str = month_date.strftime("%Y-%m")
            st.info(f"**{month_str}**\n\n📅 {month_start} 至 {month_end}")

            month_logs = get_daily_logs_by_date_range(config, month_start, month_end)
            st.metric("本月日志数", f"{len(month_logs)} 天")

            if month_logs:
                st.markdown("**已记录日期：**")
                for log in month_logs:
                    st.markdown(f"- {log['date']}（{log.get('main_line', '其他')}）")

            if st.button("📊 生成月报", type="primary", use_container_width=True):
                if not month_logs:
                    st.warning("⚠️ 本月没有日志记录")
                else:
                    with st.spinner("正在生成月报..."):
                        report_md = generate_monthly_report(month_logs, config, month_date_str)
                        file_path = save_report_file(config, report_md, "monthly", month_str)
                        save_report(config, "monthly", month_str, report_md, file_path)
                        st.session_state["last_monthly"] = report_md
                        st.success(f"✅ 月报已保存：{file_path}")

        with col2:
            st.subheader("📄 月报内容")
            if "last_monthly" in st.session_state:
                st.markdown(st.session_state["last_monthly"])
                st.download_button(
                    label="📥 下载月报",
                    data=st.session_state["last_monthly"],
                    file_name=f"{month_str}_monthly.md",
                    mime="text/markdown",
                    key="download_monthly",
                )
            else:
                st.info("👈 选择日期并点击「生成月报」按钮")

    # ==================== 历史记录 ====================
    elif active_page == "history":
        st.header("📚 历史记录查询与编辑")
        col_hist1, col_hist2 = st.columns([1, 1.5])

        with col_hist1:
            st.subheader("🔍 选择日期")
            all_dates = get_all_log_dates(config)

            if not all_dates:
                st.info("暂无历史记录")
                selected_date = None
            else:
                st.write(f"共 **{len(all_dates)}** 条记录")
                selected_date = st.selectbox("选择要查看的日期", all_dates, format_func=lambda x: x)

                if selected_date:
                    log_data = get_daily_log(config, selected_date)
                    if log_data:
                        st.markdown("---")
                        st.markdown(f"**📅 日期：** {log_data['date']}")
                        st.markdown(f"**🎯 主线：** {log_data.get('main_line', '其他')}")

                        col_edit, col_del = st.columns(2)
                        with col_edit:
                            if st.button("✏️ 编辑此记录", use_container_width=True):
                                st.session_state["editing_date"] = selected_date
                                st.session_state["edit_mode"] = True
                        with col_del:
                            if st.button("🗑️ 删除此记录", use_container_width=True):
                                delete_daily_log(config, selected_date)
                                st.success("已删除")
                                if "editing_date" in st.session_state:
                                    del st.session_state["editing_date"]
                                st.rerun()

                        stats = log_data.get("stats", {})
                        if stats:
                            st.markdown("---")
                            st.metric("涉及方向", stats.get("total_directions", 0))
                            st.metric("提炼要点", stats.get("total_points", 0))

        with col_hist2:
            st.subheader("📄 记录详情")

            if "editing_date" in st.session_state and st.session_state.get("edit_mode", False):
                edit_date = st.session_state["editing_date"]
                log_data = get_daily_log(config, edit_date)

                if log_data:
                    st.markdown(f"**编辑日期：** {edit_date}")
                    edited_text = st.text_area(
                        "编辑日志内容（可追加或删减）",
                        value=log_data["raw_text"],
                        height=300,
                        key="edit_text",
                    )

                    col_append, col_replace = st.columns(2)

                    with col_append:
                        append_text = st.text_area(
                            "追加新内容（将合并到原记录后）",
                            height=100,
                            placeholder="输入要追加的新内容...",
                            key="append_text",
                        )

                        if st.button("➕ 追加并重新分析", type="primary", use_container_width=True):
                            if append_text.strip():
                                combined_text = log_data["raw_text"] + "\n\n" + append_text
                                result, mode = do_analysis(combined_text, config, edit_date)
                                save_daily_log(config, edit_date, combined_text, result)
                                summary_md = format_daily_summary_md(result, edit_date, combined_text)
                                save_daily_log_file(config, summary_md, edit_date)
                                st.success(f"✅ 已追加并重新分析（{mode}）")
                                st.session_state["edit_mode"] = False
                                st.rerun()

                    with col_replace:
                        if st.button("🔄 全文替换并重新分析", use_container_width=True):
                            if edited_text.strip():
                                result, mode = do_analysis(edited_text, config, edit_date)
                                save_daily_log(config, edit_date, edited_text, result)
                                summary_md = format_daily_summary_md(result, edit_date, edited_text)
                                save_daily_log_file(config, summary_md, edit_date)
                                st.success(f"✅ 已更新并重新分析（{mode}）")
                                st.session_state["edit_mode"] = False
                                st.rerun()

                    if st.button("❌ 取消编辑"):
                        st.session_state["edit_mode"] = False
                        st.rerun()

            elif selected_date:
                log_data = get_daily_log(config, selected_date) if selected_date else None
                if log_data:
                    summary_data = {
                        "main_line": log_data["main_line"],
                        "main_line_info": config["main_lines"].get(log_data["main_line"], {}),
                        "overall": f"该日期记录围绕「{log_data['main_line']}」展开",
                        "directions": log_data["directions"],
                        "optimization_points": log_data.get("problems", []),
                        "next_plan": log_data["next_plan"],
                        "stats": log_data["stats"],
                    }
                    render_analysis_result(
                        summary_data, config, selected_date, log_data["raw_text"],
                        button_key_suffix="history",
                    )
                    with st.expander("查看原始日志"):
                        st.text(log_data["raw_text"])
            else:
                st.info("👈 请在左侧选择日期查看记录")

    # ==================== 设置 ====================
    elif active_page == "settings":
        st.header("⚙️ 系统设置")

        # 公开体验说明
        st.markdown("""
        <div style="background: #ecfdf5; border-left: 4px solid #10b981; border-radius: 8px; padding: 12px 16px; margin-bottom: 16px;">
            <p style="color: #065f46; margin: 0;"><b>🌐 公开体验说明</b></p>
            <p style="color: #065f46; margin: 8px 0 0 0; font-size: 0.9em;">
            本应用已部署为公开体验版本，所有数据通过<b>工作区 ID</b>隔离，互不干扰。<br>
            • 你的 API Key 和自定义配置仅保存在<b>当前浏览器会话</b>中，关闭后自动清除，不会留存服务器<br>
            • 日志数据保存在云端工作区中，可通过链接 <code>?workspace=xxxx</code> 恢复<br>
            • 建议使用「固定工作区」功能收藏你的专属工作区链接
            </p>
        </div>
        """, unsafe_allow_html=True)

        # ---- 大模型API设置 ----
        st.subheader("🤖 大模型 API 设置")
        st.markdown("启用后，日志和周报分析将使用大模型进行深度理解，效果更好但需要API Key。")

        # API类型提醒
        st.markdown("""
        <div style="background: #fef3c7; border-left: 4px solid #f59e0b; border-radius: 8px; padding: 12px 16px; margin-bottom: 16px;">
            <p style="color: #92400e; margin: 0;"><b>💡 API类型说明</b></p>
            <p style="color: #92400e; margin: 8px 0 0 0; font-size: 0.9em;">
            大模型API分为两类协议：<br>
            <b>1. OpenAI兼容协议</b>（OpenAI / DeepSeek / 国内多数服务商）：使用 <code>/chat/completions</code> 接口<br>
            <b>2. Anthropic协议</b>（Claude系列）：使用 <code>/v1/messages</code> 接口<br>
            请根据你的API服务商选择对应的类型。<br>
            <b>🔒 隐私保护：</b>API Key 仅保存在当前会话，不写入服务器文件。
            </p>
        </div>
        """, unsafe_allow_html=True)

        api_config = load_api_config()

        # 免费 API 推荐提示
        st.markdown("""
        <div style="background: #dbeafe; border-left: 4px solid #3b82f6; border-radius: 8px; padding: 12px 16px; margin-bottom: 16px;">
            <p style="color: #1e40af; margin: 0;"><b>🎁 免费 API 推荐：Agnes AI</b></p>
            <p style="color: #1e40af; margin: 8px 0 0 0; font-size: 0.9em;">
            Agnes AI 提供<b>无限期、不限量、完全免费</b>的大模型 API，兼容 OpenAI 协议，开箱即用。<br>
            👉 <a href="https://agnes-ai.com/" target="_blank">点击注册 Agnes AI</a>，登录后在控制台创建 API Key 即可使用。<br>
            <b>体验步骤：</b>下方选择「Agnes AI（免费推荐）」→ 填入你的 API Key → 启用 → 保存
            </p>
        </div>
        """, unsafe_allow_html=True)

        col_api1, col_api2 = st.columns(2)
        with col_api1:
            api_enabled = st.checkbox("启用大模型API", value=api_config.get("enabled", False))
            provider_options = ["agnes", "deepseek", "openai", "anthropic", "custom"]
            provider_labels = {
                "agnes": "Agnes AI（免费推荐）",
                "deepseek": "DeepSeek",
                "openai": "OpenAI",
                "anthropic": "Anthropic (Claude)",
                "custom": "自定义",
            }
            current_provider = api_config.get("provider", "agnes")
            provider_idx = provider_options.index(current_provider) if current_provider in provider_options else 0
            provider = st.selectbox(
                "API服务商类型",
                provider_options,
                index=provider_idx,
                format_func=lambda x: provider_labels.get(x, x),
            )
            api_key = st.text_input("API Key", value=api_config.get("api_key", ""), type="password")

        with col_api2:
            default_urls = {
                "agnes": "https://apihub.agnes-ai.com/v1",
                "deepseek": "https://api.deepseek.com/v1",
                "openai": "https://api.openai.com/v1",
                "anthropic": "https://api.anthropic.com",
                "custom": "",
            }
            default_models = {
                "agnes": "agnes-2.0-flash",
                "deepseek": "deepseek-chat",
                "openai": "gpt-4o-mini",
                "anthropic": "claude-3-5-sonnet-20241022",
                "custom": "",
            }
            base_url = st.text_input("Base URL", value=api_config.get("base_url", default_urls.get(provider, "")))
            model = st.text_input("模型名称", value=api_config.get("model", default_models.get(provider, "")))

            st.markdown("**常见配置参考：**")
            st.markdown("- **Agnes AI**（免费推荐，OpenAI兼容）：`https://apihub.agnes-ai.com/v1`，模型 `agnes-2.0-flash`")
            st.markdown("- **DeepSeek**（OpenAI兼容）：`https://api.deepseek.com/v1`，模型 `deepseek-chat`")
            st.markdown("- **OpenAI**（OpenAI兼容）：`https://api.openai.com/v1`，模型 `gpt-4o-mini`")
            st.markdown("- **Anthropic**（Claude）：`https://api.anthropic.com`，模型 `claude-3-5-sonnet-20241022`")

        col_save_api, col_test_api = st.columns(2)

        with col_save_api:
            if st.button("💾 保存API配置", type="primary", use_container_width=True):
                new_api_config = {
                    "enabled": api_enabled,
                    "provider": provider,
                    "api_key": api_key,
                    "base_url": base_url,
                    "model": model,
                }
                save_api_config(new_api_config)
                # 弹出配置成功提示
                if api_enabled and api_key:
                    st.success(f"✅ API配置已保存！\n\n📋 当前配置：\n- 服务商：{provider}\n- 模型：{model}\n- 状态：已启用")
                else:
                    st.warning(f"⚠️ 配置已保存，但API未启用或未填写Key\n\n📋 当前配置：\n- 服务商：{provider}\n- 模型：{model}\n- 状态：未启用")
                st.rerun()

        with col_test_api:
            if st.button("🔌 测试连接", use_container_width=True):
                test_config = {
                    "enabled": api_enabled,
                    "provider": provider,
                    "api_key": api_key,
                    "base_url": base_url,
                    "model": model,
                }
                with st.spinner("正在测试连接..."):
                    from src.llm_analyzer import test_api_connection
                    success, message = test_api_connection(test_config)
                    if success:
                        st.success(f"✅ {message}")
                    else:
                        st.error(f"❌ {message}")

        st.markdown("---")

        # ---- 自定义科研主线 ----
        st.subheader("🎯 自定义科研主线")
        st.markdown("添加或删除你的研究主线。每个主线包含名称、描述、颜色。")

        main_lines = config.get("main_lines", {})

        for line_name, line_info in list(main_lines.items()):
            col_ml1, col_ml2, col_ml3, col_ml4 = st.columns([2, 3, 2, 1])
            with col_ml1:
                st.text(line_name)
            with col_ml2:
                st.text(line_info.get("description", ""))
            with col_ml3:
                st.color_picker("颜色", value=line_info.get("color", "#64748b"), key=f"ml_color_{line_name}", disabled=True)
            with col_ml4:
                if st.button("删除", key=f"del_ml_{line_name}"):
                    del main_lines[line_name]
                    user_config = {"main_lines": main_lines, "directions": config.get("directions", {})}
                    save_user_config(user_config)
                    st.success(f"已删除主线：{line_name}")
                    st.rerun()

        st.markdown("**添加新主线：**")
        col_new_ml1, col_new_ml2, col_new_ml3 = st.columns([2, 3, 2])
        with col_new_ml1:
            new_ml_name = st.text_input("主线名称", key="new_ml_name", placeholder="如：博士论文")
        with col_new_ml2:
            new_ml_desc = st.text_input("主线描述", key="new_ml_desc", placeholder="如：博士学位论文的撰写")
        with col_new_ml3:
            new_ml_color = st.color_picker("颜色", value="#3b82f6", key="new_ml_color")

        if st.button("➕ 添加主线"):
            if new_ml_name:
                main_lines[new_ml_name] = {"description": new_ml_desc, "color": new_ml_color}
                user_config = {"main_lines": main_lines, "directions": config.get("directions", {})}
                save_user_config(user_config)
                st.success(f"已添加主线：{new_ml_name}")
                st.rerun()

        st.markdown("---")

        # ---- 自定义研究方向 ----
        st.subheader("📋 自定义研究方向")
        st.markdown("添加或删除研究方向。每个方向包含名称、图标、颜色、关键词。")

        directions = config.get("directions", {})

        for dir_name, dir_info in list(directions.items()):
            with st.expander(f"{dir_info.get('icon', '📌')} {dir_name} - {dir_info.get('description', '')}"):
                st.text(f"关键词：{', '.join(dir_info.get('keywords', []))}")
                if st.button("删除此方向", key=f"del_dir_{dir_name}"):
                    del directions[dir_name]
                    user_config = {"main_lines": config.get("main_lines", {}), "directions": directions}
                    save_user_config(user_config)
                    st.success(f"已删除方向：{dir_name}")
                    st.rerun()

        st.markdown("**添加新方向：**")
        col_new_d1, col_new_d2, col_new_d3 = st.columns(3)
        with col_new_d1:
            new_d_name = st.text_input("方向名称", key="new_d_name", placeholder="如：理论推导")
        with col_new_d2:
            new_d_desc = st.text_input("方向描述", key="new_d_desc", placeholder="如：理论分析与公式推导")
        with col_new_d3:
            new_d_icon = st.text_input("图标", key="new_d_icon", value="📌", placeholder="如：📐")

        new_d_color = st.color_picker("颜色", value="#10b981", key="new_d_color")
        new_d_keywords = st.text_input("关键词（逗号分隔）", key="new_d_keywords", placeholder="如：理论,推导,公式,证明")

        if st.button("➕ 添加方向"):
            if new_d_name and new_d_keywords:
                keywords = [k.strip() for k in new_d_keywords.split(",") if k.strip()]
                directions[new_d_name] = {
                    "description": new_d_desc,
                    "icon": new_d_icon,
                    "color": new_d_color,
                    "keywords": keywords,
                }
                user_config = {"main_lines": config.get("main_lines", {}), "directions": directions}
                save_user_config(user_config)
                st.success(f"已添加方向：{new_d_name}")
                st.rerun()

        st.markdown("---")

        # ---- 重置配置 ----
        st.subheader("🔄 重置配置")
        st.markdown("清除当前工作区的自定义主线和方向，恢复为系统默认配置。")
        if st.button("⚠️ 重置为默认配置"):
            if "user_config" in st.session_state:
                del st.session_state["user_config"]
            st.success("已重置为默认配置")
            st.rerun()


if __name__ == "__main__":
    main()
