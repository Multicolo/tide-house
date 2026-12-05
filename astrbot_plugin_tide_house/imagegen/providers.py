"""生图服务商解析：本插件配置 → 多模型生图插件配置 → AstrBot 模型里的 dashscope key。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

from .client import ImageError, ImageProvider


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001
        return None


def _parse_items(raw: Any) -> list[dict]:
    if isinstance(raw, str) and raw.strip():
        try:
            raw = json.loads(raw)
        except Exception:  # noqa: BLE001
            return []
    if isinstance(raw, dict):
        if isinstance(raw.get("providers"), list):
            return [item for item in raw["providers"] if isinstance(item, dict)]
        return [raw]
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    return []


def load_providers(
    cfg: Callable[[str, Any], Any],
    *,
    data_dir: Path | None = None,
) -> tuple[list[ImageProvider], list[str]]:
    errors: list[str] = []
    items = _parse_items(cfg("image_providers_json", "")) or _parse_items(cfg("providers_json", ""))

    if not items and data_dir is not None:
        # 同一台机器上装了「多模型生图」时，直接沿用它的服务商配置
        for name in ("astrbot_plugin_dafeiyu_image", "astrbot_plugin_character_atelier"):
            sibling = data_dir.parents[1] / "config" / f"{name}_config.json"
            if not sibling.is_file():
                continue
            raw = _read_json(sibling)
            if not isinstance(raw, dict):
                continue
            items = _parse_items(raw.get("providers_json"))
            if not items:
                legacy = {
                    "name": "imagegen",
                    "type": raw.get("provider_type") or "dashscope",
                    "api_key": raw.get("api_key") or "",
                    "api_base": raw.get("api_base") or "",
                    "model": raw.get("model") or "qwen-image-2.1-turbo",
                }
                if legacy["api_key"]:
                    items = [legacy]
            if items:
                break

    if not items:
        api_key = os.environ.get("DASHSCOPE_API_KEY", "").strip().lstrip("\ufeff")
        if not api_key and data_dir is not None:
            cmd_config = data_dir.parents[1] / "cmd_config.json"
            raw = _read_json(cmd_config)
            if isinstance(raw, dict):
                raw_providers = (
                    raw.get("providers")
                    or raw.get("provider")
                    or raw.get("provider_sources")
                    or []
                )
                if isinstance(raw_providers, dict):
                    raw_providers = list(raw_providers.values())
                for item in raw_providers:
                    if not isinstance(item, dict):
                        continue
                    for field in ("api_key", "key", "embedding_api_key"):
                        value = str(item.get(field) or "").strip().lstrip("\ufeff")
                        if value.startswith("sk-"):
                            api_key = value
                            break
                    if api_key:
                        break
        if api_key:
            items = [
                {
                    "name": "dashscope",
                    "type": "dashscope",
                    "api_key": api_key,
                    "model": "qwen-image-2.1-turbo",
                }
            ]

    providers: list[ImageProvider] = []
    seen: set[str] = set()
    for index, item in enumerate(items):
        if str(item.get("type") or "").lower() == "local":
            item = {**item, "type": "openai"}
        try:
            provider = ImageProvider.from_dict(item, index)
        except Exception as exc:  # noqa: BLE001
            errors.append(str(exc))
            continue
        if provider.name in seen:
            continue
        seen.add(provider.name)
        providers.append(provider)
    if not providers and not errors:
        errors.append("还没有配置生图服务商：请在本插件配置或「多模型生图」插件里填 API Key")
    return providers, errors


def data_uri(path: Path, max_bytes: int = 6 * 1024 * 1024) -> str:
    import base64
    import mimetypes

    data = path.read_bytes()
    if len(data) > max_bytes:
        raise ImageError("参考图太大，无法发送给生图模型")
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")
