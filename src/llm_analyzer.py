# 大模型 API 集成模块 - 支持 OpenAI 和 Anthropic 两类协议
import json
import requests

from src.security import MAX_LOG_CHARS, validate_api_endpoint


def _validate_request(raw_text, api_config):
    if not isinstance(raw_text, str) or not raw_text.strip():
        return False, "日志内容不能为空"
    if len(raw_text) > MAX_LOG_CHARS:
        return False, f"日志内容不能超过 {MAX_LOG_CHARS} 个字符"
    if not api_config.get("api_key"):
        return False, "未配置 API Key"
    return validate_api_endpoint(api_config.get("base_url", ""), api_config.get("model", ""))


def analyze_with_llm(raw_text, config, api_config):
    """
    使用大模型 API 对日志进行深度分析

    api_config: {
        "provider": "deepseek" | "openai" | "anthropic" | "custom",
        "api_key": "...",
        "base_url": "...",
        "model": "..."
    }
    """
    valid, message = _validate_request(raw_text, api_config)
    if not valid:
        return {"error": message}

    main_lines = list(config.get("main_lines", {}).keys())
    directions = list(config.get("directions", {}).keys())

    system_prompt = f"""你是一个科研日志分析助手。请对用户输入的每日科研工作小结进行深度分析和提炼总结。

要求：
1. 识别今日工作属于哪条研究主线（可选：{', '.join(main_lines)}）
2. 将工作内容按研究方向分类（可选方向：{', '.join(directions)}），只分类实际涉及的方向
3. 对每个方向下的工作进行简洁凝练的分点概述，每点是一个完整的短句，概括具体做了什么
4. 提取待优化之处
5. 提取明日计划

输出格式为 JSON：
{{
    "main_lines": ["主线1"],
    "overall": "一段整体评估文字",
    "directions": {{
        "方向名": {{
            "points": ["要点1（简洁短句）", "要点2"],
            "notes": ["注意事项1"]
        }}
    }},
    "optimization_points": ["待优化1"],
    "next_plan": ["计划1"]
}}

注意：
- points 必须是简洁凝练的概述，不是原话复制
- 每个要点应该是一个完整的短句，说明具体做了什么工作
- 只分类实际涉及的方向，不要强行分配"""

    provider = api_config.get("provider", "openai")

    try:
        if provider in ("openai", "deepseek", "agnes", "custom"):
            return _call_openai_compatible(raw_text, system_prompt, api_config, config)
        elif provider == "anthropic":
            return _call_anthropic(raw_text, system_prompt, api_config, config)
        else:
            return {"error": f"不支持的API类型：{provider}"}
    except Exception as e:
        return {"error": str(e)}


def _call_openai_compatible(raw_text, system_prompt, api_config, config):
    """调用 OpenAI 兼容协议（OpenAI/DeepSeek/自定义）"""
    base_url = api_config.get("base_url", "https://api.openai.com/v1")
    model = api_config.get("model", "gpt-4o-mini")
    api_key = api_config.get("api_key", "")

    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": raw_text},
        ],
        "temperature": 0.3,
    }

    response = requests.post(url, headers=headers, json=payload, timeout=(10, 60), allow_redirects=False)
    response.raise_for_status()
    result = response.json()
    content = result["choices"][0]["message"]["content"]

    return _parse_llm_response(content, config)


def _call_anthropic(raw_text, system_prompt, api_config, config):
    """调用 Anthropic Claude 协议"""
    base_url = api_config.get("base_url", "https://api.anthropic.com")
    model = api_config.get("model", "claude-3-5-sonnet-20241022")
    api_key = api_config.get("api_key", "")

    url = f"{base_url.rstrip('/')}/v1/messages"
    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    payload = {
        "model": model,
        "max_tokens": 4096,
        "system": system_prompt,
        "messages": [
            {"role": "user", "content": raw_text},
        ],
    }

    response = requests.post(url, headers=headers, json=payload, timeout=(10, 60), allow_redirects=False)
    response.raise_for_status()
    result = response.json()
    content = result["content"][0]["text"]

    return _parse_llm_response(content, config)


