"""潮汐小屋 · 桌面客户端。

一个只跑在本机的反向代理 + WebView 窗口：
  127.0.0.1:8710  ->  面板（默认 https://39.106.37.44）

这样页面来源是 http://127.0.0.1（安全上下文），浏览器才允许摄像头/麦克风；
登录 cookie 由本地代理保管，页面本身不用改。
"""
from __future__ import annotations

import json
import os
import re
import socket
import ssl
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from login_page import render as render_login

import caps as device_caps

APP_NAME = "潮汐小屋"
DEFAULT_BASE = "https://39.106.37.44:8443"
PLUGIN = "astrbot_plugin_tide_house"
LOCAL_PORT = 8710
UA = "TideHouseDesktop/1.0"

CONFIG_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "TideHouse"
CONFIG_FILE = CONFIG_DIR / "client.json"


def load_config() -> dict:
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(cfg: dict) -> None:
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


class Session:
    def __init__(self) -> None:
        cfg = load_config()
        self.base = (cfg.get("base") or DEFAULT_BASE).rstrip("/")
        self.token = cfg.get("token") or ""
        self.username = cfg.get("username") or ""
        self.password = cfg.get("password") or ""
        self.remember = bool(cfg.get("remember", True))
        self.page_path = cfg.get("page_path") or ""

    def persist(self) -> None:
        if self.remember:
            save_config({
                "base": self.base, "token": self.token, "username": self.username,
                "password": self.password, "remember": True, "page_path": self.page_path,
            })
        else:
            save_config({"base": self.base, "remember": False})

    def cookie(self) -> str:
        return f"astrbot_dashboard_jwt={self.token}" if self.token else ""

    def clear(self) -> None:
        self.token = ""
        self.page_path = ""


SESSION = Session()
LOCK = threading.Lock()


def remote_url(path: str) -> str:
    return SESSION.base + path


def _ssl_ctx(url: str):
    """面板地址是 IP 时，证书一般是域名签的，跳过校验（仅自建服务用）。"""
    host = (urllib.parse.urlsplit(url).hostname or "")
    if re.fullmatch(r"[0-9.]+", host) or ":" in host:
        return ssl._create_unverified_context()
    return None


def request(path: str, method: str = "GET", body: bytes | None = None,
            headers: dict | None = None, timeout: float = 30.0):
    h = {"User-Agent": UA, "Accept": "*/*"}
    if SESSION.token:
        h["Cookie"] = SESSION.cookie()
    if headers:
        h.update(headers)
    req = urllib.request.Request(remote_url(path), data=body, headers=h, method=method)
    return urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx(remote_url(path)))


def local_page() -> str:
    parts = urllib.parse.urlsplit(ensure_page())
    return parts.path + (("?" + parts.query) if parts.query else "")


def ensure_page() -> str:
    """拿到插件页面的 content_path（带 asset token）。"""
    if SESSION.page_path:
        return SESSION.page_path
    with request(f"/api/v1/plugins/{PLUGIN}/views/house") as r:
        data = json.loads(r.read().decode("utf-8"))
    path = ((data or {}).get("data") or {}).get("content_path") or ""
    if not path:
        raise RuntimeError("没有拿到页面地址，请确认面板里已启用潮汐小屋插件")
    SESSION.page_path = path
    SESSION.persist()
    return path


