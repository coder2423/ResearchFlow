# 日志总结模块 - 深度提炼与内容生成
import re
from collections import Counter


def _normalized(text):
    """统一大小写和空白，供本地关键词匹配使用。"""
    return re.sub(r"\s+", "", str(text).lower())


def _keyword_score(text, keyword):
    """长短语权重高于宽泛单词，同时保留重复出现带来的信号。"""
    haystack = _normalized(text)
    needle = _normalized(keyword)
    if not needle:
        return 0
    hits = haystack.count(needle)
    if not hits:
        return 0
    weight = 1
    if len(needle) >= 4:
        weight += 1
    if len(needle) >= 7:
        weight += 1
    return hits * weight


def split_sentences(text):
    """将文本拆分为句子"""
    sentences = re.split(r"[。\n！!？?；;]", text)
    return [s.strip() for s in sentences if s.strip() and len(s.strip()) > 3]


def identify_main_lines(text, config):
    """按用户当前配置识别研究主线；每次调用都读取最新关键词。"""
    main_line_keywords = config.get("main_line_keywords", {})
    scores = {}

    for line_name, keywords in main_line_keywords.items():
        score = sum(_keyword_score(text, keyword) for keyword in keywords)
        score += _keyword_score(text, line_name) * 2
        if score > 0:
            scores[line_name] = score

    if not scores:
        return ["其他"]

    # 取所有得分大于0的主线，按得分排序
    sorted_lines = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    # 取前2个（避免过多主线）
    top_lines = [line for line, score in sorted_lines[:2] if score > 0]
    return top_lines if top_lines else ["其他"]


def score_sentence_directions(sentence, config):
    """返回一个句子对各研究方向的可解释匹配分数。"""
    directions = config.get("directions", {})
    scores = {}
    for dir_name, dir_config in directions.items():
        keywords = dir_config.get("keywords", [])
        score = sum(_keyword_score(sentence, keyword) for keyword in keywords)
        score += _keyword_score(sentence, dir_name) * 2
        if score:
            scores[dir_name] = score
    return scores


def classify_sentence_to_directions(sentence, config):
    """允许同一句科研记录进入最多两个明确相关方向，减少强制单标签造成的信息损失。"""
    scores = score_sentence_directions(sentence, config)
    if not scores:
        return []
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    best_score = ranked[0][1]
    selected = [name for name, score in ranked if score >= max(1, best_score * 0.65)][:2]
    return selected


def classify_sentence_to_direction(sentence, config):
    """兼容旧调用：返回最高分方向。"""
    selected = classify_sentence_to_directions(sentence, config)
    return selected[0] if selected else None


def classify_sentences(text, config):
    """将文本按工作方向分类，未明确匹配的句子不分配"""
    sentences = split_sentences(text)
    classified = {}

    for sentence in sentences:
        for dir_name in classify_sentence_to_directions(sentence, config):
            if dir_name not in classified:
                classified[dir_name] = []
            if sentence not in classified[dir_name]:
                classified[dir_name].append(sentence)

    return classified


def extract_optimization_points(text, config):
    """提取待优化之处（替代原来的问题与风险）"""
    sentences = split_sentences(text)
    problem_keywords = list(config.get("problem_keywords", [])) + [
        "波动", "偏低", "不稳定", "内存占用", "尚未", "还没", "缺少", "原因还不清楚"
    ]
    points = []

    for sentence in sentences:
        for keyword in problem_keywords:
            if keyword in sentence:
                # 排除计划性句子
                if not re.search(r"计划|准备|将要|打算|明天|下周|后续", sentence):
                    clean = sentence.lstrip("- *•·").strip()
                    clean = re.sub(r"^(遇到的问题|问题|今日问题)[：:]", "", clean).strip()
                    if clean and len(clean) > 4 and clean not in points:
                        points.append(clean)
                break
    return points


def extract_plans(text, config):
    """提取明日计划"""
    sentences = split_sentences(text)
    plan_keywords = config.get("plan_keywords", [])
    plans = []

    for sentence in sentences:
        for keyword in plan_keywords:
            if keyword in sentence:
                if not re.search(r"问题|错误|bug|失败|异常|发现", sentence):
                    if not re.search(r"运行正常|大约需要|耗时|花费", sentence):
                        clean = sentence.lstrip("- *•·").strip()
                        clean = re.sub(r"^(明天计划|明日计划|计划|下一步|后续计划)[：:]", "", clean).strip()
                        if clean and len(clean) > 4 and clean not in plans:
                            plans.append(clean)
                break
    return plans


