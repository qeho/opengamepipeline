"""命令行入口。"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
from pathlib import Path

from .config import load_config, resolve_path
from .pipeline import run_animations, run_stills
from .providers.comfy import ComfyClient
from .store import Store, write_json
from .tools import preflight


def _emit(data: dict) -> int:
    sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return 0 if data.get("ok", True) else 1


def _store(cfg: dict, workspace: str | None) -> Store:
    root = Path(workspace).expanduser() if workspace else resolve_path(cfg, cfg.get("workspace") or "workspace")
    root.mkdir(parents=True, exist_ok=True)
    return Store(root)


def _payload(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="art2d", description="2D 美术资源管线")
    ap.add_argument("--config", help="配置文件，默认 config/pipeline.json")
    ap.add_argument("--workspace", help="工作区目录")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("stills", help="生产或导入一批静图")
    p.add_argument("--input", required=True)
    p.add_argument("--generator", choices=["mock", "comfy", "command", "python"])

    p = sub.add_parser("animate", help="用已验收源图生成动画")
    p.add_argument("--input", required=True)
    p.add_argument("--generator", choices=["mock", "comfy", "command", "python"])

    p = sub.add_parser("preflight", help="动画前验收一张源图")
    p.add_argument("--input", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--composition", default="grounded", choices=list(preflight.COMPOSITIONS))

    sub.add_parser("ledger", help="检查台账")
    sub.add_parser("doctor", help="检查运行环境")

    args = ap.parse_args(argv)
    cfg = load_config(args.config)

    if args.cmd == "stills":
        return _emit(run_stills(_store(cfg, args.workspace), _payload(args.input), cfg, args.generator))
    if args.cmd == "animate":
        return _emit(run_animations(_store(cfg, args.workspace), _payload(args.input), cfg, args.generator))
    if args.cmd == "preflight":
        accept = cfg.get("acceptance") or {}
        out = Path(args.out)
        rec = preflight.prepare(Path(args.input), out, max_side=int(accept.get("maxSide", 512)),
                                min_side=int(accept.get("minSide", 160)), composition=args.composition)
        write_json(out.with_suffix(".json"), rec)
        rec["ok"] = rec["accepted"]
        return _emit(rec)
    if args.cmd == "ledger":
        rec = _store(cfg, args.workspace).check()
        rec["ok"] = rec["clean"]
        return _emit(rec)
    if args.cmd == "doctor":
        tools = cfg.get("tools") or {}
        ffmpeg = shutil.which(tools.get("ffmpeg") or "ffmpeg")
        image = ((cfg.get("generators") or {}).get("image") or {})
        video = ((cfg.get("generators") or {}).get("video") or {})
        comfy_url = ((image.get("comfy") or {}).get("url") or "http://127.0.0.1:8188")
        pillow = importlib.util.find_spec("PIL") is not None
        return _emit({
            "ok": pillow,
            "config": cfg["_configPath"],
            "python": sys.version.split()[0],
            "pillow": pillow,
            "ffmpeg": ffmpeg or "",
            "imageGenerator": image.get("type"),
            "videoGenerator": video.get("type"),
            "comfy": ComfyClient(comfy_url).available(),
        })
    return 2
