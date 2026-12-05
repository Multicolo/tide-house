#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""部署资产检查器 · 反向自测（证明它真的会红）

跑法：python tools/test_check_deploy.py
覆盖：正常通过 / 端口不一致 / proxy_pass 少斜杠 / host 不是 127.0.0.1 /
      缺 EnvironmentFile / 文档缺令牌步骤 / ExecStart 指向不存在的脚本。
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_deploy as cd  # noqa: E402

FAILS: list[str] = []

UNIT = """[Service]
EnvironmentFile=-/etc/tide-config.env
ExecStart=/usr/bin/python3 /opt/tide-house/panel/server.py --host 127.0.0.1 --port 8901 --data-root /opt/qqbot/astrbot-data
ReadWritePaths=/opt/qqbot/astrbot-data
"""

NGINX = """location /tide-config/ {
    proxy_pass http://127.0.0.1:8901/;
}
"""

DOC = "systemctl daemon-reload\nhttps://host/tide-config/?token=xxx\nnginx -t\n"


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def build(tmp: Path, unit=UNIT, nginx=NGINX, doc=DOC) -> Path:
    root = tmp / "repo"
    (root / "panel" / "deploy").mkdir(parents=True, exist_ok=True)
    (root / "panel" / "server.py").write_text("# fake\n", encoding="utf-8")
    (root / "panel" / "deploy" / "tide-config.service").write_text(unit, encoding="utf-8")
    (root / "panel" / "deploy" / "nginx-tide-config.conf").write_text(nginx, encoding="utf-8")
    (root / "panel" / "deploy" / "README.md").write_text(doc, encoding="utf-8")
    return root


def main() -> int:
    print("[1] 正常")
    ok, problems = cd.check(build(Path(tempfile.mkdtemp(prefix="tide-cd-"))))
    check("通过", ok is True, str(problems))

    print("[2] 端口不一致必须红")
    ok, problems = cd.check(build(Path(tempfile.mkdtemp(prefix="tide-cd-")),
                                  nginx=NGINX.replace(":8901/", ":9999/")))
    check("红", ok is False)
    check("点名端口", any("端口不一致" in p for p in problems), str(problems))

    print("[3] proxy_pass 少结尾斜杠必须红")
    ok, problems = cd.check(build(Path(tempfile.mkdtemp(prefix="tide-cd-")),
                                  nginx="location /tide-config/ {\n    proxy_pass http://127.0.0.1:8901;\n}\n"))
    check("红", ok is False)
    check("点名斜杠", any("少了 /" in p for p in problems), str(problems))

    print("[4] host 不是 127.0.0.1 必须红")
    ok, problems = cd.check(build(Path(tempfile.mkdtemp(prefix="tide-cd-")),
                                  unit=UNIT.replace("--host 127.0.0.1", "--host 0.0.0.0")))
    check("红", ok is False)
    check("点名 host", any("127.0.0.1" in p for p in problems), str(problems))

    print("[5] 缺 EnvironmentFile 必须红")
    ok, problems = cd.check(build(Path(tempfile.mkdtemp(prefix="tide-cd-")),
                                  unit=UNIT.replace("EnvironmentFile=-/etc/tide-config.env\n", "")))
    check("红", ok is False)
    check("点名令牌", any("EnvironmentFile" in p for p in problems), str(problems))

    print("[6] 文档缺令牌步骤必须红")
    ok, problems = cd.check(build(Path(tempfile.mkdtemp(prefix="tide-cd-")),
                                  doc="systemctl daemon-reload\nnginx -t\n"))
    check("红", ok is False)
    check("点名 token", any("?token=" in p for p in problems), str(problems))

    print("[7] ExecStart 指向不存在的脚本必须红")
    ok, problems = cd.check(build(Path(tempfile.mkdtemp(prefix="tide-cd-")),
                                  unit=UNIT.replace("panel/server.py", "panel/nope.py")))
    check("红", ok is False)
    check("点名脚本", any("ExecStart" in p for p in problems), str(problems))

    print("[8] 缺文件必须红")
    root = Path(tempfile.mkdtemp(prefix="tide-cd-"))
    ok, problems = cd.check(root)
    check("红", ok is False)
    check("点名缺文件", any("缺文件" in p for p in problems), str(problems))

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