# ==================== 核心改写：内容提炼与生成 ====================

def extract_core_action(sentence):
    """从句子中提取核心动作类型"""
    s = sentence.strip()
    action_patterns = [
        (r"修改|调整|改进|优化|完善|升级|调参", "改进"),
        (r"完成|实现|做出|得到|搞定|产出", "完成"),
        (r"阅读|查阅|研读|看了一篇|看了|调研", "调研"),
        (r"撰写|写作|编写|起草|写了", "撰写"),
        (r"测试|验证|评估|对比|测试集|跑实验", "验证"),
        (r"发现|观察到|注意到|遇到|出现", "发现"),
        (r"讨论|交流|汇报|请教|导师", "讨论"),
        (r"搭建|构建|开发|设计", "构建"),
        (r"处理|清洗|标注|预处理|绘图|可视化", "处理"),
    ]
    for pattern, label in action_patterns:
        if re.search(pattern, s):
            return label
    return "推进"


def condense_sentence(sentence):
    """将原句凝练为简洁要点"""
    s = sentence.strip()

    # 去除引导句
    prefixes = [
        "今天主要围绕", "今日主要围绕", "今天围绕", "今日围绕",
        "今天主要", "今日主要", "主要", "继续", "进一步",
        "在算法仿真方面", "在实验验证方面", "在论文阅读方面", "在论文撰写方面",
        "在数据处理方面", "在代码开发方面", "在问题讨论方面",
        "关于", "对于", "针对", "通过", "利用", "使用", "采用",
        "今天", "今日",
    ]
    for prefix in prefixes:
        if s.startswith(prefix):
            s = s[len(prefix):].lstrip("，,、 ：:")

    # 去除冗余词
    fillers = ["然后", "接着", "之后", "并且", "同时", "另外", "此外", "而且", "但是"]
    for filler in fillers:
        s = s.replace(filler, "")

    # 去除句尾冗余
    s = re.sub(r"[。，、的了着过]+$", "", s).strip()

    # 过滤过短或无内容
    if len(s) < 5:
        return ""
    if re.match(r"^.+(展开工作|展开|的工作)$", s):
        return ""

    return s


def generate_direction_summary(dir_name, sentences):
    """为单个方向生成简洁凝练的分点概述（非原话，是提炼后的短句）"""
    if not sentences:
        return []

    points = []

    for sentence in sentences:
        condensed = condense_sentence(sentence)
        if not condensed:
            continue
        # 跳过计划性内容
        if re.match(r"^\d+[)）]", condensed):
            continue
        # 跳过纯描述性内容
        if re.match(r"^(运行正常|大约需要|耗时)", condensed):
            continue

        # 提取核心动作作为前缀
        action = extract_core_action(sentence)

        # 生成简洁概述：动作 + 凝练内容
        # 限制长度
        if len(condensed) > 40:
            condensed = condensed[:40] + "..."
        points.append(f"{action}：{condensed}")

    return points


def generate_direction_notes(dir_name, sentences):
    """生成针对性的注意事项"""
    notes = []

    if dir_name == "论文阅读":
        has_title = any(re.search(r"题目|title|名为", s) for s in sentences)
        has_viewpoint = any(re.search(r"观点|结论|提出|认为|发现", s) for s in sentences)
        has_inspiration = any(re.search(r"启发|思路|借鉴|参考|应用", s) for s in sentences)
        if not has_title:
            notes.append("建议补充论文题目便于检索")
        if not has_viewpoint:
            notes.append("建议记录论文核心观点")
        if not has_inspiration:
            notes.append("建议明确文献对自身研究的启发")
        notes.append("及时整理到文献管理工具")

    elif dir_name == "算法仿真":
        has_result = any(re.search(r"准确率|误差|收敛|提升|降低|结果", s) for s in sentences)
        has_comparison = any(re.search(r"对比|比较|vs|baseline|基准", s) for s in sentences)
        if has_result and not has_comparison:
            notes.append("建议补充与基准方法的对比数据")
        notes.append("保存仿真代码版本和结果文件")

    elif dir_name == "实验验证":
        has_env = any(re.search(r"环境|条件|设置|配置|随机种子", s) for s in sentences)
        if not has_env:
            notes.append("记录实验环境与配置保证可复现")
        notes.append("对比实验需确保条件一致性")

    elif dir_name == "论文撰写":
        has_structure = any(re.search(r"章节|部分|结构|框架|大纲", s) for s in sentences)
        if not has_structure:
            notes.append("明确当前撰写章节及位置")
        notes.append("注意图表编号与交叉引用同步")

    elif dir_name == "数据处理":
        has_source = any(re.search(r"原始|来源|读取|导入", s) for s in sentences)
        if not has_source:
            notes.append("记录数据来源与原始路径")
        notes.append("保留原始数据备份")

    elif dir_name == "代码开发":
        has_purpose = any(re.search(r"功能|模块|实现|用于", s) for s in sentences)
        if not has_purpose:
            notes.append("说明代码功能与使用场景")
        notes.append("及时提交代码版本")

    elif dir_name == "问题讨论":
        has_feedback = any(re.search(r"建议|反馈|意见|要求|指出", s) for s in sentences)
        has_action = any(re.search(r"计划|准备|将|需要|后续", s) for s in sentences)
        if has_feedback and not has_action:
            notes.append("将反馈转化为具体行动项")
        notes.append("记录讨论结论与下一步方向")

    return notes


