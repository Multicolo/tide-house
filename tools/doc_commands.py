#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文档里的命令，真的能跑吗？

文档最容易烂的地方不是文字过时，是**命令跑不通**：路径改了、脚本改名了、少了参数。
这个工具把文档里的代码块抽出来，只跑「安全且本地」的那几条，剩下的列出来让人自己跑：

    python tools/doc_commands.py            # 跑安全命令 + 列出需要人工执行的
    python tools/doc_commands.py --list     # 只看，不跑

判定「安全」的白名单很窄（自测、编译、发布自检）；`deploy` / `acceptance --base` / `ssh` / `scp` /
`docker` / `rm` / `npx` 一律不跑——**这个工具不允许改任何东西**。
"""

from __future__ import annotations

import argparse
import re
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DOCS = [
    "README.md",
    "RELEASE-CHECKLIST.md",
    "docs/故障排查.md",
    "panel/README.md",
    "backup/README.md",
    "clients/README.md",
    "astrbot_plugin_tide_house/docs/使用说明.md",
    "astrbot_plugin_tide_house/docs/设备能力契约.md",
]

SAFE = [
    re.compile(r"^python3?\s+-m\s+compileall\b"),
    re.compile(r"^python3?\s+tools/preflight_release\.py\b"),
    re.compile(r"^python3?\s+(tools|panel|backup)/test_[a-z_]+\.py\b"),
    re.compile(r"^python3?\s+panel/test_[a-z_]+\.py\b"),
]

DANGER = re.compile(
    r"\b(deploy\.py|acceptance\.py|ssh|scp|docker|rm\s|npx|curl|wget|pip\s+install|apt)\b"
)
PLACEHOLDER = re.compile(r"<[^>]+>|\.\.\.|\$\{|YOUR_|\bxxx\b")


def blocks(text: str) -> list[tuple[int, str, str]]:
    """抽出 ``` 代码块：返回 (起始行号, 语言, 内容)。"""
    out: list[tuple[int, str, str]] = []
    lines = text.splitlines()
    inside = False
    lang = ""
    start = 0
    buf: list[str] = []
    for number, line in enumerate(lines, 1):
        if line.strip().startswith("```"):
            if not inside:
                inside, lang, start, buf = True, line.strip()[3:].strip(), number, []
            else:
                inside = False
                out.append((start, lang, "\n".join(buf)))
            continue
        if inside:
            buf.append(line)
    return out


def commands(doc: Path) -> list[dict]:
    """把代码块拆成一行一条命令，标出安全 / 需人工 / 含占位符。"""
    found: list[dict] = []
    text = doc.read_text(encoding="utf-8", errors="ignore")
    for line_no, lang, body in blocks(text):
        if lang not in {"bash", "sh", "shell", "powershell", "ps1"}:
            continue
        for offset, raw in enumerate(body.splitlines()):
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("//"):
                continue
            line = re.sub(r"^\$\s+", "", line)
            line = re.sub(r"\s+#.*$", "", line).strip()
            if not line:
                continue
            kind = "manual"
            if PLACEHOLDER.search(line):
                kind = "placeholder"
            elif DANGER.search(line):
                kind = "unsafe"
            elif any(pat.match(line) for pat in SAFE):
                kind = "safe"
            found.append({"doc": doc.relative_to(ROOT).as_posix(), "line": line_no + 1 + offset,
                          "cmd": line, "kind": kind})
    return found


def collect() -> list[dict]:
    items: list[dict] = []
    for rel in DOCS:
        doc = ROOT / rel
        if doc.is_file():
            items.extend(commands(doc))
    return items


def run(cmd: str, timeout: int = 300) -> tuple[int, str]:
    # 文档面向 Linux 写的是 python3；在 Windows 上换成 python，否则一定 9009（找不到命令）
    if sys.platform.startswith("win") and cmd.startswith("python3 "):
        cmd = "python " + cmd[len("python3 "):]
    try:
        proc = subprocess.run(shlex.split(cmd), cwd=str(ROOT), capture_output=True,  # noqa: S603
                              text=True, timeout=timeout)
        return proc.returncode, (proc.stdout + proc.stderr).strip()[-400:]
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="跑一遍文档里安全的命令")
    parser.add_argument("--list", action="store_true", help="只列不跑")
    args = parser.parse_args(argv)

    items = collect()
    safe = [i for i in items if i["kind"] == "safe"]
    skipped = [i for i in items if i["kind"] != "safe"]

    print(f"文档命令：共 {len(items)} 条，安全可跑 {len(safe)} 条，其余 {len(skipped)} 条需要人工执行")
    for item in skipped:
        print(f"  [跳过:{item['kind']}] {item['doc']}:{item['line']}  {item['cmd'][:110]}")
    if args.list:
        for item in safe:
            print(f"  [将跑] {item['doc']}:{item['line']}  {item['cmd']}")
        return 0

    failed = 0
    print()
    for item in safe:
        code, tail = run(item["cmd"])
        mark = "ok  " if code == 0 else "FAIL"
        print(f"  {mark} {item['cmd'][:110]}")
        if code != 0:
            failed += 1
            print(f"       exit={code} {tail[:300]}")
    print()
    print(f"安全命令：{len(safe) - failed}/{len(safe)} 通过")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