def _parse_llm_response(content, config):
    """解析大模型返回的JSON内容"""
    content = content.strip()
    if content.startswith("```"):
        content = content.split("```")[1]
        if content.startswith("json"):
            content = content[4:]
        content = content.strip()

    parsed = json.loads(content)
    if not isinstance(parsed, dict):
        raise ValueError("模型返回格式不是 JSON 对象")

    allowed_directions = set(config.get("directions", {}))
    directions = parsed.get("directions", {})
    if not isinstance(directions, dict):
        directions = {}
    clean_directions = {}
    for name, data in directions.items():
        if name not in allowed_directions or not isinstance(data, dict):
            continue
        points = data.get("points", [])
        notes = data.get("notes", [])
        clean_directions[str(name)[:50]] = {
            "points": [str(value)[:500] for value in points[:20]] if isinstance(points, list) else [],
            "notes": [str(value)[:500] for value in notes[:20]] if isinstance(notes, list) else [],
        }
    parsed["directions"] = clean_directions

    allowed_lines = set(config.get("main_lines", {}))
    main_lines = parsed.get("main_lines", [])
    parsed["main_lines"] = [line for line in main_lines if line in allowed_lines][:2] or ["其他"]
    for field in ("optimization_points", "next_plan"):
        values = parsed.get(field, [])
        parsed[field] = [str(value)[:500] for value in values[:20]] if isinstance(values, list) else []
    parsed["overall"] = str(parsed.get("overall", ""))[:1000]

    # 补充统计信息
    total_points = sum(len(d.get("points", [])) for d in parsed.get("directions", {}).values())
    direction_ratio = {}
    if total_points > 0:
        for dir_name, data in parsed.get("directions", {}).items():
            direction_ratio[dir_name] = round(len(data.get("points", [])) / total_points, 2)

    parsed["stats"] = {
        "total_directions": len(parsed.get("directions", {})),
        "total_points": total_points,
        "direction_ratio": direction_ratio,
    }
    parsed["main_line"] = parsed.get("main_lines", ["其他"])[0] if parsed.get("main_lines") else "其他"
    parsed["main_line_info"] = config["main_lines"].get(parsed["main_line"], {})

    return parsed


def analyze_weekly_with_llm(week_logs, config, api_config):
    """使用大模型对一周的日志进行深度分析生成周报"""
    if not api_config.get("api_key"):
        return {"error": "未配置 API Key"}

    main_lines = list(config.get("main_lines", {}).keys())
    directions = list(config.get("directions", {}).keys())

    # 准备本周日志摘要
    logs_summary = []
    for log in week_logs:
        logs_summary.append(f"【{log['date']}】\n{log['raw_text']}")

    logs_text = "\n\n".join(logs_summary)

    valid, message = _validate_request(logs_text, api_config)
    if not valid:
        return {"error": message}

    system_prompt = f"""你是一个科研周报分析助手。请对用户本周的每日科研日志进行深度分析和提炼总结，生成一份结构化的周报。

要求：
1. 识别本周工作的主要研究主线（可选：{', '.join(main_lines)}）
2. 将本周工作按研究方向分类（可选方向：{', '.join(directions)}），只分类实际涉及的方向
3. 对每个方向下的工作进行简洁凝练的分点概述，合并同类工作，提炼本周进展
4. 提取本周待优化之处
5. 提取下周计划

输出格式为 JSON：
{{
    "main_lines": ["主线1"],
    "overall": "本周整体评估文字（概括本周主要进展和方向）",
    "directions": {{
        "方向名": {{
            "points": ["要点1（简洁短句，概括本周该方向的进展）", "要点2"],
            "notes": ["注意事项1"]
        }}
    }},
    "optimization_points": ["待优化1"],
    "next_plan": ["下周计划1"]
}}

注意：
- points 必须是简洁凝练的概述，不是每天日志的原话复制
- 要合并同类工作，提炼出本周的整体进展
- 只分类实际涉及的方向，不要强行分配"""

    provider = api_config.get("provider", "openai")

    try:
        if provider in ("openai", "deepseek", "agnes", "custom"):
            return _call_openai_compatible(logs_text, system_prompt, api_config, config)
        elif provider == "anthropic":
            return _call_anthropic(logs_text, system_prompt, api_config, config)
        else:
            return {"error": f"不支持的API类型：{provider}"}
    except Exception as e:
        return {"error": str(e)}


