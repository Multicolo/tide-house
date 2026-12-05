"""潮汐小屋 —— 让她有房子住，也让你随时看见她在做什么。"""

from __future__ import annotations

import asyncio
import base64
import json
import random
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.message_components import Image
from astrbot.api.star import Context, Star, StarTools, register
from astrbot.api.web import error_response, json_response, request
from astrbot.core.message.message_event_result import MessageChain

from .house import diary as diary_mod
from .house import mood as moods
from .house.ai import Brain
from .house.audio import AudioError, AudioService
from .house.device import DeviceRegistry
from .house.diagnose import diagnose as build_diagnose
from .house.insight import build as build_insight
from .house.memorymap import build as build_memory
from .house.media import MediaStore
from .house.prompts import fallback_photo_caption
from .house.rooms import (
    ALL_ROOMS,
    OUTSIDE_ORDER,
    PLAN_H,
    PLAN_W,
    ROOM_ORDER,
    is_outside,
    public_places,
    public_rooms,
    room,
)
from .house.state import (
    HouseState,
    normalize_schedule,
    strip_private,
)

try:  # aiohttp 由 AstrBot 自带
    from aiohttp import web as aiohttp_web
except Exception:  # pragma: no cover
    aiohttp_web = None  # type: ignore[assignment]

PLUGIN_NAME = "astrbot_plugin_tide_house"
PLUGIN_VERSION = "1.4.0"
BUILD_ID = "2026-12-05-tide"
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


