#!/usr/bin/env python
"""进入动画前的源图验收：能自动处理的先处理，只有修不好才拒绝。

用法:
  python -m art2d.tools.preflight src.png -o .tmp/preflight/src.png
  python -m art2d.tools.preflight src.png -o out.png --max-side 512 --composition icon

自动处理:
  1. 长边超过 --max-side（默认 512）时等比例缩小
  2. 长边过小时等比例放大到可用尺寸
  3. 没有透明底且边缘是浅色平涂背景时，从边缘抠掉背景
  4. 主体贴边时补透明留白
  5. 落地构图底部留白过大时，把主体下移贴底

结论:
  accepted  原图可直接用
  repaired  自动处理后可用
  rejected  无法打开、全空或没有主体
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from . import audit as audit_mod
from . import cutout as cut_mod

DEFAULT_MAX_SIDE = 512
DEFAULT_MIN_SIDE = 160
COMPOSITIONS = ("grounded", "centered", "icon", "peek")


def default_composition(asset_type: str | None) -> str:
    if asset_type == "ui":
        return "icon"
    if asset_type == "vfx":
        return "centered"
    return "grounded"


def _has_alpha(im: Image.Image) -> bool:
    return im.getchannel("A").getextrema()[0] < 250


def _corner_is_light(im: Image.Image) -> bool:
    """四角都是浅色，才认为可以按边缘洪水填充抠背景。"""
    w, h = im.size
    px = im.load()
    corners = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
    for xy in corners:
        r, g, b, a = px[xy]
        if a < 250 or min(r, g, b) < 225:
            return False
    return True


def _resize_long_side(im: Image.Image, target: int) -> Image.Image:
    w, h = im.size
    scale = target / float(max(w, h))
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    return im.resize((nw, nh), Image.LANCZOS)


def _pad(im: Image.Image, ratio: float = 0.08) -> Image.Image:
    w, h = im.size
    px = max(2, int(round(max(w, h) * ratio)))
    canvas = Image.new("RGBA", (w + px * 2, h + px * 2), (0, 0, 0, 0))
    canvas.alpha_composite(im, (px, px))
    return canvas


def _ground(im: Image.Image, gap_ratio: float = 0.06) -> Image.Image:
    """落地构图：把主体下移，底部只留少量空隙。"""
    bb = im.getchannel("A").getbbox()
    if not bb:
        return im
    body = im.crop(bb)
    w, h = im.size
    gap = max(1, int(round(h * gap_ratio)))
    y = max(0, h - gap - body.height)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas.alpha_composite(body, (bb[0], y))
    return canvas


def _cut_background(im: Image.Image) -> tuple[Image.Image, str]:
    try:
        return cut_mod.clean_alpha(cut_mod.rembg_cut(im, "birefnet-general"), 1), "rembg"
    except (SystemExit, Exception):  # noqa: BLE001 - rembg 不可用时退回边缘抠图
        pass
    if _corner_is_light(im):
        return cut_mod.clean_alpha(cut_mod.flood_cut(im, 30), 1), "flood"
    return im, "skip"


def prepare(src: Path, dst: Path, max_side: int = DEFAULT_MAX_SIDE,
            min_side: int = DEFAULT_MIN_SIDE, composition: str = "grounded") -> dict:
    """验收并整理一张源图。返回验收记录，整理后的图写到 dst。"""
    src, dst = Path(src), Path(dst)
    repairs: list[str] = []
    notes: list[str] = []
    record = {
        "source": str(src),
        "output": str(dst),
        "composition": composition,
        "maxSide": int(max_side),
        "acceptance": "rejected",
        "accepted": False,
        "repairs": repairs,
        "notes": notes,
        "visual": "pending",
    }
    try:
        with Image.open(src) as opened:
            im = opened.convert("RGBA")
    except Exception as exc:  # noqa: BLE001
        notes.append("无法打开源图：" + type(exc).__name__)
        return record

    record["original"] = [im.width, im.height]

    # 1. 尺寸：过大等比例缩小，过小等比例放大
    long_side = max(im.size)
    if max_side > 0 and long_side > max_side:
        before = list(im.size)
        im = _resize_long_side(im, max_side)
        repairs.append("长边 %d > %d，等比例缩小 %dx%d -> %dx%d" % (
            long_side, max_side, before[0], before[1], im.width, im.height))
    elif min_side > 0 and long_side < min_side:
        before = list(im.size)
        im = _resize_long_side(im, min_side)
        repairs.append("长边 %d < %d，等比例放大 %dx%d -> %dx%d" % (
            long_side, min_side, before[0], before[1], im.width, im.height))

    # 2. 透明底
    if not _has_alpha(im):
        cut, mode = _cut_background(im)
        if mode != "skip" and _has_alpha(cut) and cut.getchannel("A").getbbox():
            im = cut
            repairs.append("源图没有透明底，已自动抠图（%s）" % mode)
        else:
            notes.append("源图没有透明底，背景不是浅色平涂，保留原背景继续")

    bb = im.getchannel("A").getbbox()
    if bb is None:
        notes.append("源图全透明，没有主体")
        return record

    # 3. 贴边补留白。peek 构图允许底部贴边
    w, h = im.size
    touch_side = bb[0] <= 0 or bb[1] <= 0 or bb[2] >= w
    touch_bottom = bb[3] >= h
    if touch_side or (touch_bottom and composition != "peek"):
        im = _pad(im)
        repairs.append("主体贴边，已补透明留白")
        # 补留白后可能又超过上限
        if max_side > 0 and max(im.size) > max_side:
            im = _resize_long_side(im, max_side)
            repairs.append("补留白后长边超限，再次等比例缩小到 %dx%d" % im.size)

    # 4. 落地构图底部留白过大
    bb = im.getchannel("A").getbbox()
    if composition == "grounded" and bb:
        gap = (im.height - bb[3]) / float(im.height)
        if gap > 0.15:
            im = _ground(im)
            repairs.append("落地构图底部留白 %.0f%%，已把主体下移贴底" % (gap * 100))

    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, "PNG")

    metrics = audit_mod.inspect(dst)
    args = SimpleNamespace(height_min=48, fill_min=0.12, fill_max=0.99,
                           bottom_gap_max=0.16, semi_max=0.06, composition=composition)
    verdict, audit_notes = audit_mod.judge(metrics, args)
    record["canvas"] = [im.width, im.height]
    record["audit"] = verdict
    notes.extend(audit_notes)

    if metrics["body_h"] == 0:
        notes.append("处理后没有主体")
        return record
    if verdict == "FAIL" and not metrics["has_alpha"]:
        # 保留不透明背景时，动画仍可用这张图当首帧
        notes.append("保留不透明背景，作为动画首帧继续使用")
    elif verdict == "FAIL":
        notes.append("几何指标仍有 FAIL，已记录；源图仍可作为动画首帧")

    record["acceptance"] = "repaired" if repairs else "accepted"
    record["accepted"] = True
    return record


def model_canvas(im: Image.Image, max_side: int = DEFAULT_MAX_SIDE, multiple: int = 32) -> Image.Image:
    """合成到白底，并把宽高补到 multiple 的倍数。只用于送给生成模型，不改验收成品。"""
    im = im.convert("RGBA")
    if max_side > 0 and max(im.size) > max_side:
        im = _resize_long_side(im, max_side)
    w, h = im.size
    step = max(1, int(multiple))
    cw = max(step, ((w + step - 1) // step) * step)
    ch = max(step, ((h + step - 1) // step) * step)
    canvas = Image.new("RGBA", (cw, ch), (255, 255, 255, 255))
    canvas.alpha_composite(im, ((cw - w) // 2, (ch - h) // 2))
    return canvas.convert("RGB")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("-o", "--out", type=Path, required=True)
    ap.add_argument("--max-side", type=int, default=DEFAULT_MAX_SIDE)
    ap.add_argument("--min-side", type=int, default=DEFAULT_MIN_SIDE)
    ap.add_argument("--composition", default="grounded", choices=COMPOSITIONS)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    rec = prepare(args.src, args.out, args.max_side, args.min_side, args.composition)
    text = json.dumps(rec, ensure_ascii=False, indent=2)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if rec["accepted"] else 1


if __name__ == "__main__":
    sys.exit(main())
