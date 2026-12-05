"""裁剪截图里的剖面画布区域，供笔刷细节核对。

用法: python tools/crop_shot.py in.png out.png [x y w h] [scale]
默认按桌面 1440x900 布局裁 #godCanvas 的位置。
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

DEFAULT = (336, 82, 748, 424)


def main() -> None:
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])
    box = DEFAULT
    scale = 2
    rest = sys.argv[3:]
    if len(rest) >= 4:
        box = tuple(int(v) for v in rest[:4])
        if len(rest) >= 5:
            scale = float(rest[4])
    im = Image.open(src).convert("RGB")
    crop = im.crop((box[0], box[1], box[0] + box[2], box[1] + box[3]))
    if scale != 1:
        crop = crop.resize((int(crop.width * scale), int(crop.height * scale)), Image.LANCZOS)
    crop.save(dst)
    print(dst, crop.size)


if __name__ == "__main__":
    main()
