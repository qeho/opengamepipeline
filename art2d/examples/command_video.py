"""外部命令生成器示例：复制首帧作为动画帧。"""
import sys
from pathlib import Path

from PIL import Image

first, _last, _prompt, frames, out = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), Path(sys.argv[5])
out.mkdir(parents=True, exist_ok=True)
with Image.open(first) as opened:
    base = opened.convert("RGBA")
for i in range(frames):
    base.save(out / ("%04d.png" % i), "PNG")
