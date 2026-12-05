#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""潮汐小屋 · 配置层（WSGI 版，挂在面板里用）

`panel/server.py` 是独立进程（自带 HTTP 服务），适合「跑起来 + 反向代理」。
如果面板本身是 Python Web（AstrBot 面板就是 FastAPI/Starlette），更省事的做法是**直接在进程内挂载**：

    from panel.wsgi import make_app
    from starlette.middleware.wsgi import WSGIMiddleware
    app.mount("/tide-config", WSGIMiddleware(make_app("/opt/qqbot/astrbot-data")))

挂上去之后，认证由面板自己那层负责——这个模块**不做登录**，也不该做。
两种形态复用同一套业务代码（`ConfigStore` / `AssetStore` / `checks`），不会出现「独立版能写、挂载版不能写」的分裂。

只依赖标准库（WSGI 本身），没有 FastAPI/Starlette 依赖。
"""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Iterable

from server import PLUGIN, AssetStore, ConfigStore, checks, optimize_identity, token_ok

STATIC = Path(__file__).resolve().parent / "static" / "index.html"

StartResponse = Callable[[str, list[tuple[str, str]]], Any]


def _json_body(data: dict[str, Any], status: str = "200 OK") -> tuple[str, list[tuple[str, str]], bytes]:
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return status, [("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store")], body


def _html_body(text: str, status: str = "200 OK") -> tuple[str, list[tuple[str, str]], bytes]:
    body = text.encode("utf-8")
    return status, [("Content-Type", "text/html; charset=utf-8"), ("Cache-Control", "no-store")], body


def _read_body(environ: dict[str, Any]) -> bytes:
    length = int(environ.get("CONTENT_LENGTH") or 0)
    if length <= 0:
        return b""
    if length > 32 * 1024 * 1024:
        raise ValueError("请求体超过 32MB")
    return environ["wsgi.input"].read(length)


def _json_in(environ: dict[str, Any]) -> dict[str, Any]:
    raw = _read_body(environ)
    if not raw:
        return {}
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("请求体必须是 JSON 对象")
    return data


def make_app(data_root: str | Path, plugin: str = PLUGIN, prefix: str = "", token: str = "") -> Callable[..., Iterable[bytes]]:
    """造一个 WSGI app。prefix 是挂载前缀（如 "/tide-config"）；token 非空则 /api/* 必须带令牌。"""
    store = ConfigStore(Path(data_root), plugin)
    assets = AssetStore(Path(data_root), plugin)
    norm_prefix = ("/" + prefix.strip("/")) if prefix.strip("/") else ""

    def app(environ: dict[str, Any], start_response: StartResponse) -> Iterable[bytes]:
        try:
            path = environ.get("PATH_INFO") or "/"
            if norm_prefix and path.startswith(norm_prefix):
                path = path[len(norm_prefix):] or "/"
            path = "/" + path.lstrip("/")
            method = (environ.get("REQUEST_METHOD") or "GET").upper()
            query = urllib.parse.parse_qs(environ.get("QUERY_STRING") or "")

            if path.startswith("/api/"):
                given = environ.get("HTTP_X_TIDE_TOKEN") or ""
                auth = str(environ.get("HTTP_AUTHORIZATION") or "")
                if not given and auth.lower().startswith("bearer "):
                    given = auth[7:].strip()
                if not given:
                    given = (query.get("token") or [""])[0]
                if not token_ok(given, token):
                    status, headers, body = _json_body({"ok": False, "error": "需要访问令牌"}, "401 Unauthorized")
                    headers = headers + [("Content-Length", str(len(body)))]
                    start_response(status, headers)
                    return [body]

            if method == "GET" and path in {"/", "/index.html"}:
                status, headers, body = _html_body(STATIC.read_text(encoding="utf-8"))
            elif method == "GET" and path == "/api/status":
                status, headers, body = _json_body(store.status())
            elif method == "GET" and path == "/api/current":
                status, headers, body = _json_body({"ok": True, **store.current()})
            elif method == "GET" and path == "/api/accounts":
                from server import ACCOUNTS  # noqa: PLC0415

                status, headers, body = _json_body({"ok": True, "accounts": ACCOUNTS})
            elif method == "GET" and path == "/api/check":
                items = checks(store)
                failed = [i for i in items if not i["ok"] and i["level"] == "error"]
                status, headers, body = _json_body({"ok": True, "items": items, "failed": len(failed)})
            elif method == "GET" and path == "/api/assets":
                kind = (query.get("kind") or [""])[0]
                sub = (query.get("sub") or [""])[0]
                status, headers, body = _json_body(assets.listing(kind, sub))
            elif method == "POST" and path == "/api/apply":
                status, headers, body = _json_body(store.apply(_json_in(environ)))
            elif method == "POST" and path == "/api/assets":
                kind = (query.get("kind") or [""])[0]
                sub = (query.get("sub") or [""])[0]
                raw_name = environ.get("HTTP_X_FILE_NAME") or (query.get("name") or [""])[0]
                name = urllib.parse.unquote(raw_name)
                data = _read_body(environ)
                if not data:
                    raise ValueError("空请求")
                status, headers, body = _json_body(assets.save(kind, name, data, sub))
            elif method == "POST" and path == "/api/persona/optimize":
                payload = _json_in(environ)
                words = str(payload.get("identity_words", "") or "").strip()
                if not words:
                    raise ValueError("先写一句身份词")
                from server import load_json  # noqa: PLC0415

                config = load_json(store.config_path)
                key = str(payload.get("api_key") or config.get("api_key") or "")
                if not key:
                    raise ValueError("没有可用的 LLM Key")
                base = str(payload.get("api_base") or config.get("api_base") or "https://api.deepseek.com")
                status, headers, body = _json_body({"ok": True, "prompt": optimize_identity(words, key, base)})
            elif method == "POST" and path == "/api/identity/save":
                payload = _json_in(environ)
                text = str(payload.get("persona_text", "") or "").strip()
                if not text:
                    raise ValueError("人设不能为空")
                settings = store.settings_path
                from server import load_json, write_json_atomic  # noqa: PLC0415

                data = load_json(settings)
                data["persona_text"] = text
                write_json_atomic(store.guard(settings), data)
                status, headers, body = _json_body({"ok": True, "chars": len(text)})
            else:
                status, headers, body = _json_body({"ok": False, "error": "unknown route"}, "404 Not Found")
        except ValueError as exc:
            status, headers, body = _json_body({"ok": False, "error": str(exc)}, "400 Bad Request")
        except Exception as exc:  # noqa: BLE001
            status, headers, body = _json_body({"ok": False, "error": str(exc)}, "500 Internal Server Error")

        headers = headers + [("Content-Length", str(len(body)))]
        start_response(status, headers)
        return [body]

    return app
