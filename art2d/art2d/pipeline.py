"""静图和动画流程。"""
from __future__ import annotations

import shutil
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote, urlparse

from PIL import Image

from .media import save_gif
from .providers import image_provider, video_provider
from .providers.base import ProviderError
from .store import Store, batch_status, rel, valid_id, write_json
from .tools import audit, cutout, pack_atlas, preflight, standardize

KINDS = {"character", "prop", "icon", "effect", "background", "overlay"}
TRANSPARENT = {"character", "prop", "icon", "effect", "overlay"}


def composition_of(asset: dict) -> str:
    if asset.get("composition"):
        return asset["composition"]
    kind = asset.get("kind")
    if kind == "icon":
        return "icon"
    if kind == "effect":
        return "centered"
    return "grounded"


def local_file(root: Path, value: str) -> Path | None:
    text = str(value).strip()
    if text.startswith("file://"):
        text = unquote(urlparse(text).path)
        if len(text) >= 3 and text[0] == "/" and text[2] == ":":
            text = text[1:]
    cand = Path(text).expanduser()
    options = [cand] if cand.is_absolute() else [root / cand, Path.cwd() / cand]
    for opt in options:
        if opt.is_file():
            return opt
    return None


def _has_alpha(im: Image.Image) -> bool:
    return im.convert("RGBA").getchannel("A").getextrema()[0] < 250


def _cut(im: Image.Image, cfg: dict) -> tuple[Image.Image, str]:
    mode = (cfg.get("cutout") or {}).get("mode", "auto")
    tolerance = int((cfg.get("cutout") or {}).get("floodTolerance", 30))
    if mode == "none":
        return im, "skip"
    if mode in ("auto", "rembg"):
        try:
            return cutout.clean_alpha(cutout.rembg_cut(im, "birefnet-general"), 1), "rembg"
        except (SystemExit, Exception):  # noqa: BLE001
            if mode == "rembg":
                raise ProviderError("rembg 不可用")
    if preflight._corner_is_light(im):
        return cutout.clean_alpha(cutout.flood_cut(im, tolerance), 1), "flood"
    return im, "skip"


def _audit_args(cfg: dict, composition: str):
    qa = cfg.get("audit") or {}
    return SimpleNamespace(
        height_min=int(qa.get("heightMin", 48)),
        fill_min=float(qa.get("fillMin", 0.12)),
        fill_max=float(qa.get("fillMax", 0.99)),
        bottom_gap_max=float(qa.get("bottomGapMax", 0.16)),
        semi_max=float(qa.get("semiMax", 0.06)),
        composition=composition,
    )


def _source_image(store: Store, asset: dict, work: Path, provider) -> tuple[Path, str]:
    source = asset.get("source") or {}
    dst = work / (asset["id"] + ".src.png")
    if source.get("path"):
        local = local_file(store.root, source["path"])
        if local is None:
            raise ProviderError("找不到本地图片：" + str(source["path"]))
        with Image.open(local) as opened:
            opened.convert("RGBA").save(dst, "PNG")
        return dst, "import"
    if source.get("url"):
        with urllib.request.urlopen(source["url"], timeout=60) as resp:
            dst.write_bytes(resp.read())
        return dst, "import"
    if asset.get("prompt"):
        provider.generate(asset, dst)
        return dst, provider.name
    raise ProviderError("需要 source.path、source.url 或 prompt")