def generate_overall_assessment(directions_summary, optimization_points, main_lines):
    """生成整体评估"""
    total_dirs = len(directions_summary)
    total_points = sum(len(d["points"]) for d in directions_summary.values())

    parts = []
    if len(main_lines) == 1:
        parts.append(f"今日工作围绕「{main_lines[0]}」主线展开")
    else:
        parts.append(f"今日工作涉及「{'、'.join(main_lines)}」等主线")

    if directions_summary:
        dir_names = list(directions_summary.keys())
        if len(dir_names) == 1:
            parts.append(f"聚焦于{dir_names[0]}方向")
        elif len(dir_names) == 2:
            parts.append(f"涉及{dir_names[0]}与{dir_names[1]}两个方向")
        else:
            parts.append(f"覆盖{len(dir_names)}个方向（{'、'.join(dir_names[:3])}等）")

    if total_points >= 5:
        parts.append(f"共推进{total_points}项具体工作")
    elif total_points >= 3:
        parts.append(f"完成{total_points}项主要工作")
    else:
        parts.append(f"推进{total_points}项核心工作")

    if optimization_points:
        parts.append(f"识别到{len(optimization_points)}处待优化")

    return "，".join(parts) + "。"


def build_research_insights(raw_text, next_plan=None):
    """从原始记录中建立产出、证据与可复现性检查，不依赖外部模型。"""
    sentences = split_sentences(raw_text)
    achievement_pattern = re.compile(r"完成|实现|得到|产出|提交|整理|绘制|撰写|验证|复现")
    evidence_pattern = re.compile(r"\d+(?:\.\d+)?%?|结果|指标|误差|准确率|损失|图|表|数据|对比|提升|降低|收敛")

    achievements = []
    evidence = []
    for sentence in sentences:
        condensed = condense_sentence(sentence)
        if not condensed:
            continue
        if achievement_pattern.search(sentence) and condensed not in achievements:
            achievements.append(condensed[:80])
        if evidence_pattern.search(sentence) and condensed not in evidence:
            evidence.append(condensed[:80])

    reproducibility_checks = {
        "数据来源": bool(re.search(r"数据集|数据来源|采集|样本", raw_text)),
        "实验配置": bool(re.search(r"配置|环境|参数|超参数|版本", raw_text)),
        "随机性控制": bool(re.search(r"随机种子|seed|重复实验", raw_text, re.I)),
        "量化指标": bool(re.search(r"\d+(?:\.\d+)?%?|误差|准确率|损失|指标|耗时", raw_text)),
        "代码留痕": bool(re.search(r"提交|commit|版本|仓库|脚本|代码", raw_text, re.I)),
        "文件归档": bool(re.search(r"保存|归档|路径|文件|导出", raw_text)),
    }
    reproducibility_score = round(sum(reproducibility_checks.values()) / len(reproducibility_checks) * 100)

    plans = next_plan or []
    plan_text = " ".join(plans)
    plan_dimensions = [
        bool(re.search(r"完成|补充|验证|整理|撰写|复现|分析|对比|检查", plan_text)),
        bool(re.search(r"论文|代码|实验|数据|图|表|章节|模型|参数", plan_text)),
        bool(re.search(r"明天|下周|本周|周[一二三四五六日]|\d+天|月底", plan_text)),
        bool(re.search(r"\d+|指标|结果|初稿|清单|报告|图表", plan_text)),
    ]
    plan_clarity = round(sum(plan_dimensions) / len(plan_dimensions) * 100) if plans else 0

    gaps = [name for name, present in reproducibility_checks.items() if not present]
    return {
        "achievements": achievements[:5],
        "evidence": evidence[:5],
        "reproducibility_score": reproducibility_score,
        "plan_clarity": plan_clarity,
        "missing_reproducibility": gaps[:4],
    }


