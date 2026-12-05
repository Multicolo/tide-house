#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文档命令提取器 · 自测（不跑任何文档命令，只测分类）

跑法：python tools/test_doc_commands.py
覆盖：安全命令识别 / 占位符识别 / 危险命令必须归到 unsafe / 注释与空行跳过 / 只认 shell 语言块。
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import doc_commands as dc  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


SAMPLE = """
# 标题

```bash
# 这是注释
python tools/test_insight.py
python3 panel/test_panel.py     # 行尾注释
python tools/deploy.py --host <host> --user root
docker restart astrbot
scp a root@host:/tmp/
python -m compileall astrbot_plugin_tide_house
```

```json
{"id": "not-a-command"}
```

```
python tools/test_device.py
```
"""


def kinds(items):
    return [(i["cmd"], i["kind"]) for i in items]


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="tide-doc-"))
    doc = tmp / "SAMPLE.md"
    doc.write_text(SAMPLE, encoding="utf-8")
    dc.ROOT = tmp
    items = dc.commands(doc)
    got = dict(kinds(items))

    print("[1] 提取")
    check("注释行被跳过", all(not c.startswith("#") for c, _ in kinds(items)), str(list(got))[:80])
    check("json 块不算命令", not any("not-a-command" in c for c in got))
    check("无语言块也不算命令", not any("test_device" in c for c in got), "只有显式 shell 语言才算")

    print("[2] 分类")
    check("自测是 safe", got.get("python tools/test_insight.py") == "safe")
    check("python3 自测也 safe", got.get("python3 panel/test_panel.py") == "safe")
    check("编译是 safe", got.get("python -m compileall astrbot_plugin_tide_house") == "safe")
    check("带占位符是 placeholder", got.get("python tools/deploy.py --host <host> --user root") == "placeholder")
    check("docker 是 unsafe", got.get("docker restart astrbot") == "unsafe")
    check("scp 是 unsafe", got.get("scp a root@host:/tmp/") == "unsafe")
    check("行尾注释被剥掉", "python3 panel/test_panel.py" in got, str(list(got)))

    print("[3] 白名单够窄")
    check("deploy 不在 safe 里", all(k != "safe" for c, k in got.items() if "deploy" in c))
    check("acceptance 不在 safe 里", not any("acceptance" in c for c, k in got.items() if k == "safe"))

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