def login(base: str, username: str, password: str) -> str:
    global SESSION
    base = base.rstrip("/")
    body = json.dumps({"username": username, "password": password}).encode("utf-8")
    req = urllib.request.Request(
        base + "/api/auth/login", data=body,
        headers={"Content-Type": "application/json", "User-Agent": UA}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=25, context=_ssl_ctx(base + "/api/auth/login")) as r:
            cookie = r.headers.get("Set-Cookie", "")
            text = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        msg = detail
        try:
            payload = json.loads(detail)
            msg = payload.get("message") or payload.get("error") or detail
        except Exception:
            pass
        raise RuntimeError(f"登录失败：{msg}")
    m = re.search(r"astrbot_dashboard_jwt=([^;]+)", cookie)
    if not m:
        try:
            data = json.loads(text)
            token = ((data.get("data") or {}).get("token")) or data.get("token")
        except Exception:
            token = ""
        if not token:
            raise RuntimeError("登录成功但没有拿到 cookie，面板版本可能不兼容")
    else:
        token = m.group(1)
    with LOCK:
        SESSION.base = base
        SESSION.token = token
        SESSION.username = username
        SESSION.password = password if SESSION.remember else ""
        SESSION.page_path = ""
        SESSION.persist()
    return token


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # 安静一点
        pass

    # ------------------------------------------------------------------ 工具
    def send_bytes(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8",
                   extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def redirect(self, to: str) -> None:
        self.send_bytes(302, b"", extra={"Location": to})

    def body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def proxy(self, path: str, method: str = "GET") -> None:
        body = self.body() if method in ("POST", "PUT", "PATCH") else None
        headers = {}
        ct = self.headers.get("Content-Type")
        if ct:
            headers["Content-Type"] = ct
        try:
            with request(path, method=method, body=body, headers=headers, timeout=90) as r:
                data = r.read()
                ctype = r.headers.get("Content-Type", "application/octet-stream")
                self.send_bytes(r.status, data, ctype)
        except urllib.error.HTTPError as e:
            data = e.read()
            self.send_bytes(e.code, data, e.headers.get("Content-Type", "application/json"))
        except Exception as e:
            self.send_bytes(502, json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False).encode(),
                            "application/json")

    # ------------------------------------------------------------------ 路由
    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path == "/":
            if SESSION.token:
                try:
                    q = urllib.parse.urlparse(self.path).query
                    target = local_page()
                    if q:
                        target += ("&" if "?" in target else "?") + q
                    self.redirect(target)
                    return
                except Exception:
                    SESSION.clear()
            self.page_login()
            return
        if path == "/local/foreground":
            data = json.dumps({"app": foreground_app()}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/local/logout":
            SESSION.clear()
            SESSION.persist()
            self.redirect("/")
            return
        if path.startswith("/view"):
            return self.serve_view(path)
        if path.startswith("/api/"):
            return self.proxy(path + ("?" + urllib.parse.urlparse(self.path).query
                                      if urllib.parse.urlparse(self.path).query else ""))
        self.send_bytes(404, b"not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path == "/local/login":
            return self.handle_login()
        if path.startswith("/api/"):
            return self.proxy(path, "POST")
        self.send_bytes(404, b"not found", "text/plain; charset=utf-8")

    def do_PUT(self) -> None:
        self.proxy(urllib.parse.urlparse(self.path).path, "PUT")

    def do_PATCH(self) -> None:
        self.proxy(urllib.parse.urlparse(self.path).path, "PATCH")

    def do_DELETE(self) -> None:
        self.proxy(urllib.parse.urlparse(self.path).path, "DELETE")

    # ------------------------------------------------------------------ 页面
    def page_login(self, error: str = "") -> None:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        theme = (q.get("theme", ["pink"])[0] or "pink").strip()
        html = render_login(SESSION.base, SESSION.username, SESSION.remember, error, theme)
        self.send_bytes(200, html.encode("utf-8"))

    def handle_login(self) -> None:
        raw = self.body().decode("utf-8", "replace")
        form = urllib.parse.parse_qs(raw)
        base = (form.get("base", [DEFAULT_BASE])[0] or DEFAULT_BASE).strip()
        user = form.get("username", [""])[0].strip()
        pwd = form.get("password", [""])[0]
        remember = bool(form.get("remember"))
        SESSION.remember = remember
        if not user or not pwd:
            return self.page_login("用户名和密码都要填")
        try:
            login(base, user, pwd)
            ensure_page()
        except Exception as e:
            return self.page_login(str(e))
        self.redirect(local_page())

    def serve_view(self, path: str) -> None:
        if not SESSION.token:
            return self.redirect("/")
        rel = path[len("/view"):].lstrip("/")
        try:
            page = ensure_page()
        except Exception as e:
            SESSION.clear()
            return self.page_login(str(e))
        parts = urllib.parse.urlsplit(page)
        base_path = parts.path if parts.path.endswith("/") else parts.path + "/"
        remote = base_path + rel
        if parts.query:
            remote += "?" + parts.query
        try:
            with request(remote, timeout=45) as r:
                data = r.read()
                ctype = r.headers.get("Content-Type", "text/html; charset=utf-8")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                SESSION.clear()
                return self.redirect("/")
            return self.send_bytes(e.code, e.read(), e.headers.get("Content-Type", "text/plain"))
        except Exception as e:
            return self.send_bytes(502, str(e).encode(), "text/plain; charset=utf-8")
        if rel in ("", "/", "index.html"):
            ctype = "text/html; charset=utf-8"
        self.send_bytes(200, data, ctype)


def start_server() -> ThreadingHTTPServer:
    global LOCAL_PORT
    last = None
    for port in range(LOCAL_PORT, LOCAL_PORT + 20):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            LOCAL_PORT = port
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            return srv
        except OSError as exc:
            last = exc
            continue
    raise RuntimeError(f"本地端口都被占用了：{last}")


def _edge_app(url: str):
    """用 Edge 的 --app 模式开一个没有地址栏的独立窗口。"""
    import subprocess
    candidates = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"),
    ]
    exe = next((c for c in candidates if os.path.exists(c)), None)
    if not exe:
        return None
    profile = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "TideHouse" / "edge-profile"
    profile.mkdir(parents=True, exist_ok=True)
    return subprocess.Popen([exe, f"--app={url}", "--window-size=1500,960",
                             f"--user-data-dir={profile}", "--no-first-run",
                             "--no-default-browser-check", "--disable-features=Translate"])


def foreground_app() -> str:
    """当前前台窗口的进程名，用于勿扰检测（仅 Windows）。"""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = kernel32.OpenProcess(0x1000, False, pid.value)
        if not h:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value)
        finally:
            kernel32.CloseHandle(h)
    except Exception:
        pass
    return ""


