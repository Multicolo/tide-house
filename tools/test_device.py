#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""潮汐小屋 · 设备能力契约自测（M4，只用标准库）。

跑法：python tools/test_device.py
覆盖：上报校验（坏平台/未知能力/空 id）/ 能力去重排序 / 登记表落盘与重载 /
      掉线判定 / 心跳刷新 / 平台优先级 / 无设备时的降级矩阵。
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from astrbot_plugin_tide_house.house import device as dv  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def raises(fn, keyword: str = "") -> tuple[bool, str]:
    try:
        fn()
    except ValueError as exc:
        return (keyword in str(exc) if keyword else True), str(exc)
    return False, "没抛异常"


def main() -> int:
    print("[1] 上报校验")
    d = dv.normalize_device({"id": "pc-1", "platform": "windows", "caps": ["camera", "mic", "camera"]}, now=100.0)
    check("能力去重", d["caps"] == ["camera", "mic"], str(d["caps"]))
    check("label 缺省用 id", d["label"] == "pc-1")
    check("last_seen 取 now", d["last_seen"] == 100.0)
    ok, msg = raises(lambda: dv.normalize_device({"id": "x", "platform": "linux"}), "platform")
    check("拒绝未知平台", ok, msg)
    ok, msg = raises(lambda: dv.normalize_device({"id": "x", "platform": "web", "caps": ["teleport"]}), "未知能力")
    check("拒绝未知能力", ok, msg)
    ok, msg = raises(lambda: dv.normalize_device({"platform": "web"}), "id")
    check("拒绝空 id", ok, msg)
    ok, msg = raises(lambda: dv.normalize_device({"id": "x" * 80, "platform": "web"}), "64")
    check("拒绝超长 id", ok, msg)

    print("[2] 登记表：落盘 + 重载 + 刷新")
    tmp = Path(tempfile.mkdtemp(prefix="tide-device-"))
    reg = dv.DeviceRegistry(tmp / "devices.json", online_ms=90_000)
    reg.touch({"id": "pc", "platform": "windows", "caps": ["camera", "mic"]}, now=1000.0)
    reg.touch({"id": "phone", "platform": "android", "caps": ["mic"]}, now=1000.0)
    reg2 = dv.DeviceRegistry(tmp / "devices.json", online_ms=90_000)
    check("重载拿到两台", len(reg2.devices) == 2, str(sorted(reg2.devices)))
    reg2.touch({"id": "pc", "platform": "windows", "caps": ["mic"]}, now=2000.0)
    check("心跳刷新 last_seen", reg2.devices["pc"]["last_seen"] == 2000.0)
    check("能力被覆盖成新值", reg2.devices["pc"]["caps"] == ["mic"], str(reg2.devices["pc"]["caps"]))
    saved = json.loads((tmp / "devices.json").read_text(encoding="utf-8"))
    check("文件里有 devices 数组", isinstance(saved.get("devices"), list), str(list(saved)))

    print("[3] 掉线判定")
    check("1000ms 内算在线", [d["id"] for d in reg2.online(now=2001.0)] == ["pc"], str(reg2.online(now=2001.0)))
    check("超过 online_ms 不算在线", reg2.online(now=2000.0 + 91.0) == [], str(reg2.online(now=2000.0 + 91.0)))
    gone = reg2.prune(now=2000.0 + 120.0)
    check("prune 清掉掉线设备（两台都过期）", set(gone) == {"pc", "phone"}, str(gone))
    check("清完剩空表", reg2.online(now=2000.0 + 120.0) == [])

    print("[4] 无设备：能退云端的退云端，要设备的标不可用")
    empty = dv.resolve([], now=5000.0)
    check("mode=server_only", empty["mode"] == "server_only")
    check("聊天走云端", empty["features"]["chat"]["route"] == "cloud")
    check("视频通话不可用", empty["features"]["video_call"]["route"] == "unavailable")
    check("不可用时写明原因", "设备" in empty["features"]["video_call"]["note"],
          empty["features"]["video_call"]["note"])
    check("桌宠不可用", empty["features"]["desktop_pet"]["route"] == "unavailable")
    check("所有功能都有结论", set(empty["features"]) == set(dv.FEATURES), str(sorted(empty["features"])))
    check("on_device=0", empty["on_device"] == 0)

    print("[5] 有设备：按能力路由")
    pc = dv.normalize_device({"id": "pc", "platform": "windows",
                              "caps": ["camera", "mic", "overlay", "llm_local"]}, now=6000.0)
    both = dv.resolve([pc], now=6000.0)
    check("mode=hybrid", both["mode"] == "hybrid")
    check("视频通话交给设备", both["features"]["video_call"]["route"] == "device")
    check("点名 pc", both["features"]["video_call"]["device"] == "pc")
    check("桌宠交给设备", both["features"]["desktop_pet"]["route"] == "device")
    check("本地模型交给设备", both["features"]["local_llm"]["route"] == "device")
    check("on_device 计入", both["on_device"] >= 3, str(both["on_device"]))
    check("聊天仍可云端", both["features"]["chat"]["route"] == "cloud")

    print("[6] 平台优先级 windows > android")
    phone = dv.normalize_device({"id": "phone", "platform": "android", "caps": ["camera", "mic"]}, now=6000.0)
    pick = dv.resolve([phone, pc], now=6000.0)
    check("两台都能干时选 windows", pick["features"]["video_call"]["device"] == "pc",
          pick["features"]["video_call"]["device"])

    print("[7] 能力不全就不能假装能干")
    phone_only = dv.resolve([phone], now=6000.0)
    check("只有手机时视频通话也能跑", phone_only["features"]["video_call"]["route"] == "device")
    check("手机没有 overlay 就做不了桌宠", phone_only["features"]["desktop_pet"]["route"] == "unavailable")
    check("手机没有 llm_local 时退云端", phone_only["features"]["local_llm"]["route"] == "cloud")

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
