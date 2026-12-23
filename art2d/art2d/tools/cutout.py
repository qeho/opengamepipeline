#!/usr/bin/env python
"""抠图：模型出图（纯白/浅灰底）→ 透明底 png，并做去黑边与 1-2px 腐蚀。

依赖（可选）:
  pip install rembg onnxruntime
模型:
  birefnet-general（默认，边缘最稳）/ isnet-general-use / u2net

只用 Pillow 也能跑：--mode threshold 走白底阈值法，适合"纯白底 + 主体不含白"的图。
硬要求：阈值法不做保护，主体里的白色（白甲、白旗）会被吃掉，所以仅作应急。
主体本身大量纯白时（线稿角色、白衣、白纸）用 --mode flood：从四角洪水填充，
只清与边缘连通的背景，主体内部的白不动。

用法:
  python -m art2d.tools.cutout raw/ -o cut/ --model birefnet-general --erode 1
  python -m art2d.tools.cutout raw/a.png -o cut/ --mode threshold --threshold 245
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageFilter

EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def threshold_cut(im: Image.Image, th: int) -> Image.Image:
    im = im.convert("RGBA")
    px = im.load()
    w, h = im.size
    for y in range(h):
        for x in range(w):
            r, g, b, _ = px[x, y]
            if r >= th and g >= th and b >= th:
                px[x, y] = (0, 0, 0, 0)
    return im


def flood_cut(im: Image.Image, th: int) -> Image.Image:
    """从四角洪水填充，只清"与画面边缘连通的浅色背景"，主体内部的白原样保留。

    用于白底线稿这类图：主体大量纯白（鱼身、白衣、白纸），阈值法会把主体一起吃掉
    （实测某角色鱼身 253,250,254 与背景 255,253,255 只差 2，阈值法必毁）。
    线稿黑边把主体白与背景白隔断，填充只会停在边缘，不会漏进去。
    th 是 RGB 三通道差值之和的容差，白底噪声一般 10–20，取 30 够。
    """
    from PIL import ImageDraw
    im = im.convert("RGBA")
    w, h = im.size
    for seed in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        ImageDraw.floodfill(im, seed, (0, 0, 0, 0), thresh=th)
    return im


def rembg_cut(im: Image.Image, model: str) -> Image.Image:
    try:
        from rembg import new_session, remove
    except ImportError:
        raise SystemExit("未装 rembg：pip install rembg onnxruntime  (或改用 --mode threshold)")
    session = new_session(model)
    return remove(im, session=session).convert("RGBA")


def clean_alpha(im: Image.Image, erode: int) -> Image.Image:
    """alpha 腐蚀 + 清掉近零 alpha 的颜色，去掉发光黑边。"""
    r, g, b, a = im.split()
    for _ in range(max(0, erode)):
        a = a.filter(ImageFilter.MinFilter(3))
    px_a = a.load()
    px_c = im.load()
    w, h = im.size
    for y in range(h):
        for x in range(w):
            if px_a[x, y] < 16:
                cr, cg, cb, _ = px_c[x, y]
                px_c[x, y] = (cr, cg, cb, 0)
    return Image.merge("RGBA", (r, g, b, a))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("-o", "--out", type=Path, required=True)
    ap.add_argument("--mode", choices=["rembg", "threshold", "flood"], default="rembg")
    ap.add_argument("--model", default="birefnet-general")
    ap.add_argument("--erode", type=int, default=1)
    ap.add_argument("--threshold", type=int, default=245,
                    help="threshold 模式=白点阈值；flood 模式=三通道差之和的容差（建议 30）")
    args = ap.parse_args()

    files = [args.src] if args.src.is_file() else sorted(
        p for p in args.src.rglob("*") if p.suffix.lower() in EXTS
    )
    if not files:
        print("没有输入图")
        return 2
    args.out.mkdir(parents=True, exist_ok=True)

    for f in files:
        with Image.open(f) as src_im:
            im = src_im.convert("RGBA")
        if args.mode == "rembg":
            out = rembg_cut(im, args.model)
        elif args.mode == "flood":
            out = flood_cut(im, args.threshold)
        else:
            out = threshold_cut(im, args.threshold)
        out = clean_alpha(out, args.erode)
        dst = args.out / f"{f.stem}.png"
        out.save(dst)
        bb = out.getchannel("A").getbbox()
        print(f"{f.name:<32} → {dst.name}  body={bb}")
    print(f"\n共 {len(files)} 张 → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
