"""离线占位生成器。不需要模型和显卡，用于测试和试跑。"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path

from PIL import Image, ImageDraw

from .base import ImageProvider, VideoProvider


def _color(text: str) -> tuple:
    h = int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:6], 16)
    return ((h >> 16) & 255, (h >> 8) & 255, h & 255, 255)


class MockImage(ImageProvider):
    name = "mock"

    def generate(self, spec: dict, out: Path) -> dict:
        w, h = int(spec.get("width") or 256), int(spec.get("height") or 256)
        kind = spec.get("kind") or "character"
        color = _color(str(spec.get("id") or "asset"))
        if kind == "background":
            im = Image.new("RGBA", (w, h), color)
        else:
            im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            margin = max(4, min(w, h) // 10)
            if kind in ("icon", "effect"):
                d.ellipse((margin, margin, w - margin, h - margin), fill=color)
            else:
                d.rounded_rectangle((w // 4, h // 5, w * 3 // 4, h - margin), radius=margin, fill=color)
        out.parent.mkdir(parents=True, exist_ok=True)
        im.save(out, "PNG")
        return {"provider": self.name}


class MockVideo(VideoProvider):
    name = "mock"

    def animate(self, first: Path, out_dir: Path, prompt: str, frames: int,
                last: Path | None = None, seed: int = 7) -> list[Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        with Image.open(first) as opened:
            base = opened.convert("RGBA")
        w, h = base.size
        paths = []
        for i in range(frames):
            phase = 2 * math.pi * i / max(frames, 1)
            bob = int(round(math.sin(phase) * h * 0.02))
            frame = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            frame.alpha_composite(base, (0, -abs(bob)))
            path = out_dir / ("%04d.png" % i)
            frame.save(path, "PNG")
            paths.append(path)
        return paths
