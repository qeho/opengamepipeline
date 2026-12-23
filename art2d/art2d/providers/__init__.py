"""按配置创建生成器。也可以用 type=python 指向自己的类。"""
from __future__ import annotations

import importlib

from .base import ImageProvider, ProviderError, VideoProvider
from .comfy import ComfyImage, ComfyVideo
from .command import CommandImage, CommandVideo
from .mock import MockImage, MockVideo


def _custom(section: dict, cfg: dict):
    target = section.get("class") or ""
    if ":" not in target:
        raise ProviderError("python 生成器需要 class，格式为 模块:类名")
    module_name, class_name = target.split(":", 1)
    cls = getattr(importlib.import_module(module_name), class_name)
    return cls(cfg, section)


def image_provider(cfg: dict, override: str | None = None) -> ImageProvider:
    section = dict((cfg.get("generators") or {}).get("image") or {})
    kind = override or section.get("type") or "mock"
    if kind == "mock":
        return MockImage()
    if kind == "comfy":
        return ComfyImage(cfg, section.get("comfy") or {})
    if kind == "command":
        return CommandImage(cfg, section.get("command") or {})
    if kind == "python":
        return _custom(section.get("python") or {}, cfg)
    raise ProviderError("未知的图片生成器：" + str(kind))


def video_provider(cfg: dict, override: str | None = None) -> VideoProvider:
    section = dict((cfg.get("generators") or {}).get("video") or {})
    kind = override or section.get("type") or "mock"
    if kind == "mock":
        return MockVideo()
    if kind == "comfy":
        return ComfyVideo(cfg, section.get("comfy") or {})
    if kind == "command":
        return CommandVideo(cfg, section.get("command") or {})
    if kind == "python":
        return _custom(section.get("python") or {}, cfg)
    raise ProviderError("未知的视频生成器：" + str(kind))
