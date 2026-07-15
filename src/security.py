"""ResearchFlow 输入与网络边界校验。"""

from __future__ import annotations

import ipaddress
import re
import secrets
import socket
from urllib.parse import urlparse


WORKSPACE_ID_PATTERN = re.compile(r"^[A-F0-9]{6}$|^[A-F0-9]{32}$")
MODEL_PATTERN = re.compile(r"^[A-Za-z0-9._:/-]{1,120}$")
HEX_COLOR_PATTERN = re.compile(r"^#[0-9A-Fa-f]{6}$")
MAX_LOG_CHARS = 20_000
MAX_IMPORT_BYTES = 2 * 1024 * 1024


def generate_workspace_id() -> str:
    """生成不可猜测的 128 位工作区访问令牌。"""
    return secrets.token_hex(16).upper()


def normalize_workspace_id(value: object) -> str | None:
    """仅接受新 32 位令牌和兼容旧数据的 6 位十六进制工作区码。"""
    if not isinstance(value, str):
        return None
    candidate = value.strip().upper()
    return candidate if WORKSPACE_ID_PATTERN.fullmatch(candidate) else None


def safe_hex_color(value: object, fallback: str = "#64748b") -> str:
    """限制用户颜色为标准六位十六进制值，避免注入 CSS。"""
    if isinstance(value, str) and HEX_COLOR_PATTERN.fullmatch(value):
        return value
    return fallback


def validate_api_endpoint(base_url: str, model: str) -> tuple[bool, str]:
    """校验自定义 API 地址，降低公开部署中的 SSRF 风险。"""
    if not isinstance(base_url, str) or len(base_url) > 500:
        return False, "Base URL 无效"
    if not MODEL_PATTERN.fullmatch(model or ""):
        return False, "模型名称只能包含字母、数字及 . _ : / -"

    parsed = urlparse(base_url.strip())
    if parsed.scheme != "https" or not parsed.hostname:
        return False, "Base URL 必须是公开可访问的 HTTPS 地址"
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        return False, "Base URL 不能包含账号、查询参数或锚点"

    hostname = parsed.hostname.rstrip(".").lower()
    if hostname == "localhost" or hostname.endswith(".local"):
        return False, "Base URL 不能指向本机或局域网地址"

    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(hostname, parsed.port or 443)}
    except socket.gaierror:
        return False, "Base URL 域名无法解析"

    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            return False, "Base URL 不能指向私有、回环或保留网络地址"
    return True, ""
