"""外部命令生成器。任何能从命令行产出图片或视频的模型都可以接进来。"""
from __future__ import annotations

import subprocess
from pathlib import Path

from ..media import find_tool, sample_frames
from .base import ImageProvider, ProviderError, VideoProvider

IMAGE_EXTS = {".png", ".webp", ".jpg", ".jpeg"}
VIDEO_EXTS = {".mp4", ".webm", ".mov"}


def _argv(template: list, values: dict) -> list[str]:
    out = []
    for part in template:
        text = str(part)
        for key, val in values.items():
            text = text.replace("{" + key + "}", "" if val is None else str(val))
        out.append(text)
    return out


def _run(argv: list[str], timeout: int) -> None:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        raise ProviderError("外部命令无法执行：" + str(exc)) from exc
    if proc.returncode != 0:
        raise ProviderError("外部命令失败：" + (proc.stderr or proc.stdout)[-800:])


class CommandImage(ImageProvider):
    name = "command"

    def __init__(self, cfg: dict, section: dict):
        self.section = section

    def generate(self, spec: dict, out: Path) -> dict:
        out.parent.mkdir(parents=True, exist_ok=True)
        values = {
            "prompt": spec.get("prompt") or "",
            "negative": spec.get("negative") or "",
            "width": spec.get("width") or 512,
            "height": spec.get("height") or 512,
            "seed": spec.get("seed") or 7,
            "out": str(out),
        }
        _run(_argv(self.section.get("argv") or [], values), int(self.section.get("timeout", 600)))
        if not out.is_file():
            raise ProviderError("外部命令没有写出图片：" + str(out))
        return {"provider": self.name}


class CommandVideo(VideoProvider):
    name = "command"

    def __init__(self, cfg: dict, section: dict):
        self.cfg = cfg
        self.section = section

    def animate(self, first: Path, out_dir: Path, prompt: str, frames: int,
                last: Path | None = None, seed: int = 7) -> list[Path]:
        produced = out_dir / "produced"
        produced.mkdir(parents=True, exist_ok=True)
        values = {
            "first": str(first),
            "last": str(last) if last else "",
            "prompt": prompt,
            "frames": frames,
            "seed": seed,
            "out": str(produced),
        }
        _run(_argv(self.section.get("argv") or [], values), int(self.section.get("timeout", 1800)))
        images = sorted(p for p in produced.iterdir() if p.suffix.lower() in IMAGE_EXTS)
        if len(images) == frames:
            return images
        videos = sorted(p for p in produced.iterdir() if p.suffix.lower() in VIDEO_EXTS)
        if not videos:
            raise ProviderError("外部命令需要输出 %d 张帧，或一个视频文件" % frames)
        ffmpeg = find_tool((self.cfg.get("tools") or {}).get("ffmpeg"), "ffmpeg")
        return sample_frames(videos[0], out_dir / "frames", frames, ffmpeg)
