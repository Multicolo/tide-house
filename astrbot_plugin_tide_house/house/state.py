"""花影落闲庭的身体状态、日程与生活时钟（纯 Python，方便单测）。

这里不依赖 AstrBot：插件层只负责把它挂到事件循环上。
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .rooms import (
    ALL_ROOMS,
    OUTSIDE,
    ROOMS,
    default_project,
    default_question,
    default_schedule,
    is_outside,
    room,
    room_id_or,
)
from .selfhood import KINDS, infer_kind, tune_for_body

def now_ts() -> float:
    return time.time()


def parse_hhmm(value: Any) -> int | None:
    text = str(value or "").strip()
    if not text:
        return None
    parts = text.replace("：", ":").split(":")
    try:
        hour = int(parts[0])
        minute = int(parts[1]) if len(parts) > 1 else 0
    except (TypeError, ValueError, IndexError):
        return None
    if hour == 24 and minute == 0:
        return 24 * 60
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour * 60 + minute


def fmt_hhmm(minutes: int) -> str:
    minutes = max(0, min(24 * 60, int(minutes)))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def clamp(value: float, low: float = 0, high: float = 100) -> float:
    # 保留小数：如果每 20 秒只回 0.8 点体力，取整会让它永远卡在原地
    return round(max(low, min(high, float(value))), 2)


def normalize_schedule(items: Any, *, default_kind: str = "infer") -> list[dict[str, Any]]:
    """清洗 LLM 或用户给的日程，保证时间递增、房间合法。

    ``kind`` 是「身体 / 日常 / 自己的事 / 歇会儿」的分账：合法就保留，缺了或写错时
    ``default_kind="infer"`` 按姿势和文案推断（LLM 路径），``"routine"`` 一律记日常
    （面板手改的路径，不新增复杂 UI）。
    """
    cleaned: list[dict[str, Any]] = []
    if not isinstance(items, list):
        return cleaned
    for raw in items:
        if not isinstance(raw, dict):
            continue
        start = parse_hhmm(raw.get("start"))
        end = parse_hhmm(raw.get("end"))
        activity = str(raw.get("activity") or "").strip()[:60]
        if start is None or end is None or not activity:
            continue
        if end <= start:
            end = min(24 * 60, start + 30)
        rid = room_id_or(raw.get("room"), "living")
        pose = str(raw.get("pose") or "").strip()
        if pose not in ALL_ROOMS[rid]["poses"]:
            pose = ALL_ROOMS[rid]["poses"][0]
        kind = str(raw.get("kind") or "").strip().lower()
        entry = {
            "start": fmt_hhmm(start),
            "end": fmt_hhmm(end),
            "room": rid,
            "pose": pose,
            "activity": activity,
            "kind": kind if kind in KINDS else "",
            "why": str(raw.get("why") or "").strip()[:40],
            "_start": start,
            "_end": end,
        }
        if not entry["kind"]:
            entry["kind"] = infer_kind(entry) if default_kind == "infer" else "routine"
        cleaned.append(entry)
    cleaned.sort(key=lambda item: item["_start"])
    # 去掉重叠：后一项的开始不早于前一项的结束
    for idx in range(1, len(cleaned)):
        if cleaned[idx]["_start"] < cleaned[idx - 1]["_end"]:
            cleaned[idx]["start"] = cleaned[idx - 1]["end"]
            cleaned[idx]["_start"] = cleaned[idx - 1]["_end"]
            if cleaned[idx]["_start"] >= cleaned[idx]["_end"]:
                cleaned[idx]["_end"] = min(24 * 60, cleaned[idx]["_start"] + 15)
                cleaned[idx]["end"] = fmt_hhmm(cleaned[idx]["_end"])
    return cleaned


def strip_private(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {key: value for key, value in item.items() if not key.startswith("_")}
        for item in items
    ]


def find_active(items: list[dict[str, Any]], minute: int) -> dict[str, Any] | None:
    """此刻她在哪一段。

    允许空档以后不能再用 ``items[-1]`` 兜底，否则中午跳去睡觉：
    时间落在空档里时停在前一段（开始时间 ≤ minute 的最后一段），凌晨则用第一段。
    """
    active = None
    last_before = None
    for item in items:
        start = item.get("_start", parse_hhmm(item.get("start")))
        end = item.get("_end", parse_hhmm(item.get("end")))
        if start is None or end is None:
            continue
        if start <= minute < end:
            active = item
            break
        if start <= minute:
            last_before = item
    if active is None and items:
        active = last_before if last_before is not None else items[0]
    return active



def _humanize(items: list[dict], day: str) -> list[dict]:
    """给 LLM/兜底日程加一点人的弹性：每段整体挪 ±6 分钟，且保证不重叠。

    记住这里**不许填满空档**：空档是她赖着不动、走到门口又回来的时间，
    只要相邻两段不重叠就行。
    """
    import random as _random

    rng = _random.Random(str(day) + "|fish")
    out = []
    prev_end = 0
    for idx, item in enumerate(items):
        start = int(item.get("_start", 0))
        end = int(item.get("_end", start + 30))
        shift = rng.randint(-6, 6)
        start = max(start + shift, prev_end if idx else 0, 0)
        # 只动起点：不把 end 往后推，免得空档被一点点吃掉
        start = min(start, max(0, end - 5))
        if idx and start < prev_end:
            start = prev_end
        if end <= start:
            end = min(1440, start + 15)
        item = dict(item)
        item["start"] = fmt_hhmm(max(0, min(start, 1439)))
        item["end"] = fmt_hhmm(end)
        item["_start"] = max(0, min(start, 1439))
        item["_end"] = end
        out.append(item)
        prev_end = end
    return out

@dataclass
class HouseState:
    room: str = "living"
    pose: str = "sit"
    activity: str = "窝在沙发上发呆"
    since: float = field(default_factory=now_ts)
    updated_at: float = field(default_factory=now_ts)
    mood: int = 68
    energy: int = 62
    satiety: int = 55
    camera: str = "follow"
    day: str = ""
    theme: str = "和平时一样的海边一天"
    note: str = ""
    # 她自己的小事 / 最近想知道的问题：都可空，没有就不显示，不硬凑
    project: str = ""
    question: str = ""
    schedule_source: str = "default"
    # 老版本从旧版生活插件插件搬过来的当天日程：这天先别自动重写，明天起小屋自己接管
    schedule_hold: str = ""
    schedule: list[dict[str, Any]] = field(default_factory=list)
    journal: list[dict[str, Any]] = field(default_factory=list)
    photo: dict[str, Any] = field(default_factory=dict)
    call: dict[str, Any] = field(default_factory=dict)
    emotion: str = "平静"
    loneliness: int = 18
    last_interaction: float = field(default_factory=now_ts)
    events: list[dict[str, Any]] = field(default_factory=list)
    pokes: list[dict[str, Any]] = field(default_factory=list)
    chat: list[dict[str, Any]] = field(default_factory=list)
    diary: list[dict[str, Any]] = field(default_factory=list)
    chat_read: int = 0
    selfie_log: list[float] = field(default_factory=list)

    # ---------------------------------------------------------------- 序列化
    def to_dict(self) -> dict[str, Any]:
        return {
            "room": self.room,
            "pose": self.pose,
            "activity": self.activity,
            "since": self.since,
            "updated_at": self.updated_at,
            "mood": round(self.mood),
            "energy": round(self.energy),
            "satiety": round(self.satiety),
            "camera": self.camera,
            "day": self.day,
            "theme": self.theme,
            "note": self.note,
            "project": self.project,
            "question": self.question,
            "schedule_source": self.schedule_source,
            "schedule_hold": self.schedule_hold,
            "schedule": strip_private(self.schedule),
            "journal": self.journal[-60:],
            "photo": self.photo,
            "call": self.call,
            "emotion": self.emotion,
            "loneliness": round(self.loneliness),
            "last_interaction": self.last_interaction,
            "events": self.events[-24:],
            "pokes": self.pokes[-40:],
            "chat": self.chat[-200:],
            "diary": self.diary[-60:],
            "chat_read": self.chat_read,
            "selfie_log": self.selfie_log[-40:],
        }

    @classmethod
    def from_dict(cls, raw: Any) -> "HouseState":
        data = raw if isinstance(raw, dict) else {}
        state = cls()
        state.room = room_id_or(data.get("room"), "living")
        state.pose = str(data.get("pose") or ALL_ROOMS[state.room]["poses"][0])
        state.activity = str(data.get("activity") or "在屋里走来走去")[:60]
        state.since = float(data.get("since") or now_ts())
        state.updated_at = float(data.get("updated_at") or now_ts())
        state.mood = clamp(data.get("mood", 68))
        state.energy = clamp(data.get("energy", 62))
        state.satiety = clamp(data.get("satiety", 55))
        state.camera = str(data.get("camera") or "follow")
        state.day = str(data.get("day") or "")
        state.theme = str(data.get("theme") or "")
        state.note = str(data.get("note") or "")
        # 老 state.json 没有这两个字段：就是空串，不编故事
        state.project = str(data.get("project") or "")[:24]
        state.question = str(data.get("question") or "")[:20]
        raw_source = str(data.get("schedule_source") or "default")
        # 旧版生活插件已下线：旧状态里的来源归一成 default，今天的 items 原样保留，
        # 记一个 schedule_hold，今天不被 tick 立刻重写，明天 0 点起小屋自己的 LLM 接管。
        state.schedule_source = raw_source if raw_source in ("llm", "manual", "default") else "default"
        state.schedule_hold = str(data.get("schedule_hold") or "")
        if raw_source not in ("llm", "manual", "default") and not state.schedule_hold:
            state.schedule_hold = str(data.get("day") or "")
        state.schedule = normalize_schedule(data.get("schedule"))
        journal: list[dict[str, Any]] = []
        for item in data.get("journal") or []:
            if not isinstance(item, dict) or not item.get("text"):
                continue
            # 老版本曾在饥饿时来回横跳，把 20 秒一条的重复日志清掉
            if (
                journal
                and item.get("text") == journal[-1].get("text")
                and abs(float(item.get("at") or 0) - float(journal[-1].get("at") or 0)) < 180
            ):
                continue
            journal.append(item)
        state.journal = journal[-60:]
        state.emotion = str(data.get("emotion") or "平静")[:12]
        state.loneliness = clamp(data.get("loneliness", 18))
        state.last_interaction = float(data.get("last_interaction") or now_ts())
        state.events = [x for x in (data.get("events") or []) if isinstance(x, dict)][-24:]
        state.pokes = [x for x in (data.get("pokes") or []) if isinstance(x, dict)][-40:]
        state.chat = [x for x in (data.get("chat") or []) if isinstance(x, dict)][-200:]
        state.diary = [x for x in (data.get("diary") or []) if isinstance(x, dict)][-60:]
        state.chat_read = max(0, int(data.get("chat_read") or 0))
        state.selfie_log = [float(x) for x in (data.get("selfie_log") or []) if isinstance(x, (int, float))][-40:]
        state.photo = data.get("photo") if isinstance(data.get("photo"), dict) else {}
        state.call = data.get("call") if isinstance(data.get("call"), dict) else {}
        return state

    # ---------------------------------------------------------------- 日程
    def set_schedule(
        self,
        items: Any,
        *,
        theme: str = "",
        note: str = "",
        source: str = "llm",
        project: str | None = None,
        question: str | None = None,
    ) -> bool:
        """写入今天的日程。

        ``project`` / ``question`` 传 None 表示保留当前值（面板手改时），
        传空串表示清空（她自己今天没想做的事），这是「不硬凑」的落点。
        """
        cleaned = normalize_schedule(items)
        if not cleaned:
            return False
        if source in ("llm", "default"):
            # 身体优先：只读 energy / satiety，不写回数值
            cleaned = tune_for_body(
                cleaned,
                energy=self.energy,
                satiety=self.satiety,
                mood=self.mood,
                loneliness=self.loneliness,
                day=self.day,
            )
            cleaned = _humanize(cleaned, self.day)
        self.schedule = cleaned
        self.theme = str(theme or "").strip()[:120] or self.theme
        self.note = str(note or "").strip()[:300] or self.note
        if project is not None:
            self.project = str(project).strip()[:24]
        if question is not None:
            self.question = str(question).strip()[:20]
        self.schedule_source = source
        if source in ("llm", "manual"):
            self.schedule_hold = ""
        if not self.schedule:
            self.schedule = normalize_schedule(default_schedule())
        return True

    def ensure_schedule(self, today: str) -> bool:
        """日期变化或日程为空时用兜底日程顶上；返回是否新的一天。"""
        changed = False
        if self.day != today:
            self.day = today
            changed = True
        if not self.schedule:
            self.schedule = normalize_schedule(default_schedule())
            self.schedule_source = "default"
            # 兜底日也有自己的小事和一个想问的问题（只给兜底日用，不写进 LLM 日程）
            if not self.project:
                self.project = default_project()
            if not self.question:
                self.question = default_question()
            changed = True
        return changed

    def current_item(self, minute: int) -> dict[str, Any] | None:
        return find_active(self.schedule, minute)

    # ---------------------------------------------------------------- 生活时钟
    def tick(self, now: datetime, *, rng: random.Random | None = None) -> dict[str, Any]:
        """推进生活：按日程换场景、慢慢消耗体力、偶尔加一句小动作。"""
        rng = rng or random
        minute = now.hour * 60 + now.minute
        stamp = now_ts()
        elapsed = max(0.0, min(600.0, stamp - self.updated_at))
        # 关键：每次推进后立刻记下时间，否则每次 tick 都会重复消耗同一段间隔
        self.updated_at = stamp
        changed: dict[str, Any] = {"moved": False}

        # 饿肚子优先：先吃饭，别被日程拽走导致厨房和日程来回横跳
        cooking = self.pose in {"cook", "taste", "open_fridge"}
        starving = self.satiety < 18
        if starving:
            # 饿着的时候只干饭，别再被「困了」抢回卧室，否则两个状态每 20 秒打架
            if self.room != "kitchen" or not cooking:
                self.room, self.pose = "kitchen", "cook"
                self.activity = "饿得不行，跑去厨房翻吃的"
                self.since = stamp
                changed["moved"] = True
                changed["event"] = {
                    "at": stamp,
                    "text": f"{ALL_ROOMS[self.room]['name']} · {self.activity}",
                }
                self.journal.append(changed["event"])
                self.journal = self.journal[-60:]
        else:
            item = self.current_item(minute)
            if item:
                if item["room"] != self.room or item["activity"] != self.activity:
                    self.room = item["room"]
                    self.pose = item["pose"]
                    self.activity = item["activity"]
                    self.since = stamp
                    changed["moved"] = True
                    changed["event"] = {
                        "at": stamp,
                        "text": f"{ALL_ROOMS[self.room]['name']} · {self.activity}",
                    }
                    self.journal.append(changed["event"])
                    self.journal = self.journal[-60:]
                else:
                    self.pose = item["pose"]

        # 体力 / 心情 / 饱腹的缓慢漂移
        rate = {
            "sleep": (2.6, 0.16, -0.02),
            "nap": (1.6, 0.14, -0.02),
            "lie": (0.2, 0.0, -0.03),
            "read": (-0.1, 0.15, -0.03),
            "phone": (-0.15, 0.05, -0.03),
            "cook": (-0.35, 0.1, -0.05),
            "bath": (0.4, 0.2, -0.02),
            "swim": (-0.5, 0.3, -0.08),
            "float": (0.3, 0.2, -0.03),
            "walk": (-0.3, 0.2, -0.06),
            "run": (-0.6, 0.3, -0.1),
            "dance": (-0.5, 0.35, -0.07),
        }.get(self.pose, (-0.15, 0.05, -0.04))
        units = elapsed / 60.0
        self.energy = clamp(self.energy + rate[0] * units)
        self.mood = clamp(self.mood + rate[1] * units)
        self.satiety = clamp(self.satiety + rate[2] * units)

        # 太累了会自己找补；饿肚子已经在上面处理过，不能在这里再抢一次
        if not starving and self.energy < 12 and self.pose not in {"sleep", "nap"}:
            self.room, self.pose = "bedroom", "sleep"
            self.activity = "困到不行，倒头就睡"
            self.since = now_ts()
            changed["moved"] = True

        if self.satiety < 30:
            self.mood = clamp(self.mood - 0.05 * units)

        # 在厨房忙了一阵就真的吃上了：把饱腹补回来，别一直饿着
        if self.pose in {"cook", "taste", "open_fridge"} and self.satiety < 60:
            need = 45 if self.satiety < 10 else (90 if self.satiety < 18 else 240)
            if stamp - self.since > need:
                self.satiety = clamp(self.satiety + 42)
                self.mood = clamp(self.mood + 6)
                self.pose = "stand"
                self.activity = "刚吃饱，端着杯子在厨房慢慢喝水"
                self.since = stamp
                changed["moved"] = True
                changed["event"] = {"at": stamp, "text": "厨房 · 终于吃上热乎的了"}
                self.journal.append(changed["event"])

        # 心情低到谷底时会自己找点乐子，不至于一直 0
        if self.mood < 30:
            self.mood = clamp(self.mood + 0.5 * units)

        # 寂寞会慢慢爬上来；有人说话/通话就会立刻回落
        lonely_rate = 0.05 if self.loneliness < 55 else 0.1
        self.loneliness = clamp(self.loneliness + lonely_rate * units)
        if self.loneliness > 70:
            self.mood = clamp(self.mood - 0.08 * units)

        return changed

    # ---------------------------------------------------------------- 互动
    def touch(self, kind: str = "chat") -> None:
        self.last_interaction = now_ts()
        drop = {"chat": 18, "call": 26, "poke": 10, "photo": 8}.get(kind, 10)
        self.loneliness = clamp(self.loneliness - drop)

    def add_chat(self, role: str, text: str, *, kind: str = "text", url: str = "", name: str = "") -> dict[str, Any]:
        item = {
            "id": f"c{int(now_ts()*1000)}",
            "role": role,
            "text": str(text)[:2000],
            "kind": kind,
            "url": url,
            "name": name,
            "at": now_ts(),
        }
        self.chat.append(item)
        self.chat = self.chat[-200:]
        if role == "user":
            self.touch("chat")
        return item

    def add_poke(self, text: str, emotion: str) -> dict[str, Any]:
        item = {
            "id": f"p{int(now_ts()*1000)}",
            "text": text,
            "emotion": emotion,
            "at": now_ts(),
            "read": False,
        }
        self.pokes.append(item)
        self.pokes = self.pokes[-40:]
        return item

    def unread_pokes(self) -> int:
        return sum(1 for p in self.pokes if not p.get("read"))

    def add_event(self, kind: str, text: str, delta: int = 0) -> None:
        self.events.append({"at": now_ts(), "kind": kind, "text": text, "delta": delta})
        self.events = self.events[-24:]
        self.journal.append({"at": now_ts(), "text": text})
        self.journal = self.journal[-60:]
        self.mood = clamp(self.mood + delta)

    # ---------------------------------------------------------------- 描述
    def describe(self) -> str:
        info = room(self.room)
        if is_outside(self.room):
            return f"她出门了，正在{info['name']}，{self.activity}。"
        return f"她正在{info['name']}，{self.activity}。"

    def public_state(self, now: datetime) -> dict[str, Any]:
        info = room(self.room)
        outside = is_outside(self.room)
        return {
            "room": self.room,
            "room_name": info["name"],
            "cam": info.get("cam") or "OUT",
            "outside": outside,
            "place": self.room if outside else "",
            "place_name": info["name"] if outside else "",
            "place_area": info.get("area", "") if outside else "",
            "place_blurb": info.get("blurb", "") if outside else "",
            "pose": self.pose,
            "activity": self.activity,
            "since": self.since,
            "elapsed": max(0, int(now_ts() - self.since)),
            "mood": round(self.mood),
            "energy": round(self.energy),
            "satiety": round(self.satiety),
            "camera": self.camera,
            "day": self.day,
            "theme": self.theme,
            "note": self.note,
            "project": self.project,
            "question": self.question,
            "schedule_source": self.schedule_source,
            "describe": self.describe(),
            "now": now.isoformat(),
            "clock": now.strftime("%H:%M"),
            "weekday": "周" + "一二三四五六日"[now.weekday()],
            "call_active": bool(self.call.get("active")),
            "emotion": self.emotion,
            "loneliness": round(self.loneliness),
            "unread_pokes": self.unread_pokes(),
            "chat_unread": max(0, len(self.chat) - int(self.chat_read or 0)),
            "diary_today": next((d for d in reversed(self.diary) if d.get("date") == self.day), None),
            "updated_at": self.updated_at,
        }