def make_tray_image():
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((2, 2, 62, 62), radius=18, fill=(255, 143, 177, 255))
    d.ellipse((14, 20, 50, 50), fill=(255, 255, 255, 255))
    d.polygon([(16, 26), (8, 14), (26, 20)], fill=(255, 255, 255, 255))
    d.polygon([(48, 26), (56, 14), (38, 20)], fill=(255, 255, 255, 255))
    d.ellipse((26, 34, 31, 39), fill=(60, 80, 100, 255))
    d.ellipse((35, 34, 40, 39), fill=(60, 80, 100, 255))
    return img


def run_tray(open_window):
    """托盘常驻：关掉窗口也不退出，点托盘再打开。"""
    try:
        import pystray
        from pystray import Menu, MenuItem
    except Exception:
        return False
    icon = pystray.Icon(APP_NAME, make_tray_image(), APP_NAME, menu=Menu(
        MenuItem("打开潮汐小屋", lambda: open_window(), default=True),
        MenuItem("退出", lambda: icon.stop()),
    ))
    icon.run()
    return True


def announce_caps() -> bool:
    """把本机能力报给插件（见插件 docs/设备能力契约.md）。失败静默：上报不该挡住启动。"""
    try:
        body = device_caps.payload(
            device_caps.device_id(), "windows", device_caps.detect("windows"), socket.gethostname()
        )
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        with request(f"/api/v1/plugins/extensions/{PLUGIN}/house/device/hello", "POST", data) as resp:
            resp.read()
        return True
    except Exception:
        return False


def announce_caps_async(interval: float = 30.0) -> None:
    """先报一次，之后每 30 秒心跳（服务器 90 秒收不到就当设备离线）。"""

    def loop() -> None:
        import time

        while True:
            if SESSION.token:
                announce_caps()
            time.sleep(interval)

    threading.Thread(target=loop, daemon=True).start()


def main() -> None:
    import webbrowser
    start_server()
    announce_caps_async()
    url = f"http://127.0.0.1:{LOCAL_PORT}/"
    if os.environ.get("TIDEHOUSE_NO_WINDOW"):
        print(f"{APP_NAME} proxy: {url}")
        threading.Event().wait()
        return
    if os.environ.get("TIDEHOUSE_NO_OPEN") == "1":
        threading.Event().wait()
        return

    opened = {"at": 0.0}

    def open_window():
        import time
        if time.time() - opened["at"] < 2:
            return
        opened["at"] = time.time()
        _edge_app(url)

    if os.environ.get("TIDEHOUSE_WEBVIEW") == "1":
        try:
            import webview  # type: ignore
            webview.create_window(APP_NAME, url, width=1500, height=960, min_size=(980, 640))
            webview.start()
            return
        except Exception:
            pass

    # 先开窗口（Edge --app），再挂托盘；托盘能重开窗口，也让代理后台常驻。
    threading.Thread(target=open_window, daemon=True).start()
    if run_tray(open_window):
        return
    webbrowser.open(url)
    threading.Event().wait()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