def _place(im: Image.Image, width: int, height: int, composition: str, keep: bool) -> Image.Image:
    if keep:
        scale = min(width / float(im.width), height / float(im.height))
        nw, nh = max(1, int(round(im.width * scale))), max(1, int(round(im.height * scale)))
        resized = im.resize((nw, nh), Image.LANCZOS)
        canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        canvas.alpha_composite(resized, ((width - nw) // 2, (height - nh) // 2))
        return canvas
    bb = im.getchannel("A").getbbox()
    if bb is None:
        raise ProviderError("图片全透明，没有主体")
    body = im.crop(bb)
    pad = 0.08
    scale = min(width * (1 - 2 * pad) / body.width, height * (1 - 2 * pad) / body.height)
    nw, nh = max(1, int(round(body.width * scale))), max(1, int(round(body.height * scale)))
    body = body.resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    y = height - nh if composition == "peek" else (height - nh) // 2
    canvas.alpha_composite(body, ((width - nw) // 2, y))
    return canvas


def _still_one(store: Store, asset: dict, cfg: dict, provider, work: Path) -> dict:
    aid = asset["id"]
    kind = asset.get("kind", "character")
    width, height = int(asset.get("width", 512)), int(asset.get("height", 512))
    composition = composition_of(asset)
    src, origin = _source_image(store, asset, work, provider)
    with Image.open(src) as opened:
        im = opened.convert("RGBA")
    cut_mode = "skip"
    if kind in TRANSPARENT and not _has_alpha(im):
        im, cut_mode = _cut(im, cfg)

    final = store.assets / (aid + ".webp")
    final.parent.mkdir(parents=True, exist_ok=True)
    repairs = []
    if kind == "background":
        im.resize((width, height), Image.LANCZOS).save(final, "WEBP", lossless=True, method=6)
        verdict, notes = "SKIP", []
    elif kind == "overlay":
        im.resize((width, height), Image.LANCZOS).save(final, "WEBP", lossless=True, method=6)
        info = audit.inspect(final)
        if not info["has_alpha"] or info["body_h"] == 0:
            verdict, notes = "FAIL", ["overlay 需要透明底和可见内容"]
        else:
            verdict, notes = "PASS", []
    else:
        if composition == "grounded" and not asset.get("keepCanvas"):
            tmp = work / (aid + ".cut.png")
            im.save(tmp, "PNG")
            standardize.standardize(tmp, work / "std", height=height, pad=0.06, fmt="webp", keep_canvas=False)
            shutil.copyfile(work / "std" / (aid + ".cut.webp"), final)
        else:
            _place(im, width, height, composition, bool(asset.get("keepCanvas"))).save(
                final, "WEBP", lossless=True, method=6)
        args = _audit_args(cfg, composition)
        verdict, notes = audit.judge(audit.inspect(final), args)
        if verdict == "FAIL":
            with Image.open(final) as opened:
                current = opened.convert("RGBA")
            if "no-alpha" in notes:
                current, mode = _cut(current, cfg)
                if mode != "skip":
                    repairs.append("已自动抠图")
            bb = current.getchannel("A").getbbox()
            if bb and composition == "grounded" and (current.height - bb[3]) / current.height > args.bottom_gap_max:
                current = preflight._ground(current)
                repairs.append("已把主体下移贴底")
            if repairs:
                current.save(final, "WEBP", lossless=True, method=6)
                verdict, notes = audit.judge(audit.inspect(final), args)

    with Image.open(final) as opened:
        canvas = list(opened.size)
    accepted = verdict != "FAIL"
    record = {
        "id": aid,
        "type": "image",
        "kind": kind,
        "file": rel(final, store.root),
        "size": canvas,
        "composition": composition,
        "origin": origin,
        "cutout": cut_mode,
        "audit": verdict,
        "notes": notes,
        "repairs": repairs,
        "accepted": accepted,
        "acceptance": "rejected" if not accepted else ("repaired" if repairs else "accepted"),
    }
    saved = store.save(record, overwrite=bool(asset.get("overwrite")))
    if saved["conflict"]:
        return {"id": aid, "released": False, "conflict": True, "record": saved["record"]}
    return {"id": aid, "released": accepted, "conflict": False, "record": record}


def run_stills(store: Store, payload: dict, cfg: dict, generator: str | None = None) -> dict:
    assets = payload.get("assets")
    if not isinstance(assets, list) or not assets:
        return {"ok": False, "status": "failed", "error": "assets 至少一项"}
    seen = set()
    for asset in assets:
        aid = asset.get("id") if isinstance(asset, dict) else None
        if not valid_id(aid) or aid in seen:
            return {"ok": False, "status": "failed", "error": "id 必须是不重复的小写短横线名称：" + str(aid)}
        if asset.get("kind", "character") not in KINDS:
            return {"ok": False, "status": "failed", "error": "未知 kind：" + str(asset.get("kind"))}
        seen.add(aid)
    provider = image_provider(cfg, generator)
    work = store.root / ".work" / str(payload.get("requestId") or "stills")
    work.mkdir(parents=True, exist_ok=True)
    results = []
    for asset in assets:
        try:
            results.append(_still_one(store, asset, cfg, provider, work))
        except Exception as exc:  # noqa: BLE001
            results.append({"id": asset["id"], "released": False, "error": str(exc)})
    released = [r["id"] for r in results if r.get("released")]
    blocked = [r["id"] for r in results if not r.get("released")]
    status = batch_status(released, blocked)
    return {"ok": status != "failed", "status": status, "released": released,
            "blocked": blocked, "results": results}


def _animation_source(store: Store, item: dict) -> tuple[Path, dict]:
    source = item.get("source") or {}
    if source.get("path"):
        local = local_file(store.root, source["path"])
        if local is None:
            raise ProviderError("找不到本地源图：" + str(source["path"]))
        return local, {}
    asset_id = source.get("asset")
    if asset_id:
        record = store.get(asset_id)
        if not record or record.get("type") != "image":
            raise ProviderError("找不到源静图：" + str(asset_id))
        path = store.root / record["file"]
        if not path.is_file():
            raise ProviderError("源静图文件不存在：" + str(path))
        return path, record
    raise ProviderError("需要 source.path 或 source.asset")


def _normalize(frames: list[Path]) -> None:
    sizes = []
    for path in frames:
        with Image.open(path) as opened:
            sizes.append(opened.size)
    if len(set(sizes)) <= 1:
        return
    w, h = max(s[0] for s in sizes), max(s[1] for s in sizes)
    for path in frames:
        with Image.open(path) as opened:
            im = opened.convert("RGBA")
        if im.size == (w, h):
            continue
        canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        canvas.alpha_composite(im, ((w - im.width) // 2, h - im.height))
        canvas.save(path, "PNG")


def _animate_one(store: Store, item: dict, cfg: dict, provider, work: Path) -> dict:
    aid = item["id"]
    src, record = _animation_source(store, item)
    composition = item.get("composition") or record.get("composition") or "grounded"
    accept_cfg = cfg.get("acceptance") or {}
    prepared = work / (aid + ".accepted.png")
    accepted = preflight.prepare(src, prepared,
                                 max_side=int(accept_cfg.get("maxSide", 512)),
                                 min_side=int(accept_cfg.get("minSide", 160)),
                                 composition=composition)
    if record.get("accepted") is False:
        accepted["notes"].append("源静图原先未通过质检，已重新验收")
    write_json(store.root / "qa" / (aid + ".json"), accepted)
    if not accepted["accepted"]:
        raise ProviderError("源图无法用于动画：" + "; ".join(accepted["notes"]))

    actions = item.get("actions") or []
    if not actions:
        raise ProviderError("actions 至少一项")
    fps = float(item.get("fps") or (cfg.get("animation") or {}).get("fps", 8))
    action_dirs, fps_map, loop_map = {}, {}, {}
    for act in actions:
        name = act.get("name")
        if not valid_id(name):
            raise ProviderError("动作名必须是小写短横线名称")
        count = int(act.get("frames") or 8)
        loop = bool(act.get("loop", True))
        last = prepared if loop or act.get("end") == "return" else None
        frames = provider.animate(prepared, work / aid / name, act.get("prompt") or "", count,
                                  last=last, seed=int(act.get("seed") or 7))
        if len(frames) != count:
            raise ProviderError("%s 产出 %d 帧，要求 %d 帧" % (name, len(frames), count))
        _normalize(frames)
        action_dirs[name] = frames
        fps_map[name] = fps
        loop_map[name] = loop

    out_dir = store.assets / "animations"
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = out_dir / aid
    quality = int((cfg.get("animation") or {}).get("quality", 90))
    rc = pack_atlas.pack_atlas(action_dirs, prefix, None, fps_map, loop_map, 0, 2, quality=quality)
    if rc != 0:
        raise ProviderError("图集打包失败")
    gifs = {}
    for name, frames in action_dirs.items():
        gif = out_dir / (aid + "-" + name + ".gif")
        save_gif(frames, gif, fps)
        gifs[name] = rel(gif, store.root)
    anim = {
        "id": aid,
        "type": "animation",
        "file": rel(prefix.with_suffix(".webp"), store.root),
        "atlas": rel(prefix.with_suffix(".json"), store.root),
        "gifs": gifs,
        "source": record.get("id") or str(src),
        "generator": provider.name,
        "composition": composition,
        "actions": {name: {"frames": len(files), "fps": fps, "loop": loop_map[name]}
                    for name, files in action_dirs.items()},
        "accepted": True,
        "acceptance": accepted["acceptance"],
        "repairs": accepted["repairs"],
    }
    saved = store.save(anim, overwrite=bool(item.get("overwrite")))
    if saved["conflict"]:
        return {"id": aid, "released": False, "conflict": True, "record": saved["record"]}
    return {"id": aid, "released": True, "conflict": False, "record": anim}


def run_animations(store: Store, payload: dict, cfg: dict, generator: str | None = None) -> dict:
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        return {"ok": False, "status": "failed", "error": "items 至少一项"}
    for item in items:
        if not isinstance(item, dict) or not valid_id(item.get("id")):
            return {"ok": False, "status": "failed", "error": "动画 id 不合法"}
    provider = video_provider(cfg, generator)
    work = store.root / ".work" / str(payload.get("requestId") or "animations")
    work.mkdir(parents=True, exist_ok=True)
    results = []
    for item in items:
        try:
            results.append(_animate_one(store, item, cfg, provider, work))
        except Exception as exc:  # noqa: BLE001
            results.append({"id": item["id"], "released": False, "error": str(exc)})
    released = [r["id"] for r in results if r.get("released")]
    blocked = [r["id"] for r in results if not r.get("released")]
    status = batch_status(released, blocked)
    return {"ok": status != "failed", "status": status, "released": released,
            "blocked": blocked, "results": results}
