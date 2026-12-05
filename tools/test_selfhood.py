"""任务 A（日程拟人化）的本地验收脚本，不依赖 AstrBot。

跑法：
    python tools/test_selfhood.py

覆盖任务书 §3.6 的几条：
- LLM 样例 JSON（含 kind/project/question、空档、「改主意」）解析；
- 体力 30 / 80 时的出门段数与 rest；
- default_schedule 能过 normalize，24:00 结束，有 rest 和 agency，kind 全合法；
- 空档时 find_active 停在前一段，不跳半夜；
- 老 state（无 project/question/kind）不报错。
"""

from __future__ import annotations

import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "astrbot_plugin_tide_house"
sys.path.insert(0, str(PLUGIN.parent))

from astrbot_plugin_tide_house.house.rooms import ALL_ROOMS, default_project, default_question, default_schedule  # noqa: E402
from astrbot_plugin_tide_house.house.selfhood import (  # noqa: E402
    KINDS,
    infer_kind,
    is_trip,
    schedule_stats,
    tune_for_body,
)
from astrbot_plugin_tide_house.house.state import (  # noqa: E402
    HouseState,
    find_active,
    normalize_schedule,
)

FAILED: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("  ok   " if ok else "  FAIL ") + name + (("  · " + detail) if detail else ""))
    if not ok:
        FAILED.append(name)


# ---------------------------------------------------------------- LLM 样例
SAMPLE = {
    "theme": "贝壳和一碗淡汤",
    "note": "哼，才不是特意分给你看的。",
    "project": "把贝壳按颜色分进三个玻璃罐",
    "question": "汤到底少放了什么才不够鲜",
    "items": [
        {"start": "07:30", "end": "07:50", "room": "bedroom", "pose": "phone", "kind": "rest",
         "activity": "赖床刷手机，脚在被子外面晃"},
        {"start": "08:05", "end": "08:35", "room": "kitchen", "pose": "cook", "kind": "drive",
         "activity": "煎蛋煎糊了，铲起来照样吃", "why": "饿了，懒得重新做"},
        {"start": "08:50", "end": "10:10", "room": "living", "pose": "sit", "kind": "agency",
         "activity": "把昨天捡的贝壳按颜色分进玻璃罐，分到一半又改了主意",
         "why": "想弄明白贝壳到底能分几类"},
        {"start": "10:10", "end": "10:25", "room": "balcony", "pose": "watch", "kind": "rest",
         "activity": "趴在栏杆上发呆，海风有点凉"},
        {"start": "10:40", "end": "11:30", "room": "entry", "pose": "change_shoes", "kind": "routine",
         "activity": "本来想去商店街，换好鞋又觉得麻烦，回来了"},
        {"start": "11:45", "end": "12:40", "room": "kitchen", "pose": "cook", "kind": "drive",
         "activity": "煮面，汤淡了，蹲在灶台边想为什么"},
        {"start": "12:55", "end": "13:40", "room": "living", "pose": "curl", "kind": "rest",
         "activity": "抱着抱枕在沙发上眯了一会儿"},
        {"start": "14:00", "end": "15:00", "room": "bedroom", "pose": "read", "kind": "routine",
         "activity": "趴在床上看绘本，看到一半睡着了"},
        {"start": "17:30", "end": "18:30", "room": "kitchen", "pose": "cook", "kind": "drive",
         "activity": "做晚饭，这次汤里多放了半勺虾皮"},
        {"start": "19:00", "end": "20:00", "room": "bathroom", "pose": "bath", "kind": "drive",
         "activity": "泡澡泡到水凉，唱歌还跑调"},
        {"start": "22:20", "end": "24:00", "room": "bedroom", "pose": "sleep", "kind": "rest",
         "activity": "睡着，尾巴还搭在被子外面"},
    ],
}


def test_parse_llm() -> None:
    print("[1] LLM 样例（含 kind/project/question/空档/改主意）")
    state = HouseState()
    state.day = "2026-11-18"
    state.energy = 72
    state.satiety = 60
    ok = state.set_schedule(
        SAMPLE["items"],
        theme=SAMPLE["theme"],
        note=SAMPLE["note"],
        source="llm",
        project=SAMPLE["project"],
        question=SAMPLE["question"],
    )
    check("set_schedule 成功", ok)
    check("段数 10–16", 10 <= len(state.schedule) <= 16, str(len(state.schedule)))
    check("kind 全部合法", all(item["kind"] in KINDS for item in state.schedule),
          str(schedule_stats(state.schedule)["counts"]))
    check("project 入库", state.project == SAMPLE["project"], state.project)
    check("question 入库", state.question == SAMPLE["question"], state.question)
    check("why 保留", any(item.get("why") for item in state.schedule))
    check("有 rest 段", any(item["kind"] == "rest" for item in state.schedule))
    # 空档：样例里 15:00–17:30 是空的（_humanize 会整段挪 ±6 分钟，所以看房间/内容不看到分钟）
    gap_item = find_active(state.schedule, 16 * 60)
    check("空档停在 14:00 那段（不跳半夜）",
          gap_item is not None and gap_item["room"] == "bedroom" and "绘本" in gap_item["activity"],
          str(gap_item and (gap_item["start"], gap_item["room"], gap_item["activity"][:8])))
    check("空档不会取最后一段睡觉",
          not (gap_item and gap_item["pose"] == "sleep"))
    # 24:00 收尾
    check("最后一段到 24:00", state.schedule[-1]["end"] == "24:00")


