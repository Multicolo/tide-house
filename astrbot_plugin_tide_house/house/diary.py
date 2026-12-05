"""每日日记：优先让模型写，失败时用日程和事件拼一份。"""
from __future__ import annotations

import datetime as dt
from typing import Any

WEEKDAYS = "一二三四五六日"


def _clock(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts).strftime("%H:%M")


def fallback_entry(state: Any, day: str) -> dict[str, Any]:
    schedule = [x for x in (state.schedule or []) if str(x.get("start", "")) < "24:00"]
    events = [x for x in (state.events or []) if x.get("text")]
    lines: list[str] = []
    if schedule:
        first = schedule[0]
        lines.append(f"今天从「{first.get('activity')}」开始。")
    good = [x for x in events if x.get("delta", 0) > 0]
    bad = [x for x in events if x.get("delta", 0) < 0]
    if good:
        lines.append("开心的事：" + "；".join(str(x["text"]) for x in good[-3:]) + "。")
    if bad:
        lines.append("不太顺的事：" + "；".join(str(x["text"]) for x in bad[-2:]) + "。")
    if not events:
        lines.append("今天没什么大事，安安静静地过完了。")
    lines.append(f"睡前心情是「{state.emotion}」，给今天打 {max(1, min(5, round(state.mood / 20)))} 分。")
    return {
        "date": day,
        "mood": int(state.mood),
        "emotion": state.emotion,
        "text": "\n".join(lines),
        "source": "fallback",
        "at": dt.datetime.now().timestamp(),
    }


def prompt(state: Any, day: str) -> str:
    items = [f"{x.get('start')}-{x.get('end')} {x.get('activity')}（{x.get('room')}）" for x in (state.schedule or [])]
    events = [f"{_clock(float(x.get('at') or 0))} {x.get('text')}（心情{x.get('delta', 0):+d}）" for x in (state.events or [])]
    chats = [f"{'我' if x.get('role') == 'user' else '她'}：{x.get('text')}" for x in (state.chat or [])[-8:]]
    weekday = WEEKDAYS[dt.date.fromisoformat(day).weekday()]
    return (
        f"请以「花影落闲庭」第一人称写今天的日记，日期 {day}（周{weekday}）。\n"
        "要求：250-400 字，口语、傲娇但真诚，像真的日记；写出今天做了什么、遇到的好事坏事、"
        "心情怎么变化、有没有想对看日记的人说的话。不要写成流水账，不要用 markdown。\n\n"
        f"今晚心情：{state.emotion}（{state.mood}/100），寂寞值 {state.loneliness}/100。\n"
        f"今天的日程：\n" + "\n".join(items) + "\n"
        f"今天发生的事：\n" + ("\n".join(events) if events else "（没有特别的事）") + "\n"
        f"最近聊天：\n" + ("\n".join(chats) if chats else "（没怎么聊天）")
    )
