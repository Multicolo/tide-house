#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地全链路演练（不碰服务器）

把「装到真机上会发生的事」在本地跑一遍：迁移 → 起配置层（带令牌）→ 打四个接口 →
上传素材 → 备份 → 校验 → 恢复到干净目录 → 模拟 nginx 前缀剥除。

    python tools/rehearsal.py          # 全部跑一遍
    python tools/rehearsal.py --keep   # 保留临时目录，方便看现场

它验证的是**命令之间能不能接上**（端口、令牌、路径、备份链路），不是单个函数对不对——
单函数由各套自测负责。真机上唯一还需要验证的只剩「网络能通」。
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = "astrbot_plugin_tide_house"
TOKEN = "rehearsal-token-abc123"
STEPS: list[dict] = []


def step(name: str, ok: bool, detail: str = "") -> bool:
    STEPS.append({"name": name, "ok": ok, "detail": detail[:300]})
    print(f"  {'ok  ' if ok else 'FAIL'} {name}" + (f"  · {detail[:160]}" if detail else ""))
    return ok


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http(url: str, method: str = "GET", body: bytes | None = None,
         headers: dict | None = None, timeout: float = 8.0) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc).encode("utf-8", "ignore")


def wait_ready(base: str, timeout: float = 15.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        code, _ = http(base + "/api/status", timeout=2)
        if code in (200, 401):
            return True
        time.sleep(0.2)
    return False


def run(cmd: list[str], timeout: int = 120) -> tuple[int, str]:
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout)  # noqa: S603
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="本地全链路演练")
    parser.add_argument("--keep", action="store_true", help="保留临时目录")
    args = parser.parse_args(argv)

    tmp = Path(tempfile.mkdtemp(prefix="tide-rehearsal-"))
    data_root = tmp / "astrbot-data"
    (data_root / "config").mkdir(parents=True)
    (data_root / "plugins").mkdir()

    print(f"临时数据根：{data_root}")

    # 1) 造一份「旧名字」的数据，验证迁移链路
    old_id = "astrbot_plugin_" + "fish" + "_house"
    old_data = data_root / "plugin_data" / old_id
    old_data.mkdir(parents=True)
    (old_data / "state.json").write_text(json.dumps({"mood": 77, "room": "living"}, ensure_ascii=False),
                                         encoding="utf-8")
    (old_data / "photos").mkdir()
    (old_data / "photos" / "photo-001.jpg").write_bytes(b"jpg")
    (data_root / "config" / f"{old_id}_config.json").write_text('{"persona_name": "花影落闲庭"}', encoding="utf-8")

    print("[1] 迁移")
    code, out = run([sys.executable, "tools/migrate.py", "--data-root", str(data_root)])
    step("migrate.py 退出码 0", code == 0, out[-160:])
    new_data = data_root / "plugin_data" / PLUGIN
    step("数据目录搬过来了", (new_data / "state.json").is_file())
    step("内容没变", json.loads((new_data / "state.json").read_text(encoding="utf-8"))["mood"] == 77)
    step("配置搬过来了", (data_root / "config" / f"{PLUGIN}_config.json").is_file())

    # 2) 起配置层（真进程、真 HTTP、带令牌）
    print("[2] 配置层服务")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen(  # noqa: S603
        [sys.executable, "panel/server.py", "--host", "127.0.0.1", "--port", str(port),
         "--data-root", str(data_root), "--token", TOKEN],
        cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        ready = wait_ready(base)
        step("服务起来了", ready)
        if not ready:
            raise RuntimeError("服务没起来，后面不用跑了")

        code, body = http(base + "/api/status")
        step("没令牌 401", code == 401, f"HTTP {code}")
        auth = {"X-Tide-Token": TOKEN}
        code, body = http(base + "/api/status", headers=auth)
        json_ok = False
        try:
            json_ok = json.loads(body).get("ok") is True
        except ValueError:
            pass
        step("带令牌读到状态", code == 200 and json_ok, f"HTTP {code}")
        code, body = http(base + "/api/check", headers=auth)
        step("体检能跑", code == 200 and len(json.loads(body).get("items", [])) >= 5, f"HTTP {code}")

        print("[3] 写配置 + 传素材")
        payload = json.dumps({"persona_name": "花影落闲庭", "api_key": "sk" + "-" + "x" * 20}).encode()
        code, body = http(base + "/api/apply", "POST", payload,
                          {"X-Tide-Token": TOKEN, "Content-Type": "application/json"})
        step("写配置 200", code == 200, f"HTTP {code}")
        cfg = json.loads((data_root / "config" / f"{PLUGIN}_config.json").read_text(encoding="utf-8"))
        step("配置真的落盘", cfg.get("persona_name") == "花影落闲庭")

        png = b"\x89PNG\r\n\x1a\n" + b"z" * 64
        code, body = http(base + "/api/assets?kind=sticker", "POST", png,
                          {"X-Tide-Token": TOKEN, "X-File-Name": "%E5%BC%80%E5%BF%83.png",
                           "Content-Type": "application/octet-stream"})
        step("上传素材 200", code == 200, f"HTTP {code}")
        step("素材落在数据目录", (new_data / "stickers" / "开心.png").is_file())

        print("[4] 备份 → 校验 → 恢复")
        out_dir = tmp / "backups"
        code, out = run([sys.executable, "backup/tide_backup.py", "make",
                         "--data-root", str(data_root), "--out", str(out_dir), "--plugin", PLUGIN])
        step("打备份成功", code == 0, out[-160:])
        archives = sorted(out_dir.glob("*.tar.gz"))
        step("产出备份包", bool(archives), str(len(archives)))
        if archives:
            code, out = run([sys.executable, "backup/tide_backup.py", "verify", str(archives[0])])
            step("校验通过", code == 0, out[-160:])
            restore_to = tmp / "restored"
            code, out = run([sys.executable, "backup/tide_backup.py", "restore", str(archives[0]),
                             "--to", str(restore_to), "--force"])
            step("恢复成功", code == 0, out[-160:])
            restored = restore_to / "plugin_data" / PLUGIN / "state.json"
            step("恢复出的文件对", restored.is_file() and
                 json.loads(restored.read_text(encoding="utf-8")).get("mood") == 77)
    except Exception as exc:  # noqa: BLE001
        step("演练中止", False, str(exc))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    # 5) 模拟 nginx 前缀剥除（进程内跑 WSGI，不占端口）
    print("[5] 前缀挂载")
    try:
        sys.path.insert(0, str(ROOT / "panel"))
        import io
        from wsgiref.util import setup_testing_defaults

        import wsgi as panel_wsgi  # noqa: PLC0415

        app = panel_wsgi.make_app(data_root, PLUGIN, prefix="/tide-config", token=TOKEN)
        environ: dict = {}
        setup_testing_defaults(environ)
        environ.update({"REQUEST_METHOD": "GET", "PATH_INFO": "/tide-config/api/status",
                        "QUERY_STRING": "", "CONTENT_LENGTH": "0", "wsgi.input": io.BytesIO(b""),
                        "HTTP_X_TIDE_TOKEN": TOKEN})
        captured: dict = {}

        def start(status, headers):
            captured["status"] = status

        body = b"".join(app(environ, start))
        step("带前缀也能路由", int(captured["status"].split()[0]) == 200 and json.loads(body).get("ok") is True,
             captured["status"])
    except Exception as exc:  # noqa: BLE001
        step("前缀挂载失败", False, str(exc))

    failed = [s for s in STEPS if not s["ok"]]
    print()
    print(f"演练结果：{len(STEPS) - len(failed)}/{len(STEPS)} 通过")
    for item in failed:
        print(f"  × {item['name']} → {item['detail'][:200]}")
    if not args.keep:
        import shutil

        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print(f"临时目录保留：{tmp}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
