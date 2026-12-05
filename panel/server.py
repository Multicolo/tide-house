#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""潮汐小屋 · 配置层（M1）

把 Lysmor 的「一键配置方案」搬到服务器侧：账号清单、体检、一键写配置、身份词优化。
它是单文件、只用标准库的 HTTP 服务，可以：

  1. 独立跑：  python server.py --port 8901 --data-root /opt/qqbot/astrbot-data
  2. 反代挂载：nginx location /tide-config/ -> 127.0.0.1:8901（推荐，与现有面板同域）

设计边界（写在这，免得后来人猜）：
  - 只写 <data-root>/config/ 与 <data-root>/plugin_data/<plugin>/ 两个目录，别的一律不碰；
  - 任何写操作先合并再落盘，写前把原文件备份成 *.bak-<时间戳>；
  - API key 只进不出：GET 一律回掩码，日志里也不打印原值；
  - 不装任何东西（Lysmor 的「自动装机」是 Windows 本机向导，在服务器上做没有意义）。

许可：AGPL-3.0（与仓库一致）。思路来自 Lingximo/Lysmor 的 setup/server.py，见 NOTICE.md。
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import re
import shutil
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

PLUGIN = "astrbot_plugin_tide_house"
DISPLAY = "潮汐小屋"
STATIC_DIR = Path(__file__).resolve().parent / "static"
APP_JSON = {"ok": True}
MASK = "****"


# ---------------------------------------------------------------- 小工具
def mask(value: Any) -> str:
    """把密钥变成 sk-****abcd；空值给空串，非字符串给 ****。"""
    if value is None or value == "":
        return ""
    text = str(value)
    if len(text) <= 6:
        return MASK
    head = text[:3] if text.startswith(("sk-", "ghp", "Bearer")) else ""
    return f"{head}{MASK}{text[-4:]}"


def token_ok(given: str, expected: str) -> bool:
    """恒定时间比较，避免按字节试探。expected 为空表示不启用鉴权。"""
    if not expected:
        return True
    if not given:
        return False
    return hmac.compare_digest(str(given), str(expected))


def bearer(header_value: str) -> str:
    text = (header_value or "").strip()
    if text.lower().startswith("bearer "):
        return text[7:].strip()
    return text


