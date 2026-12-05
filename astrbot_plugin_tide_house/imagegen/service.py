"""千问生图服务：只负责「把提示词变成图片字节」。

这层不依赖潮汐小屋的 state / 房间 / 人设，任何插件都能单独拿去用：

    service = ImageService(cfg, data_dir=plugin.data_dir)
    data, provider = await service.generate("一只蓝色鲸鱼女仆", size="1024*1024")
"""

from __future__ import annotations

import asyncio
import base64
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from .client import ImageClient, ImageError, ImageProvider
from .providers import data_uri, load_providers


class ImageService:
    """多服务商轮换 + 120 秒配置缓存 + 成功服务商记忆。"""

    def __init__(
        self,
        cfg: Callable[[str, Any], Any],
        *,
        data_dir: Path | None = None,
        logger: Any = None,
    ) -> None:
        self.cfg = cfg
        self.data_dir = data_dir
        self.logger = logger
        self._providers: list[ImageProvider] = []
        self._errors: list[str] = []
        self._checked_at = 0.0
        self._preferred = 0

    # ------------------------------------------------------------------ 配置
    def providers(self, force: bool = False) -> tuple[list[ImageProvider], list[str]]:
        if force or not self._providers or time.time() - self._checked_at > 120:
            providers, errors = load_providers(self.cfg, data_dir=self.data_dir)
            self._providers = providers
            self._errors = errors
            self._checked_at = time.time()
        return self._providers, self._errors

    @property
    def errors(self) -> list[str]:
        return list(self._errors)

    def info(self) -> dict[str, Any]:
        providers, errors = self.providers()
        return {"count": len(providers), "names": [p.name for p in providers], "errors": errors}

    # ------------------------------------------------------------------ 生成
    async def generate(
        self,
        prompt: str,
        *,
        size: str = "1024*1024",
        refs: list[str] | None = None,
        negative: str = "",
        timeout: float | None = None,
    ) -> tuple[bytes, str]:
        """返回 (图片字节, 服务商名)。所有服务商失败时抛 ImageError。"""
        providers, errors = self.providers()
        if not providers:
            raise ImageError(errors[0] if errors else "没有可用的生图服务商")
        limit = timeout or float(self.cfg("image_timeout", 240) or 240)
        ordered = providers[self._preferred :] + providers[: self._preferred]
        last_error: Exception | None = None
        for provider in ordered:
            started = time.time()
            try:
                client = ImageClient(provider)
                result = await asyncio.wait_for(
                    client.generate(
                        prompt,
                        size=size,
                        negative_prompt=negative,
                        watermark=False,
                        prompt_extend=False,
                        enable_thinking=False,
                        reference_images=refs or [],
                    ),
                    timeout=limit,
                )
                data = await self._read_result(client, result)
                self._preferred = providers.index(provider)
                if self.logger is not None:
                    self.logger.info(
                        "imagegen: 生图成功 provider=%s %.1fs %d bytes",
                        provider.name,
                        time.time() - started,
                        len(data),
                    )
                return data, provider.name
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                if self.logger is not None:
                    self.logger.warning("imagegen: provider=%s 失败: %s", provider.name, exc)
        raise ImageError(str(last_error) if last_error else "所有生图服务商都失败了")

    async def _read_result(self, client: ImageClient, result: Any) -> bytes:
        ref = result if isinstance(result, str) else getattr(result, "url", "")
        ref = str(ref or "")
        if ref.startswith("data:"):
            return base64.b64decode(ref.split(",", 1)[-1])
        if not ref:
            raise ImageError("生图接口没有返回图片")
        with tempfile.TemporaryDirectory() as tmp:
            path = await client.download(ref, Path(tmp) / "out")
            return Path(path).read_bytes()

    @staticmethod
    def data_uri(path: Path, max_bytes: int = 6 * 1024 * 1024) -> str:
        """把本地参考图转成 data URI，供生图接口做角色参考。"""
        return data_uri(path, max_bytes=max_bytes)


__all__ = ["ImageService", "ImageError", "ImageProvider", "ImageClient", "data_uri"]
