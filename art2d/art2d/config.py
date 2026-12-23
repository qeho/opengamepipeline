"""读取管线配置。模型、工作流和外部命令都由配置决定。"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PACKAGE_ROOT / "config" / "pipeline.example.json"


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for key, val in extra.items():
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], val)
        else:
            out[key] = copy.deepcopy(val)
    return out


def find_config(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("ART2D_CONFIG")
    if env:
        return Path(env).expanduser().resolve()
    local = Path.cwd() / "config" / "pipeline.json"
    if local.is_file():
        return local.resolve()
    return DEFAULT_CONFIG


def load_config(explicit: str | None = None) -> dict:
    path = find_config(explicit)
    base = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    if path != DEFAULT_CONFIG.resolve():
        base = _merge(base, json.loads(path.read_text(encoding="utf-8")))
    root = path.parent.parent if path.parent.name == "config" else path.parent
    if path.parent.name == "examples" and path.parent.parent.name == "config":
        root = path.parent.parent.parent
    base["_configPath"] = str(path)
    base["_root"] = str(root)
    return base


def resolve_path(cfg: dict, value: str | None) -> Path | None:
    if not value:
        return None
    path = Path(value).expanduser()
    if path.is_absolute():
        return path
    local = (Path(cfg["_root"]) / path).resolve()
    if local.exists():
        return local
    bundled = (PACKAGE_ROOT / path).resolve()
    return bundled if bundled.exists() else local