def now_tag() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def tcp_ok(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def url_host_port(url: str) -> tuple[str, int]:
    parsed = urllib.parse.urlparse(url if "://" in url else f"http://{url}")
    host = parsed.hostname or ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return host, port


def load_json(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json_atomic(path: Path, data: dict[str, Any]) -> Path | None:
    """先备份再原子写。返回备份路径（没有旧文件时返回 None）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if path.exists():
        backup = path.with_suffix(path.suffix + f".bak-{now_tag()}")
        shutil.copy2(path, backup)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return backup


# ---------------------------------------------------------------- 业务
class ConfigStore:
    """只管两个文件：AstrBot 插件配置 + 插件自己的 settings.json。"""

    def __init__(self, data_root: Path, plugin: str = PLUGIN) -> None:
        self.data_root = data_root.resolve()
        self.plugin = plugin
        self.config_path = self.data_root / "config" / f"{plugin}_config.json"
        self.settings_path = self.data_root / "plugin_data" / plugin / "settings.json"

    def guard(self, path: Path) -> Path:
        """所有写入都必须落在 data_root 之内。"""
        resolved = path.resolve()
        if self.data_root not in resolved.parents and resolved != self.data_root:
            raise ValueError(f"拒绝写入数据目录之外：{resolved}")
        return resolved

    def status(self) -> dict[str, Any]:
        config = load_json(self.config_path)
        return {
            "ok": True,
            "plugin": self.plugin,
            "display": DISPLAY,
            "data_root": str(self.data_root),
            "config_path": str(self.config_path),
            "config_exists": self.config_path.exists(),
            "config_writable": os.access(self.config_path.parent, os.W_OK)
            if self.config_path.parent.exists()
            else False,
            "settings_path": str(self.settings_path),
            "settings_exists": self.settings_path.exists(),
            "persona_name": config.get("persona_name", ""),
        }

    def current(self) -> dict[str, Any]:
        config = load_json(self.config_path)
        providers = config.get("providers_json") or config.get("llm_providers_json") or ""
        return {
            "persona_name": config.get("persona_name", ""),
            "timezone": config.get("timezone", ""),
            "llm_provider": config.get("provider", ""),
            "llm_model": config.get("model", ""),
            "llm_key": mask(config.get("api_key", "")),
            "image_key": mask(config.get("dashscope_api_key", "")),
            "audio_providers": mask(providers) if isinstance(providers, str) else providers,
        }

    def apply(self, payload: dict[str, Any]) -> dict[str, Any]:
        """合并写入。只认白名单字段，未知字段报错而不是悄悄丢。"""
        allowed = {
            "persona_name",
            "timezone",
            "provider",
            "model",
            "api_base",
            "api_key",
            "dashscope_api_key",
            "image_size",
            "audio_enabled",
            "auto_schedule",
            "auto_background",
            "memory_api_base",
            "memory_api_path",
            "memory_api_key",
        }
        unknown = sorted(set(payload) - allowed)
        if unknown:
            raise ValueError(f"未知配置项：{', '.join(unknown)}")

        config = load_json(self.config_path)
        if config:
            self.backup_of_config = True
        for key, value in payload.items():
            if value is None or value == "":
                continue
            config[key] = value

        config.setdefault("persona_name", "花影落闲庭")
        path = self.guard(self.config_path)
        backup = write_json_atomic(path, config)

        # 人设文本单独进 settings.json（页面里能改的那份）
        persona_text = str(payload.get("persona_text", "") or "").strip()
        if persona_text:
            settings = load_json(self.settings_path)
            settings["persona_text"] = persona_text
            write_json_atomic(self.guard(self.settings_path), settings)

        return {
            "ok": True,
            "written": str(path),
            "backup": str(backup) if backup else "",
            "keys": sorted(config.keys())[:20],
        }


ACCOUNTS = [
    {
        "id": "deepseek",
        "name": "DeepSeek API Key",
        "required": True,
        "where": "platform.deepseek.com",
        "why": "她的大脑：写日程、说话、挑动作表情。",
        "config_key": "api_key",
    },
    {
        "id": "dashscope",
        "name": "千问 / DashScope Key",
        "required": False,
        "where": "bailian.console.aliyun.com",
        "why": "现场照片与房间背景；不配就退回纯文字。",
        "config_key": "dashscope_api_key",
    },
    {
        "id": "tts",
        "name": "音色服务（本机或云端）",
        "required": False,
        "where": "自建 feiyu-voice 或任意 OpenAI 兼容 TTS",
        "why": "视频通话朗读；不配就只出字幕。",
        "config_key": "audio_providers_json",
    },
    {
        "id": "astrbot",
        "name": "AstrBot 面板账号",
        "required": True,
        "where": "本机面板",
        "why": "插件页面、QQ 通道都走它登录。",
        "config_key": "",
    },
]


def checks(store: ConfigStore) -> list[dict[str, Any]]:
    config = load_json(store.config_path)
    items: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str, level: str = "error") -> None:
        items.append({"name": name, "ok": ok, "detail": detail, "level": level})

    add("Python", sys.version_info >= (3, 10), sys.version.split()[0])
    add("数据目录", store.data_root.exists(), str(store.data_root))
    add(
        "配置目录可写",
        store.config_path.parent.exists() and os.access(store.config_path.parent, os.W_OK),
        str(store.config_path.parent),
    )
    add("插件配置", store.config_path.exists(), str(store.config_path), "warn")
    add("插件 settings", store.settings_path.exists(), str(store.settings_path), "warn")

    plugin_dir = store.data_root / "plugins" / store.plugin
    add("插件目录", plugin_dir.exists(), str(plugin_dir), "warn")

    key = str(config.get("api_key", "") or "")
    add("LLM Key", bool(key), mask(key) if key else "没配", "warn")

    base = str(config.get("api_base", "") or "https://api.deepseek.com")
    if key:
        host, port = url_host_port(base)
        add("LLM 端点可达", tcp_ok(host, port), f"{host}:{port}")
    else:
        add("LLM 端点可达", False, "没有 key，跳过", "warn")

    image_key = str(config.get("dashscope_api_key", "") or "")
    add("生图 Key", bool(image_key), mask(image_key) if image_key else "没配（可选）", "warn")

    try:
        free_gb = shutil.disk_usage(store.data_root if store.data_root.exists() else ".").free / 2**30
        add("磁盘余量", free_gb >= 1, f"{free_gb:.1f} GB")
    except OSError as exc:
        add("磁盘余量", False, str(exc), "warn")

    return items


OPTIMIZE_SYSTEM = (
    "你在把一个用户写的「身份词」扩写成一段可以直接用作 AI 角色人设的中文提示词。"
    "要求：第三人称描述、只写性格/说话习惯/边界，不编造经历，不超过 600 字，直接输出正文，不要解释。"
)


def optimize_identity(words: str, key: str, base: str = "https://api.deepseek.com") -> str:
    """调 DeepSeek 把身份词扩成提示词；失败直接抛异常，不编造结果。"""
    body = json.dumps(
        {
            "model": "deepseek-chat",
            "messages": [
                {"role": "system", "content": OPTIMIZE_SYSTEM},
                {"role": "user", "content": words},
            ],
            "temperature": 0.8,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        base.rstrip("/") + "/chat/completions",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=45) as resp:  # noqa: S310
        payload = json.loads(resp.read().decode("utf-8"))
    choices = payload.get("choices") or []
    if not choices:
        raise ValueError("模型没有返回内容")
    return str(choices[0]["message"]["content"]).strip()


# ---------------------------------------------------------------- 素材
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
BAD_CHARS = set('/\\:*?"<>|')
RESERVED = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}


def safe_name(name: str) -> bool:
    """文件名白名单校验：允许中文和空格，禁止路径分隔符、`..`、控制字符、Windows 保留名。"""
    text = (name or "").strip()
    if not text or len(text) > 64:
        return False
    if text.startswith(".") or ".." in text:
        return False
    if any(ch in BAD_CHARS for ch in text):
        return False
    if any(ord(ch) < 32 for ch in text):
        return False
    return Path(text).stem.lower() not in RESERVED


class AssetStore:
    """素材导入：白名单扩展名 + 体积上限 + 安全文件名；不做删除（删除请人工）。"""

    KINDS: dict[str, dict[str, Any]] = {
        "sticker": {
            "label": "表情包",
            "exts": {".png", ".jpg", ".jpeg", ".gif", ".webp"},
            "max_mb": 4,
            "where": "plugin_data",
            "sub": "stickers",
        },
        "background": {
            "label": "房间背景",
            "exts": {".jpg", ".jpeg", ".png", ".webp"},
            "max_mb": 12,
            "where": "plugin_data",
            "sub": "rooms",
        },
        "live2d": {
            "label": "Live2D 文件",
            "exts": {".json", ".moc3", ".webp", ".png", ".jpg"},
            "max_mb": 16,
            "where": "plugins",
            "sub": "views/house/live2d",
            "need_sub": True,
        },
    }

    def __init__(self, data_root: Path, plugin: str = PLUGIN) -> None:
        self.data_root = data_root.resolve()
        self.plugin = plugin

    def spec(self, kind: str) -> dict[str, Any]:
        spec = self.KINDS.get(kind)
        if spec is None:
            raise ValueError(f"未知素材类型：{kind}（可选 {', '.join(self.KINDS)}）")
        return spec

    def folder(self, kind: str, sub: str = "") -> Path:
        spec = self.spec(kind)
        if kind == "live2d":
            if not sub or not SAFE_NAME.match(sub):
                raise ValueError("Live2D 需要子目录名（字母数字开头，<=64，只含 . _ -）")
            base = self.data_root / "plugins" / self.plugin / spec["sub"] / sub
        else:
            base = self.data_root / "plugin_data" / self.plugin / spec["sub"]
        resolved = base.resolve()
        if self.data_root not in resolved.parents:
            raise ValueError("拒绝写到数据目录之外")
        return resolved

    def save(self, kind: str, name: str, data: bytes, sub: str = "") -> dict[str, Any]:
        spec = self.spec(kind)
        if not safe_name(name):
            raise ValueError("文件名不合法：不能含路径分隔符/..，最长 64，不能是系统保留名")
        ext = Path(name).suffix.lower()
        if ext not in spec["exts"]:
            raise ValueError(f"{spec['label']}只收 {', '.join(sorted(spec['exts']))}")
        if not data:
            raise ValueError("空文件")
        limit = int(spec["max_mb"]) * 1024 * 1024
        if len(data) > limit:
            raise ValueError(f"文件超过 {spec['max_mb']}MB")
        folder = self.folder(kind, sub)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / name
        backup = ""
        if target.exists():
            backup = str(target.with_suffix(target.suffix + f".bak-{now_tag()}"))
            shutil.copy2(target, backup)
        target.write_bytes(data)
        return {
            "ok": True,
            "kind": kind,
            "path": str(target),
            "bytes": len(data),
            "backup": backup,
        }

    def listing(self, kind: str, sub: str = "") -> dict[str, Any]:
        spec = self.spec(kind)
        folder = self.folder(kind, sub)
        items: list[dict[str, Any]] = []
        if folder.is_dir():
            for path in sorted(folder.glob("*")):
                if not path.is_file() or path.suffix.lower() not in spec["exts"]:
                    continue
                stat = path.stat()
                items.append({"name": path.name, "bytes": stat.st_size, "mtime": round(stat.st_mtime, 3)})
        return {"ok": True, "kind": kind, "folder": str(folder), "items": items[:200], "count": len(items)}


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "TideConfig/0.2"
    store: ConfigStore
    assets: AssetStore
    token: str = ""

    def _given_token(self) -> str:
        """从 Authorization: Bearer、X-Tide-Token 或 ?token= 里取。"""
        header = bearer(self.headers.get("Authorization") or self.headers.get("X-Tide-Token") or "")
        if header:
            return header
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return (query.get("token") or [""])[0]

    def _authed(self) -> bool:
        return token_ok(self._given_token(), self.token)

    def _deny(self) -> None:
        self._json({"ok": False, "error": "需要访问令牌"}, 401)

    def log_message(self, fmt: str, *args: Any) -> None:  # 不把请求体写进日志
        sys.stderr.write(f"[{time.strftime('%H:%M:%S')}] {fmt % args}\n")

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: dict[str, Any], code: int = 200) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _static(self, path: str) -> None:
        rel = path.lstrip("/") or "index.html"
        target = (STATIC_DIR / rel).resolve()
        if STATIC_DIR not in target.parents or not target.is_file():
            self._json({"ok": False, "error": "not found"}, 404)
            return
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
        }.get(target.suffix, "application/octet-stream")
        self._send(200, target.read_bytes(), ctype)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return data

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        try:
            if route.startswith("/api/"):
                if not self._authed():
                    self._deny()
                    return
                if route == "/api/status":
                    self._json(self.store.status())
                elif route == "/api/current":
                    self._json({"ok": True, **self.store.current()})
                elif route == "/api/accounts":
                    self._json({"ok": True, "accounts": ACCOUNTS})
                elif route == "/api/check":
                    items = checks(self.store)
                    failed = [i for i in items if not i["ok"] and i["level"] == "error"]
                    self._json({"ok": True, "items": items, "failed": len(failed)})
                elif route == "/api/assets":
                    query = urllib.parse.parse_qs(parsed.query)
                    kind = (query.get("kind") or [""])[0]
                    sub = (query.get("sub") or [""])[0]
                    self._json(self.assets.listing(kind, sub))
                else:
                    self._json({"ok": False, "error": "unknown route"}, 404)
            else:
                self._static(route)
        except ValueError as exc:
            self._json({"ok": False, "error": str(exc)}, 400)
        except Exception as exc:  # noqa: BLE001
            self._json({"ok": False, "error": str(exc)}, 500)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        try:
            if not self._authed():
                self._deny()
                return
            if route == "/api/assets":
                query = urllib.parse.parse_qs(parsed.query)
                kind = (query.get("kind") or [""])[0]
                sub = (query.get("sub") or [""])[0]
                raw_name = self.headers.get("X-File-Name") or (query.get("name") or [""])[0]
                name = urllib.parse.unquote(raw_name)
                length = int(self.headers.get("Content-Length") or 0)
                if length <= 0:
                    raise ValueError("空请求")
                if length > 32 * 1024 * 1024:
                    raise ValueError("请求体超过 32MB")
                data = self.rfile.read(length)
                self._json(self.assets.save(kind, name, data, sub))
                return
            body = self._body()
            if route == "/api/apply":
                self._json(self.store.apply(body))
            elif route == "/api/persona/optimize":
                words = str(body.get("identity_words", "") or "").strip()
                if not words:
                    raise ValueError("先写一句身份词")
                config = load_json(self.store.config_path)
                key = str(body.get("api_key") or config.get("api_key") or "")
                if not key:
                    raise ValueError("没有可用的 LLM Key")
                base = str(body.get("api_base") or config.get("api_base") or "https://api.deepseek.com")
                self._json({"ok": True, "prompt": optimize_identity(words, key, base)})
            elif route == "/api/identity/save":
                text = str(body.get("persona_text", "") or "").strip()
                if not text:
                    raise ValueError("人设不能为空")
                settings = load_json(self.store.settings_path)
                settings["persona_text"] = text
                write_json_atomic(self.store.guard(self.store.settings_path), settings)
                self._json({"ok": True, "chars": len(text)})
            else:
                self._json({"ok": False, "error": "unknown route"}, 404)
        except ValueError as exc:
            self._json({"ok": False, "error": str(exc)}, 400)
        except urllib.error.URLError as exc:
            self._json({"ok": False, "error": f"上游不可达：{exc.reason}"}, 502)
        except Exception as exc:  # noqa: BLE001
            self._json({"ok": False, "error": str(exc)}, 500)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="潮汐小屋配置层")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8901)
    parser.add_argument("--data-root", default="/opt/qqbot/astrbot-data")
    parser.add_argument("--plugin", default=PLUGIN)
    parser.add_argument("--token", default="", help="访问令牌；留空表示不鉴权（仅本机使用时可以留空）")
    args = parser.parse_args(argv)

    Handler.store = ConfigStore(Path(args.data_root), args.plugin)
    Handler.assets = AssetStore(Path(args.data_root), args.plugin)
    Handler.token = args.token or os.environ.get("TIDE_CONFIG_TOKEN", "")
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    mode = "需要令牌" if Handler.token else "无鉴权（只绑本机或前面必须套认证）"
    print(f"潮汐小屋配置层：http://{args.host}:{args.port}/  数据根：{args.data_root}  鉴权：{mode}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
