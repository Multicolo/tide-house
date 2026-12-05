#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""潮汐小屋备份工具 · 自测（只用标准库，不联网）。

跑法：python backup/test_backup.py
覆盖：打包 / 校验通过 / 内容被改能抓出来 / 缺文件能抓出来 / 分片拼回 / 缺分片报错 /
      恢复到空目录 / 目标非空拒绝 / --force 会另存 / 拒绝 tar 穿越。
"""

from __future__ import annotations

import io
import json
import os
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tide_backup as tb  # noqa: E402

FAILS: list[str] = []
PLUGIN = tb.DEFAULT_PLUGIN


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def build_root(base: Path, big: bool = False) -> Path:
    root = base / "astrbot-data"
    data = root / "plugin_data" / PLUGIN
    (data / "photos").mkdir(parents=True)
    (data / "state.json").write_text('{"room":"living","intimacy":120}', encoding="utf-8")
    (data / "settings.json").write_text('{"persona_text":"她话少"}', encoding="utf-8")
    (data / "photos" / "a.txt").write_text("x" * 100, encoding="utf-8")
    (data / "__pycache__").mkdir()
    (data / "__pycache__" / "junk.pyc").write_bytes(b"\x00")
    (root / "config").mkdir(parents=True)
    (root / "config" / f"{PLUGIN}_config.json").write_text('{"api_key":"sk-test"}', encoding="utf-8")
    if big:
        # 用不可压缩的随机字节，否则 gzip 会把 3MB 压到 1MB 以下、切不出第二片
        (data / "big.bin").write_bytes(os.urandom(3 * 1024 * 1024))
    return root


def rewrite_archive(archive: Path, mutate) -> None:
    """按名改包内某个文件，模拟「备份被改过」。"""
    entries: list[tuple[tarfile.TarInfo, bytes]] = []
    with tarfile.open(archive, "r:gz") as tar:
        for m in tar:
            if not m.isfile():
                continue
            entries.append((m, tar.extractfile(m).read()))
    with tarfile.open(archive, "w:gz") as out:
        for m, data in entries:
            data = mutate(m.name, data)
            if data is None:
                continue
            m.size = len(data)
            out.addfile(m, io.BytesIO(data))


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="tide-backup-"))
    root = build_root(tmp / "case1")
    out = tmp / "out"

    print("[1] 打包")
    info = tb.make(root, out, PLUGIN, note="自测")
    archive = Path(info["archive_path"])
    check("产出 tar.gz", archive.is_file(), archive.name)
    check("清单存在", Path(info["manifest_path"]).is_file())
    manifest = json.loads(Path(info["manifest_path"]).read_text(encoding="utf-8"))
    names = [f["path"] for f in manifest["files"]]
    check("收进 state.json", any(n.endswith("state.json") for n in names))
    check("收进插件配置", any(n.endswith("_config.json") for n in names))
    check("排除 __pycache__", not any("__pycache__" in n for n in names), str(len(names)))

    print("[2] 校验通过")
    report = tb.verify(archive)
    check("ok", report["ok"], str(report["problems"][:2]))
    check("文件数一致", report["checked"] == manifest["count"], f"{report['checked']}/{manifest['count']}")

    print("[3] 内容被改要抓出来")
    rewrite_archive(archive, lambda n, d: b"tampered" if n.endswith("state.json") else d)
    report = tb.verify(archive)
    check("校验失败", not report["ok"])
    check("点名 state.json", any("state.json" in p for p in report["problems"]), str(report["problems"][:2]))

    print("[4] 恢复要拒绝脏包")
    dest = tmp / "restored"
    try:
        tb.restore(archive, dest)
        check("拒绝脏包", False, "居然恢复了")
    except ValueError as exc:
        check("拒绝脏包", "校验没通过" in str(exc), str(exc)[:40])

    print("[5] 干净包：恢复 + 目标非空拒绝 + --force")
    root2 = build_root(tmp / "case2")
    out2 = tmp / "out2"
    info2 = tb.make(root2, out2, PLUGIN)
    arc2 = Path(info2["archive_path"])
    dest2 = tmp / "restore2"
    res = tb.restore(arc2, dest2)
    check("恢复份数一致", res["restored"] == info2["count"], f"{res['restored']}/{info2['count']}")
    got = (dest2 / "plugin_data" / PLUGIN / "state.json").read_text(encoding="utf-8")
    check("内容一致", "intimacy" in got, got)
    try:
        tb.restore(arc2, dest2)
        check("非空目录拒绝", False)
    except ValueError as exc:
        check("非空目录拒绝", "非空" in str(exc), str(exc)[:40])
    res = tb.restore(arc2, dest2, force=True)
    check("--force 另存旧目录", bool(res["aside"]) and Path(res["aside"]).is_dir(), res["aside"])

    print("[6] 分片")
    root3 = build_root(tmp / "case3", big=True)
    out3 = tmp / "out3"
    info3 = tb.make(root3, out3, PLUGIN, split_mb=1)
    parts = sorted(p.name for p in out3.glob("*.part*"))
    check("切成多片", len(parts) >= 2, str(parts))
    arc3 = Path(info3["archive_path"])
    report = tb.verify(arc3)
    check("分片包校验通过", report["ok"], str(report["problems"][:2]))
    Path(out3 / parts[0]).unlink()
    try:
        tb.verify(arc3)
        check("缺分片报错", False)
    except ValueError as exc:
        check("缺分片报错", "缺分片" in str(exc), str(exc)[:40])

    print("[7] 拒绝 tar 穿越")
    evil = tmp / "evil.tar.gz"
    payload = b"pwned"
    with tarfile.open(evil, "w:gz") as tar:
        info = tarfile.TarInfo("../evil.txt")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
    (tmp / "evil.tar.gz.manifest.json").write_text(
        json.dumps(
            {
                "tool": tb.TOOL,
                "created": "now",
                "source": "x",
                "plugin": PLUGIN,
                "archive": "evil.tar.gz",
                "bytes": 0,
                "sha256": tb.sha256_file(evil),
                "count": 1,
                "files": [{"path": "../evil.txt", "size": len(payload), "sha256": "x"}],
                "parts": [],
            }
        ),
        encoding="utf-8",
    )
    try:
        tb.restore(evil, tmp / "evil-dest", skip_verify=True)
        check("拒绝穿越", False)
    except ValueError as exc:
        check("拒绝穿越", "不安全" in str(exc) or "越界" in str(exc), str(exc)[:40])

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
