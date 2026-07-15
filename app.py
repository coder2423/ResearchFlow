# ResearchFlow - 科研日志与汇报自动生成系统
# Streamlit 主应用（左侧栏布局 + 美化排版 + API配置提示 + 多用户工作区隔离）
import sys
import json
import html
import base64
from pathlib import Path
from datetime import datetime, date, timedelta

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
    get_all_daily_logs,
    delete_daily_log,
    save_report,
    export_workspace,
    import_workspace,
)
from src.summarize import summarize_daily, format_daily_summary_md, enrich_summary_with_local_insights
from src.report_generator import (
    generate_weekly_report,
    generate_monthly_report,
    generate_monthly_report_smart,
    save_report_file,
    save_daily_log_file,
    get_week_range,
    get_month_range,
    get_week_number,
)
from src.demo_data import load_demo_logs
from src.ppt_generator import generate_weekly_ppt
from src.attachments import save_log_images, existing_image_paths, MAX_IMAGES_PER_LOG
from src.security import (
    MAX_IMPORT_BYTES,
    MAX_LOG_CHARS,
    generate_workspace_id,
    normalize_workspace_id,
    safe_hex_color,
    validate_api_endpoint,
)

CONFIG_PATH = ROOT_DIR / "config.yaml"
USER_CONFIG_PATH = ROOT_DIR / "user_config.json"
API_CONFIG_PATH = ROOT_DIR / "api_config.json"
LOGO_PATH = ROOT_DIR / "assets" / "researchflow-logo.png"
HERO_POSTER_PATH = ROOT_DIR / "assets" / "researchflow-hero-poster.webp"
API_SECURITY_VERSION = 2
API_WIDGET_KEYS = (
    "settings_api_enabled",
    "settings_api_provider",
    "settings_api_key",
    "settings_api_url",
    "settings_api_model",
    "confirm_clear_api",
)


def default_api_config():
    """返回不包含凭据的安全默认配置。"""
    return {
        "enabled": False,
        "provider": "agnes",
        "api_key": "",
        "base_url": "https://apihub.agnes-ai.com/v1",
        "model": "agnes-2.0-flash",
    }


