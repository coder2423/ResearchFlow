"""将结构化科研周报生成为可继续编辑的组会 PPT 初稿。"""

from __future__ import annotations

from collections import Counter, defaultdict
from io import BytesIO

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt

from src.report_generator import get_week_number, get_week_range
from src.summarize import build_research_insights


NAVY = RGBColor(15, 23, 42)
BLUE = RGBColor(37, 99, 235)
CYAN = RGBColor(14, 165, 233)
SLATE = RGBColor(71, 85, 105)
LIGHT = RGBColor(241, 245, 249)
WHITE = RGBColor(255, 255, 255)
AMBER = RGBColor(245, 158, 11)


def _set_background(slide, color=NAVY):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _add_text(slide, text, left, top, width, height, size=22, color=NAVY, bold=False, align=PP_ALIGN.LEFT):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraph = frame.paragraphs[0]
    paragraph.text = str(text)
    paragraph.alignment = align
    paragraph.font.name = "Microsoft YaHei"
    paragraph.font.size = Pt(size)
    paragraph.font.bold = bold
    paragraph.font.color.rgb = color
    return box


def _add_title(slide, title, subtitle=None):
    _add_text(slide, title, 0.7, 0.35, 11.9, 0.65, 26, NAVY, True)
    accent = slide.shapes.add_shape(1, Inches(0.7), Inches(1.08), Inches(0.75), Inches(0.06))
    accent.fill.solid()
    accent.fill.fore_color.rgb = BLUE
    accent.line.fill.background()
    if subtitle:
        _add_text(slide, subtitle, 1.6, 0.92, 10.9, 0.35, 10, SLATE)


def _add_footer(slide, page, engine_label="本地可解释分析"):
    _add_text(slide, f"ResearchFlow 研途 · {engine_label}", 0.7, 7.1, 6.2, 0.22, 9, SLATE)
    _add_text(slide, str(page), 12.0, 7.1, 0.5, 0.22, 9, SLATE, align=PP_ALIGN.RIGHT)


def _add_bullet_box(slide, title, items, left, top, width, height, accent=BLUE, max_items=6):
    shape = slide.shapes.add_shape(5, Inches(left), Inches(top), Inches(width), Inches(height))
    shape.fill.solid()
    shape.fill.fore_color.rgb = LIGHT
    shape.line.color.rgb = RGBColor(226, 232, 240)
    _add_text(slide, title, left + 0.3, top + 0.2, width - 0.6, 0.4, 16, accent, True)

    frame = slide.shapes.add_textbox(
        Inches(left + 0.3), Inches(top + 0.75), Inches(width - 0.6), Inches(height - 0.95)
    ).text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = Inches(0.05)
    frame.margin_right = Inches(0.05)
    visible = [str(item).strip() for item in items if str(item).strip()][:max_items]
    if not visible:
        visible = ["暂无记录"]
    for index, item in enumerate(visible):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = item[:90] + ("…" if len(item) > 90 else "")
        paragraph.level = 0
        paragraph.font.name = "Microsoft YaHei"
        paragraph.font.size = Pt(14)
        paragraph.font.color.rgb = NAVY
        paragraph.space_after = Pt(9)
        paragraph.text = f"• {paragraph.text}"


def _collect_week_data(week_logs):
    main_lines = Counter(log.get("main_line", "其他") for log in week_logs)
    directions = defaultdict(list)
    problems = []
    plans = []
    for log in week_logs:
        for name, data in log.get("directions", {}).items():
            directions[name].extend(data.get("points", []))
        problems.extend(log.get("problems", []))
        plans.extend(log.get("next_plan", []))
    return main_lines, directions, list(dict.fromkeys(problems)), list(dict.fromkeys(plans))


