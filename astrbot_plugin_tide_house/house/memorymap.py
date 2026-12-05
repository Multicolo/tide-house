# -*- coding: utf-8 -*-
"""潮汐小屋 · 记忆星图（数据侧）

「记忆用 LivingMemory」这条要求在这里被落成一个**可配置的数据源**，而不是再建一套记忆库：

  - 配了 `memory_api_base` → 去读它，返回聚类后的星图；
  - 没配 → 明确回「不可用 + 原因」，**不返回空星图**（空的看起来像「她没有记忆」，会误导人）；
  - 读失败 → 同样回不可用 + 原因，界面据此置灰。

接口形状按最保守的假设写：能接受裸数组，也接受 `{items|memories|data: [...]}`；
单条记忆认 `text|summary|content`、`topic|tag|cluster|category`、`importance`、`created_at|at|time`。
真实接口不一样时，只需要改 `_pick_*` 这几个取值函数，不用动上层。

纯函数 + 一个 HTTP 抓取（可注入 opener，方便单测）。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Callable

DEFAULT_PATH = "/memories"
UNCLASSIFIED = "未分类"


def _pick(item: dict[str, Any], keys: tuple[str, ...], default: Any = "") -> Any:
    for key in keys:
        if key in item and item[key] not in (None, ""):
            return item[key]
    return default


def normalize(raw: Any) -> list[dict[str, Any]]:
    """把各种形状的记忆列表收敛成统一结构；读不懂的条目跳过而不是整个失败。"""
    if isinstance(raw, dict):
        for key in ("items", "memories", "data", "list"):
            if isinstance(raw.get(key), list):
                raw = raw[key]
                break
        else:
            raw = []
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        text = str(_pick(item, ("text", "summary", "content", "memory"), "") or "").strip()
        if not text:
            continue
        topic = str(_pick(item, ("topic", "tag", "cluster", "category"), UNCLASSIFIED) or UNCLASSIFIED).strip()
        try:
            importance = float(_pick(item, ("importance", "weight", "score"), 0) or 0)
        except (TypeError, ValueError):
            importance = 0.0
        when = _pick(item, ("created_at", "at", "time", "ts"), 0)
        out.append({"text": text[:280], "topic": topic or UNCLASSIFIED, "importance": importance, "at": when})
    return out


def group(items: list[dict[str, Any]], limit: int = 40) -> list[dict[str, Any]]:
    """按主题聚成簇，簇内按重要度降序；簇按数量降序。"""
    buckets: dict[str, list[dict[str, Any]]] = {}
    for item in items[: max(0, limit)]:
        buckets.setdefault(item["topic"], []).append(item)
    clusters = []
    for topic, members in buckets.items():
        members.sort(key=lambda m: m["importance"], reverse=True)
        clusters.append(
            {
                "topic": topic,
                "count": len(members),
                "items": members[:8],
                "top": members[0]["text"][:80],
            }
        )
    clusters.sort(key=lambda c: (-c["count"], c["topic"]))
    return clusters


def fetch(url: str, key: str = "", timeout: float = 5.0) -> Any:
    """GET 一个 JSON；失败抛异常，由 build 转成「不可用 + 原因」。"""
    headers = {"Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8") or "null")


def build(
    base_url: str,
    path: str = DEFAULT_PATH,
    key: str = "",
    timeout: float = 5.0,
    limit: int = 40,
    opener: Callable[[str, str, float], Any] | None = None,
) -> dict[str, Any]:
    base = (base_url or "").strip()
    if not base:
        return {
            "ok": True,
            "available": False,
            "reason": "没配 memory_api_base：记忆星图要读 LivingMemory，先告诉它地址",
            "clusters": [],
            "total": 0,
        }
    url = base.rstrip("/") + "/" + (path or DEFAULT_PATH).lstrip("/")
    getter = opener or (lambda u, k, t: fetch(u, k, t))
    try:
        raw = getter(url, key, timeout)
    except urllib.error.HTTPError as exc:
        return {"ok": True, "available": False, "reason": f"记忆接口返回 HTTP {exc.code}", "clusters": [], "total": 0}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"ok": True, "available": False, "reason": f"连不上记忆接口：{exc}", "clusters": [], "total": 0}
    except ValueError as exc:
        return {"ok": True, "available": False, "reason": f"记忆接口返回的不是 JSON：{exc}", "clusters": [], "total": 0}

    items = normalize(raw)
    clusters = group(items, limit=limit)
    return {
        "ok": True,
        "available": True,
        "source": url,
        "total": len(items),
        "clusters": clusters,
        "note": "" if items else "接口通了，但没有读到记忆（可能是空库，或字段名对不上）",
    }
