"""科研日志图片附件的校验、保存与展示路径管理。"""

from __future__ import annotations

import hashlib
import re
from io import BytesIO
from pathlib import Path

from PIL import Image


ALLOWED_FORMATS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGES_PER_LOG = 8


def save_log_images(config, log_date, uploaded_files):
    """验证并保存图片，返回可持久化的文件路径列表。"""
    files = list(uploaded_files or [])[:MAX_IMAGES_PER_LOG]
    if not files:
        return []

    save_dir = Path(config["data"]["logs_dir"]) / log_date[:4] / log_date[5:7] / "images" / log_date
    save_dir.mkdir(parents=True, exist_ok=True)
    saved = []

    for index, uploaded in enumerate(files, 1):
        payload = uploaded.getvalue()
        if not payload or len(payload) > MAX_IMAGE_BYTES:
            raise ValueError(f"图片 {uploaded.name} 为空或超过 8 MB")
        try:
            with Image.open(BytesIO(payload)) as image:
                image.verify()
                image_format = image.format
        except Exception as exc:
            raise ValueError(f"{uploaded.name} 不是有效图片") from exc
        if image_format not in ALLOWED_FORMATS:
            raise ValueError(f"{uploaded.name} 的格式不受支持")

        safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(uploaded.name).stem).strip("-")[:40] or "figure"
        digest = hashlib.sha256(payload).hexdigest()[:10]
        filename = f"{index:02d}_{safe_stem}_{digest}{ALLOWED_FORMATS[image_format]}"
        path = save_dir / filename
        path.write_bytes(payload)
        saved.append(str(path))
    return saved


def existing_image_paths(paths):
    """过滤已经丢失或被移动的附件路径。"""
    return [str(Path(path)) for path in paths or [] if Path(path).is_file()]