def get_logo_data_uri():
    """将项目 Logo 内嵌进品牌首屏，部署时无需额外静态文件服务。"""
    if not LOGO_PATH.exists():
        return ""
    payload = base64.b64encode(LOGO_PATH.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{payload}"


def get_hero_poster_data_uri():
    """读取欢迎页宣传海报。"""
    if not HERO_POSTER_PATH.exists():
        return ""
    payload = base64.b64encode(HERO_POSTER_PATH.read_bytes()).decode("ascii")
    return f"data:image/webp;base64,{payload}"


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
            raw_id = query_params["workspace"]
            if isinstance(raw_id, list):
                raw_id = raw_id[0] if raw_id else ""
            ws_id = normalize_workspace_id(raw_id)
            if ws_id:
                st.session_state["workspace_id"] = ws_id
                return ws_id
    except Exception:
        pass

    # 2. 从 session_state 读取
    if "workspace_id" in st.session_state:
        ws_id = normalize_workspace_id(st.session_state["workspace_id"])
        if ws_id:
            return ws_id

    # 3. 新生成一个 128 位不可猜测工作区令牌
    new_id = generate_workspace_id()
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
    """只从当前 Streamlit 会话读取 API 配置，绝不自动加载磁盘密钥。"""
    # 旧版本可能已经从 api_config.json 把密钥带入会话；升级后一次性清除。
    if st.session_state.get("_api_security_version") != API_SECURITY_VERSION:
        st.session_state.pop("api_config", None)
        for key in API_WIDGET_KEYS:
            st.session_state.pop(key, None)
        st.session_state["_api_security_version"] = API_SECURITY_VERSION
    return dict(st.session_state.get("api_config", default_api_config()))


def save_api_config(api_config):
    """保存API配置到 session_state（多用户隔离，不写文件）"""
    st.session_state["api_config"] = dict(api_config)
    st.session_state["_api_security_version"] = API_SECURITY_VERSION


def clear_api_config(remove_legacy_file=True):
    """清除会话凭据、API 输入组件状态以及旧版磁盘配置。"""
    st.session_state["api_config"] = default_api_config()
    st.session_state["_api_security_version"] = API_SECURITY_VERSION
    for key in API_WIDGET_KEYS:
        st.session_state.pop(key, None)
    if remove_legacy_file:
        try:
            API_CONFIG_PATH.unlink(missing_ok=True)
        except OSError:
            st.session_state["_api_clear_file_warning"] = True
    st.session_state["_api_clear_notice"] = True


def reset_all_preferences():
    """恢复分类默认值并同步清除所有 API 凭据。"""
    st.session_state.pop("user_config", None)
    for key in ("quickstart_daily_results", "quickstart_weekly_results", "last_summary"):
        st.session_state.pop(key, None)
    clear_api_config(remove_legacy_file=True)
    st.session_state["_reset_all_notice"] = True


def save_user_config(user_config):
    """保存用户配置并让所有本地分析结果立即失效，下一次分析使用新分类。"""
    st.session_state["user_config"] = user_config
    st.session_state["config_revision"] = st.session_state.get("config_revision", 0) + 1
    for key in ("quickstart_daily_results", "quickstart_weekly_results", "last_summary"):
        st.session_state.pop(key, None)


# ==================== 渲染辅助函数 ====================

def render_direction_card(dir_name, dir_data, dir_config):
    """渲染单个工作方向的卡片"""
    icon = html.escape(str(dir_config.get("icon", "📌"))[:8])
    color = safe_hex_color(dir_config.get("color"))
    safe_name = html.escape(str(dir_name))
    points = dir_data.get("points", [])
    notes = dir_data.get("notes", [])

    st.markdown(
        f"""
        <div style="background: linear-gradient(135deg, {color}15 0%, {color}05 100%);
                    border-left: 4px solid {color};
                    border-radius: 8px;
                    padding: 16px;
                    margin-bottom: 12px;">
            <h4 style="color: {color}; margin: 0 0 8px 0;">{icon} {safe_name}</h4>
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
                f'<p style="color: #64748b; font-size: 0.85em; margin-left: 16px;">• {html.escape(str(note))}</p>',
                unsafe_allow_html=True,
            )


def render_main_line_badge(main_line, config):
    """渲染主线标签"""
    main_lines = config.get("main_lines", {})
    info = main_lines.get(main_line, {"description": "", "color": "#64748b"})
    color = safe_hex_color(info.get("color"))
    desc = html.escape(str(info.get("description", "")))
    safe_main_line = html.escape(str(main_line))

    st.markdown(
        f"""
        <div style="background: {color}20;
                    border: 2px solid {color};
                    border-radius: 12px;
                    padding: 16px;
                    text-align: center;
                    margin-bottom: 16px;">
            <h2 style="color: {color}; margin: 0;">🎯 {safe_main_line}</h2>
            <p style="color: #64748b; margin: 8px 0 0 0;">{desc}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_stats_cards(stats):
    """渲染统计卡片"""
    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric("涉及方向", f"{stats.get('total_directions', 0)} 个")
    with col2:
        st.metric("提炼要点", f"{stats.get('total_points', 0)} 条")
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
                <p style="color: #0369a1; margin: 0;"><b>📝 整体评估：</b>{html.escape(str(summary_data['overall']))}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    main_line = summary_data.get("main_line", "其他")
    render_main_line_badge(main_line, config)
    render_stats_cards(summary_data.get("stats", {}))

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
    else:
        st.info("未识别到明确的后续计划；建议补充具体动作、对象和时间节点。")

    insights = summary_data.get("insights", {})
    stats = summary_data.get("stats", {})
    st.markdown("---")
    st.subheader("🔎 科研质量检查")
    quality_cols = st.columns(4)
    with quality_cols[0]:
        st.metric("证据性记录", f"{stats.get('evidence_count', len(insights.get('evidence', [])))} 条")
    with quality_cols[1]:
        st.metric("可复现性完整度", f"{stats.get('reproducibility_score', 0)}%")
    with quality_cols[2]:
        st.metric("计划清晰度", f"{stats.get('plan_clarity', 0)}%")
    with quality_cols[3]:
        st.metric("分类覆盖率", f"{stats.get('classification_coverage', 0)}%")
    if insights.get("achievements") or insights.get("missing_reproducibility"):
        with st.expander("查看产出证据与记录缺口"):
            if insights.get("achievements"):
                st.markdown("**阶段性产出**")
                for item in insights["achievements"]:
                    st.markdown(f"- {item}")
            if insights.get("missing_reproducibility"):
                st.markdown("**建议补充的可复现信息**")
                st.markdown("、".join(insights["missing_reproducibility"]))

    st.markdown("---")
    summary_md = format_daily_summary_md(summary_data, log_date_str, raw_text)
    st.download_button(
        label="📥 下载日报 Markdown",
        data=summary_md,
        file_name=f"{log_date_str}_daily.md",
        mime="text/markdown",
        key=f"download_daily_{log_date_str}_{button_key_suffix}",
    )


def do_analysis(raw_text, config, log_date_str, engine="auto"):
    """执行日报分析；engine 可显式选择 local、ai 或 auto。"""
    api_config = load_api_config()

    use_ai = engine == "ai" or (
        engine == "auto" and api_config.get("enabled") and api_config.get("api_key")
    )
    if use_ai and not (api_config.get("enabled") and api_config.get("api_key")):
        st.warning("尚未配置可用的大模型 API，本次使用本地分析；可在设置中心快速接入。")
        use_ai = False

    if use_ai:
        from src.llm_analyzer import analyze_with_llm

        with st.spinner("🤖 正在使用大模型分析..."):
            result = analyze_with_llm(raw_text, config, api_config)
            if result and "error" not in result:
                enriched = enrich_summary_with_local_insights(raw_text, result)
                local_reference = summarize_daily(raw_text, config, log_date_str)
                for key in ("classification_coverage", "unclassified_sentences"):
                    enriched.setdefault("stats", {})[key] = local_reference.get("stats", {}).get(key, 0)
                return enriched, "AI 语义分析"
            elif result and "error" in result:
                st.warning(f"大模型API调用失败：{result['error']}，已回退到默认分析")
            else:
                st.warning("大模型API未返回结果，已回退到默认分析")

    with st.spinner("正在分析日志..."):
        result = summarize_daily(raw_text, config, log_date_str)
        return result, "本地可解释分析"


def calculate_streak(logs):
    """计算截至最近记录日的连续记录天数。"""
    if not logs:
        return 0
    days = sorted({datetime.strptime(log["date"], "%Y-%m-%d").date() for log in logs}, reverse=True)
    streak = 1
    for previous, current in zip(days, days[1:]):
        if previous - current == timedelta(days=1):
            streak += 1
        else:
            break
    return streak


def render_homepage(config):
    """默认欢迎页：用宣传海报解释产品价值，不预先进入任何工作台功能。"""
    poster_uri = get_hero_poster_data_uri()
    poster_style = f"background-image:linear-gradient(90deg,rgba(3,8,24,.95) 0%,rgba(3,8,24,.78) 35%,rgba(3,8,24,.08) 72%),url('{poster_uri}');"
    st.markdown(
        f"""
        <section class="welcome-poster" style="{poster_style}">
            <div class="poster-copy">
                <div class="eyebrow-light">你身边的科研助手</div>
                <h2><span>让每一天的科研进展</span><span>都成为可复盘的成长轨迹</span></h2>
                <p><span>从论文、代码与实验记录出发</span><span>沉淀为日报、周报与可编辑的组会材料</span></p>
                <div class="poster-tags"><span>本地可解释</span><span>AI 可增强</span><span>数据可追溯</span></div>
            </div>
        </section>
        """,
        unsafe_allow_html=True,
    )
    action_a, action_b, spacer = st.columns([1.35, 1.15, 3.5])
    with action_a:
        if st.button("开始五分钟体验", type="primary", use_container_width=True, key="home_quickstart"):
            st.session_state["active_page"] = "dashboard"
            st.rerun()
    with action_b:
        if st.button("记录今天的科研", use_container_width=True, key="home_daily"):
            st.session_state["active_page"] = "daily"
            st.rerun()
    st.markdown(
        """
        <div class="home-value-grid">
            <div><b>01 · CAPTURE</b><h3>记录真实过程</h3><p>文字与实验图片共同保存，不让关键细节散落。</p></div>
            <div><b>02 · REFLECT</b><h3>建立研究脉络</h3><p>识别主线、方向、证据、问题与下一步行动。</p></div>
            <div><b>03 · PRESENT</b><h3>形成汇报材料</h3><p>从一周日志生成周报和可继续编辑的 PPT。</p></div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _analyzed_log(log, config):
    """按最新个性化配置临时分析一条日志，供本地周报和 PPT 使用。"""
    summary = summarize_daily(log.get("raw_text", ""), config, log.get("date"))
    return {
        **log,
        "main_line": summary.get("main_line", "其他"),
        "directions": summary.get("directions", {}),
        "problems": summary.get("optimization_points", []),
        "next_plan": summary.get("next_plan", []),
        "stats": summary.get("stats", {}),
    }


def render_quickstart_analysis(summary, mode, config):
    """紧凑展示一次快速入门分析，便于并列比较本地与 AI。"""
    st.caption(f"实际引擎：{mode}")
    render_main_line_badge(summary.get("main_line", "其他"), config)
    st.write(summary.get("overall", ""))
    stats = summary.get("stats", {})
    cols = st.columns(4)
    cols[0].metric("研究方向", stats.get("total_directions", 0))
    cols[1].metric("证据记录", stats.get("evidence_count", 0))
    cols[2].metric("可复现性", f"{stats.get('reproducibility_score', 0)}%")
    cols[3].metric("分类覆盖", f"{stats.get('classification_coverage', 0)}%")
    for name, data in summary.get("directions", {}).items():
        with st.expander(f"{name} · {len(data.get('points', []))} 项", expanded=False):
            for point in data.get("points", []):
                st.markdown(f"- {point}")
    problems = summary.get("optimization_points", [])
    plans = summary.get("next_plan", [])
    if problems:
        st.markdown("**识别到的问题**：" + "；".join(problems[:3]))
    if plans:
        st.markdown("**后续计划**：" + "；".join(plans[:3]))
    else:
        st.info("这一天没有明确写出后续计划，系统未自动编造。")


def render_dashboard(config):
    """分步骤体验个性化设置、原文导入、主动分析以及周报/PPT 对比。"""
    st.markdown(
        """
        <div class="empty-hero quickstart-hero">
            <div class="eyebrow">GUIDED EXPERIENCE · 5 MINUTES</div>
            <h2>用六天科研记录，完成从日志到组会汇报的闭环</h2>
            <p>先确定个性化分类和分析引擎，再导入原始记录；每一次分析和汇报生成都由你主动确认。</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    api_config = load_api_config()
    ai_ready = bool(api_config.get("enabled") and api_config.get("api_key"))
    today_str = date.today().strftime("%Y-%m-%d")
    current_start, current_end = get_week_range(today_str)
    current_logs = get_daily_logs_by_date_range(config, current_start, current_end)

    st.markdown("### ① 个性化你的体验")
    setup_left, setup_right = st.columns([1.15, 1], gap="large")
    with setup_left:
        with st.container(border=True):
            st.markdown("**先选择本次体验的分析引擎**")
            engine_choice = st.radio(
                "分析引擎",
                ["本地分析", "AI 分析"],
                horizontal=True,
                key="quickstart_engine",
                label_visibility="collapsed",
            )
            if engine_choice == "本地分析":
                st.success("无需联网 · 使用当前主线与方向配置 · 过程可解释")
            elif ai_ready:
                st.success(f"已连接模型 · {api_config.get('model', '未知模型')}")
            else:
                st.warning("尚未配置可用的 AI API，请先前往设置中心。")
    with setup_right:
        with st.container(border=True):
            st.markdown("**当前个性化分类**")
            st.caption(f"{len(config.get('main_lines', {}))} 条研究主线 · {len(config.get('directions', {}))} 个研究方向")
            st.caption("设置保存后会立即进入本地分析，不需要重启应用。")
            if st.button("打开个性化设置", use_container_width=True, key="quickstart_open_settings"):
                st.session_state["active_page"] = "settings"
                st.rerun()

    st.markdown("### ② 导入原始示例，不自动分析")
    import_col, note_col = st.columns([1.35, 3.65], vertical_alignment="center")
    with import_col:
        if st.button(
            "导入 / 刷新六天示例",
            type="primary",
            use_container_width=True,
            key="quickstart_import_demo",
        ):
            anchor = date.today()
            if current_logs:
                for week_offset in range(1, 53):
                    candidate = date.today() - timedelta(days=7 * week_offset)
                    start, end = get_week_range(candidate.strftime("%Y-%m-%d"))
                    if not get_daily_logs_by_date_range(config, start, end):
                        anchor = candidate
                        break
            dates = load_demo_logs(config, anchor, analyze=False)
            st.session_state["quickstart_anchor"] = dates[0]
            st.session_state["quickstart_daily_results"] = {}
            st.session_state["quickstart_weekly_results"] = {}
            st.success("只导入了六天原始记录，尚未执行任何分析。")
            st.rerun()
    with note_col:
        st.caption("示例会写入最近的空白周以避免覆盖；导入阶段只保存原文，后续由你选择日期和引擎后确认分析。")

    anchor_str = st.session_state.get("quickstart_anchor")
    if not anchor_str:
        st.info("完成上方两项设置后导入示例，下一步才会出现日期选择与确认分析。")
        return
    demo_start, demo_end = get_week_range(anchor_str)
    demo_logs = get_daily_logs_by_date_range(config, demo_start, demo_end)
    if not demo_logs:
        st.warning("示例记录已被删除，请重新导入。")
        return

    st.markdown("### ③ 选择一天，确认后再分析")
    labels = {f"{log['date']} · 第 {index} 天": log for index, log in enumerate(demo_logs, 1)}
    selected_label = st.selectbox("选择要分析的日期", list(labels), key="quickstart_day")
    selected_log = labels[selected_label]
    with st.expander("查看这一天的原始记录", expanded=True):
        st.write(selected_log.get("raw_text", ""))

    selected_engine = "ai" if engine_choice == "AI 分析" else "local"
    analysis_disabled = selected_engine == "ai" and not ai_ready
    confirm_col, compare_hint = st.columns([1.35, 3.65], vertical_alignment="center")
    with confirm_col:
        if st.button(
            f"确认使用{engine_choice}",
            type="primary",
            use_container_width=True,
            disabled=analysis_disabled,
            key="quickstart_confirm_daily",
        ):
            result, mode = do_analysis(selected_log["raw_text"], config, selected_log["date"], selected_engine)
            results = dict(st.session_state.get("quickstart_daily_results", {}))
            results[f"{selected_log['date']}|{selected_engine}"] = {"summary": result, "mode": mode}
            st.session_state["quickstart_daily_results"] = results
            st.success(f"分析完成 · {mode}")
    with compare_hint:
        st.caption("完成一种引擎后，可切换上方引擎并再次确认；同一天的两份结果会保留在下方标签页中，便于对比。")

    daily_results = st.session_state.get("quickstart_daily_results", {})
    available = []
    for key, label in (("local", "本地分析结果"), ("ai", "AI 分析结果")):
        value = daily_results.get(f"{selected_log['date']}|{key}")
        if value:
            available.append((label, value))
    if available:
        tabs = st.tabs([item[0] for item in available])
        for tab, (_, payload) in zip(tabs, available):
            with tab:
                render_quickstart_analysis(payload["summary"], payload["mode"], config)

    st.markdown("### ④ 选择引擎，确认生成周报与 PPT")
    st.caption("周报和 PPT 不会随日报自动生成；切换引擎后再次确认，可保留两套汇报结果进行比较。")
    with st.container(border=True):
        generate_col, status_col = st.columns([1.45, 3.55], vertical_alignment="center")
        with generate_col:
            if st.button(
                f"使用{engine_choice}生成周报 + PPT",
                type="primary",
                use_container_width=True,
                disabled=analysis_disabled,
                key="quickstart_confirm_weekly",
            ):
                prepared_logs = [_analyzed_log(log, config) for log in demo_logs]
                selected_api = api_config if selected_engine == "ai" else None
                with st.spinner("正在建立本周研究脉络与汇报材料..."):
                    report_md, mode, analysis_data = generate_weekly_report(
                        prepared_logs, config, anchor_str, selected_api, return_data=True
                    )
                    ppt_bytes = generate_weekly_ppt(prepared_logs, anchor_str, analysis_data, mode)
                results = dict(st.session_state.get("quickstart_weekly_results", {}))
                results[selected_engine] = {"report": report_md, "ppt": ppt_bytes, "mode": mode}
                st.session_state["quickstart_weekly_results"] = results
                st.success(f"周报与 PPT 已生成 · {mode}")
        with status_col:
            st.caption(f"本周共 {len(demo_logs)} 天原始记录；本地路径会使用最新个性化配置重新分析全部日志。")

    weekly_results = st.session_state.get("quickstart_weekly_results", {})
    weekly_available = [(key, weekly_results[key]) for key in ("local", "ai") if key in weekly_results]
    if weekly_available:
        tabs = st.tabs(["本地汇报" if key == "local" else "AI 汇报" for key, _ in weekly_available])
        for tab, (key, payload) in zip(tabs, weekly_available):
            with tab:
                st.caption(f"实际生成引擎：{payload['mode']}")
                with st.expander("预览周报", expanded=True):
                    st.markdown(payload["report"])
                download_md, download_ppt = st.columns(2)
                download_md.download_button(
                    "下载周报 Markdown",
                    payload["report"],
                    file_name=f"researchflow_demo_{key}_weekly.md",
                    mime="text/markdown",
                    key=f"quickstart_download_md_{key}",
                    use_container_width=True,
                )
                download_ppt.download_button(
                    "下载组会 PPTX",
                    payload["ppt"],
                    file_name=f"researchflow_demo_{key}_group_meeting.pptx",
                    mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    key=f"quickstart_download_ppt_{key}",
                    use_container_width=True,
                )


def render_data_settings(config):
    """数据、备份与隐私设置。"""
    st.markdown("### 数据与隐私")
    st.caption("管理工作区数据的流转方式，并了解公开体验版的安全边界。")
    st.markdown(
        """
        <div style="background:linear-gradient(135deg,#eff6ff,#ecfeff);border:1px solid #bfdbfe;border-radius:16px;padding:18px 20px;margin:14px 0 22px;">
            <div style="color:#1e40af;font-weight:800;margin-bottom:8px;">🔐 你的数据如何被处理</div>
            <div style="color:#475569;font-size:.86rem;line-height:1.8;">
            工作区链接相当于访问凭证，请勿公开分享；API Key 仅保存在当前会话。启用第三方模型后，日志会发送给对应服务商。Community Cloud 本地文件可能重置，建议定期备份。
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    backup_payload = export_workspace(config)
    backup_bytes = json.dumps(backup_payload, ensure_ascii=False, indent=2).encode("utf-8")
    export_col, import_col = st.columns(2)
    with export_col:
        st.markdown("#### 导出工作区")
        st.caption("保存日志、附件路径和已生成报告，不包含 API Key；实验图片文件请另行归档。")
        st.download_button(
            "⬇️ 下载 JSON 备份",
            data=backup_bytes,
            file_name=f"researchflow_backup_{date.today().isoformat()}.json",
            mime="application/json",
            use_container_width=True,
        )
        st.caption(f"包含 {len(backup_payload['daily_logs'])} 条日志 · {len(backup_payload['reports'])} 份报告")
    with import_col:
        st.markdown("#### 恢复与迁移")
        st.caption("合并其他工作区备份；同日期日志将被覆盖。")
        uploaded_backup = st.file_uploader(
            "选择备份文件",
            type=["json"],
            key="settings_backup_upload",
            help="文件上限 2 MB",
        )
        if uploaded_backup and st.button("校验并导入", key="settings_import_backup", use_container_width=True):
            if uploaded_backup.size > MAX_IMPORT_BYTES:
                st.error("备份文件超过 2 MB 限制")
            else:
                try:
                    payload = json.loads(uploaded_backup.getvalue().decode("utf-8"))
                    log_count, report_count = import_workspace(config, payload)
                    st.success(f"导入完成：{log_count} 条日志，{report_count} 份报告")
                    st.rerun()
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                    st.error(f"导入失败：{exc}")


def render_ai_settings():
    """AI 分析引擎设置。"""
    st.markdown("### AI 分析引擎")
    st.caption("基础分类无需 API；接入大模型后，可获得更自然的语义提炼和周报总结。")
    api_config = load_api_config()
    if st.session_state.pop("_api_clear_notice", False):
        st.success("API 凭据已从当前会话和旧版本地配置中清除。")
    if st.session_state.pop("_api_clear_file_warning", False):
        st.warning("会话凭据已清除，但旧版 api_config.json 暂时无法删除；请关闭占用它的程序后重试。")

    enabled_now = bool(api_config.get("enabled") and api_config.get("api_key"))
    status_color = "#059669" if enabled_now else "#64748b"
    status_text = f"已连接 · {api_config.get('model', '未知模型')}" if enabled_now else "本地规则模式"
    st.markdown(
        f"""
        <div style="display:flex;align-items:center;gap:12px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:15px;padding:15px 18px;margin:14px 0 22px;">
            <div style="width:10px;height:10px;border-radius:50%;background:{status_color};box-shadow:0 0 0 5px {status_color}18;"></div>
            <div><b style="color:#0f172a;">{html.escape(status_text)}</b><div style="color:#64748b;font-size:.8rem;margin-top:2px;">API Key 仅保存在当前浏览器会话</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        """
        <div class="agnes-card">
            <div><b>✦ 新手推荐 · Agnes AI</b><p>提供便于体验的 OpenAI 兼容接口；免费额度与模型可用性请以服务商页面为准。</p></div>
            <a href="https://app.agnes-ai.com/" target="_blank" rel="noopener noreferrer">打开 Agnes 获取 API Key ↗</a>
        </div>
        """,
        unsafe_allow_html=True,
    )

    api_enabled = st.toggle(
        "启用大模型分析",
        value=api_config.get("enabled", False),
        key="settings_api_enabled",
    )
    provider_options = ["agnes", "deepseek", "openai", "anthropic", "custom"]
    provider_labels = {
        "agnes": "Agnes AI（OpenAI 兼容）",
        "deepseek": "DeepSeek",
        "openai": "OpenAI",
        "anthropic": "Anthropic (Claude)",
        "custom": "自定义兼容接口",
    }
    current_provider = api_config.get("provider", "agnes")
    provider_idx = provider_options.index(current_provider) if current_provider in provider_options else 0

    config_left, config_right = st.columns(2)
    with config_left:
        provider = st.selectbox(
            "API 服务商",
            provider_options,
            index=provider_idx,
            format_func=lambda value: provider_labels.get(value, value),
            key="settings_api_provider",
        )
        api_key = st.text_input(
            "API Key",
            value=api_config.get("api_key", ""),
            type="password",
            key="settings_api_key",
            placeholder="仅在当前会话中使用",
        )
    with config_right:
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
        base_url = st.text_input(
            "Base URL",
            value=api_config.get("base_url") or default_urls.get(provider, ""),
            key="settings_api_url",
        )
        model = st.text_input(
            "模型名称",
            value=api_config.get("model") or default_models.get(provider, ""),
            key="settings_api_model",
        )

    with st.expander("查看协议与隐私说明"):
        st.markdown(
            "OpenAI、DeepSeek、Agnes 与多数自定义服务使用 `/chat/completions`；Anthropic 使用 `/v1/messages`。"
            "启用前请确认服务商的数据政策，并避免发送涉密或未脱敏材料。"
        )

    save_col, test_col, _ = st.columns([1.25, 1.25, 2])
    new_api_config = {
        "enabled": api_enabled,
        "provider": provider,
        "api_key": api_key,
        "base_url": base_url,
        "model": model,
    }
    with save_col:
        if st.button("保存配置", type="primary", key="settings_save_api", use_container_width=True):
            endpoint_valid, endpoint_message = validate_api_endpoint(base_url, model)
            if api_enabled and api_key and not endpoint_valid:
                st.error(f"API 配置未保存：{endpoint_message}")
            else:
                save_api_config(new_api_config)
                st.success("AI 分析配置已保存")
                st.rerun()
    with test_col:
        if st.button("测试连接", key="settings_test_api", use_container_width=True):
            with st.spinner("正在测试连接..."):
                from src.llm_analyzer import test_api_connection

                success, message = test_api_connection(new_api_config)
                (st.success if success else st.error)(message)

    st.markdown("---")
    st.markdown("#### 清除 API 凭据")
    st.caption("立即移除当前会话中的 API Key，并删除旧版本可能留下的本地 api_config.json；不会影响科研日志。")
    confirm_clear_api = st.checkbox("我确认清除 API Key 与模型连接配置", key="confirm_clear_api")
    st.button(
        "清除 API 凭据",
        key="settings_clear_api",
        disabled=not confirm_clear_api,
        on_click=clear_api_config,
        kwargs={"remove_legacy_file": True},
    )


def render_main_line_settings(config):
    """科研主线设置。"""
    st.markdown("### 科研主线")
    st.caption("主线回答“这项工作最终服务于什么目标”，例如小论文、毕业论文或实验室项目。")
    main_lines = config.get("main_lines", {})
    main_line_keywords = config.get("main_line_keywords", {})

    for line_name, line_info in list(main_lines.items()):
        color = safe_hex_color(line_info.get("color"))
        with st.expander(f"●  {line_name}  ·  {line_info.get('description', '')}"):
            detail_col, action_col = st.columns([4, 1])
            with detail_col:
                st.markdown(f"**识别关键词**　{' · '.join(main_line_keywords.get(line_name, [])) or '未设置'}")
                st.markdown(
                    f'<div class="color-swatch"><span style="background:{color}"></span><b>标识色</b><code>{color}</code></div>',
                    unsafe_allow_html=True,
                )
            with action_col:
                if st.button("删除主线", key=f"new_del_ml_{line_name}", use_container_width=True):
                    del main_lines[line_name]
                    main_line_keywords.pop(line_name, None)
                    save_user_config({
                        "main_lines": main_lines,
                        "directions": config.get("directions", {}),
                        "main_line_keywords": main_line_keywords,
                    })
                    st.rerun()

    st.markdown("#### 添加一条新主线")
    name_col, desc_col, color_col = st.columns([1.4, 2.5, 1])
    with name_col:
        new_ml_name = st.text_input("主线名称", key="new2_ml_name", placeholder="如：博士论文")
    with desc_col:
        new_ml_desc = st.text_input("简短描述", key="new2_ml_desc", placeholder="它最终服务于什么目标？")
    with color_col:
        new_ml_color = st.color_picker("标识色", value="#315efb", key="new2_ml_color")
    new_ml_keywords = st.text_input(
        "识别关键词",
        key="new2_ml_keywords",
        placeholder="使用逗号分隔，例如：博士论文, 学位论文, 毕业",
    )
    add_col, _ = st.columns([1.3, 3])
    with add_col:
        if st.button("添加科研主线", type="primary", key="new2_add_ml", use_container_width=True):
            if new_ml_name and new_ml_keywords:
                main_lines[new_ml_name] = {"description": new_ml_desc, "color": new_ml_color}
                main_line_keywords[new_ml_name] = [item.strip() for item in new_ml_keywords.split(",") if item.strip()]
                save_user_config({
                    "main_lines": main_lines,
                    "directions": config.get("directions", {}),
                    "main_line_keywords": main_line_keywords,
                })
                st.rerun()
            else:
                st.warning("请填写主线名称和至少一个关键词")


def render_direction_settings(config):
    """研究活动方向设置。"""
    st.markdown("### 研究方向")
    st.caption("方向描述“今天具体做了哪类工作”，用于分类文献、代码、仿真、实验和写作等活动。")
    directions = config.get("directions", {})

    for dir_name, dir_info in list(directions.items()):
        color = safe_hex_color(dir_info.get("color"))
        with st.expander(f"{dir_info.get('icon', '📌')}  {dir_name}  ·  {dir_info.get('description', '')}"):
            detail_col, action_col = st.columns([4, 1])
            with detail_col:
                st.markdown(f"**识别关键词**　{' · '.join(dir_info.get('keywords', []))}")
                st.markdown(
                    f'<div class="color-swatch"><span style="background:{color}"></span><b>标识色</b><code>{color}</code></div>',
                    unsafe_allow_html=True,
                )
            with action_col:
                if st.button("删除方向", key=f"new_del_dir_{dir_name}", use_container_width=True):
                    del directions[dir_name]
                    save_user_config({
                        "main_lines": config.get("main_lines", {}),
                        "directions": directions,
                        "main_line_keywords": config.get("main_line_keywords", {}),
                    })
                    st.rerun()

    st.markdown("#### 添加一个研究方向")
    name_col, desc_col, icon_col = st.columns([1.4, 2.5, 1])
    with name_col:
        new_d_name = st.text_input("方向名称", key="new2_d_name", placeholder="如：理论推导")
    with desc_col:
        new_d_desc = st.text_input("简短描述", key="new2_d_desc", placeholder="该方向包含哪些活动？")
    with icon_col:
        new_d_icon = st.text_input("图标", key="new2_d_icon", value="📐")
    color_col, keywords_col = st.columns([1, 4])
    with color_col:
        new_d_color = st.color_picker("标识色", value="#06b6d4", key="new2_d_color")
    with keywords_col:
        new_d_keywords = st.text_input(
            "识别关键词",
            key="new2_d_keywords",
            placeholder="使用逗号分隔，例如：理论, 推导, 公式, 证明",
        )
    add_col, _ = st.columns([1.3, 3])
    with add_col:
        if st.button("添加研究方向", type="primary", key="new2_add_d", use_container_width=True):
            if new_d_name and new_d_keywords:
                directions[new_d_name] = {
                    "description": new_d_desc,
                    "icon": new_d_icon,
                    "color": new_d_color,
                    "keywords": [item.strip() for item in new_d_keywords.split(",") if item.strip()],
                }
                save_user_config({
                    "main_lines": config.get("main_lines", {}),
                    "directions": directions,
                    "main_line_keywords": config.get("main_line_keywords", {}),
                })
                st.rerun()
            else:
                st.warning("请填写方向名称和至少一个关键词")


def render_reset_settings():
    """恢复所有偏好设置，并清理敏感 API 凭据。"""
    st.markdown("### 恢复全部默认")
    st.caption("重置科研主线和研究方向，同时清除 API Key；不会删除日志、报告或实验图片。")
    if st.session_state.pop("_reset_all_notice", False):
        st.success("偏好设置已恢复默认，API 凭据已清除。")
    st.markdown(
        """
        <div style="background:#fff7ed;border:1px solid #fed7aa;border-radius:16px;padding:18px 20px;margin:16px 0 22px;color:#9a3412;">
            <b>这是一个不可撤销的配置操作</b><br><span style="font-size:.84rem;">自定义主线、方向和关键词将恢复预设，API Key 与旧版本地 API 配置会被清除。</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    confirm_reset = st.checkbox("我确认恢复分类并清除 API 凭据", key="new_confirm_reset")
    st.button(
        "恢复全部默认",
        key="new_reset_defaults",
        disabled=not confirm_reset,
        use_container_width=False,
        on_click=reset_all_preferences,
    )


def render_settings_page(config):
    """桌面应用式设置中心：左侧分类，右侧单页编辑。"""
    title_col, close_col = st.columns([5, 1], vertical_alignment="center")
    with title_col:
        st.header("设置中心")
    with close_col:
        if st.button("✕ 关闭", key="settings_close", use_container_width=True):
            st.session_state["active_page"] = "home"
            st.rerun()
    st.caption("将工作区调整成适合你研究习惯的样子。所有修改都只作用于当前会话与工作区。")
    if "settings_section" not in st.session_state:
        st.session_state["settings_section"] = "data"

    sections = [
        ("data", "◈", "数据与隐私", "备份、恢复与安全边界"),
        ("ai", "✦", "AI 分析", "模型、密钥与连接"),
        ("main_lines", "◎", "科研主线", "长期研究目标"),
        ("directions", "⌘", "研究方向", "日常活动分类"),
        ("reset", "↺", "恢复全部默认", "重置分类并清除 API"),
    ]
    nav_col, content_col = st.columns([1.05, 3.45], gap="large")
    with nav_col:
        with st.container(border=True, key="settings_nav"):
            st.markdown(
                '<div class="settings-intro"><div class="section-kicker">PREFERENCES</div><h3>研途设置</h3><p>选择一个类别，在右侧集中完成设置。</p></div>',
                unsafe_allow_html=True,
            )
            for section_key, icon, title, description in sections:
                is_active = st.session_state["settings_section"] == section_key
                if st.button(
                    f"{icon}  {title}",
                    key=f"settings_nav_{section_key}",
                    type="primary" if is_active else "secondary",
                    use_container_width=True,
                ):
                    st.session_state["settings_section"] = section_key
                    st.rerun()
                st.caption(description)

    with content_col:
        with st.container(border=True, key="settings_content"):
            section = st.session_state["settings_section"]
            if section == "data":
                render_data_settings(config)
            elif section == "ai":
                render_ai_settings()
            elif section == "main_lines":
                render_main_line_settings(config)
            elif section == "directions":
                render_direction_settings(config)
            else:
                render_reset_settings()


# ==================== 主函数 ====================

def main():
    st.set_page_config(
        page_title="ResearchFlow 研途",
        page_icon="🧭",
        layout="wide",
    )

    st.markdown(
        """
        <style>
        :root { --rf-navy:#0b1220; --rf-blue:#315efb; --rf-violet:#7c3aed; --rf-cyan:#06b6d4; --rf-muted:#64748b; }
        .stApp { background:
            radial-gradient(circle at 82% 2%, rgba(49,94,251,.08), transparent 26rem),
            radial-gradient(circle at 46% 42%, rgba(6,182,212,.045), transparent 32rem),
            #f8fafc; }
        [data-testid="stHeader"] { background: transparent; }
        .block-container { max-width: 1280px; padding-top: 1.35rem; padding-bottom: 5rem; }
        [data-testid="stSidebar"] {
            border-right: 1px solid rgba(148,163,184,.22);
            background: linear-gradient(180deg,#f1f5f9 0%,#eef2ff 54%,#f8fafc 100%);
        }
        [data-testid="stSidebar"] > div { padding-top:1.2rem; }
        .main-header {
            position: relative; overflow: hidden;
            background: radial-gradient(circle at 83% 8%, rgba(34,211,238,.32), transparent 24%),
                        radial-gradient(circle at 98% 82%, rgba(124,58,237,.38), transparent 25%),
                        linear-gradient(132deg, #081120 0%, #14224a 54%, #254edb 100%);
            padding: 34px 40px; border-radius: 24px; margin-bottom: 24px;
            box-shadow: 0 24px 60px rgba(15,23,42,.22), inset 0 1px 0 rgba(255,255,255,.15);
            isolation:isolate;
        }
        .main-header:before { content:""; position:absolute; inset:0; z-index:-1; opacity:.13;
            background-image:linear-gradient(rgba(255,255,255,.28) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.28) 1px,transparent 1px);
            background-size:38px 38px; mask-image:linear-gradient(90deg,transparent 25%,#000); }
        .main-header:after { content:""; position:absolute; width:220px; height:220px; border:1px solid rgba(255,255,255,.18); border-radius:50%; right:-58px; top:-85px; box-shadow:0 0 0 32px rgba(255,255,255,.035),0 0 0 66px rgba(255,255,255,.025); z-index:-1; }
        .brand-lockup { display:flex; align-items:center; gap:18px; }
        .brand-mark { width:66px; height:66px; border-radius:19px; display:grid; place-items:center; overflow:hidden;
            background:linear-gradient(145deg,#fffdf5,#f4ecd9); border:1px solid rgba(255,255,255,.9); box-shadow:0 13px 30px rgba(3,8,24,.3),0 0 0 1px rgba(255,255,255,.18),inset 0 1px 1px rgba(255,255,255,.9); }
        .brand-mark img { width:58px; height:58px; object-fit:contain; filter:drop-shadow(0 7px 12px rgba(14,165,233,.2)); }
        .main-header .eyebrow-light { color:#67e8f9; font-size:.7rem; letter-spacing:.14em; font-weight:800; }
        .main-header h1 { color:white; margin:2px 0 0; font-size:2.52rem; letter-spacing:.015em; line-height:1.08; }
        .main-header h1 .en-title { font-family:"Book Antiqua","Palatino Linotype",Georgia,serif; font-weight:800; text-shadow:0 4px 22px rgba(34,211,238,.2); }
        .main-header h1 .cn-title { color:#a5f3fc; font-family:"STKaiti","KaiTi","FangSong",serif; font-weight:700; margin-left:.25em; text-shadow:0 3px 18px rgba(165,243,252,.2); }
        .main-header p { color:rgba(255,255,255,.76); margin:20px 0 0 72px; max-width:760px; font-size:.98rem; line-height:1.75; }
        .stTextArea textarea { border-radius:12px; border-color:#dbe3f0; background:rgba(255,255,255,.86); }
        div[data-testid="stButton"] button { border-radius:12px; font-weight:720; font-size:.96rem; min-height:2.85rem; transition:transform .18s ease,box-shadow .18s ease,border-color .18s ease; }
        div[data-testid="stButton"] button:hover { transform:translateY(-1px); box-shadow:0 8px 20px rgba(49,94,251,.12); border-color:#93a8ff; }
        button[data-testid="stBaseButton-primary"] { background:linear-gradient(115deg,#315efb,#635bff 64%,#7c3aed); border:0; box-shadow:0 10px 24px rgba(49,94,251,.22); }
        div[data-testid="stMetric"] { background:rgba(255,255,255,.88); border:1px solid rgba(226,232,240,.95); padding:14px 16px; border-radius:16px; box-shadow:0 10px 28px rgba(15,23,42,.055); }
        [data-testid="stVerticalBlockBorderWrapper"] { background:rgba(255,255,255,.96); border:1px solid rgba(226,232,240,.96)!important; border-radius:20px!important; box-shadow:0 16px 45px rgba(15,23,42,.065); }
        .metric-card { min-height:132px; padding:20px; border:1px solid rgba(226,232,240,.9); border-radius:18px; background:linear-gradient(145deg,rgba(255,255,255,.98),rgba(241,245,249,.84)); box-shadow:0 14px 35px rgba(15,23,42,.06); }
        .metric-card span,.metric-card small { display:block; color:#64748b; }
        .metric-card strong { display:block; color:#0f172a; font-size:1.9rem; margin:8px 0 5px; letter-spacing:-.04em; }
        .metric-card small { font-size:.78rem; }
        .empty-hero { padding:38px; border:1px solid rgba(147,197,253,.75); border-radius:22px; background:radial-gradient(circle at 90% 10%,rgba(34,211,238,.16),transparent 32%),linear-gradient(135deg,#eef4ff,#ecfeff); margin:18px 0; box-shadow:0 18px 50px rgba(37,99,235,.08); }
        .empty-hero h2 { color:#0f172a; margin:.45rem 0; }
        .empty-hero p { color:#475569; margin:0; }
        .quickstart-hero { background:radial-gradient(circle at 84% 18%,rgba(34,211,238,.22),transparent 26%),radial-gradient(circle at 96% 100%,rgba(124,58,237,.16),transparent 30%),linear-gradient(135deg,#eef4ff,#f5f3ff 58%,#ecfeff); }
        .quickstart-hero h2 { max-width:980px; font-size:clamp(1.75rem,3vw,2.55rem); line-height:1.18; letter-spacing:-.035em; text-wrap:balance; }
        .quickstart-hero p { max-width:900px; line-height:1.75; text-wrap:pretty; }
        .welcome-poster { position:relative; min-height:520px; border-radius:25px; overflow:hidden; background-size:cover; background-position:center; display:flex; align-items:center; padding:54px; box-shadow:0 28px 70px rgba(3,8,24,.28); border:1px solid rgba(96,165,250,.28); margin:18px 0 20px; }
        .welcome-poster:after { content:""; position:absolute; inset:0; pointer-events:none; background:linear-gradient(180deg,rgba(255,255,255,.06),transparent 35%); }
        .poster-copy { position:relative; z-index:1; width:min(620px,64%); }
        .poster-copy .eyebrow-light { color:#67e8f9; font-size:.78rem; letter-spacing:.16em; font-weight:850; text-shadow:0 0 18px rgba(34,211,238,.38); }
        .poster-copy h2 { color:#fff; font-size:clamp(2rem,3.1vw,2.9rem); line-height:1.13; letter-spacing:-.045em; margin:.65rem 0 1.15rem; }
        .poster-copy h2 span { display:block; white-space:nowrap; }
        .poster-copy p { color:#dbeafe; font-size:.98rem; line-height:1.75; max-width:570px; margin:0; }
        .poster-copy p span { display:block; white-space:nowrap; }
        .poster-tags { display:flex; flex-wrap:wrap; gap:9px; margin-top:24px; }
        .poster-tags span { color:#cffafe; border:1px solid rgba(103,232,249,.32); background:rgba(8,47,73,.48); padding:7px 11px; border-radius:999px; font-size:.74rem; font-weight:750; }
        .home-value-grid { display:grid; grid-template-columns:repeat(3,1fr); gap:16px; margin:24px 0 8px; }
        .home-value-grid > div { padding:22px; border:1px solid #e2e8f0; border-radius:18px; background:rgba(255,255,255,.9); box-shadow:0 12px 30px rgba(15,23,42,.055); }
        .home-value-grid b { color:#315efb; font-size:.7rem; letter-spacing:.1em; }
        .home-value-grid h3 { color:#0f172a; font-size:1.03rem; margin:10px 0 6px; }
        .home-value-grid p { color:#64748b; font-size:.82rem; line-height:1.6; margin:0; }
        .onboarding-step { min-height:146px; padding:20px 21px; border-radius:18px; border:1px solid rgba(203,213,225,.82); background:rgba(255,255,255,.9); box-shadow:0 12px 30px rgba(15,23,42,.055); }
        .onboarding-step > span { display:inline-grid; place-items:center; width:34px; height:34px; border-radius:11px; color:#fff; font-size:.75rem; font-weight:850; background:linear-gradient(135deg,#315efb,#7c3aed); box-shadow:0 8px 18px rgba(49,94,251,.2); }
        .onboarding-step h3 { color:#0f172a; font-size:1.04rem; margin:14px 0 6px; }
        .onboarding-step p { color:#64748b; font-size:.81rem; line-height:1.55; margin:0; }
        .nav-caption { min-height:2.45rem; display:flex; align-items:flex-start; justify-content:center; text-align:center; color:#64748b; font-size:.76rem; line-height:1.4; padding:.45rem .25rem 0; }
        .eyebrow { color:#2563eb; font-size:.74rem; font-weight:800; letter-spacing:.09em; text-transform:uppercase; }
        .focus-card { padding:24px; border-radius:18px; background:radial-gradient(circle at 100% 0,rgba(34,211,238,.28),transparent 36%),linear-gradient(145deg,#0b1220,#172554); color:#fff; margin-bottom:16px; box-shadow:0 16px 36px rgba(15,23,42,.18); }
        .focus-card h3 { color:#fff; margin:.6rem 0 .3rem; font-size:1.45rem; }
        .focus-card p { color:#cbd5e1; margin:0; }
        .section-kicker { color:#315efb; font-weight:800; font-size:.72rem; letter-spacing:.11em; text-transform:uppercase; margin-bottom:.25rem; }
        .workflow-bridge { display:flex; align-items:center; justify-content:center; gap:12px; color:#64748b; font-size:.78rem; font-weight:700; letter-spacing:.06em; margin:8px 0; }
        .workflow-bridge:before,.workflow-bridge:after { content:""; height:1px; width:88px; background:linear-gradient(90deg,transparent,#cbd5e1); }
        .workflow-bridge:after { background:linear-gradient(90deg,#cbd5e1,transparent); }
        .st-key-settings_nav { position:sticky; top:1rem; }
        .settings-intro { padding:4px 4px 14px; }
        .settings-intro h3 { margin:.2rem 0; color:#0f172a; font-size:1.25rem; white-space:nowrap; }
        .settings-intro p { margin:0; color:#64748b; font-size:.82rem; line-height:1.55; }
        .color-swatch { display:flex; align-items:center; gap:9px; margin-top:12px; color:#475569; font-size:.82rem; }
        .color-swatch span { width:34px; height:24px; border-radius:8px; border:2px solid #fff; box-shadow:0 0 0 1px rgba(148,163,184,.5),0 4px 10px rgba(15,23,42,.12); }
        .color-swatch code { color:#64748b; background:#f1f5f9; padding:2px 7px; border-radius:6px; }
        .agnes-card { display:flex; align-items:center; justify-content:space-between; gap:20px; padding:18px 20px; margin:0 0 22px; border-radius:17px; border:1px solid #c7d2fe; background:radial-gradient(circle at 100% 0,rgba(34,211,238,.18),transparent 38%),linear-gradient(135deg,#eef2ff,#f0fdfa); }
        .agnes-card b { color:#3730a3; }
        .agnes-card p { color:#64748b; font-size:.8rem; margin:4px 0 0; }
        .agnes-card a { white-space:nowrap; color:#fff!important; text-decoration:none; font-size:.82rem; font-weight:750; padding:10px 14px; border-radius:11px; background:linear-gradient(115deg,#315efb,#7c3aed); box-shadow:0 8px 18px rgba(49,94,251,.2); }
        [data-testid="stProgressBar"] > div > div { background:linear-gradient(90deg,#2563eb,#06b6d4); }
        @media (max-width: 700px) {
            .block-container { padding-top:.7rem; }
            .main-header { padding:22px; border-radius:14px; }
            .brand-mark { width:52px; height:52px; border-radius:15px; }
            .brand-mark img { width:46px; height:46px; }
            .main-header h1 { font-size:1.75rem; }
            .main-header p { margin-left:0; font-size:.88rem; }
            .st-key-settings_nav { position:static; }
            .agnes-card { align-items:flex-start; flex-direction:column; }
            .welcome-poster { min-height:470px; padding:30px 24px; background-position:62% center; align-items:flex-start; }
            .poster-copy { width:100%; }
            .poster-copy h2 { font-size:2rem; }
            .poster-copy h2 span { white-space:normal; }
            .poster-copy p span { white-space:normal; }
            .poster-copy p { font-size:.88rem; max-width:90%; }
            .home-value-grid { grid-template-columns:1fr; }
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

    logo_data_uri = get_logo_data_uri()
    logo_html = f'<img src="{logo_data_uri}" alt="researchflow 研途 Logo">' if logo_data_uri else "R"
    st.markdown(
        f"""
        <div class="main-header">
            <div class="brand-lockup">
                <div class="brand-mark">{logo_html}</div>
                <div>
                    <div class="eyebrow-light">AI-powered scientific research assistant</div>
                    <h1><span class="en-title">ResearchFlow</span><span class="cn-title">研途</span></h1>
                </div>
            </div>
            <p>沉淀科研资产，绘制成长轨迹。</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ==================== 左侧栏：设置 + 历史记录 ====================
    with st.sidebar:
        st.markdown("## 👤 当前工作区")
        st.markdown(f"**访问令牌：** `{workspace_id[:6]}…{workspace_id[-4:]}`")
        st.caption("🔐 工作区链接相当于访问凭证，请勿公开分享")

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
                new_id = generate_workspace_id()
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
                            st.session_state["pending_delete"] = selected_hist_date
                        if st.session_state.get("pending_delete") == selected_hist_date:
                            st.warning("删除后不可撤销，建议先导出备份。")
                            if st.button("确认永久删除", key="sidebar_confirm_del", type="primary"):
                                delete_daily_log(config, selected_hist_date)
                                st.session_state.pop("pending_delete", None)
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
        st.session_state["active_page"] = "home"

    # 卡片式导航
    st.markdown('<div class="section-kicker">RESEARCH WORKSPACE</div>', unsafe_allow_html=True)
    workspace_title, home_action = st.columns([5, 1], vertical_alignment="center")
    with workspace_title:
        st.subheader("研究工作台")
    with home_action:
        if st.button("⌂ 主界面", key="nav_home", use_container_width=True):
            st.session_state["active_page"] = "home"
            st.rerun()
    nav_cols = st.columns(5)

    nav_items = [
        ("dashboard", "🚀", "快速入门", "六天示例体验完整闭环"),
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
            st.markdown(f'<div class="nav-caption">{html.escape(desc)}</div>', unsafe_allow_html=True)

    st.markdown("---")

    active_page = st.session_state["active_page"]

    # ==================== 宣传主界面 ====================
    if active_page == "home":
        render_homepage(config)

    # ==================== 快速入门 ====================
    elif active_page == "dashboard":
        render_dashboard(config)

    # ==================== 每日日志 ====================
    elif active_page == "daily":
        st.header("每日科研复盘")
        api_config = load_api_config()
        st.caption("用几分钟写下事实，系统会把它整理成主线、进展、问题与下一步。")
        engine_choice = st.radio(
            "分析方式",
            ["本地分析", "AI 分析"],
            horizontal=True,
            key="daily_engine_choice",
            help="本地分析无需联网且过程可解释；AI 分析需要先在设置中心配置 API。",
        )
        selected_engine = "ai" if engine_choice == "AI 分析" else "local"
        if selected_engine == "ai" and api_config.get("enabled") and api_config.get("api_key"):
            analysis_mode_text = f"AI 深度分析 · {api_config.get('model', '未知')}"
        elif selected_engine == "ai":
            analysis_mode_text = "AI 尚未配置 · 将安全回退到本地"
        else:
            analysis_mode_text = "本地可解释分析 · 无需 API Key"

        with st.container(border=True, key="daily_input_panel"):
            st.markdown('<div class="section-kicker">STEP 01 · CAPTURE</div>', unsafe_allow_html=True)
            title_col, date_col, mode_col = st.columns([2.2, 1, 1.4], vertical_alignment="bottom")
            with title_col:
                st.subheader("记录今天真实发生的科研工作")
            with date_col:
                log_date = st.date_input("日志日期", value=date.today(), key="daily_date")
            with mode_col:
                st.caption(f"分析引擎\n\n**{analysis_mode_text}**")
            log_date_str = log_date.strftime("%Y-%m-%d")

            existing_log = get_daily_log(config, log_date_str)
            if existing_log:
                st.info("📅 该日期已有记录（可在「历史记录」页面编辑）")

            tool_space, template_col, clear_col = st.columns([4.6, 1.2, 1.2])
            with template_col:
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
            with clear_col:
                if st.button("🗑️ 清除输入", use_container_width=True):
                    st.session_state["daily_input"] = ""
                    st.rerun()

            daily_text = st.text_area(
                "输入今日科研小结",
                height=350,
                placeholder="在此输入今天的科研工作小结...",
                key="daily_input",
                max_chars=MAX_LOG_CHARS,
            )
            st.caption(f"{len(daily_text):,} / {MAX_LOG_CHARS:,} 字符 · 请勿填入尚未公开的敏感数据或密钥")

            uploaded_images = st.file_uploader(
                "添加关键实验图像（可选）",
                type=["png", "jpg", "jpeg", "webp"],
                accept_multiple_files=True,
                key="daily_image_uploads",
                help=f"最多 {MAX_IMAGES_PER_LOG} 张，每张不超过 8 MB；用于保存结果图、装置照片或关键数据截图。",
            )
            if uploaded_images:
                preview_files = uploaded_images[:MAX_IMAGES_PER_LOG]
                st.image(
                    [item.getvalue() for item in preview_files],
                    caption=[item.name for item in preview_files],
                    width=220,
                )

            action_space, col_gen, col_save = st.columns([4, 1.25, 1.45])
            with col_gen:
                generate_btn = st.button("🔍 预览分析", type="primary", use_container_width=True)
            with col_save:
                save_btn = st.button("💾 分析并保存", use_container_width=True)

        st.markdown('<div class="workflow-bridge">AI 结构化整理</div>', unsafe_allow_html=True)

        with st.container(border=True, key="daily_output_panel"):
            st.markdown('<div class="section-kicker">STEP 02 · REFLECT</div>', unsafe_allow_html=True)
            output_title, col_out_btn1, col_out_btn2 = st.columns([4, 1.2, 1.2], vertical_alignment="center")
            with output_title:
                st.subheader("结构化复盘与行动建议")
            with col_out_btn1:
                if st.button("🧹 清除输出", use_container_width=True):
                    if "last_summary" in st.session_state:
                        del st.session_state["last_summary"]
                    st.rerun()
            with col_out_btn2:
                if st.button("🔄 重新分析", use_container_width=True):
                    if daily_text.strip():
                        result, mode = do_analysis(daily_text, config, log_date_str, selected_engine)
                        st.session_state["last_summary"] = result
                        st.session_state["last_analysis_mode"] = mode
                        st.rerun()
                    else:
                        st.warning("请先输入日志内容")

            if generate_btn or save_btn:
                if not daily_text.strip():
                    st.warning("⚠️ 请先输入日志内容")
                else:
                    result, mode = do_analysis(daily_text, config, log_date_str, selected_engine)
                    st.session_state["last_summary"] = result
                    st.session_state["last_analysis_mode"] = mode
                    if save_btn:
                        try:
                            new_attachments = save_log_images(config, log_date_str, uploaded_images)
                        except ValueError as exc:
                            st.error(f"图片保存失败：{exc}")
                            new_attachments = []
                        retained = existing_image_paths(existing_log.get("attachments", []) if existing_log else [])
                        attachments = list(dict.fromkeys(retained + new_attachments))
                        save_daily_log(config, log_date_str, daily_text, result, attachments)
                        summary_md = format_daily_summary_md(result, log_date_str, daily_text)
                        file_path = save_daily_log_file(config, summary_md, log_date_str)
                        st.success(f"💾 已保存到：{file_path}")
                    else:
                        st.success(f"✅ 预览完成（{mode}），确认后请点击「分析并保存」。")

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
                    existing_images = existing_image_paths(existing_log.get("attachments", []))
                    if existing_images:
                        st.markdown("#### 实验图像")
                        st.image(existing_images, width=260)
            else:
                st.markdown(
                    """
                    <div style="text-align:center;padding:38px 20px 44px;color:#64748b;">
                        <div style="font-size:2.2rem;margin-bottom:10px;">✦</div>
                        <div style="font-weight:750;color:#334155;margin-bottom:6px;">等待一次真实的科研记录</div>
                        <div style="font-size:.86rem;">完成上方输入后，主线识别、工作分类、问题复盘与明日计划会在这里展开。</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    # ==================== 周报生成 ====================
    elif active_page == "weekly":
        st.header("📊 周报生成")

        api_config = load_api_config()
        weekly_engine = st.radio(
            "生成引擎",
            ["本地代码", "AI 分析"],
            horizontal=True,
            key="weekly_engine_choice",
            help="本地代码无需 API；AI 分析会调用设置中心配置的大模型，并在失败时回退。",
        )
        if weekly_engine == "AI 分析" and not (api_config.get("enabled") and api_config.get("api_key")):
            st.info("AI 尚未配置，本次生成将回退到本地代码。可在设置中心使用 Agnes 等兼容接口。")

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
                        selected_api = api_config if weekly_engine == "AI 分析" else None
                        prepared_week_logs = [_analyzed_log(log, config) for log in week_logs]
                        report_md, mode, analysis_data = generate_weekly_report(
                            prepared_week_logs, config, week_date_str, selected_api, return_data=True
                        )
                        file_path = save_report_file(config, report_md, "weekly", week_num)
                        save_report(config, "weekly", week_num, report_md, file_path)
                        st.session_state["last_weekly"] = report_md
                        st.session_state["last_weekly_mode"] = mode
                        st.session_state["last_weekly_ppt"] = generate_weekly_ppt(
                            prepared_week_logs, week_date_str, analysis_data, mode
                        )
                        st.success(f"✅ 周报与组会 PPT 初稿已生成：{file_path}")

        with col2:
            st.subheader("📄 周报内容")
            if "last_weekly" in st.session_state:
                if "last_weekly_mode" in st.session_state:
                    st.caption(f"分析方式：{st.session_state['last_weekly_mode']}")
                st.markdown(st.session_state["last_weekly"])
                download_md, download_ppt = st.columns(2)
                with download_md:
                    st.download_button(
                        label="📥 下载周报 Markdown",
                        data=st.session_state["last_weekly"],
                        file_name=f"{week_num}_weekly.md",
                        mime="text/markdown",
                        key="download_weekly",
                        use_container_width=True,
                    )
                with download_ppt:
                    if "last_weekly_ppt" in st.session_state:
                        st.download_button(
                            label="🎞️ 下载组会 PPTX",
                            data=st.session_state["last_weekly_ppt"],
                            file_name=f"{week_num}_group_meeting.pptx",
                            mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                            key="download_weekly_ppt",
                            use_container_width=True,
                        )
                st.caption("PPT 为可编辑初稿，只使用已保存日志内容；正式汇报前请核对数据和结论。")
            else:
                st.info("👈 选择日期并点击「生成周报」按钮")

    # ==================== 月报生成 ====================
    elif active_page == "monthly":
        st.header("📅 月报生成")

        api_config = load_api_config()
        monthly_engine = st.radio(
            "生成引擎",
            ["本地代码", "AI 分析"],
            horizontal=True,
            key="monthly_engine_choice",
            help="两条路径都生成可下载 Markdown；AI 路径侧重里程碑与跨周脉络。",
        )
        if monthly_engine == "AI 分析" and not (api_config.get("enabled") and api_config.get("api_key")):
            st.info("AI 尚未配置，本次生成将回退到本地代码。")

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
                        selected_api = api_config if monthly_engine == "AI 分析" else None
                        prepared_month_logs = [_analyzed_log(log, config) for log in month_logs]
                        report_md, mode, _ = generate_monthly_report_smart(
                            prepared_month_logs, config, month_date_str, selected_api
                        )
                        file_path = save_report_file(config, report_md, "monthly", month_str)
                        save_report(config, "monthly", month_str, report_md, file_path)
                        st.session_state["last_monthly"] = report_md
                        st.session_state["last_monthly_mode"] = mode
                        st.success(f"✅ 月报已保存：{file_path}")

        with col2:
            st.subheader("📄 月报内容")
            if "last_monthly" in st.session_state:
                st.caption(f"分析方式：{st.session_state.get('last_monthly_mode', '本地可解释分析')}")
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
            st.subheader("🔍 检索科研时间线")
            all_dates = get_all_log_dates(config)

            search_term = st.text_input(
                "关键词",
                placeholder="搜索论文、实验、算法、导师反馈……",
                help="检索原始日志、研究主线和工作方向",
            ).strip().lower()
            if search_term and all_dates:
                matched_dates = []
                for candidate_date in all_dates:
                    candidate = get_daily_log(config, candidate_date)
                    searchable = " ".join([
                        candidate.get("raw_text", ""),
                        candidate.get("main_line", ""),
                        " ".join(candidate.get("directions", {}).keys()),
                    ]).lower()
                    if search_term in searchable:
                        matched_dates.append(candidate_date)
                all_dates = matched_dates
                st.caption(f"找到 {len(all_dates)} 条匹配记录")

            if not all_dates:
                st.info("暂无匹配记录" if search_term else "暂无历史记录")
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
                                st.session_state["pending_history_delete"] = selected_date

                        if st.session_state.get("pending_history_delete") == selected_date:
                            st.warning("此操作不可撤销，建议先在设置中导出备份。")
                            confirm_col, cancel_col = st.columns(2)
                            with confirm_col:
                                if st.button("确认删除", key="confirm_history_delete", type="primary", use_container_width=True):
                                    delete_daily_log(config, selected_date)
                                    st.session_state.pop("pending_history_delete", None)
                                    st.session_state.pop("editing_date", None)
                                    st.success("已删除")
                                    st.rerun()
                            with cancel_col:
                                if st.button("取消", key="cancel_history_delete", use_container_width=True):
                                    st.session_state.pop("pending_history_delete", None)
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
                    history_images = existing_image_paths(log_data.get("attachments", []))
                    if history_images:
                        st.markdown("#### 关联实验图像")
                        st.image(history_images, width=260)
            else:
                st.info("👈 请在左侧选择日期查看记录")

    # ==================== 设置 ====================
    elif active_page == "settings":
        render_settings_page(config)
        return

        # 公开体验说明
        st.markdown("""
        <div style="background: #eff6ff; border-left: 4px solid #2563eb; border-radius: 8px; padding: 12px 16px; margin-bottom: 16px;">
            <p style="color: #1e3a8a; margin: 0;"><b>🔐 数据与隐私边界</b></p>
            <p style="color: #1e3a8a; margin: 8px 0 0 0; font-size: 0.9em;">
            • 工作区链接采用随机访问令牌隔离，但它<b>不是账号登录系统</b>；拿到链接的人可访问该工作区<br>
            • API Key 与自定义配置仅保存在当前会话，不写入项目文件<br>
            • 启用第三方模型时，日志正文会发送给所选 API 服务商，请勿上传涉密或未脱敏材料<br>
            • Streamlit Community Cloud 的本地文件可能随重启或重新部署丢失，请定期导出备份
            </p>
        </div>
        """, unsafe_allow_html=True)

        st.subheader("📦 数据备份与迁移")
        st.markdown("备份包含当前工作区的日志和已生成报告，**不包含 API Key**。")
        backup_payload = export_workspace(config)
        backup_bytes = json.dumps(backup_payload, ensure_ascii=False, indent=2).encode("utf-8")
        backup_col, import_col = st.columns(2)
        with backup_col:
            st.download_button(
                "⬇️ 导出工作区备份",
                data=backup_bytes,
                file_name=f"researchflow_backup_{date.today().isoformat()}.json",
                mime="application/json",
                use_container_width=True,
            )
            st.caption(f"当前备份：{len(backup_payload['daily_logs'])} 条日志，{len(backup_payload['reports'])} 份报告")
        with import_col:
            uploaded_backup = st.file_uploader("导入备份（JSON，最多 2 MB）", type=["json"], label_visibility="collapsed")
            if uploaded_backup and st.button("⬆️ 校验并合并导入", use_container_width=True):
                if uploaded_backup.size > MAX_IMPORT_BYTES:
                    st.error("备份文件超过 2 MB 限制")
                else:
                    try:
                        payload = json.loads(uploaded_backup.getvalue().decode("utf-8"))
                        log_count, report_count = import_workspace(config, payload)
                        st.success(f"导入完成：{log_count} 条日志，{report_count} 份报告")
                        st.rerun()
                    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                        st.error(f"导入失败：{exc}")

        st.markdown("---")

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

        # API 提示
        st.markdown("""
        <div style="background: #dbeafe; border-left: 4px solid #3b82f6; border-radius: 8px; padding: 12px 16px; margin-bottom: 16px;">
            <p style="color: #1e40af; margin: 0;"><b>🧠 可选增强：第三方大模型</b></p>
            <p style="color: #1e40af; margin: 8px 0 0 0; font-size: 0.9em;">
            不配置 API 也可使用本地规则完成分类与汇总；配置后可获得更自然的语义提炼。<br>
            第三方服务的价格、额度与数据政策可能变化，请以服务商官方说明为准。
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
                endpoint_valid, endpoint_message = validate_api_endpoint(base_url, model)
                if api_enabled and api_key and not endpoint_valid:
                    st.error(f"API 配置未保存：{endpoint_message}")
                else:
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
        st.markdown("添加或删除你的研究主线。关键词用于本地规则识别该主线。")

        main_lines = config.get("main_lines", {})
        main_line_keywords = config.get("main_line_keywords", {})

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
                    main_line_keywords.pop(line_name, None)
                    user_config = {
                        "main_lines": main_lines,
                        "directions": config.get("directions", {}),
                        "main_line_keywords": main_line_keywords,
                    }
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
        new_ml_keywords = st.text_input(
            "主线关键词（逗号分隔）",
            key="new_ml_keywords",
            placeholder="如：博士论文,学位论文,毕业",
        )

        if st.button("➕ 添加主线"):
            if new_ml_name and new_ml_keywords:
                main_lines[new_ml_name] = {"description": new_ml_desc, "color": new_ml_color}
                main_line_keywords[new_ml_name] = [
                    keyword.strip() for keyword in new_ml_keywords.split(",") if keyword.strip()
                ]
                user_config = {
                    "main_lines": main_lines,
                    "directions": config.get("directions", {}),
                    "main_line_keywords": main_line_keywords,
                }
                save_user_config(user_config)
                st.success(f"已添加主线：{new_ml_name}")
                st.rerun()
            else:
                st.warning("请填写主线名称和至少一个识别关键词")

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
                    user_config = {
                        "main_lines": config.get("main_lines", {}),
                        "directions": directions,
                        "main_line_keywords": config.get("main_line_keywords", {}),
                    }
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
                user_config = {
                    "main_lines": config.get("main_lines", {}),
                    "directions": directions,
                    "main_line_keywords": config.get("main_line_keywords", {}),
                }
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
