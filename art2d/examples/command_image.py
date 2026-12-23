"""外部命令生成器示例：不调用模型，只画一张占位图。"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

prompt, width, height, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4])
im = Image.new("RGBA", (width, height), (0, 0, 0, 0))
ImageDraw.Draw(im).ellipse((width // 5, height // 5, width * 4 // 5, height * 4 // 5), fill=(80, 120, 200, 255))
out.parent.mkdir(parents=True, exist_ok=True)
im.save(out, "PNG")
