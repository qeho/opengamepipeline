#!/usr/bin/env python
"""同族拼图：把一批素材按统一高度并排成一张对比图，用来做"成组定标"和目检。

为什么需要：单张看着都对，摆在一起才发现三阶高度不一致、朝向混乱、质感不齐。
先并排、再定标，是控制"同族比例"最省事的办法。

用法:
  python -m art2d.tools.contactsheet assets/ -o review/towers.png --height 220 --label
  python -m art2d.tools.contactsheet assets/ -o review/enemies.png --height 180 --on-bg "#ece1c8"
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

EXTS = {".png", ".webp"}


def find_font():
    for p in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(p).exists():
            return p
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", nargs="+", type=Path,
                    help="目录（收其中全部 png/webp）或若干图片文件；按传入顺序从左到右")
    ap.add_argument("-o", "--out", type=Path, required=True)
    ap.add_argument("--height", type=int, default=200, help="每格主体目标高")
    ap.add_argument("--gap", type=int, default=24)
    ap.add_argument("--label", action="store_true")
    ap.add_argument("--on-bg", default=None, help="铺底色，如 #ece1c8；默认棋盘格")
    args = ap.parse_args()

    files = []
    for s in args.src:
        if s.is_file():
            files.append(s)
        else:
            files.extend(sorted(p for p in s.rglob("*") if p.suffix.lower() in EXTS))
    seen, uniq = set(), []
    for f in files:
        k = str(f.resolve())
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    files = uniq
    if not files:
        print("没有输入图")
        return 2

    tiles, tw_max = [], 0
    for f in files:
        with Image.open(f) as src_im:      # 不 close 会在 Windows 上锁文件并抛 ResourceWarning
            im = src_im.convert("RGBA")
        s = args.height / im.height
        im = im.resize((max(1, int(im.width * s)), args.height), Image.LANCZOS)
        tiles.append((f.stem, im))
        tw_max = max(tw_max, im.width)

    font = None
    if args.label:
        fp = find_font()
        font = ImageFont.truetype(fp, 16) if fp else ImageFont.load_default()

    cell_w = tw_max + args.gap
    label_h = 24 if args.label else 0
    W = cell_w * len(tiles) + args.gap
    H = args.height + label_h + args.gap * 2

    sheet = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    d = ImageDraw.Draw(sheet)

    if args.on_bg:
        r = int(args.on_bg[1:3], 16); g = int(args.on_bg[3:5], 16); b = int(args.on_bg[5:7], 16)
        d.rectangle([0, 0, W, H], fill=(r, g, b, 255))
    else:
        s = 16
        for y in range(0, H, s):
            for x in range(0, W, s):
                if (x // s + y // s) % 2:
                    d.rectangle([x, y, x + s, y + s], fill=(235, 235, 235, 255))

    for i, (name, im) in enumerate(tiles):
        x = args.gap + i * cell_w + (tw_max - im.width) // 2
        y = args.gap + label_h
        sheet.alpha_composite(im, (x, y))
        if args.label:
            d.text((args.gap + i * cell_w + 4, args.gap), name, fill=(30, 36, 32, 255), font=font)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    sheet.convert("RGB").save(args.out, quality=92)
    print(f"{len(tiles)} 张 → {args.out} ({W}x{H})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
