"""生成器接口。新增模型时实现这两个接口之一，再在配置里登记。"""
from __future__ import annotations

from pathlib import Path


class ProviderError(RuntimeError):
    pass


class ImageProvider:
    name = "base"

    def generate(self, spec: dict, out: Path) -> dict:
        """生成一张图并写到 out。返回 {"provider": name}。"""
        raise NotImplementedError


class VideoProvider:
    name = "base"

    def animate(self, first: Path, out_dir: Path, prompt: str, frames: int,
                last: Path | None = None, seed: int = 7) -> list[Path]:
        """以 first 为首帧生成 frames 张帧，返回按时间排序的帧路径。"""
        raise NotImplementedError