def generate_weekly_ppt(week_logs, target_date, analysis_data=None, engine_label="本地可解释分析"):
    """生成 16:9 PPTX；支持本地结构化结果与大模型结构化结果两条路径。"""
    if not week_logs:
        raise ValueError("生成 PPT 至少需要一条周日志")

    week_num = get_week_number(target_date)
    start_date, end_date = get_week_range(target_date)
    main_lines, directions, problems, plans = _collect_week_data(week_logs)
    if analysis_data:
        selected_lines = analysis_data.get("main_lines") or [analysis_data.get("main_line", "其他")]
        main_lines = Counter({str(item): 1 for item in selected_lines if str(item).strip()})
        ai_directions = analysis_data.get("directions", {})
        directions = defaultdict(list, {
            name: list(data.get("points", [])) for name, data in ai_directions.items()
        })
        problems = list(dict.fromkeys(analysis_data.get("optimization_points", problems)))
        plans = list(dict.fromkeys(analysis_data.get("next_plan", plans)))

    combined_text = "\n".join(log.get("raw_text", "") for log in week_logs)
    local_insights = build_research_insights(combined_text, plans)
    achievements = list(dict.fromkeys(local_insights.get("achievements", [])))
    evidence = list(dict.fromkeys(local_insights.get("evidence", [])))
    reproducibility_score = local_insights.get("reproducibility_score", 0)
    missing_reproducibility = local_insights.get("missing_reproducibility", [])

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # 1. 封面
    slide = prs.slides.add_slide(blank)
    _set_background(slide)
    _add_text(slide, "ResearchFlow 研途", 0.85, 0.65, 5.0, 0.35, 12, CYAN, True)
    _add_text(slide, "科研工作周报", 0.85, 2.0, 8.0, 0.9, 34, WHITE, True)
    _add_text(slide, week_num, 0.85, 3.0, 4.0, 0.45, 18, CYAN, True)
    _add_text(slide, f"{start_date}  —  {end_date}", 0.85, 3.55, 5.5, 0.35, 14, WHITE)
    _add_text(slide, f"{engine_label}生成 · 内容需汇报人复核", 0.85, 6.5, 7.0, 0.3, 11, RGBColor(148, 163, 184))

    # 2. 一周概览
    slide = prs.slides.add_slide(blank)
    _add_title(slide, "本周科研概览", "从日志密度、研究主线与具体进展快速回顾本周")
    metrics = [
        ("记录天数", str(len(week_logs))),
        ("研究方向", str(len(directions))),
        ("进展要点", str(sum(len(items) for items in directions.values()))),
        ("主要主线", main_lines.most_common(1)[0][0] if main_lines else "其他"),
    ]
    for index, (label, value) in enumerate(metrics):
        left = 0.7 + index * 3.1
        card = slide.shapes.add_shape(5, Inches(left), Inches(1.55), Inches(2.75), Inches(1.55))
        card.fill.solid(); card.fill.fore_color.rgb = LIGHT
        card.line.fill.background()
        _add_text(slide, value, left + 0.2, 1.75, 2.35, 0.55, 24 if len(value) < 8 else 17, BLUE, True, PP_ALIGN.CENTER)
        _add_text(slide, label, left + 0.2, 2.4, 2.35, 0.3, 11, SLATE, False, PP_ALIGN.CENTER)
    _add_bullet_box(
        slide,
        "研究主线分布",
        [f"{name}：{count} 天" for name, count in main_lines.most_common()],
        0.7, 3.55, 5.8, 2.85,
    )
    _add_bullet_box(
        slide,
        "本周记录日期",
        [f"{log['date']} · {log.get('main_line', '其他')}" for log in week_logs],
        6.8, 3.55, 5.8, 2.85,
        accent=CYAN,
    )
    _add_footer(slide, 2, engine_label)

    # 3. 成果证据与可复现性：把“做了什么”提升为“有什么证据、能否复现”
    slide = prs.slides.add_slide(blank)
    _add_title(slide, "成果、证据与可复现性", "从日志中提取可核验产出，并提示实验记录缺口")
    score = int(reproducibility_score)
    score_card = slide.shapes.add_shape(5, Inches(0.7), Inches(1.55), Inches(2.35), Inches(4.95))
    score_card.fill.solid(); score_card.fill.fore_color.rgb = LIGHT
    score_card.line.fill.background()
    _add_text(slide, f"{score}%", 0.9, 2.05, 1.95, 0.8, 32, BLUE, True, PP_ALIGN.CENTER)
    _add_text(slide, "可复现性完整度", 0.9, 2.9, 1.95, 0.35, 12, SLATE, True, PP_ALIGN.CENTER)
    _add_text(slide, f"证据记录：{len(evidence)} 条", 0.95, 3.55, 1.85, 0.75, 11, NAVY)
    _add_text(slide, "建议补充：" + ("、".join(missing_reproducibility) if missing_reproducibility else "信息完整"), 0.95, 4.55, 1.85, 0.95, 11, AMBER)
    _add_bullet_box(slide, "阶段性产出", achievements, 3.35, 1.55, 4.45, 4.95, accent=BLUE, max_items=7)
    _add_bullet_box(slide, "量化结果 / 证据记录", evidence, 8.1, 1.55, 4.5, 4.95, accent=CYAN, max_items=7)
    _add_footer(slide, len(prs.slides), engine_label)

    # 3~n. 按方向展示，每页最多 3 个方向
    direction_items = list(directions.items())
    for page_start in range(0, len(direction_items), 3):
        slide = prs.slides.add_slide(blank)
        _add_title(slide, "研究方向进展", "按科研主线组织进展，避免日期流水账")
        batch = direction_items[page_start:page_start + 3]
        width = 3.9 if len(batch) == 3 else (5.8 if len(batch) == 2 else 8.2)
        total_width = len(batch) * width + max(0, len(batch) - 1) * 0.35
        left = (13.333 - total_width) / 2
        for index, (name, points) in enumerate(batch):
            _add_bullet_box(slide, name, list(dict.fromkeys(points)), left + index * (width + 0.35), 1.55, width, 4.95, max_items=7)
        _add_footer(slide, len(prs.slides), engine_label)

    # 最后一页：问题与计划
    slide = prs.slides.add_slide(blank)
    _add_title(slide, "问题复盘与下周计划", "把科研阻塞转化为可执行的下一步")
    _add_bullet_box(slide, "待优化 / 风险", problems, 0.7, 1.55, 5.9, 4.95, accent=AMBER, max_items=8)
    _add_bullet_box(slide, "下一步行动", plans, 6.75, 1.55, 5.85, 4.95, accent=BLUE, max_items=8)
    _add_footer(slide, len(prs.slides), engine_label)

    output = BytesIO()
    prs.save(output)
    return output.getvalue()
