#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""部署资产一致性检查（systemd 单元 + nginx 片段 + 文档）

复制粘贴类文档最容易出的错：端口不一致、`proxy_pass` 少了结尾斜杠、路径改名没跟着改。
这些都能机械判，所以不靠人眼：

    python tools/check_deploy.py

`preflight_release.py` 会调用它；任何一条不过，发布门就红。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UNIT = ROOT / "panel" / "deploy" / "tide-config.service"
NGINX = ROOT / "panel" / "deploy" / "nginx-tide-config.conf"
DOC = ROOT / "panel" / "deploy" / "README.md"


def check(root: Path = ROOT, unit: Path | None = None, nginx: Path | None = None,
          doc: Path | None = None) -> tuple[bool, list[str]]:
    """root 与三个文件都可替换，方便用假文件做反向测试。"""
    unit = unit or (root / "panel" / "deploy" / "tide-config.service")
    nginx = nginx or (root / "panel" / "deploy" / "nginx-tide-config.conf")
    doc = doc or (root / "panel" / "deploy" / "README.md")
    problems: list[str] = []

    for path in (unit, nginx, doc):
        if not path.is_file():
            problems.append(f"缺文件：{path}")
    if problems:
        return False, problems

    unit_text = unit.read_text(encoding="utf-8")
    nginx_text = nginx.read_text(encoding="utf-8")
    doc_text = doc.read_text(encoding="utf-8")

    # 1) systemd 单元：脚本路径必须真实存在
    match = re.search(r"ExecStart=\S+\s+(\S+)", unit_text)
    if not match:
        problems.append("systemd 单元里找不到 ExecStart 的脚本路径")
    else:
        target = match.group(1)
        rel = target.split("/opt/tide-house/", 1)[-1] if "/opt/tide-house/" in target else ""
        if not rel or not (root / rel).is_file():
            problems.append(f"ExecStart 指向的脚本不在仓库里：{target}")
    if "--port" not in unit_text or "--data-root" not in unit_text:
        problems.append("systemd 单元缺少 --port 或 --data-root")
    if "--host 127.0.0.1" not in unit_text:
        problems.append("systemd 单元没有把 --host 固定在 127.0.0.1（不该裸奔）")
    if "EnvironmentFile" not in unit_text:
        problems.append("systemd 单元没有 EnvironmentFile，令牌只能出现在命令行（会被 ps 看到）")
    if "ReadWritePaths" not in unit_text:
        problems.append("systemd 单元没有 ReadWritePaths，ProtectSystem=strict 下写不了数据")

    # 2) 端口一致
    unit_port = re.search(r"--port\s+(\d+)", unit_text)
    proxy_port = re.search(r"proxy_pass\s+http://127\.0\.0\.1:(\d+)/", nginx_text)
    if not unit_port or not proxy_port:
        problems.append("端口对不上：service 或 nginx 里找不到端口")
    elif unit_port.group(1) != proxy_port.group(1):
        problems.append(f"端口不一致：service {unit_port.group(1)} vs nginx {proxy_port.group(1)}")

    # 3) proxy_pass 结尾必须有 /
    if not re.search(r"proxy_pass\s+http://127\.0\.0\.1:\d+/;", nginx_text):
        problems.append("proxy_pass 结尾少了 /（否则子路径不会被剥掉，接口全 404）")

    # 4) location 必须带结尾斜杠，且与文档一致
    loc = re.search(r"location\s+(/[\w-]+)/\s*\{", nginx_text)
    if not loc:
        problems.append("nginx 里找不到 location /xxx/ 形式的前缀")
    else:
        prefix = loc.group(1) + "/"
        if prefix not in doc_text:
            problems.append(f"文档里没提到这个前缀：{prefix}")

    # 5) 文档要给出可执行的三步
    for needle in ("systemctl", "?token=", "nginx -t"):
        if needle not in doc_text:
            problems.append(f"部署文档缺少关键步骤：{needle}")

    return (not problems), problems


def main() -> int:
    ok, problems = check()
    if ok:
        print("ok   部署资产一致（systemd / nginx / 文档）")
        return 0
    print("FAIL 部署资产有问题：")
    for item in problems:
        print(f"  - {item}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
