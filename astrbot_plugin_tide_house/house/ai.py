"""花影落闲庭的“脑子”：人设、日程、视频通话台词；生图交给 imagegen 包。"""

from __future__ import annotations

import asyncio
import base64
import json
import re
from typing import Any

from ..imagegen import ImageService
from .media import MediaStore
from .prompts import (
    EXPRESSIONS,
    GAZES,
    MOTIONS,
    STYLE,
    call_system_prompt,
    photo_prompt,
    room_bg_prompt,
    schedule_prompt,
)
from .rooms import room
from .selfhood import schedule_stats
from .state import HouseState, now_ts

DEFAULT_PERSONA = (
    "你是「花影落闲庭」，一只住在潮汐小屋的蓝发鲸鱼女仆。"
    "Q 版身材，蓝色长发、鲸鱼耳鳍、深蓝女仆裙和白色围裙，身后有鲸鱼尾巴。"
    "嘴硬心软，傲娇，有点懒，喜欢海、甜食和被夸；被夸会脸红，嘴上还要嫌弃两句。"
    "说话短、口语化，偶尔带“哼”“才不是”，但不会真的伤人。"
)


def _text_of(resp: Any) -> str:
    for attr in ("completion_text", "text", "content"):
        value = getattr(resp, attr, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    if isinstance(resp, dict):
        for key in ("completion_text", "text", "content"):
            value = resp.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def parse_json_object(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    try:
        value = json.loads(cleaned)
        return value if isinstance(value, dict) else None
    except Exception:  # noqa: BLE001
        pass
    start = cleaned.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escaped = False
        for index in range(start, len(cleaned)):
            char = cleaned[index]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
                continue
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    chunk = cleaned[start : index + 1]
                    try:
                        value = json.loads(chunk)
                        if isinstance(value, dict):
                            return value
                    except Exception:  # noqa: BLE001
                        break
        start = cleaned.find("{", start + 1)
    return None


class Brain:
    def __init__(self, plugin) -> None:  # noqa: ANN001 - 插件实例
        self.plugin = plugin
        self.media: MediaStore = plugin.media
        # 生图独立成 imagegen 包，Brain 只负责把「画什么」翻译成提示词
        self.images = ImageService(
            self.cfg,
            data_dir=plugin.data_dir,
            logger=plugin.logger,
        )

    # ------------------------------------------------------------------ 配置
    def cfg(self, key: str, default: Any = None) -> Any:
        return self.plugin.cfg(key, default)

    @property
    def context(self):
        return self.plugin.context

    # ------------------------------------------------------------------ 生图
    def providers(self, force: bool = False):
        """兼容旧调用：返回 (providers, errors)。"""
        return self.images.providers(force)

    async def generate_image(
        self,
        prompt: str,
        *,
        size: str = "1024*1024",
        refs: list[str] | None = None,
        negative: str = "",
        timeout: float | None = None,
    ) -> tuple[bytes, str]:
        data, provider = await self.images.generate(
            prompt,
            size=size,
            refs=refs,
            negative=negative,
            timeout=timeout,
        )
        self.plugin.logger.info("tide_house: 现场图来自 %s（%d bytes）", provider, len(data))
        return data, provider

    # ------------------------------------------------------------------ 文本
    async def llm(
        self, prompt: str, *, system: str, session: str, umo: str = "", images: list[str] | None = None
    ) -> str:
        provider, provider_id = self._pick_llm(umo)
        if provider is None:
            raise RuntimeError("没有可用的对话模型")
        timeout = float(self.cfg("llm_timeout", 60) or 60)
        kwargs: dict[str, Any] = {"prompt": prompt, "session_id": session, "system_prompt": system}
        if images:
            kwargs["image_urls"] = images
        try:
            resp = await asyncio.wait_for(provider.text_chat(**kwargs), timeout=timeout)
        except TypeError:
            kwargs.pop("image_urls", None)
            resp = await asyncio.wait_for(provider.text_chat(**kwargs), timeout=timeout)
        text = _text_of(resp)
        if not text:
            raise RuntimeError("模型没有返回内容")
        return text

    async def describe_image(self, data: bytes, prompt: str) -> str:
        if not data:
            return ""
        uri = "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
        text = await self.llm(
            prompt,
            system="你是一个简洁的视觉描述助手，只输出一句中文描述，不要客套。",
            session="tidehouse-screen",
            images=[uri],
        )
        return (text or "").strip()[:200]

    def _pick_llm(self, umo: str = ""):
        provider_id = str(self.cfg("llm_provider_id", "") or "").strip()
        if provider_id:
            try:
                provider = self.context.get_provider_by_id(provider_id)
            except Exception:  # noqa: BLE001
                provider = None
            if provider is not None:
                return provider, provider_id
        # get_using_provider() 不传 umo 时部分版本拿不到默认配置，会直接返回 None，
        # 这里同时从 provider_manager 里挑第一个能聊天的。
        try:
            pm = getattr(self.context, "provider_manager", None)
            for inst in getattr(pm, "provider_insts", None) or []:
                conf = getattr(inst, "provider_config", None)
                kind = str(getattr(conf, "provider_type", "") or "")
                if kind and kind != "chat_completion":
                    continue
                if hasattr(inst, "text_chat"):
                    return inst, (str(getattr(conf, "id", "") or "") if conf else "")
        except Exception:  # noqa: BLE001
            pass
        try:
            if umo:
                provider = self.context.get_using_provider(umo)
                if provider is not None:
                    return provider, ""
        except Exception:  # noqa: BLE001
            pass
        try:
            return self.context.get_using_provider(), ""
        except Exception:  # noqa: BLE001
            return None, ""

    # ------------------------------------------------------------------ 人设
    async def persona(self, umo: str = "") -> tuple[str, str]:
        name = str(self.cfg("persona_name", "花影落闲庭") or "花影落闲庭")
        custom = str(self.cfg("persona_text", "") or "").strip()
        if custom:
            return name, custom
        pm = getattr(self.context, "persona_manager", None)
        if pm is None:
            return name, DEFAULT_PERSONA
        text = ""
        try:
            if umo:
                conv_mgr = getattr(self.context, "conversation_manager", None)
                if conv_mgr is not None:
                    cid = await conv_mgr.get_curr_conversation_id(umo)
                    conv = await conv_mgr.get_conversation(umo, cid) if cid else None
                    pid = getattr(conv, "persona_id", "") if conv else ""
                    if pid:
                        persona = await pm.get_persona(pid)
                        text = str(getattr(persona, "system_prompt", "") or "")
            if not text:
                default = await pm.get_default_persona_v3(umo=umo) if umo else None
                if isinstance(default, dict):
                    name = str(default.get("name") or name)
                    text = str(default.get("prompt") or "")
                elif default is not None:
                    text = str(getattr(default, "system_prompt", "") or "")
        except Exception as exc:  # noqa: BLE001
            self.plugin.logger.debug("tide_house: 读取人设失败: %s", exc)
        return name, text or DEFAULT_PERSONA

    def recent_life(self, state: HouseState, limit: int = 6) -> str:
        lines: list[str] = []
        if state.theme:
            lines.append(f"今天的主题：{state.theme}")
        if state.note:
            lines.append(f"日程本上的话：{state.note}")
        # 她自己的小事 / 想知道的问题：只在有内容时带，轻量，不每句注入
        if state.project:
            lines.append(f"她最近给自己留的小事：{state.project}")
        if state.question:
            lines.append(f"她最近想弄明白：{state.question}")
        for item in state.journal[-limit:]:
            text = str(item.get("text") or "").strip()
            if text:
                lines.append(f"- {text}")
        return "\n".join(lines)

    # ------------------------------------------------------------------ 日程
    async def make_schedule(
        self,
        state: HouseState,
        *,
        umo: str,
        day: str,
        weekday: str,
        clock: str = "",
    ) -> tuple[bool, str]:
        persona_name, persona_text = await self.persona(umo)
        prompt = schedule_prompt(
            persona=persona_name,
            day=day,
            weekday=weekday,
            recent=self.recent_life(state),
            energy=round(state.energy),
            satiety=round(state.satiety),
            mood=round(state.mood),
            loneliness=round(state.loneliness),
            clock=clock,
        )
        system = f"你是「{persona_name}」的日程作者。只输出 JSON，不解释。\n{persona_text[:1200]}"
        try:
            text = await self.llm(
                prompt,
                system=system,
                session=f"fish-house-schedule-{day}",
                umo=umo,
            )
        except Exception as exc:  # noqa: BLE001
            return False, f"写日程失败：{exc}"
        data = parse_json_object(text)
        if not data:
            return False, "日程格式不对，先用默认日程"
        # 空串 = 今天没有这件小事 / 没有想问的问题，就是不硬凑
        project = str(data.get("project") or "").strip()
        question = str(data.get("question") or "").strip()
        if not state.set_schedule(
            data.get("items"),
            theme=str(data.get("theme") or ""),
            note=str(data.get("note") or ""),
            source="llm",
            project=project,
            question=question,
        ):
            return False, "日程格式不对，先用默认日程"
        stats = schedule_stats(state.schedule)
        self.plugin.logger.info(
            "tide_house: %s 的日程写好了（%d 段，rest=%d agency=%d 出门=%d）",
            day,
            stats["segments"],
            stats["counts"]["rest"],
            stats["counts"]["agency"],
            stats["trips"],
        )
        return True, "ok"

    # ------------------------------------------------------------------ 通话
    async def call_reply(
        self,
        state: HouseState,
        *,
        umo: str,
        user_text: str,
        history: list[dict[str, str]],
    ) -> dict[str, str]:
        persona_name, persona_text = await self.persona(umo)
        system = call_system_prompt(
            persona_name=persona_name,
            persona_text=persona_text,
            room_id=state.room,
            activity=state.activity,
            mood=state.mood,
            energy=state.energy,
            recent=self.recent_life(state, 4),
            extra=str(self.cfg("persona_extra", "") or ""),
        )
        transcript = []
        for turn in history[-8:]:
            role = "她" if turn.get("role") == "assistant" else "用户"
            content = str(turn.get("text") or "").strip()
            if content:
                transcript.append(f"{role}：{content}")
        transcript.append(f"用户：{user_text.strip()}")
        prompt = "\n".join(transcript) + "\n\n按规则只输出 JSON。"
        text = await self.llm(
            prompt,
            system=system,
            session=f"fish-house-call-{umo or 'web'}",
            umo=umo,
        )
        data = parse_json_object(text) or {}
        reply = str(data.get("reply") or "").strip()
        if not reply:
            reply = text.strip().splitlines()[0][:80] if text.strip() else "哼，看到了。"
        motion = str(data.get("motion") or "idle").strip()
        if motion not in [item.strip() for item in MOTIONS.split(",")]:
            motion = "idle"
        expression = str(data.get("expression") or "normal").strip()
        if expression not in [item.strip() for item in EXPRESSIONS.split(",")]:
            expression = "normal"
        gaze = str(data.get("gaze") or "camera").strip()
        if gaze not in [item.strip() for item in GAZES.split(",")]:
            gaze = "camera"
        return {
            "reply": reply[:120],
            "motion": motion,
            "expression": expression,
            "gaze": gaze,
            "at": str(now_ts()),
        }

    # ------------------------------------------------------------------ 提示词
    def photo_prompt_for(self, state: HouseState, user_hint: str = "") -> str:
        return photo_prompt(
            room_id=state.room,
            pose=state.pose,
            activity=state.activity,
            extra=user_hint,
            style=str(self.cfg("photo_style", "") or STYLE),
        )

    def room_prompt_for(self, room_id: str) -> str:
        return room_bg_prompt(room_id)

    def room_label(self, room_id: str) -> str:
        return room(room_id)["name"]
