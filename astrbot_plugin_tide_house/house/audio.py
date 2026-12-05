"""把文字变成语音：支持千问、小米 MiMo、肥鱼音色任务协议、任意 OpenAI 兼容接口和本地服务。"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_PROVIDERS: list[dict[str, Any]] = [
    {
        "name": "肥鱼音色（服务器）",
        "type": "feiyu",
        "enabled": False,
        "base_url": "http://172.18.0.1:9880",
        "voice": "feiyu",
        "style": "cute",
        "api_key": "",
    },
    {
        "name": "千问 qwen-tts",
        "type": "dashscope",
        "enabled": False,
        "base_url": "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation",
        "model": "qwen-tts",
        "voice": "Cherry",
        "api_key": "",
    },
    {
        "name": "小米 MiMo TTS",
        "type": "openai",
        "enabled": False,
        "base_url": "https://api.xiaomimimo.com/v1",
        "model": "mimo-v2.5-tts-voicedesign",
        "voice": "dafeiyu",
        "api_key": "",
    },
    {
        "name": "本地 TTS（OpenAI 兼容）",
        "type": "local",
        "enabled": False,
        "base_url": "http://127.0.0.1:9880/v1",
        "model": "tts-1",
        "voice": "dafeiyu",
        "api_key": "",
    },
]


class AudioError(RuntimeError):
    pass


class AudioService:
    def __init__(self, cfg_get, logger=None, data_dir=None) -> None:
        self._cfg = cfg_get
        self.logger = logger
        self._cache: list[dict[str, Any]] = []
        self._cache_at = 0.0
        self.errors: list[str] = []
        self.data_dir = Path(data_dir) if data_dir else None
        self.cache_dir = (self.data_dir / "tts_cache") if self.data_dir else None
        self.last_provider = ""
        self.last_cached = False

    # ---------------------------------------------------------------- 配置
    def providers(self, force: bool = False) -> list[dict[str, Any]]:
        if self._cache and not force and time.time() - self._cache_at < 120:
            return self._cache
        raw = self._cfg("audio_providers_json", "")
        items: list[dict[str, Any]] = []
        if isinstance(raw, str) and raw.strip():
            try:
                loaded = json.loads(raw)
                if isinstance(loaded, list):
                    items = [x for x in loaded if isinstance(x, dict)]
            except Exception:  # noqa: BLE001
                self.errors.append("audio_providers_json 不是合法 JSON")
        if not items:
            items = [dict(x) for x in DEFAULT_PROVIDERS]
            for item in items:
                if item["type"] == "dashscope":
                    item["api_key"] = os.environ.get("DASHSCOPE_API_KEY", "")
                elif item["type"] == "openai":
                    item["api_key"] = os.environ.get("MIMO_API_KEY", "")
        for idx, item in enumerate(items, 1):
            item.setdefault("name", f"音频服务 {idx}")
            item.setdefault("type", "openai")
            item.setdefault("base_url", "")
            item.setdefault("model", "")
            item.setdefault("voice", "feiyu" if item.get("type") == "feiyu" else "dafeiyu")
            item.setdefault("style", "cute")
            item.setdefault("enabled", True)
        self._cache = items
        self._cache_at = time.time()
        return items

    def info(self) -> dict[str, Any]:
        items = self.providers()
        return {
            "count": len([x for x in items if x.get("enabled", True)]),
            "names": [x.get("name") for x in items if x.get("enabled", True)],
            "errors": self.errors[-3:],
            "last_provider": self.last_provider,
            "last_cached": self.last_cached,
        }

    # ---------------------------------------------------------------- 缓存
    def _cache_key(self, voice: str, style: str, text: str) -> str:
        raw = f"{voice}|{style}|{text}".encode("utf-8")
        return hashlib.sha1(raw).hexdigest()

    def _cache_get(self, key: str):
        if not self.cache_dir:
            return None
        path = self.cache_dir / (key + ".wav")
        try:
            if path.is_file() and path.stat().st_size > 64:
                return path.read_bytes()
        except OSError:
            return None
        return None

    def _cache_put(self, key: str, data: bytes) -> None:
        if not self.cache_dir or len(data) < 64:
            return
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.cache_dir / (key + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(self.cache_dir / (key + ".wav"))
        except OSError as exc:
            if self.logger:
                self.logger.info("tide_house: 写 TTS 缓存失败: %s", exc)

    # ---------------------------------------------------------------- 合成
    async def speak(self, text: str, voice: str = "", timeout: float | None = None) -> tuple[bytes, str, str]:
        text = (text or "").strip()[:600]
        if not text:
            raise AudioError("没有要读的文字")
        deadline = (time.monotonic() + float(timeout)) if timeout else None
        last: Exception | None = None
        for item in self.providers():
            if not item.get("enabled", True):
                continue
            kind = str(item.get("type") or "openai").lower()
            use_voice = voice or str(item.get("voice") or ("feiyu" if kind == "feiyu" else "dafeiyu"))
            style = str(item.get("style") or "cute").lower()
            if kind == "feiyu":
                if style not in ("cute", "gentle"):
                    style = "cute"
                key = self._cache_key(use_voice, style, text)
                hit = self._cache_get(key)
                if hit:
                    self.last_provider = str(item.get("name"))
                    self.last_cached = True
                    return hit, "audio/wav", str(item.get("name")) + "·缓存"
            try:
                data, mime = await asyncio.to_thread(self._call, item, text, use_voice, deadline)
                if data:
                    if kind == "feiyu" and ("wav" in mime or data[:4] == b"RIFF"):
                        self._cache_put(self._cache_key(use_voice, style, text), data)
                    self.last_provider = str(item.get("name"))
                    self.last_cached = False
                    return data, mime, str(item.get("name"))
            except Exception as exc:  # noqa: BLE001
                last = exc
                self.errors.append(f"{item.get('name')}: {exc}")
                if self.logger:
                    self.logger.info("tide_house: TTS %s 失败: %s", item.get("name"), exc)
        raise AudioError(str(last or "没有可用的语音服务"))

    def _headers(self, item: dict[str, Any]) -> dict[str, str]:
        key = str(item.get("api_key") or "")
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        return headers

    def _remaining(self, deadline: float | None, default: float = 60.0) -> float:
        if not deadline:
            return default
        left = deadline - time.monotonic()
        if left <= 0:
            raise AudioError("语音合成超时")
        return min(default, max(0.8, left))

    def _urlopen(self, req, timeout: float):
        return urllib.request.urlopen(req, timeout=timeout)

    def _call(self, item: dict[str, Any], text: str, voice: str, deadline: float | None = None) -> tuple[bytes, str]:
        kind = str(item.get("type") or "openai").lower()
        if kind == "feiyu":
            return self._call_feiyu(item, text, voice, deadline)
        model = str(item.get("model") or "")
        voice = voice or str(item.get("voice") or "dafeiyu")
        if kind == "dashscope":
            url = str(item.get("base_url") or DEFAULT_PROVIDERS[1]["base_url"])
            body = json.dumps(
                {"model": model or "qwen-tts", "input": {"text": text, "voice": voice}}
            ).encode("utf-8")
            req = urllib.request.Request(url, data=body, headers=self._headers(item), method="POST")
            with self._urlopen(req, self._remaining(deadline)) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            audio_url = (
                payload.get("output", {}).get("audio", {}).get("url")
                or payload.get("output", {}).get("audio_url")
            )
            if not audio_url:
                raise AudioError(f"千问没有返回音频: {str(payload)[:200]}")
            with self._urlopen(audio_url, self._remaining(deadline)) as resp:
                return resp.read(), resp.headers.get_content_type() or "audio/wav"
        # OpenAI / MiMo / 本地兼容
        base = str(item.get("base_url") or "").rstrip("/")
        if not base:
            raise AudioError("没有填 base_url")
        url = base + "/audio/speech"
        body = json.dumps(
            {
                "model": model or "tts-1",
                "voice": voice,
                "input": text,
                "response_format": str(item.get("format") or "mp3"),
            }
        ).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=self._headers(item), method="POST")
        with self._urlopen(req, self._remaining(deadline)) as resp:
            return resp.read(), resp.headers.get_content_type() or "audio/mpeg"

    def _call_feiyu(self, item: dict[str, Any], text: str, voice: str, deadline: float | None = None) -> tuple[bytes, str]:
        """肥鱼音色服务的任务协议：POST /v1/speech → 轮询 /v1/jobs/{id} → 取 WAV。

        不是 OpenAI 的 /audio/speech；style 只认 cute / gentle。
        """
        base = str(item.get("base_url") or "").rstrip("/")
        if not base:
            raise AudioError("肥鱼音色服务没有填 base_url")
        style = str(item.get("style") or "cute").lower()
        if style not in ("cute", "gentle"):
            style = "cute"
        voice = voice or str(item.get("voice") or "feiyu")
        body = json.dumps({"voice": voice, "text": text, "style": style}).encode("utf-8")
        req = urllib.request.Request(base + "/v1/speech", data=body, headers=self._headers(item), method="POST")
        with self._urlopen(req, self._remaining(deadline, 20.0)) as resp:
            payload = json.loads(resp.read().decode("utf-8") or "{}")
        job_id = str(payload.get("id") or "")
        if not job_id:
            raise AudioError(f"肥鱼服务没有返回任务 id: {str(payload)[:160]}")
        status = ""
        error = ""
        while True:
            req = urllib.request.Request(base + "/v1/jobs/" + job_id, headers=self._headers(item))
            with self._urlopen(req, self._remaining(deadline, 15.0)) as resp:
                row = json.loads(resp.read().decode("utf-8") or "{}")
            status = str(row.get("status") or "")
            error = str(row.get("error") or "")
            if status == "success":
                break
            if status == "failed":
                raise AudioError("肥鱼合成失败: " + (error or "未知原因"))
            if self._remaining(deadline, 2.0) <= 1.0:
                raise AudioError("肥鱼合成超时")
            time.sleep(0.9)
        req = urllib.request.Request(base + "/v1/jobs/" + job_id + "/audio", headers=self._headers(item))
        with self._urlopen(req, self._remaining(deadline, 20.0)) as resp:
            data = resp.read()
        if len(data) < 64:
            raise AudioError("肥鱼返回的音频是空的")
        return data, "audio/wav"