def test_energy() -> None:
    print("[2] 体力 30 / 80 的身体校正")
    items = [dict(item) for item in SAMPLE["items"]]
    # 造 3 段出门，验证超额被砍
    items[3] = {"start": "10:10", "end": "10:25", "room": "cafe", "pose": "sit",
                "kind": "routine", "activity": "在咖啡馆靠着窗看海"}
    items[4] = {"start": "10:40", "end": "11:30", "room": "bookstore", "pose": "read",
                "kind": "routine", "activity": "在旧书店翻一本旧绘本"}
    items[5] = {"start": "11:45", "end": "12:40", "room": "nightmarket", "pose": "walk",
                "kind": "routine", "activity": "在夜市灯笼底下晃了一圈"}
    low = tune_for_body(items, energy=30, satiety=55, day="2026-11-18")
    trips_low = sum(1 for item in low if is_trip(item))
    check("体力 30：出门 ≤1", trips_low <= 1, str(trips_low))
    check("体力 30：有 rest", any(item["kind"] == "rest" for item in low))
    check("体力 30：改主意的文案出现",
          any("门口" in item["activity"] or "回来" in item["activity"] for item in low))
    mid = tune_for_body(items, energy=45, satiety=55, day="2026-11-18")
    check("体力 45：出门 ≤1", sum(1 for item in mid if is_trip(item)) <= 1)
    high = tune_for_body(items, energy=80, satiety=55, day="2026-11-18")
    check("体力 80：出门 ≤2", sum(1 for item in high if is_trip(item)) <= 2,
          str(sum(1 for item in high if is_trip(item))))
    check("体力 80：kind 全部合法", all(item["kind"] in KINDS for item in high))
    # 自主段最多 2
    many = [dict(item) for item in items]
    for idx in (0, 2, 3):
        many[idx]["kind"] = "agency"
    capped = tune_for_body(many, energy=80, satiety=55, day="2026-11-18")
    check("agency ≤2", sum(1 for item in capped if item["kind"] == "agency") <= 2,
          str(sum(1 for item in capped if item["kind"] == "agency")))


def test_default() -> None:
    print("[3] 兜底日程")
    items = normalize_schedule(default_schedule())
    stats = schedule_stats(items)
    check("段数 10–16", 10 <= len(items) <= 16, str(len(items)))
    check("kind 全部合法", all(item["kind"] in KINDS for item in items))
    check("有 ≥1 段 rest", stats["counts"]["rest"] >= 1, str(stats["counts"]))
    check("有 ≥1 段 agency", stats["counts"]["agency"] >= 1, str(stats["counts"]))
    check("24:00 结束", items[-1]["end"] == "24:00")
    check("有 5–15 分钟空档",
          any(
              _mins(items[i]["end"]) < _mins(items[i + 1]["start"])
              for i in range(len(items) - 1)
          ),
          str([(items[i]["end"], items[i + 1]["start"]) for i in range(3)]))
    check("房间/姿势都合法",
          all(item["room"] in ALL_ROOMS and item["pose"] in ALL_ROOMS[item["room"]]["poses"] for item in items))
    check("不再强制去海边/夜市", stats["trips"] <= 2, str(stats["trips"]))
    check("default_project/default_question 非空",
          bool(default_project()) and bool(default_question()))


def test_old_state() -> None:
    print("[4] 老 state.json（没有 project/question/kind）")
    old = {
        "room": "living",
        "pose": "sit",
        "day": "2026-11-17",
        "theme": "老版本的一天",
        "schedule_source": "llm",
        "schedule": [
            {"start": "08:00", "end": "09:00", "room": "kitchen", "pose": "cook", "activity": "做早饭"},
            {"start": "09:00", "end": "10:00", "room": "beach", "pose": "walk", "activity": "去海边走走"},
            {"start": "23:00", "end": "24:00", "room": "bedroom", "pose": "sleep", "activity": "睡觉"},
        ],
    }
    state = HouseState.from_dict(old)
    check("老状态能读", state.schedule and len(state.schedule) == 3)
    check("缺字段是空串", state.project == "" and state.question == "")
    check("老日程补出合法 kind", all(item["kind"] in KINDS for item in state.schedule),
          str([item["kind"] for item in state.schedule]))
    check("空档 10:00–23:00 停在前一段",
          (find_active(state.schedule, 15 * 60) or {}).get("room") == "beach")
    check("深夜空档 23:30 是睡觉那段",
          (find_active(state.schedule, 23 * 60 + 30) or {}).get("pose") == "sleep")
    check("凌晨 03:00 取第一段",
          (find_active(state.schedule, 3 * 60) or {}).get("start") == "08:00")


def test_infer() -> None:
    print("[5] 关键词推断")
    cases = [
        ({"pose": "sleep", "activity": "睡着"}, "rest"),
        ({"pose": "cook", "activity": "煎蛋"}, "drive"),
        ({"pose": "sit", "activity": "想弄明白汤为什么不够鲜"}, "agency"),
        ({"pose": "sit", "activity": "坐在沙发上"}, "routine"),
        ({"pose": "read", "activity": "趴在床上看绘本，看到一半睡着了"}, "rest"),
    ]
    for item, want in cases:
        got = infer_kind(item)
        check(f"infer {want}", got == want, f'{item["activity"]} -> {got}')


def _mins(value: str) -> int:
    hour, minute = str(value).split(":")
    return int(hour) * 60 + int(minute)


if __name__ == "__main__":
    test_parse_llm()
    test_energy()
    test_default()
    test_old_state()
    test_infer()
    print()
    if FAILED:
        print(f"FAILED {len(FAILED)}: {', '.join(FAILED)}")
        raise SystemExit(1)
    print("ALL OK")
