"""千问（以及 OpenAI / Gemini）生图的独立封装。

对外只需要 `ImageService`：`await service.generate(prompt, size=..., refs=[...])`
返回 `(bytes, provider_name)`，不依赖 AstrBot 的页面、房间或人设。
"""

from .client import ImageClient, ImageError, ImageProvider
from .providers import data_uri, load_providers
from .service import ImageService

__all__ = [
    "ImageClient",
    "ImageError",
    "ImageProvider",
    "ImageService",
    "data_uri",
    "load_providers",
]