def enrich_summary_with_local_insights(raw_text, summary_data):
    """为本地或 AI 总结统一补充可解释的科研质量指标。"""
    insights = build_research_insights(raw_text, summary_data.get("next_plan", []))
    summary_data["insights"] = insights
    stats = summary_data.setdefault("stats", {})
    stats["evidence_count"] = len(insights["evidence"])
    stats["reproducibility_score"] = insights["reproducibility_score"]
    stats["plan_clarity"] = insights["plan_clarity"]
    return summary_data


def summarize_daily(raw_text, config, log_date=None):
    """对每日日志进行深度提炼与内容生成"""
    main_lines = identify_main_lines(raw_text, config)
    classified = classify_sentences(raw_text, config)

    directions_summary = {}
    for dir_name, sentences in classified.items():
        if sentences:
            points = generate_direction_summary(dir_name, sentences)
            notes = generate_direction_notes(dir_name, sentences)
            directions_summary[dir_name] = {
                "points": points,
                "notes": notes,
            }

    optimization_points = extract_optimization_points(raw_text, config)
    next_plan = extract_plans(raw_text, config)
    overall = generate_overall_assessment(directions_summary, optimization_points, main_lines)

    total_points = sum(len(d["points"]) for d in directions_summary.values())
    direction_ratio = {}
    if total_points > 0:
        for dir_name, data in directions_summary.items():
            direction_ratio[dir_name] = round(len(data["points"]) / total_points, 2)

    all_sentences = split_sentences(raw_text)
    classified_sentences = {sentence for sentences in classified.values() for sentence in sentences}
    coverage = round(len(classified_sentences) / len(all_sentences) * 100) if all_sentences else 0
    stats = {
        "total_directions": len(directions_summary),
        "total_points": total_points,
        "direction_ratio": direction_ratio,
        "classification_coverage": coverage,
        "unclassified_sentences": max(0, len(all_sentences) - len(classified_sentences)),
    }

    summary_data = {
        "main_lines": main_lines,
        "main_line": main_lines[0] if main_lines else "其他",
        "main_line_info": config["main_lines"].get(main_lines[0] if main_lines else "其他", {}),
        "overall": overall,
        "directions": directions_summary,
        "optimization_points": optimization_points,
        "next_plan": next_plan,
        "stats": stats,
    }
    return enrich_summary_with_local_insights(raw_text, summary_data)


def format_daily_summary_md(summary_data, log_date, raw_text):
    """将日报总结格式化为 Markdown"""
    main_lines_str = "、".join(summary_data.get("main_lines", [summary_data.get("main_line", "其他")]))

    md = f"""# 每日科研日志分析

**日期：** {log_date}

---

## 🎯 研究主线

**{main_lines_str}**

---

## 📝 整体评估

{summary_data['overall']}

---

## 📊 工作方向详情

"""
    if summary_data["directions"]:
        for dir_name, data in summary_data["directions"].items():
            md += f"### {dir_name}\n\n"
            md += "**核心要点：**\n"
            for point in data["points"]:
                md += f"- {point}\n"
            if data["notes"]:
                md += "\n**注意事项：**\n"
                for note in data["notes"]:
                    md += f"- {note}\n"
            md += "\n"
    else:
        md += "未识别到明确的工作方向。\n\n"

    md += """---

## 💡 待优化之处

"""
    if summary_data.get("optimization_points"):
        for point in summary_data["optimization_points"]:
            md += f"- {point}\n"
    else:
        md += "- 今日无明显待优化项\n"

    md += """
---

## 📅 明日计划

"""
    if summary_data["next_plan"]:
        for plan in summary_data["next_plan"]:
            md += f"- {plan}\n"

    md += f"""

---

## 📈 统计

- 涉及方向数：{summary_data['stats']['total_directions']}
- 提炼要点数：{summary_data['stats']['total_points']}
- 证据性记录数：{summary_data['stats'].get('evidence_count', 0)}
- 可复现性完整度：{summary_data['stats'].get('reproducibility_score', 0)}%
- 计划清晰度：{summary_data['stats'].get('plan_clarity', 0)}%

---

## 附：原始日志

```
{raw_text}
```
"""

    return md