def analyze_monthly_with_llm(month_logs, config, api_config):
    """使用大模型提炼月度里程碑、研究脉络与下月行动。"""
    if not api_config.get("api_key"):
        return {"error": "未配置 API Key"}

    main_lines = list(config.get("main_lines", {}).keys())
    directions = list(config.get("directions", {}).keys())
    logs_text = "\n\n".join(f"【{log['date']}】\n{log['raw_text']}" for log in month_logs)
    truncation_note = "\n（内容过长，已截取到安全上限）"
    if len(logs_text) > MAX_LOG_CHARS:
        logs_text = logs_text[:MAX_LOG_CHARS - len(truncation_note)] + truncation_note

    valid, message = _validate_request(logs_text, api_config)
    if not valid:
        return {"error": message}

    system_prompt = f"""你是科研月度复盘助手。请根据一个月的真实日志提炼阶段里程碑、证据、风险与下月计划，不得编造未记录的数据。

研究主线候选：{', '.join(main_lines)}
研究方向候选：{', '.join(directions)}

输出 JSON：
{{
  "main_lines": ["主线"],
  "overall": "月度整体评估，突出阶段演进而非流水账",
  "milestones": ["可验证的里程碑"],
  "directions": {{"方向名": {{"points": ["合并后的月度进展"], "notes": ["证据或记录建议"]}}}},
  "optimization_points": ["风险或待优化项"],
  "next_plan": ["具体、可执行的下月计划"]
}}

要求：只使用日志中出现的事实；合并重复活动；优先保留量化结果、代码版本、实验配置和论文产出。"""

    provider = api_config.get("provider", "openai")
    try:
        if provider in ("openai", "deepseek", "agnes", "custom"):
            return _call_openai_compatible(logs_text, system_prompt, api_config, config)
        if provider == "anthropic":
            return _call_anthropic(logs_text, system_prompt, api_config, config)
        return {"error": f"不支持的API类型：{provider}"}
    except Exception as exc:
        return {"error": str(exc)}


def test_api_connection(api_config):
    """测试API连接是否成功"""
    if not api_config.get("api_key"):
        return False, "未配置API Key"

    valid, message = validate_api_endpoint(api_config.get("base_url", ""), api_config.get("model", ""))
    if not valid:
        return False, message

    provider = api_config.get("provider", "openai")

    try:
        if provider in ("openai", "deepseek", "agnes", "custom"):
            base_url = api_config.get("base_url", "https://api.openai.com/v1")
            model = api_config.get("model", "gpt-4o-mini")
            api_key = api_config.get("api_key", "")

            url = f"{base_url.rstrip('/')}/chat/completions"
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            }
            payload = {
                "model": model,
                "messages": [{"role": "user", "content": "测试连接，请回复OK"}],
                "max_tokens": 10,
            }

            response = requests.post(url, headers=headers, json=payload, timeout=(10, 30), allow_redirects=False)
            response.raise_for_status()
            return True, f"连接成功，模型：{model}"

        elif provider == "anthropic":
            base_url = api_config.get("base_url", "https://api.anthropic.com")
            model = api_config.get("model", "claude-3-5-sonnet-20241022")
            api_key = api_config.get("api_key", "")

            url = f"{base_url.rstrip('/')}/v1/messages"
            headers = {
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            }
            payload = {
                "model": model,
                "max_tokens": 10,
                "messages": [{"role": "user", "content": "测试连接，请回复OK"}],
            }

            response = requests.post(url, headers=headers, json=payload, timeout=(10, 30), allow_redirects=False)
            response.raise_for_status()
            return True, f"连接成功，模型：{model}"

        return False, f"不支持的API类型：{provider}"
    except requests.exceptions.ConnectionError:
        return False, "连接失败，请检查网络或Base URL"
    except requests.exceptions.HTTPError as e:
        status_code = e.response.status_code if e.response else "未知"
        if status_code == 401:
            return False, "认证失败，请检查API Key是否正确"
        elif status_code == 404:
            return False, "接口不存在，请检查Base URL是否正确"
        elif status_code == 400:
            return False, f"请求错误，请检查模型名称是否正确（当前：{api_config.get('model', '')}）"
        return False, f"HTTP错误：{status_code}"
    except Exception as e:
        return False, f"连接失败：{str(e)}"
