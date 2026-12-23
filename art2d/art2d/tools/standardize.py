#!/usr/bin/env python
"""把"生成的图"标准化成"能直接进游戏的素材"：按主体裁切、统一高度、底部对齐、四周留白、写 meta。

这是整条生产线里最值钱的一步：显示尺寸不靠人定，靠这张图的实测比例反算。

用法:
  python -m art2d.tools.standardize raw/ -o assets/ --height 512 --pad 0.06
  python -m art2d.tools.standardize raw/ -o assets/ --height 512 --keep-canvas   # 只裁切不缩放
  python -m art2d.tools.standardize raw/tower.png -o assets/ --height 300 --name tower-l1

输出:
  assets/<id>.webp        透明底成品
  assets/meta.json        每张的实测画布、主体 bbox、ratio、bottom_gap
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image

EXTS = {".png", ".webp", ".jpg", ".jpeg"}


def body_bbox(im: Image.Image):
    return im.convert("RGBA").getchannel("A").getbbox()


def standardize(src: Path, dst_dir: Path, height: int | None, pad: float,
                fmt: str, keep_canvas: bool) -> dict:
    with Image.open(src) as src_im:
        im = src_im.convert("RGBA")
    bb = body_bbox(im)
    if bb is None:
        raise ValueError(f"{src.name}: 全透明，无法定主体")
    body = im.crop(bb)
    bw, bh = body.size

    pad_px = int(round(bh * pad))
    canvas = Image.new("RGBA", (bw + pad_px * 2, bh + pad_px * 2), (0, 0, 0, 0))
    canvas.paste(body, (pad_px, pad_px))

    if height and not keep_canvas:
        scale = height / canvas.height          # 只按高度定，宽度按比例走
        nw = max(1, int(round(canvas.width * scale)))
        canvas = canvas.resize((nw, max(1, int(round(height)))), Image.LANCZOS)

    dst_dir.mkdir(parents=True, exist_ok=True)
    out = dst_dir / f"{src.stem}.{fmt}"
    if fmt == "webp":
        canvas.save(out, "WEBP", lossless=True, method=6)
    else:
        canvas.save(out, "PNG", optimize=True)

    # 再次实测成品（缩放会带来 1px 级误差，meta 必须取成品值）
    bb2 = body_bbox(canvas)
    bw2, bh2 = bb2[2] - bb2[0], bb2[3] - bb2[1]
    return {
        "id": src.stem,
        "file": out.name,
        "canvas": [canvas.width, canvas.height],
        "body": [bw2, bh2],
        "bbox": list(bb2),
        "ratio": round(bw2 / bh2, 4),
        "bottom_gap": round((canvas.height - bb2[3]) / canvas.height, 4),
        "scale_from": [bw, bh],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("-o", "--out", type=Path, required=True)
    ap.add_argument("--height", type=int, default=None, help="成品画布目标高度（px）")
    ap.add_argument("--pad", type=float, default=0.06, help="四周透明留白，相对主体高")
    ap.add_argument("--format", choices=["webp", "png"], default="webp")
    ap.add_argument("--keep-canvas", action="store_true", help="不缩放，只裁切加留白")
    ap.add_argument("--name", help="单文件模式下的输出 id")
    args = ap.parse_args()

    files = [args.src] if args.src.is_file() else sorted(
        p for p in args.src.rglob("*") if p.suffix.lower() in EXTS
    )
    if not files:
        print(f"没有输入图: {args.src}")
        return 2

    metas, err = [], 0
    for f in files:
        try:
            metas.append(standardize(f, args.out, args.height, args.pad,
                                     args.format, args.keep_canvas))
        except Exception as e:                                  # noqa: BLE001
            print(f"[skip] {f.name}: {e}")
            err += 1

    if args.name and len(metas) == 1:
        metas[0]["id"] = args.name

    mf = args.out / "meta.json"
    mf.write_text(json.dumps(metas, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"{'id':<28}{'canvas':>12}{'body':>12}{'ratio':>8}{'b_gap':>8}")
    for m in metas:
        cw, ch = m['canvas']
        bw, bh = m['body']
        print(f"{m['id']:<28}{f'{cw}x{ch}':>12}"
              f"{f'{bw}x{bh}':>12}{m['ratio']:>8.3f}{m['bottom_gap']:>7.1%}")
    print(f"\n输出 {len(metas)} 张 → {args.out}；meta → {mf}；跳过 {err}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