@register(
    PLUGIN_NAME,
    "花影落闲庭",
    "潮汐小屋：花影落闲庭住在有客厅、主卧、阳台、卫生间、厨房的房子里，会按日程生活；"
    "网页监控实时看她，点房间能推门进第一人称探房；问她在干嘛会生成现场照片；还能打视频通话（朗读用肥鱼音色）。",
    PLUGIN_VERSION,
)
class TideHousePlugin(Star):
    def __init__(self, context: Context, config: dict | None = None) -> None:
        super().__init__(context)
        self.config = config or {}
        try:
            self.data_dir = Path(StarTools.get_data_dir(PLUGIN_NAME))
        except Exception:  # noqa: BLE001
            self.data_dir = Path("/AstrBot/data/plugin_data") / PLUGIN_NAME
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logger
        self.media = MediaStore(self.data_dir)
        self.state = HouseState()
        self.brain = Brain(self)
        self._lock = asyncio.Lock()
        self._photo_lock = asyncio.Lock()
        self._bg_locks: dict[str, asyncio.Lock] = {}
        self._settings: dict[str, Any] = {}
        self._call_history: dict[str, list[dict[str, str]]] = {}
        self._task: asyncio.Task | None = None
        self._last_save = 0.0
        self._last_day_check = 0.0
        self._schedule_job: asyncio.Task | None = None
        self._schedule_retry_at = 0.0
        self._started_at = time.time()
        self._photo_task: asyncio.Task | None = None
        self._selfie_task: asyncio.Task | None = None
        self._selfie_key = ""
        self._photo_error = ""
        self.audio = AudioService(self.cfg, logger, self.data_dir)
        self._rng = random.Random()
        self._poke_at = 0.0
        self._diary_task: asyncio.Task | None = None
        self._screen_frame = b""
        self._screen_at = 0.0

    # ------------------------------------------------------------------ 生命周期
    async def initialize(self) -> None:
        self._load_settings()
        self.state = self._load_state()
        self._ensure_day(force=True)
        try:
            await self._sync_qq_memory()
        except Exception as exc:  # noqa: BLE001
            self.logger.info("tide_house: 同步 QQ 记忆跳过: %s", exc)
        self._register_web_apis()
        self._task = asyncio.create_task(self._loop())
        self.logger.info(
            "tide_house: 潮汐小屋已开门，房间=%s 数据=%s",
            self.state.room,
            self.data_dir,
        )

    async def terminate(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None
        if self._schedule_job:
            self._schedule_job.cancel()
            self._schedule_job = None
        if self._photo_task:
            self._photo_task.cancel()
            self._photo_task = None
        self._save(force=True)

    # ------------------------------------------------------------------ 配置
    def cfg(self, key: str, default: Any = None) -> Any:
        # 页面里保存的设置优先于 AstrBot 配置里的默认值，否则默认值会盖住 UI 的修改。
        value = self._settings.get(key, None)
        if value is None:
            value = self.config.get(key, None)
        if value is None:
            return default
        if isinstance(default, bool) and isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return value

    def _settings_path(self) -> Path:
        return self.data_dir / "settings.json"

    def _load_settings(self) -> None:
        try:
            raw = json.loads(self._settings_path().read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._settings = raw
        except Exception:  # noqa: BLE001
            self._settings = {}

    def _save_settings(self) -> None:
        try:
            self._settings_path().write_text(
                json.dumps(self._settings, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            self.logger.warning("tide_house: 保存设置失败: %s", exc)

    def _state_path(self) -> Path:
        return self.data_dir / "state.json"

    def _load_state(self) -> HouseState:
        try:
            raw = json.loads(self._state_path().read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            raw = {}
        return HouseState.from_dict(raw)

    def _save(self, force: bool = False) -> None:
        if not force and time.time() - self._last_save < 8:
            return
        try:
            payload = self.state.to_dict()
            payload["saved_at"] = time.time()
            tmp = self._state_path().with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
            )
            tmp.replace(self._state_path())
            self._last_save = time.time()
        except OSError as exc:
            self.logger.warning("tide_house: 保存状态失败: %s", exc)

    @property
    def tz(self):
        from zoneinfo import ZoneInfo

        name = str(self.cfg("timezone", "Asia/Shanghai") or "Asia/Shanghai")
        try:
            return ZoneInfo(name)
        except Exception:  # noqa: BLE001
            return ZoneInfo("Asia/Shanghai")

    def _now(self) -> datetime:
        return datetime.now(self.tz)

    # ------------------------------------------------------------------ 日程 / 时钟
    def _quiet(self) -> bool:
        """她睡着/打盹或正在通话时，别打扰她（自拍、戳一戳都先忍住）。"""
        if str(self.state.pose or "") in ("sleep", "nap"):
            return True
        return bool((self.state.call or {}).get("active"))

    def _ensure_day(self, force: bool = False) -> None:
        now = self._now()
        today = now.strftime("%Y-%m-%d")
        was_new = self.state.ensure_schedule(today)
        if was_new:
            self.state.theme = self.state.theme or "和平时一样的海边一天"
            self.state.activity = self.state.activity or "在屋里走来走去"
            self._save(force=True)
        if force or was_new:
            self._maybe_generate_schedule(today)
        if was_new:
            self.state.journal.append(
                {
                    "at": time.time(),
                    "text": f"新的一天 · {today}",
                }
            )
            self.state.journal = self.state.journal[-60:]

    def _maybe_generate_schedule(self, today: str) -> None:
        if not self.cfg("auto_schedule", True):
            return
        if time.time() < self._schedule_retry_at:
            return
        # 从旧版旧版生活插件搬过来的当天日程：先按住不重写，明天起自己接管
        if self.state.schedule_hold and self.state.schedule_hold == today:
            return
        if self._schedule_job and not self._schedule_job.done():
            return
        # 今天已经是大模型写的、或用户手动改过，就别自动覆盖
        if self.state.day == today and self.state.schedule_source in ("llm", "manual"):
            return
        self._schedule_job = asyncio.create_task(self._generate_schedule(today))

    async def _generate_schedule(self, today: str) -> None:
        try:
            now = self._now()
            ok, message = await self.brain.make_schedule(
                self.state,
                umo=str(self.cfg("owner_umo", "") or ""),
                day=today,
                weekday="周" + "一二三四五六日"[now.weekday()],
                clock=now.strftime("%H:%M"),
            )
            if ok:
                self._schedule_retry_at = 0.0
                self.state.journal.append(
                    {
                        "at": time.time(),
                        "text": f"日程写好了 · {self.state.theme or today}",
                    }
                )
                self._save(force=True)
            else:
                self._schedule_retry_at = time.time() + 120
                self.logger.info("tide_house: %s", message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("tide_house: 生成日程异常: %s", exc)

    async def _loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(20)
                try:
                    await self._tick()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    self.logger.warning("tide_house: 生活时钟异常: %s", exc)
        except asyncio.CancelledError:
            return

    async def _tick(self) -> None:
        async with self._lock:
            now = self._now()
            today = now.strftime("%Y-%m-%d")
            if self.state.day != today:
                self._ensure_day(force=True)
            changed = self.state.tick(now)
            self._life_tick(now)
            self._schedule_selfie(now)
            self._ensure_diary(now)
            # 浏览器崩溃/断网时通话标记会一直留着，超过两小时自动收起
            call = self.state.call or {}
            if call.get("active") and time.time() - float(call.get("started") or 0) > 7200:
                self.state.call = {"active": False, "ended": time.time()}
                self.state.journal.append(
                    {"at": time.time(), "text": "视频通话好像断了，她对着黑掉的屏幕挥了挥手"}
                )
            if self.cfg("auto_background", False):
                self._ensure_room_bg_async(self.state.room)
            self._maybe_outing_selfie(now)
            # 插件可能比对话模型先加载，日程没写成就过一会儿再试，别一天都空着
            if (
                self.cfg("auto_schedule", True)
                and self.state.schedule_source != "llm"
                and time.time() >= self._schedule_retry_at
            ):
                self._maybe_generate_schedule(today)
            if changed.get("moved") or time.time() - self._last_save > 90:
                self._save(force=True)
            if time.time() - self._last_day_check > 600:
                self._last_day_check = time.time()
                self._ensure_day()

    def _maybe_outing_selfie(self, now: datetime) -> None:
        """出门玩的时候，过一阵子自己拍张自拍，可以顺手发到 QQ。"""
        if not is_outside(self.state.room):
            return
        if self._quiet():
            return
        if not bool(self.cfg("auto_selfie", True)):
            return
        key = f"{self.state.room}|{self.state.activity}"
        if key == self._selfie_key:
            return
        if self._selfie_task and not self._selfie_task.done():
            return
        if time.time() - float(self.state.since or 0) < 420:
            return
        self._selfie_key = key
        self._selfie_task = asyncio.create_task(self._outing_selfie_worker(key))

    async def _outing_selfie_worker(self, key: str) -> None:
        try:
            place = self.state.room
            if not self.media.room_bg(place):
                try:
                    await self._generate_room_bg(place)
                except Exception as exc:  # noqa: BLE001
                    self.logger.info("tide_house: 外出背景生成失败 %s: %s", place, exc)
            result = await self._take_photo(
                hint="自拍：手臂伸远一点举着手机，像她自己拍的，构图随意一点"
            )
            info = room(place)
            self.state.journal.append(
                {"at": time.time(), "text": f"在外面拍了一张自拍 · {info['name']}"}
            )
            self.state.journal = self.state.journal[-60:]
            self._save(force=True)
            if bool(self.cfg("push_selfie", True)) and str(
                self.cfg("owner_umo", "") or ""
            ).strip():
                await self._push_selfie(result)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            self.logger.info("tide_house: 自拍失败 %s: %s", key, exc)

    async def _push_selfie(self, result: dict[str, Any]) -> None:
        umo = str(self.cfg("owner_umo", "") or "").strip()
        if not umo:
            return
        path = self.media.photos_dir / str(result.get("name") or "")
        if not path.exists():
            return
        chain = MessageChain()
        chain.message(str(result.get("caption") or "给你看，我在外面玩。"))
        chain.chain.append(Image.fromFileSystem(str(path)))
        try:
            await self.context.send_message(umo, chain)
            self.logger.info("tide_house: 自拍已推送到 %s", umo)
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("tide_house: 自拍推送失败: %s", exc)

    def _ensure_room_bg_async(self, room_id: str) -> None:
        if self.media.room_bg(room_id):
            return
        lock = self._bg_locks.setdefault(room_id, asyncio.Lock())
        if lock.locked():
            return

        async def worker() -> None:
            async with lock:
                try:
                    await self._generate_room_bg(room_id)
                except Exception as exc:  # noqa: BLE001
                    self.logger.info("tide_house: 自动生成 %s 背景失败: %s", room_id, exc)

        asyncio.create_task(worker())

    # ------------------------------------------------------------------ 生活与心情
    def _life_tick(self, now: datetime) -> None:
        chance = max(0.0, min(100.0, float(self.cfg("event_chance", 22) or 22)))
        if self._rng.random() * 100 < chance * (20.0 / 600.0):
            found = moods.roll_event(self.state.room, self.state.pose, self._rng)
            if found:
                text, delta = found
                moods.apply_event(self.state, text, delta, self._rng)
                self.logger.info("tide_house: 生活事件 %s (%+d)", text, delta)
        self._maybe_poke(now)

    def _period(self, now: datetime) -> str:
        hour = now.hour
        if hour < 6:
            return "凌晨"
        if hour < 9:
            return "早上"
        if hour < 12:
            return "上午"
        if hour < 14:
            return "中午"
        if hour < 18:
            return "下午"
        if hour < 23:
            return "晚上"
        return "深夜"

    def _maybe_poke(self, now: datetime) -> None:
        if not bool(self.cfg("poke_enabled", True)):
            return
        cooldown = max(600, int(float(self.cfg("poke_cooldown", 2700) or 2700)))
        if time.time() - self._poke_at < cooldown:
            return
        lonely = self.state.loneliness
        mood = self.state.mood
        if lonely < 68 and mood > 34:
            return
        text = f"鱼在【{self._period(now)}】戳了戳你，心情是「{self.state.emotion}」"
        item = self.state.add_poke(text, self.state.emotion)
        self._poke_at = time.time()
        self.state.journal.append({"at": time.time(), "text": "想你了，戳了戳你"})
        self.state.journal = self.state.journal[-60:]
        self._save(force=True)
        umo = str(self.cfg("owner_umo", "") or "").strip()
        if (
            umo
            and not self._in_dnd(now)
            and not self._quiet()
            and bool(self.cfg("poke_push_qq", False))
        ):
            asyncio.create_task(self._push_poke(item, umo))

    async def _push_poke(self, item: dict[str, Any], umo: str) -> None:
        try:
            chain = MessageChain()
            chain.message(str(item.get("text") or "戳了戳你"))
            await self.context.send_message(umo, chain)
        except Exception as exc:  # noqa: BLE001
            self.logger.info("tide_house: 戳一戳推送失败: %s", exc)

    def _in_dnd(self, now: datetime) -> bool:
        if not bool(self.cfg("dnd_enabled", False)):
            return False
        try:
            start = str(self.cfg("dnd_start", "23:30") or "23:30")
            end = str(self.cfg("dnd_end", "08:00") or "08:00")
            cur = now.strftime("%H:%M")
            if start <= end:
                return start <= cur < end
            return cur >= start or cur < end
        except Exception:  # noqa: BLE001
            return False

    def _schedule_selfie(self, now: datetime) -> None:
        if not bool(self.cfg("selfie_enabled", True)):
            return
        if self._quiet():
            return
        hours = str(self.cfg("selfie_hours", "09:00-22:30") or "09:00-22:30")
        try:
            start, end = hours.split("-")[:2]
            cur = now.strftime("%H:%M")
            if not (start <= cur <= end):
                return
        except Exception:  # noqa: BLE001
            pass
        if self._selfie_task and not self._selfie_task.done():
            return
        today = now.strftime("%Y-%m-%d")
        logs = [x for x in self.state.selfie_log if datetime.fromtimestamp(x).strftime("%Y-%m-%d") == today]
        if len(logs) >= int(float(self.cfg("selfie_daily", 3) or 3)):
            return
        min_gap = max(600, int(float(self.cfg("selfie_min_gap", 90) or 90)) * 60)
        max_gap = max(min_gap + 600, int(float(self.cfg("selfie_max_gap", 240) or 240)) * 60)
        if logs:
            gap = min_gap + (max_gap - min_gap) * 0.45
            if time.time() - max(logs) < gap:
                return
        elif time.time() - float(self.state.since or 0) < 900:
            return
        self.state.selfie_log.append(time.time())
        self._selfie_task = asyncio.create_task(self._outing_selfie_worker("selfie"))

    def _ensure_diary(self, now: datetime) -> None:
        if now.hour < 22:
            return
        today = now.strftime("%Y-%m-%d")
        if any(str(x.get("date")) == today for x in self.state.diary):
            return
        if self._diary_task and not self._diary_task.done():
            return
        self._diary_task = asyncio.create_task(self._diary_worker(today))

    async def _diary_worker(self, day: str) -> None:
        entry: dict[str, Any] | None = None
        try:
            text = await self.brain.llm(
                diary_mod.prompt(self.state, day),
                system="你是一只住在潮汐小屋的蓝发鲸鱼女仆，写日记时用第一人称，口吻自然、傲娇但真诚。",
                session=f"tidehouse-diary-{day}",
            )
            if text and len(text) > 80:
                entry = {
                    "date": day,
                    "mood": int(self.state.mood),
                    "emotion": self.state.emotion,
                    "text": text.strip()[:2000],
                    "source": "llm",
                    "at": time.time(),
                }
        except Exception as exc:  # noqa: BLE001
            self.logger.info("tide_house: 日记生成失败，改用兜底: %s", exc)
        if not entry:
            entry = diary_mod.fallback_entry(self.state, day)
        self.state.diary.append(entry)
        self.state.diary = self.state.diary[-60:]
        self.state.journal.append({"at": time.time(), "text": "把今天写进了日记本"})
        self._save(force=True)

    async def _sync_qq_memory(self) -> None:
        """把主人在 QQ 里最近的几句话并进站内聊天，避免两边记忆断层。"""
        umo = str(self.cfg("owner_umo", "") or "").strip()
        if not umo:
            return
        manager = getattr(self.context, "conversation_manager", None)
        if manager is None:
            return
        cid = manager.get_curr_conversation_id(umo)
        if asyncio.iscoroutine(cid):
            cid = await cid
        if not cid:
            return
        conv = manager.get_conversation(umo, cid)
        if asyncio.iscoroutine(conv):
            conv = await conv
        if not conv:
            return
        raw = getattr(conv, "history", None)
        if isinstance(raw, str):
            try:
                history = json.loads(raw)
            except Exception:  # noqa: BLE001
                return
        else:
            history = raw or []
        if not isinstance(history, list):
            return
        known = {str(x.get("text") or "") for x in self.state.chat[-40:]}
        added = 0
        for item in history[-12:]:
            if not isinstance(item, dict):
                continue
            role = "user" if str(item.get("role")) in {"user", "human"} else "assistant"
            content = item.get("content")
            if isinstance(content, list):
                text = " ".join(str(x.get("text") or "") for x in content if isinstance(x, dict))
            else:
                text = str(content or "")
            text = text.strip()
            if not text or text in known:
                continue
            self.state.chat.append(
                {"id": f"qq{int(time.time()*1000)}{added}", "role": role, "text": text[:2000],
                 "kind": "text", "url": "", "name": "qq", "at": time.time()}
            )
            known.add(text)
            added += 1
        if added:
            self.state.chat.sort(key=lambda x: float(x.get("at") or 0))
            self.state.chat = self.state.chat[-200:]
            self.state.chat_read = max(0, len(self.state.chat) - added)
            self._save(force=True)
            self.logger.info("tide_house: 从 QQ 对话同步了 %d 条记忆", added)

    def _touch(self, kind: str = "chat") -> None:
        self.state.touch(kind)

    # ------------------------------------------------------------------ 状态快照
    def _media_versions(self) -> dict[str, Any]:
        return self.media.versions()

    def _public(self) -> dict[str, Any]:
        today = self._now().strftime("%Y-%m-%d")
        state = self.state.public_state(self._now())
        schedule = strip_private(self.state.schedule)
        minute = self._now().hour * 60 + self._now().minute
        marked = []
        for item in schedule:
            start = self._minutes(item.get("start"))
            end = self._minutes(item.get("end"))
            cursor = "past" if end <= minute else ("now" if start <= minute < end else "future")
            marked.append({**item, "status": cursor})
        versions = self._media_versions()
        providers, errors = self.brain.providers()
        return {
            "ok": True,
            "state": state,
            "schedule": marked,
            "rooms": public_rooms(),
            "room_order": ROOM_ORDER,
            "places": public_places(),
            "place_order": OUTSIDE_ORDER,
            "plan": {"w": PLAN_W, "h": PLAN_H},
            "media": versions,
            "providers": {
                "count": len(providers),
                "names": [item.name for item in providers],
                "errors": errors,
            },
            "capabilities": {
                "auto_schedule": bool(self.cfg("auto_schedule", True)),
                "auto_background": bool(self.cfg("auto_background", False)),
                "image": bool(providers),
                "llm": self._has_llm(),
                "photo_size": str(self.cfg("image_size", "1024*1024")),
                "version": PLUGIN_VERSION,
                "build": BUILD_ID,
                "uptime": int(time.time() - self._started_at),
            },
            "photo": self.state.photo or None,
            "pokes": [
                {**x, "clock": datetime.fromtimestamp(float(x.get("at") or 0)).strftime("%H:%M")}
                for x in self.state.pokes[-8:][::-1]
            ],
            "diary_latest": self.state.diary[-1] if self.state.diary else None,
            "audio": self.audio.info(),
            "journal": [
                {"at": float(item.get("at") or 0), "text": str(item.get("text") or "")}
                for item in self.state.journal[-8:][::-1]
            ],
            "settings": {
                "auto_schedule": bool(self.cfg("auto_schedule", True)),
                "auto_background": bool(self.cfg("auto_background", False)),
                "persona_extra": str(self.cfg("persona_extra", "") or ""),
                "photo_style": str(self.cfg("photo_style", "") or ""),
                "voice_enabled": bool(self.cfg("voice_enabled", True)),
                "voice_pitch": float(self.cfg("voice_pitch", 1.35) or 1.35),
                "voice_rate": float(self.cfg("voice_rate", 1.08) or 1.08),
                "auto_selfie": bool(self.cfg("auto_selfie", True)),
                "push_selfie": bool(self.cfg("push_selfie", True)),
                "selfie_enabled": bool(self.cfg("selfie_enabled", True)),
                "selfie_hours": str(self.cfg("selfie_hours", "09:00-22:30") or "09:00-22:30"),
                "selfie_min_gap": int(float(self.cfg("selfie_min_gap", 90) or 90)),
                "selfie_max_gap": int(float(self.cfg("selfie_max_gap", 240) or 240)),
                "selfie_daily": int(float(self.cfg("selfie_daily", 3) or 3)),
                "call_refuse_chance": int(float(self.cfg("call_refuse_chance", 32) or 32)),
                "call_delay_chance": int(float(self.cfg("call_delay_chance", 55) or 55)),
                "call_camera_off_chance": int(float(self.cfg("call_camera_off_chance", 30) or 30)),
                "event_chance": int(float(self.cfg("event_chance", 22) or 22)),
                "poke_enabled": bool(self.cfg("poke_enabled", True)),
                "poke_cooldown": int(float(self.cfg("poke_cooldown", 2700) or 2700)),
                "poke_push_qq": bool(self.cfg("poke_push_qq", False)),
                "dnd_enabled": bool(self.cfg("dnd_enabled", False)),
                "dnd_start": str(self.cfg("dnd_start", "23:30") or "23:30"),
                "dnd_end": str(self.cfg("dnd_end", "08:00") or "08:00"),
                "dnd_apps": str(self.cfg("dnd_apps", "") or ""),
                "chat_tts": bool(self.cfg("chat_tts", True)),
                "tts_voice": str(self.cfg("tts_voice", "") or ""),
                "audio_providers_json": str(self.cfg("audio_providers_json", "") or ""),
                "call_voice_wait": int(float(self.cfg("call_voice_wait", 45) or 45)),
                "call_voice_fallback": str(self.cfg("call_voice_fallback", "browser") or "browser"),
                "image_providers_json": str(self.cfg("image_providers_json", "") or ""),
                "screen_share_enabled": bool(self.cfg("screen_share_enabled", True)),
                "call_mouse_follow": bool(self.cfg("call_mouse_follow", True)),
                "share_to_qq": bool(self.cfg("share_to_qq", False)),
            },
        }

    @staticmethod
    def _minutes(value: Any) -> int:
        text = str(value or "")
        try:
            hour, minute = text.split(":")[:2]
            return int(hour) * 60 + int(minute)
        except Exception:  # noqa: BLE001
            return 0

    @staticmethod
    def _query(name: str, default: str = "") -> str:
        try:
            query = getattr(request, "query", None)
            if query is not None:
                value = query.get(name)
                if value is not None:
                    return str(value)
        except Exception:  # noqa: BLE001
            pass
        return default

    def _has_llm(self) -> bool:
        provider, _ = self.brain._pick_llm()
        return provider is not None

    # ------------------------------------------------------------------ 图片生成
    async def _generate_room_bg(self, room_id: str, force: bool = False, angle: str = "center") -> Path:
        room_id = room_id if room_id in ALL_ROOMS else "living"
        angle = angle if angle in {"left", "center", "right"} else "center"
        if not force:
            existing = self.media.room_bg(room_id, angle)
            if existing and (angle == "center" or self.media.room_angles(room_id).count(angle)):
                return existing
        prompt = self.brain.room_prompt_for(room_id, angle)
        data, provider = await self.brain.generate_image(
            prompt, size=str(self.cfg("room_bg_size", "1664*928") or "1664*928")
        )
        path = self.media.save_room_bg(room_id, data, angle)
        self.logger.info("tide_house: %s 背景已生成（%s）", room_id, provider)
        return path

    async def _take_photo(self, *, hint: str = "", umo: str = "") -> dict[str, Any]:
        async with self._photo_lock:
            state = self.state
            prompt = self.brain.photo_prompt_for(state, hint)
            refs: list[str] = []
            size = str(self.cfg("image_size", "1024*1024") or "1024*1024")
            data, provider = await self.brain.generate_image(
                prompt, size=size, refs=refs
            )
            path = await asyncio.to_thread(self.media.save_photo, data)
            info = room(state.room)
            caption = fallback_photo_caption(state.activity, info["name"])
            self.state.photo = {
                "name": path.name,
                "ts": time.time(),
                "caption": caption,
                "room": state.room,
                "room_name": info["name"],
                "activity": state.activity,
                "provider": provider,
            }
            self.state.journal.append(
                {
                    "at": time.time(),
                    "text": f"拍了一张照片 · {info['name']}",
                }
            )
            self.state.journal = self.state.journal[-60:]
            self._save(force=True)
            return {
                "ok": True,
                "url": f"/house/image/photo/{path.name}",
                "name": path.name,
                "caption": caption,
                "photo": self.state.photo,
            }

    def _image_bytes(self, path: Path):
        data = path.read_bytes()
        mime = MIME.get(path.suffix.lower(), "image/png")
        headers = {"Cache-Control": "public, max-age=120"}
        # AstrBot 4.x 的面板是 FastAPI，直接返回 aiohttp Response 会被序列化成 {}
        try:
            from fastapi.responses import Response as FastAPIResponse

            return FastAPIResponse(content=data, media_type=mime, headers=headers)
        except Exception:  # noqa: BLE001
            pass
        if aiohttp_web is not None:
            return aiohttp_web.Response(body=data, content_type=mime, headers=headers)
        return json_response(
            {
                "ok": True,
                "mime": mime,
                "image": base64.b64encode(data).decode("ascii"),
            }
        )

    # ------------------------------------------------------------------ Web API
    def _register_web_apis(self) -> None:
        apis = [
            ("/house/state", self.api_state, ["GET"], "潮汐小屋实时状态"),
            ("/house/insight", self.api_insight, ["GET"], "生命/画廊/控制台数据"),
            ("/house/life", self.api_life_page, ["GET"], "生命与画廊页面"),
            ("/house/capabilities", self.api_capabilities, ["GET"], "设备能力与功能路由"),
            ("/house/device/hello", self.api_device_hello, ["POST"], "设备上报自己的能力"),
            ("/house/diagnose", self.api_diagnose, ["GET"], "自我诊断：文件/服务商/健康"),
            ("/house/memory", self.api_memory, ["GET"], "记忆星图（读 LivingMemory）"),
            ("/house/schedule", self.api_schedule_get, ["GET"], "读取日程"),
            ("/house/schedule", self.api_schedule_save, ["POST"], "保存日程"),
            ("/house/schedule/generate", self.api_schedule_generate, ["POST"], "让花影落闲庭重写日程"),
            ("/house/asset", self.api_asset, ["GET"], "以 base64 读取图片（页面兜底）"),
            ("/house/room/<room_id>/generate", self.api_room_generate, ["POST"], "生成房间背景"),
            ("/house/photo", self.api_photo, ["POST"], "拍一张现场照片"),
            ("/house/photo/status", self.api_photo_status, ["GET"], "拍照进度"),
            ("/house/image/room/<room_id>", self.api_image_room, ["GET"], "房间背景"),
            ("/house/image/photo/<name>", self.api_image_photo, ["GET"], "现场照片"),
            ("/house/call/start", self.api_call_start, ["POST"], "开始视频通话"),
            ("/house/call/turn", self.api_call_turn, ["POST"], "视频通话一轮"),
            ("/house/call/end", self.api_call_end, ["POST"], "结束视频通话"),
            ("/house/settings", self.api_settings, ["POST"], "保存小屋设置"),
            ("/house/chat", self.api_chat_get, ["GET"], "聊天记录"),
            ("/house/chat/send", self.api_chat_send, ["POST"], "发一条聊天"),
            ("/house/chat/read", self.api_chat_read, ["POST"], "聊天已读"),
            ("/house/chat/upload", self.api_chat_upload, ["POST"], "上传聊天图片/语音/视频"),
            ("/house/chat/file/<name>", self.api_chat_file, ["GET"], "聊天文件"),
            ("/house/chat/tts", self.api_tts, ["POST"], "文字转语音"),
            ("/house/chat/stickers", self.api_stickers, ["GET"], "表情包列表"),
            ("/house/chat/sticker", self.api_sticker_upload, ["POST"], "上传表情包"),
            ("/house/chat/sticker/<name>", self.api_sticker_image, ["GET"], "表情包图片"),
            ("/house/diary", self.api_diary, ["GET"], "日记本"),
            ("/house/diary/generate", self.api_diary_generate, ["POST"], "生成今天的日记"),
            ("/house/pokes/read", self.api_poke_read, ["POST"], "戳一戳已读"),
            ("/house/pokes/test", self.api_poke_test, ["POST"], "测试戳一戳"),
            ("/house/emotions", self.api_emotions, ["GET"], "情绪词库"),
            ("/house/selfie", self.api_selfie, ["POST"], "让她自拍一张"),
            ("/house/call/screen", self.api_call_screen, ["POST"], "共享屏幕帧"),
        ]
        for route, handler, methods, desc in apis:
            # 前端把 endpoint 拼成 /api/v1/plugins/extensions/{pluginName}/{endpoint}，
            # 后端用 "/{pluginName}/{endpoint}" 匹配注册表，所以路由必须以插件标识开头。
            full_route = f"/<plugin>{route}"
            try:
                self.context.register_web_api(full_route, handler, methods, desc)
            except Exception as exc:  # noqa: BLE001
                self.logger.warning("tide_house: 注册 %s 失败: %s", full_route, exc)

    # ------------------------------------------------------------------ 聊天 / 日记 / 表情
    def _blob_response(self, data: bytes, mime: str, cache: str = "no-store"):
        headers = {"Cache-Control": cache}
        try:
            from fastapi.responses import Response as FastAPIResponse

            return FastAPIResponse(content=data, media_type=mime, headers=headers)
        except Exception:  # noqa: BLE001
            pass
        if aiohttp_web is not None:
            return aiohttp_web.Response(body=data, content_type=mime, headers=headers)
        return json_response({"ok": True, "mime": mime, "audio": base64.b64encode(data).decode("ascii")})

    def _chat_context(self, limit: int = 10) -> str:
        recent = self.state.chat[-limit:]
        lines = []
        for item in recent:
            who = "你" if item.get("role") == "user" else "花影落闲庭"
            kind = item.get("kind") or "text"
            text = str(item.get("text") or "")
            if kind != "text":
                text = f"[{kind}] {text}"
            lines.append(f"{who}：{text[:200]}")
        return "\n".join(lines)

    async def api_chat_get(self, **kwargs: Any):
        since = max(0, int(float(self._query("since", "0") or 0)))
        items = self.state.chat[since:]
        return json_response(
            {
                "ok": True,
                "total": len(self.state.chat),
                "items": items,
                "unread": max(0, len(self.state.chat) - int(self.state.chat_read or 0)),
                "pokes": self.state.pokes[-8:][::-1],
            }
        )

    async def api_chat_send(self, **kwargs: Any):
        payload = await request.json({})
        payload = payload if isinstance(payload, dict) else {}
        text = str(payload.get("text") or "").strip()[:800]
        kind = str(payload.get("kind") or "text")[:16]
        url = str(payload.get("url") or "")[:500]
        name = str(payload.get("name") or "")[:80]
        if not text and not url:
            return error_response("说点什么呀")
        user_item = self.state.add_chat("user", text or name or f"[{kind}]", kind=kind, url=url, name=name)
        self.state.chat_read = len(self.state.chat) - 1
        self.state.touch("chat")
        self._save(force=True)
        reply = ""
        emotion = self.state.emotion
        try:
            system = (
                "你是一只住在潮汐小屋的蓝发鲸鱼女仆，正在和主人用站内聊天框说话。"
                "口吻傲娇、嘴硬心软，句子短，1-3 句，别用 markdown。"
                f"你现在的状态：{self.state.describe()}；心情「{self.state.emotion}」{self.state.mood}/100，"
                f"寂寞值 {self.state.loneliness}/100。最近的聊天：\n{self._chat_context()}"
            )
            prompt = f"主人说：{text or '（发来一张图片/表情）'}\n只回复你说的话。"
            reply = (await self.brain.llm(prompt, system=system, session="tidehouse-chat") or "").strip()
        except Exception as exc:  # noqa: BLE001
            self.logger.info("tide_house: 聊天回复失败: %s", exc)
        if not reply:
            reply = "……嗯，我听着呢。" if self.state.emotion not in {"开心", "舒畅"} else "哼，知道啦。"
        low = text.lower()
        if any(k in low for k in ("喜欢你", "可爱", "想你", "抱抱")):
            self.state.mood = min(100, self.state.mood + 3)
            self.state.loneliness = max(0, self.state.loneliness - 8)
        elif any(k in low for k in ("讨厌", "滚", "烦")):
            self.state.mood = max(0, self.state.mood - 4)
        self.state.emotion = moods.pick_emotion(self.state.mood, self.state.loneliness, self._rng)
        reply_item = self.state.add_chat("assistant", reply, kind="text")
        self._save(force=True)
        return json_response(
            {
                "ok": True,
                "items": [user_item, reply_item],
                "state": self.state.public_state(self._now()),
                "emotion": self.state.emotion,
            }
        )

    async def api_chat_read(self, **kwargs: Any):
        self.state.chat_read = len(self.state.chat)
        self._save(force=True)
        return json_response({"ok": True})

    async def api_chat_upload(self, **kwargs: Any):
        files = await request.files()
        upload = files.get("file") if files else None
        if upload is None:
            return error_response("没收到文件")
        kind = self._query("kind", "image")
        ext = Path(str(getattr(upload, "filename", "") or "")).suffix.lower()
        if ext not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp3", ".wav", ".ogg", ".m4a", ".mp4", ".webm"}:
            ext = ".png" if kind == "image" else ".mp3"
        folder = self.data_dir / "chat"
        folder.mkdir(parents=True, exist_ok=True)
        name = f"chat-{int(time.time()*1000)}{ext}"
        target = folder / name
        await upload.save(str(target), max_bytes=30 * 1024 * 1024)
        mime = MIME.get(ext, "application/octet-stream")
        return json_response({"ok": True, "url": f"/house/chat/file/{name}", "name": name, "mime": mime})

    async def api_chat_file(self, **kwargs: Any):
        name = str(kwargs.get("name") or "")
        if "/" in name or "\\" in name or ".." in name:
            return error_response("名字不对", status_code=400)
        path = self.data_dir / "chat" / name
        if not path.is_file():
            return error_response("文件不在了", status_code=404)
        return self._blob_response(path.read_bytes(), MIME.get(path.suffix.lower(), "application/octet-stream"), "public, max-age=600")

    async def api_tts(self, **kwargs: Any):
        payload = await request.json({})
        payload = payload if isinstance(payload, dict) else {}
        text = str(payload.get("text") or "").strip()
        if not text:
            return error_response("没有要读的文字")
        voice = str(payload.get("voice") or self.cfg("tts_voice", "") or "")
        wait = max(5, min(120, int(float(self.cfg("call_voice_wait", 45) or 45))))
        try:
            data, mime, provider = await asyncio.wait_for(
                self.audio.speak(text, voice, timeout=wait), timeout=wait + 3
            )
        except asyncio.TimeoutError:
            self.logger.info("tide_house: TTS 超过 %s 秒没回来", wait)
            return error_response(f"语音合成超过 {wait} 秒", 504)
        except AudioError as exc:
            return error_response(str(exc), 503)
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("tide_house: 语音合成异常: %s", exc)
            return error_response(f"语音合成失败：{exc}", 500)
        self.logger.info(
            "tide_house: TTS %s %s %d 字 %.0fKB",
            provider,
            "缓存" if self.audio.last_cached else "合成",
            len(text),
            len(data) / 1024,
        )
        return json_response(
            {
                "ok": True,
                "audio": base64.b64encode(data).decode("ascii"),
                "mime": mime,
                "provider": provider,
                "cached": bool(self.audio.last_cached),
                "wait": wait,
            }
        )

    def _sticker_dirs(self) -> list[Path]:
        dirs = [self.data_dir / "stickers"]
        base = self.data_dir.parent
        for name in ("astrbot_plugin_meme_manager", "astrbot_plugin_meme", "meme_manager"):
            folder = base / name
            if folder.is_dir():
                dirs.extend([folder, folder / "memes", folder / "stickers", folder / "data"])
        return dirs

    def _stickers(self) -> list[dict[str, Any]]:
        seen: set[str] = set()
        items: list[dict[str, Any]] = []
        for folder in self._sticker_dirs():
            if not folder.is_dir():
                continue
            for path in sorted(folder.iterdir()):
                if path.suffix.lower() not in MIME and path.suffix.lower() != ".gif":
                    continue
                key = f"{folder.name}-{path.name}"
                if key in seen:
                    continue
                seen.add(key)
                items.append(
                    {
                        "name": key,
                        "label": path.stem[:24],
                        "url": f"/house/chat/sticker/{key}",
                        "source": folder.name,
                    }
                )
                if len(items) >= 120:
                    return items
        return items

    async def api_stickers(self, **kwargs: Any):
        return json_response({"ok": True, "items": self._stickers()})

    async def api_sticker_upload(self, **kwargs: Any):
        files = await request.files()
        upload = files.get("file") if files else None
        if upload is None:
            return error_response("没收到文件")
        ext = Path(str(getattr(upload, "filename", "") or "")).suffix.lower()
        if ext not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
            return error_response("只支持图片表情包")
        folder = self.data_dir / "stickers"
        folder.mkdir(parents=True, exist_ok=True)
        name = f"sticker-{int(time.time()*1000)}{ext}"
        await upload.save(str(folder / name), max_bytes=8 * 1024 * 1024)
        return json_response({"ok": True, "name": name, "url": f"/house/chat/sticker/{name}"})

    async def api_sticker_image(self, **kwargs: Any):
        name = str(kwargs.get("name") or "")
        if "/" in name or "\\" in name or ".." in name:
            return error_response("名字不对", status_code=400)
        for folder in self._sticker_dirs():
            path = folder / name
            if path.is_file():
                return self._blob_response(path.read_bytes(), MIME.get(path.suffix.lower(), "image/png"), "public, max-age=600")
        return error_response("表情不在了", status_code=404)

    async def api_diary(self, **kwargs: Any):
        return json_response(
            {"ok": True, "items": list(reversed(self.state.diary[-60:])), "today": self._now().strftime("%Y-%m-%d")}
        )

    async def api_diary_generate(self, **kwargs: Any):
        day = self._now().strftime("%Y-%m-%d")
        if not any(str(x.get("date")) == day for x in self.state.diary):
            await self._diary_worker(day)
        return json_response({"ok": True, "entry": self.state.diary[-1] if self.state.diary else None})

    async def api_poke_read(self, **kwargs: Any):
        for item in self.state.pokes:
            item["read"] = True
        self._save(force=True)
        return json_response({"ok": True})

    async def api_poke_test(self, **kwargs: Any):
        item = self.state.add_poke(
            f"鱼在【{self._period(self._now())}】戳了戳你，心情是「{self.state.emotion}」", self.state.emotion
        )
        self._save(force=True)
        return json_response({"ok": True, "poke": item})

    async def api_emotions(self, **kwargs: Any):
        return json_response(
            {
                "ok": True,
                "groups": [
                    {"name": name, "sign": info["sign"], "words": info["words"]}
                    for name, info in moods.GROUPS.items()
                ],
                "current": self.state.emotion,
                "mood": self.state.mood,
            }
        )

    async def api_selfie(self, **kwargs: Any):
        if self._photo_lock.locked():
            return error_response("她正在拍，等一下", status_code=429)
        try:
            result = await self._take_photo(hint="自拍：举着手机对镜头，像她自己拍的，背景是当前所在地点")
        except Exception as exc:  # noqa: BLE001
            return error_response(f"自拍失败：{exc}", status_code=500)
        self.state.selfie_log.append(time.time())
        self.state.add_chat("assistant", "给你看，刚刚拍的。", kind="image", url=f"/house/image/photo/{result['name']}")
        self._save(force=True)
        return json_response({"ok": True, **result})

    async def api_call_screen(self, **kwargs: Any):
        payload = await request.json({})
        payload = payload if isinstance(payload, dict) else {}
        raw = str(payload.get("image") or "")
        if "," in raw and raw.startswith("data:"):
            raw = raw.split(",", 1)[1]
        try:
            data = base64.b64decode(raw, validate=False)
        except Exception:  # noqa: BLE001
            return error_response("屏幕帧格式不对")
        if not data or len(data) > 3 * 1024 * 1024:
            return error_response("屏幕帧太大或为空")
        self._screen_frame = data
        self._screen_at = time.time()
        return json_response({"ok": True, "bytes": len(data)})

    async def _describe_screen(self) -> str:
        if not self._screen_frame:
            return ""
        try:
            return await self.brain.describe_image(
                self._screen_frame,
                "这是用户共享的屏幕截图。用一句中文概括画面里最重要的内容（在做什么、看什么视频/游戏/代码），不要细节罗列。",
            )
        except Exception as exc:  # noqa: BLE001
            self.logger.info("tide_house: 识别屏幕失败: %s", exc)
            return ""

    async def api_state(self, **kwargs: Any):
        try:
            return json_response(self._public())
        except Exception as exc:  # noqa: BLE001
            self.logger.exception("tide_house: state 失败")
            return error_response(str(exc), status_code=500)

    async def api_insight(self, **kwargs: Any):
        """生命面板 / 画廊 / 控制台：只读视图模型，页面不自己算阈值。"""
        try:
            payload = self._public()
            limit = int(float(self.cfg("gallery_limit", 24) or 24))
            return json_response(
                build_insight(payload.get("state") or {}, payload, self.data_dir, limit=limit)
            )
        except Exception as exc:  # noqa: BLE001
            self.logger.exception("tide_house: insight 失败")
            return error_response(str(exc), status_code=500)

    async def api_life_page(self, **kwargs: Any):
        """生命与画廊页面（单文件 HTML，数据走 /house/insight）。"""
        try:
            page = Path(__file__).resolve().parent / "views" / "house" / "insight.html"
            return self._blob_response(page.read_bytes(), "text/html; charset=utf-8")
        except OSError as exc:
            return error_response(f"页面读不出来：{exc}", status_code=500)

    def _device_registry(self) -> DeviceRegistry:
        return DeviceRegistry(self.data_dir / "devices.json")

    async def api_capabilities(self, **kwargs: Any):
        """每台设备能干什么、每个功能现在归谁跑（device / cloud / unavailable）。"""
        try:
            return json_response(self._device_registry().resolve())
        except Exception as exc:  # noqa: BLE001
            self.logger.exception("tide_house: capabilities 失败")
            return error_response(str(exc), status_code=500)

    async def api_device_hello(self, **kwargs: Any):
        """设备启动/心跳时上报：{id, platform, caps[], label?}。"""
        try:
            payload = await request.json({})
            registry = self._device_registry()
            device = registry.touch(payload)
            return json_response({"ok": True, "device": device, "route": registry.resolve()})
        except ValueError as exc:
            return error_response(str(exc), status_code=400)
        except Exception as exc:  # noqa: BLE001
            self.logger.exception("tide_house: device hello 失败")
            return error_response(str(exc), status_code=500)

    async def api_memory(self, **kwargs: Any):
        """记忆星图：读配置里的 LivingMemory 接口；没配就明说不可用，不返回空图骗人。"""
        try:
            report = build_memory(
                str(self.cfg("memory_api_base", "") or ""),
                path=str(self.cfg("memory_api_path", "/memories") or "/memories"),
                key=str(self.cfg("memory_api_key", "") or ""),
            )
            return json_response(report)
        except Exception as exc:  # noqa: BLE001
            self.logger.exception("tide_house: memory 失败")
            return error_response(str(exc), status_code=500)

    async def api_diagnose(self, **kwargs: Any):
        """自我诊断：把「她怎么不动了」需要的信息一次给全，只读。"""
        try:
            payload = self._public()
            report = build_diagnose(self.data_dir, Path(__file__).resolve().parent, payload)
            return json_response(report)
        except Exception as exc:  # noqa: BLE001
            self.logger.exception("tide_house: diagnose 失败")
            return error_response(str(exc), status_code=500)

    async def api_schedule_get(self, **kwargs: Any):
        return json_response(
            {
                "ok": True,
                "day": self.state.day,
                "theme": self.state.theme,
                "note": self.state.note,
                "project": self.state.project,
                "question": self.state.question,
                "source": self.state.schedule_source,
                "items": strip_private(self.state.schedule),
            }
        )

    async def api_schedule_save(self, **kwargs: Any):
        payload = await request.json({})
        if not isinstance(payload, dict):
            return error_response("请求格式不对")
        items = payload.get("items")
        if items is None:
            return error_response("缺少 items")
        # 面板手改的行没有 kind：一律记日常，不新增"选类型"的复杂 UI
        cleaned = normalize_schedule(items, default_kind="routine")
        if not cleaned:
            return error_response("日程最少要有一段，开始和结束时间要能读懂")
        async with self._lock:
            self.state.schedule = cleaned
            self.state.schedule_source = "manual"
            if payload.get("theme") is not None:
                self.state.theme = str(payload.get("theme") or "")[:120]
            if payload.get("note") is not None:
                self.state.note = str(payload.get("note") or "")[:300]
            # project / question 不在这里改：手动保存保留她自己原本的小事和问题
            self._save(force=True)
        return json_response(
            {
                "ok": True,
                "items": strip_private(self.state.schedule),
                "theme": self.state.theme,
                "note": self.state.note,
                "project": self.state.project,
                "question": self.state.question,
            }
        )

    async def api_schedule_generate(self, **kwargs: Any):
        payload = await request.json({})
        umo = str((payload or {}).get("umo") or self.cfg("owner_umo", "") or "")
        ok, message = await self.brain.make_schedule(
            self.state,
            umo=umo,
            day=self.state.day or self._now().strftime("%Y-%m-%d"),
            weekday="周" + "一二三四五六日"[self._now().weekday()],
            clock=self._now().strftime("%H:%M"),
        )
        if not ok:
            return error_response(message, status_code=502)
        self._save(force=True)
        return json_response(
            {
                "ok": True,
                "items": strip_private(self.state.schedule),
                "theme": self.state.theme,
                "note": self.state.note,
                "project": self.state.project,
                "question": self.state.question,
                "source": self.state.schedule_source,
            }
        )

    async def api_room_generate(self, **kwargs: Any):
        room_id = str(kwargs.get("room_id") or "").strip()
        if room_id not in ALL_ROOMS:
            return error_response("没有这个房间")
        payload = await request.json({}) or {}
        force = bool(payload.get("force"))
        angle = str(payload.get("angle") or "center")
        if angle not in {"left", "center", "right"}:
            angle = "center"
        lock = self._bg_locks.setdefault(room_id, asyncio.Lock())
        if lock.locked():
            return json_response({"ok": True, "pending": True, "room": room_id})
        self._ensure_room_bg_job(room_id, force=force, angle=angle)
        return json_response({"ok": True, "pending": True, "room": room_id})

    def _ensure_room_bg_job(self, room_id: str, *, force: bool = False, angle: str = "center") -> None:
        lock = self._bg_locks.setdefault(room_id, asyncio.Lock())
        if lock.locked():
            return

        async def worker() -> None:
            async with lock:
                try:
                    await self._generate_room_bg(room_id, force=force, angle=angle)
                    self._save(force=True)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    self.logger.warning(
                        "tide_house: %s 背景生成失败: %s", room_id, exc
                    )

        asyncio.create_task(worker())

    async def api_photo(self, **kwargs: Any):
        payload = await request.json({})
        hint = str((payload or {}).get("hint") or "")[:200]
        if self._photo_task and not self._photo_task.done():
            return json_response({"ok": True, "pending": True})
        self._photo_error = ""
        self._photo_task = asyncio.create_task(self._photo_worker(hint))
        return json_response({"ok": True, "pending": True})

    async def _photo_worker(self, hint: str) -> None:
        try:
            await self._take_photo(hint=hint)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            self._photo_error = str(exc)
            self.logger.warning("tide_house: 拍照失败: %s", exc)

    async def api_photo_status(self, **kwargs: Any):
        running = bool(self._photo_task and not self._photo_task.done())
        return json_response(
            {
                "ok": True,
                "running": running,
                "error": self._photo_error,
                "photo": self.state.photo or None,
                "media": self._media_versions(),
                "room_pending": [
                    rid for rid, lock in self._bg_locks.items() if lock.locked()
                ],
            }
        )

    async def api_asset(self, **kwargs: Any):
        kind = str(self._query("kind") or kwargs.get("kind") or "")
        ident = str(self._query("id") or kwargs.get("id") or "")
        path: Path | None = None
        if kind == "room":
            path = self.media.room_bg(ident)
        elif kind == "photo":
            if ident.startswith("photo-") and "/" not in ident and "\\" not in ident:
                candidate = self.media.photos_dir / ident
                path = candidate if candidate.is_file() else None
        if not path:
            return error_response("还没有这张图", status_code=404)
        data = path.read_bytes()
        return json_response(
            {
                "ok": True,
                "mime": MIME.get(path.suffix.lower(), "image/png"),
                "image": base64.b64encode(data).decode("ascii"),
                "mtime": round(path.stat().st_mtime, 3),
            }
        )

    async def api_image_room(self, **kwargs: Any):
        room_id = str(kwargs.get("room_id") or "")
        angle = str(self._query("angle") or "center")
        path = self.media.room_bg(room_id, angle)
        if not path:
            return error_response("这个房间还没有背景", status_code=404)
        return self._image_bytes(path)

    async def api_image_photo(self, **kwargs: Any):
        name = str(kwargs.get("name") or "")
        if not name.startswith("photo-") or "/" in name or "\\" in name:
            return error_response("名字不对", status_code=400)
        path = self.media.photos_dir / name
        if not path.is_file():
            return error_response("照片不在了", status_code=404)
        return self._image_bytes(path)

    # ------------------------------------------------------------------ 视频通话
    async def api_call_start(self, **kwargs: Any):
        payload = await request.json({})
        payload = payload if isinstance(payload, dict) else {}
        client = str(payload.get("client") or "web")[:64]
        devices = payload.get("devices") if isinstance(payload.get("devices"), dict) else {}
        activity = str(self.state.activity or "")
        pose = str(self.state.pose or "")
        busy = pose in {"sleep", "swim", "brush"} or any(
            k in activity for k in ("睡", "洗澡", "泡澡", "游泳", "刷牙", "忙", "开会", "电影", "看书", "做饭")
        )
        refused = False
        retry_after = 0
        if busy and self._rng.random() * 100 < max(0, min(100, int(float(self.cfg("call_refuse_chance", 32) or 32)))):
            refused = True
            if self._rng.random() * 100 < max(0, min(100, int(float(self.cfg("call_delay_chance", 55) or 55)))):
                retry_after = self._rng.randint(20, 110)
        if refused:
            lines = {
                "sleep": "唔……现在几点了……我还没醒，等会儿再打给我好不好。",
                "brush": "嘴里都是泡沫，接不了啦，等我两分钟。",
                "swim": "我在水里呢，手机在岸上，等会儿再打。",
            }
            reply = lines.get(pose) or f"现在正{activity}，腾不出手接。等会儿再说，好不好？"
            self.state.journal.append({"at": time.time(), "text": "没接视频通话：" + reply})
            return json_response(
                {
                    "ok": True,
                    "refused": True,
                    "retry_after": retry_after,
                    "reply": reply,
                    "emotion": self.state.emotion,
                    "state": self.state.public_state(self._now()),
                }
            )
        camera_off = busy and self._rng.random() * 100 < max(
            0, min(100, int(float(self.cfg("call_camera_off_chance", 30) or 30)))
        )
        self._call_history[client] = []
        self.state.call = {
            "active": True,
            "client": client,
            "started": time.time(),
            "camera": bool(devices.get("camera", True)) and not camera_off,
            "mic": bool(devices.get("mic", True)),
        }
        self._touch("call")
        self._save(force=True)
        greeting = ""
        motion = "wave"
        expression = "normal"
        try:
            reply = await self.brain.call_reply(
                self.state,
                umo=str(self.cfg("owner_umo", "") or ""),
                user_text="（接通了视频通话，你把镜头对准了她）",
                history=[],
            )
            greeting = reply["reply"]
            motion = reply["motion"]
            expression = reply["expression"]
        except Exception as exc:  # noqa: BLE001
            self.logger.info("tide_house: 通话开场白用兜底: %s", exc)
            greeting = "……接通了？我这边信号不太好。"
        return json_response(
            {
                "ok": True,
                "client": client,
                "greeting": {
                    "reply": greeting,
                    "motion": motion,
                    "expression": expression,
                    "gaze": "camera",
                },
                "state": self.state.public_state(self._now()),
                "media": self._media_versions(),
                "voice": {
                    "enabled": bool(self.cfg("voice_enabled", True)),
                    "pitch": float(self.cfg("voice_pitch", 1.35) or 1.35),
                    "rate": float(self.cfg("voice_rate", 1.08) or 1.08),
                },
                "camera_off": camera_off,
                "camera_off_text": "她把摄像头关掉了，说现在不太方便露脸。" if camera_off else "",
            }
        )

    async def api_call_turn(self, **kwargs: Any):
        payload = await request.json({})
        payload = payload if isinstance(payload, dict) else {}
        client = str(payload.get("client") or "web")[:64]
        text = str(payload.get("text") or "").strip()[:500]
        if not text:
            return error_response("说点什么呀")
        if not self.state.call.get("active"):
            return error_response("通话已经挂断了", status_code=409)
        history = self._call_history.setdefault(client, [])
        history.append({"role": "user", "text": text})
        if self._screen_frame and time.time() - self._screen_at < 20:
            desc = await self._describe_screen()
            if desc:
                history.append({"role": "system", "text": "（用户正在共享屏幕，画面内容：" + desc + "）"})
        self.state.add_chat("user", text, kind="text")
        self._touch("call")
        try:
            reply = await self.brain.call_reply(
                self.state,
                umo=str(self.cfg("owner_umo", "") or ""),
                user_text=text,
                history=history,
            )
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("tide_house: 通话回复失败: %s", exc)
            return error_response(f"她那边卡住了：{exc}", status_code=502)
        history.append({"role": "assistant", "text": reply["reply"]})
        self._call_history[client] = history[-40:]
        self.state.add_chat("assistant", reply["reply"], kind="text")
        return json_response(
            {
                "ok": True,
                "reply": reply,
                "state": self.state.public_state(self._now()),
            }
        )

    async def api_call_end(self, **kwargs: Any):
        payload = await request.json({})
        payload = payload if isinstance(payload, dict) else {}
        client = str(payload.get("client") or "web")[:64]
        seconds = int(payload.get("seconds") or 0)
        self._call_history.pop(client, None)
        if self.state.call.get("active"):
            self.state.call = {"active": False, "ended": time.time()}
            if seconds > 5:
                self.state.journal.append(
                    {
                        "at": time.time(),
                        "text": f"和用户视频通话 {max(1, seconds // 60)} 分钟",
                    }
                )
                self.state.journal = self.state.journal[-60:]
            self._save(force=True)
        return json_response({"ok": True})

    async def api_settings(self, **kwargs: Any):
        payload = await request.json({})
        if not isinstance(payload, dict):
            return error_response("请求格式不对")
        allowed = {
            "auto_schedule": bool,
            "auto_background": bool,
            "persona_extra": str,
            "photo_style": str,
            "voice_enabled": bool,
            "voice_pitch": float,
            "voice_rate": float,
            "auto_selfie": bool,
            "push_selfie": bool,
            "selfie_enabled": bool,
            "selfie_hours": str,
            "selfie_min_gap": int,
            "selfie_max_gap": int,
            "selfie_daily": int,
            "call_refuse_chance": int,
            "call_delay_chance": int,
            "call_camera_off_chance": int,
            "event_chance": int,
            "poke_enabled": bool,
            "poke_cooldown": int,
            "poke_push_qq": bool,
            "dnd_enabled": bool,
            "dnd_start": str,
            "dnd_end": str,
            "dnd_apps": str,
            "chat_tts": bool,
            "call_voice_wait": int,
            "call_voice_fallback": str,
            "tts_voice": str,
            "audio_providers_json": str,
            "image_providers_json": str,
            "screen_share_enabled": bool,
            "call_mouse_follow": bool,
            "share_to_qq": bool,
        }
        for key, cast in allowed.items():
            if key not in payload:
                continue
            try:
                value = payload[key]
                if cast is bool:
                    if isinstance(value, str):
                        value = value.strip().lower() not in {"", "0", "false", "off", "no"}
                    self._settings[key] = bool(value)
                elif cast is float:
                    self._settings[key] = max(0.5, min(2.0, float(value)))
                elif cast is int:
                    self._settings[key] = max(0, min(100000, int(float(value))))
                elif key in {"audio_providers_json", "image_providers_json"}:
                    self._settings[key] = str(value)[:60000]
                else:
                    self._settings[key] = str(value)[:600]
            except (TypeError, ValueError):
                continue
        self._save_settings()
        self.audio.providers(force=True)
        self.brain.images.providers(force=True)
        if "auto_schedule" in payload:
            self._maybe_generate_schedule(self._now().strftime("%Y-%m-%d"))
        return json_response({"ok": True, "settings": self._public()["settings"]})

    # ------------------------------------------------------------------ QQ 命令 / 工具
    async def _photo_for_bot(self, hint: str = "") -> tuple[Path | None, str]:
        try:
            result = await self._take_photo(hint=hint)
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("tide_house: QQ 拍照失败: %s", exc)
            return None, f"照片没拍成：{exc}"
        path = self.media.photos_dir / str(result.get("name") or "")
        return (path if path.is_file() else None), str(result.get("caption") or "")

    @filter.command("她在干嘛", alias={"看看她", "她在哪"})
    async def cmd_camera(self, event: AstrMessageEvent):
        """让花影落闲庭拍一张此刻的现场照片。"""
        yield event.plain_result("等一下，我把镜头转过来……")
        path, caption = await self._photo_for_bot()
        state = self.state.public_state(self._now())
        head = f"{state['room_name']}｜{state['clock']}｜{state['activity']}"
        if not path:
            yield event.plain_result(f"{head}\n{caption}")
            return
        try:
            chain = MessageChain()
            chain.message(f"{head}\n{caption}")
            chain.chain.append(Image.fromFileSystem(str(path)))
            await self.context.send_message(event.unified_msg_origin, chain)
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("tide_house: 发送照片失败: %s", exc)
            yield event.plain_result(f"{head}\n（照片发送失败：{exc}）")

    @filter.llm_tool(name="tide_house_camera")
    async def tool_camera(self, event: AstrMessageEvent, focus: str = ""):
        """查看花影落闲庭此刻在潮汐小屋的哪里、正在做什么，并拍一张现场照片发过去。
        当用户问“花影落闲庭在干嘛/在哪/在做什么/看看她”时调用。

        Args:
            focus(string): 可选，用户特别想看的内容，比如“她在厨房吗”“尾巴”
        """
        path, caption = await self._photo_for_bot(hint=str(focus or "")[:120])
        state = self.state.public_state(self._now())
        summary = (
            f"花影落闲庭现在在{state['room_name']}，{state['activity']}。"
            f"心情 {state['mood']}/100，体力 {state['energy']}/100。"
        )
        if not path:
            return summary + f"（照片没拍成：{caption}）"
        try:
            chain = MessageChain()
            chain.message(caption)
            chain.chain.append(Image.fromFileSystem(str(path)))
            await self.context.send_message(event.unified_msg_origin, chain)
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("tide_house: 工具发图失败: %s", exc)
            return summary + f"（照片发送失败：{exc}）"
        return summary + "照片已经发过去了，可以顺着照片讲两句。"
