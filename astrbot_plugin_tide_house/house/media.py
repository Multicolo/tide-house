"""图片素材：三视图、房间背景、现场照片的落盘与预处理。"""

from __future__ import annotations

import io
import time
import uuid
from pathlib import Path
from typing import Any


try:  # Pillow 在 AstrBot 容器里默认可用
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
except Exception:  # pragma: no cover - 运行环境缺 Pillow 时降级
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    ImageFilter = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]

MAX_PHOTO_SIDE = 1280


class MediaError(RuntimeError):
    pass


def _require_pil() -> None:
    if Image is None:
        raise MediaError("缺少 Pillow，无法处理图片。请先安装 pillow。")


def _open(raw: bytes):
    _require_pil()
    try:
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)
        return img.convert("RGBA")
    except Exception as exc:  # noqa: BLE001
        raise MediaError("这张图片读不出来，换一张试试") from exc


def _trim(img, pad_ratio: float = 0.02):
    bbox = img.getchannel("A").getbbox()
    if not bbox:
        return img
    pad = max(2, int(max(img.size) * pad_ratio))
    left = max(0, bbox[0] - pad)
    top = max(0, bbox[1] - pad)
    right = min(img.width, bbox[2] + pad)
    bottom = min(img.height, bbox[3] + pad)
    return img.crop((left, top, right, bottom))


def _encode_png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def prepare_room_bg(raw: bytes, *, width: int = 1280, height: int = 720) -> bytes:
    img = _open(raw).convert("RGB")
    img = ImageOps.fit(img, (width, height), Image.LANCZOS, centering=(0.5, 0.45))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=84, optimize=True, progressive=True)
    return buf.getvalue()


def prepare_photo(raw: bytes, *, max_side: int = MAX_PHOTO_SIDE) -> bytes:
    img = _open(raw).convert("RGB")
    if max(img.size) > max_side:
        ratio = max_side / max(img.size)
        img = img.resize(
            (max(1, int(img.width * ratio)), max(1, int(img.height * ratio))),
            Image.LANCZOS,
        )
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88, optimize=True, progressive=True)
    return buf.getvalue()


class MediaStore:
    def __init__(self, data_dir: Path) -> None:
        self.root = Path(data_dir)
        self.rooms_dir = self.root / "rooms"
        self.photos_dir = self.root / "photos"
        for folder in (self.rooms_dir, self.photos_dir):
            folder.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ 房间背景
    def room_bg(self, room_id: str, angle: str = "center") -> Path | None:
        angle = angle if angle in {"left", "center", "right"} else "center"
        name = f"{room_id}.jpg" if angle == "center" else f"{room_id}-{angle}.jpg"
        path = self.rooms_dir / name
        if angle != "center" and not (path.is_file() and path.stat().st_size > 500):
            # 没画过侧视角就先退回正面，前端会按需触发生成
            path = self.rooms_dir / f"{room_id}.jpg"
        return path if path.is_file() and path.stat().st_size > 500 else None

    def room_angles(self, room_id: str) -> list[str]:
        got = []
        for angle in ("left", "center", "right"):
            path = self.rooms_dir / (f"{room_id}.jpg" if angle == "center" else f"{room_id}-{angle}.jpg")
            if path.is_file() and path.stat().st_size > 500:
                got.append(angle)
        return got

    def save_room_bg(self, room_id: str, raw: bytes, angle: str = "center") -> Path:
        data = prepare_room_bg(raw)
        angle = angle if angle in {"left", "center", "right"} else "center"
        name = f"{room_id}.jpg" if angle == "center" else f"{room_id}-{angle}.jpg"
        dest = self.rooms_dir / name
        tmp = dest.with_suffix(".jpg.tmp")
        tmp.write_bytes(data)
        tmp.replace(dest)
        return dest

    # ------------------------------------------------------------------ 照片
    def save_photo(self, raw: bytes) -> Path:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        dest = self.photos_dir / f"photo-{stamp}-{uuid.uuid4().hex[:6]}.jpg"
        dest.write_bytes(prepare_photo(raw))
        self._prune_photos()
        return dest

    def _prune_photos(self, keep: int = 60) -> None:
        try:
            files = sorted(
                self.photos_dir.glob("photo-*.jpg"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for path in files[keep:]:
                path.unlink(missing_ok=True)
        except OSError:
            pass

    # ------------------------------------------------------------------ 版本号
    def versions(self) -> dict[str, Any]:
        rooms: dict[str, float] = {}
        for path in self.rooms_dir.glob("*.jpg"):
            rooms[path.stem] = round(path.stat().st_mtime, 3)
        photos = sorted(
            self.photos_dir.glob("photo-*.jpg"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        return {
            "rooms": rooms,
            "photo": (
                {
                    "name": photos[0].name,
                    "mtime": round(photos[0].stat().st_mtime, 3),
                    "url": f"/media/photo/{photos[0].name}",
                }
                if photos
                else None
            ),
        }

    def read_bytes(self, path: Path) -> bytes:
        return path.read_bytes()
