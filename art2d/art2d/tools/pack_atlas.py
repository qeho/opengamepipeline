#!/usr/bin/env python
"""帧序列 → 图集 + texturepacker json，并自动算出与 poster 对齐的 offset。

用途：把"程序化/逐帧/视频抽帧"得到的单帧 png，打包成引擎能直接播的图集。
关键点：offset 不是手填的，而是按"动作帧脚底中心 = poster 脚底中心"反算的，
换 poster 后重跑一次即可，不会出现动画整体陷进地里或飘在空中。

目录约定:
  frames/
    walk/    0001.png 0002.png ...
    attack/  0001.png ...

用法:
  python -m art2d.tools.pack_atlas frames/ -o out/enemy-trooper --poster raw/trooper.png
  python -m art2d.tools.pack_atlas frames/ -o out/enemy-trooper --poster-size 300x360
  python -m art2d.tools.pack_atlas frames/ -o out/x --poster p.png --fps walk=8 --fps attack=10
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from PIL import Image

EXTS = {".png", ".webp"}


def cell_size(frames):
    """所有帧统一到一个单元尺寸：取主体最大宽高，保证帧间不跳。"""
    w = h = 0
    for f in frames:
        with Image.open(f) as im:
            bb = im.convert("RGBA").getchannel("A").getbbox()
        if bb:
            w = max(w, bb[2] - bb[0])
            h = max(h, bb[3] - bb[1])
    return w, h


def pack_atlas(actions, out_prefix, poster_size, fps_map, loop_map, cols, pad,
              quality=90, alpha_quality=100):
    """输出 texturepacker 运行时能直接吃的 TexturePacker 风格图集。

    与 cell 格式的区别：不居中重排，而是保留每帧在**原画布**中的真实位置
    （spriteSourceSize），因此要求所有帧同画布尺寸；引擎按 sourceSize 缩放整帧，
    脚底/枢轴自动对齐，不需要 offset。

    编码默认有损 quality=90 + alpha_quality=100：实测 8 帧 768×864 从 1.25 MB 降到
    0.26 MB（20%），RGB 平均误差 1.52/255，alpha 零误差。alpha 单独给满，是因为描边
    与半透明边缘比色差更容易被看出来。
    quality<=0 走无损（校验、比对时用）。
    """
    frames = []
    sizes = set()
    for name, fs in actions.items():
        for f in fs:
            with Image.open(f) as src_im:
                im = src_im.convert("RGBA")
            sizes.add(im.size)
            frames.append((name, f, im))
    if len(sizes) > 1:
        msg = "texturepacker 格式要求所有帧同画布尺寸，实测 " + str(sorted(sizes))
        msg += "；先补齐画布（不要紧裁）"
        raise SystemExit(msg)

    SW, SH = frames[0][2].size
    n = len(frames)
    cols = cols or max(1, int(math.ceil(math.sqrt(n))))
    rows = int(math.ceil(n / cols))
    W = cols * (SW + pad) + pad
    H = rows * (SH + pad) + pad

    sheet = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    frame_meta, anims, counts = {}, {}, {}
    for idx, (name, src, im) in enumerate(frames):
        r, c = divmod(idx, cols)
        cell_x = pad + c * (SW + pad)
        cell_y = pad + r * (SH + pad)
        bb = im.getchannel("A").getbbox()
        if not bb:
            raise SystemExit("帧全透明：" + str(src))
        body = im.crop(bb)
        px = cell_x + bb[0]
        py = cell_y + bb[1]
        sheet.alpha_composite(body, (px, py))
        key = name + "_" + str(counts.get(name, 0)).zfill(3)
        counts[name] = counts.get(name, 0) + 1
        frame_meta[key] = {
            "frame": {"x": px, "y": py, "w": body.width, "h": body.height},
            "rotated": False,
            "trimmed": True,
            "spriteSourceSize": {"x": bb[0], "y": bb[1], "w": body.width, "h": body.height},
            "sourceSize": {"w": SW, "h": SH},
        }
        anims.setdefault(name, []).append(key)

    actions_meta = []
    for name, keys in anims.items():
        fps = fps_map.get(name, 8)
        actions_meta.append({
            "id": name,
            "fps": round(float(fps), 6),
            "loop": loop_map.get(name, name in ("walk", "idle", "run")),
            "frameCount": len(keys),
            "duration": round(len(keys) / float(fps), 6),
        })

    scale = "1"
    PW = PH = None
    if poster_size:
        PW, PH = (int(v) for v in str(poster_size).lower().split("x"))
        scale = format(PH / float(SH), ".10f").rstrip("0").rstrip(".") or "1"

    out_prefix.parent.mkdir(parents=True, exist_ok=True)
    image_name = out_prefix.with_suffix(".webp").name
    if quality and quality > 0:
        sheet.save(out_prefix.with_suffix(".webp"), "WEBP", quality=int(quality),
                   alpha_quality=int(alpha_quality), method=6)
    else:
        sheet.save(out_prefix.with_suffix(".webp"), "WEBP", lossless=True, method=6)
    doc = {
        "frames": frame_meta,
        "animations": anims,
        "meta": {
            "app": "art2d/pack_atlas",
            "version": "1.0",
            "image": image_name,
            "format": "RGBA8888",
            "size": {"w": W, "h": H},
            "scale": scale,
            "atlasScale": 1,
            "posterCanvas": {"w": PW, "h": PH} if PW else None,
            "actions": actions_meta,
        },
    }
    out_prefix.with_suffix(".json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("texturepacker 图集 " + str(W) + "x" + str(H) + "，cell " + str(SW) + "x" + str(SH)
          + "，帧 " + str(len(frame_meta)) + "，scale " + scale)
    for a in actions_meta:
        print("  " + a["id"].ljust(8) + " frames=" + str(a["frameCount"])
              + " fps=" + str(a["fps"]) + " loop=" + str(a["loop"]))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path, help="帧目录（子目录 = 动作）")
    ap.add_argument("--format", choices=["cell", "texturepacker"], default="cell",
                    help="cell=自用网格：cell；texturepacker=运行时图集：TexturePacker 风格")
    ap.add_argument("--loop", action="append", default=[], help="walk=true，texturepacker 用")
    ap.add_argument("--duration", action="append", default=[],
                    help="保留位：walk=1.0；默认按 帧数/fps 计算")
    ap.add_argument("-o", "--out", type=Path, required=True, help="输出前缀，不带扩展名")
    ap.add_argument("--poster", type=Path, help="poster 图，用于算 offset")
    ap.add_argument("--poster-size", help="没有 poster 文件时直接给 WxH")
    ap.add_argument("--fps", action="append", default=[], help="walk=8，每个动作一档")
    ap.add_argument("--cols", type=int, default=0, help="图集列数，默认按帧数开方")
    ap.add_argument("--pad", type=int, default=2, help="帧间距")
    ap.add_argument("--quality", type=int, default=90,
                    help="webp 有损质量；0 = 无损（比对/校验时用）")
    ap.add_argument("--alpha-quality", type=int, default=100,
                    help="alpha 通道质量，默认给满，避免描边发毛")
    args = ap.parse_args()

    actions = {}
    for d in sorted(p for p in args.src.iterdir() if p.is_dir()):
        fs = sorted(p for p in d.iterdir() if p.suffix.lower() in EXTS)
        if fs:
            actions[d.name] = fs
    if not actions:
        print(f"{args.src} 下没有动作子目录")
        return 2

    fps = {a.split("=")[0]: float(a.split("=")[1]) for a in args.fps}

    if args.format == "texturepacker":
        loop_map = {}
        for item in args.loop:
            k, v = item.split("=", 1)
            loop_map[k] = v.lower() in ("1", "true", "yes", "on")
        return pack_atlas(actions, args.out, args.poster_size, fps, loop_map, args.cols, args.pad,
                         quality=args.quality, alpha_quality=args.alpha_quality)

    all_frames = [f for fs in actions.values() for f in fs]
    cw, ch = cell_size(all_frames)
    if cw == 0 or ch == 0:
        print("帧全透明，无法打包")
        return 2

    n = len(all_frames)
    cols = args.cols or max(1, int(math.ceil(math.sqrt(n))))
    rows = int(math.ceil(n / cols))
    W = cols * (cw + args.pad) + args.pad
    H = rows * (ch + args.pad) + args.pad

    sheet = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    frames_meta, anims = {}, {}
    idx = 0
    for name, fs in actions.items():
        names, durations = [], []
        for f in fs:
            r, c = divmod(idx, cols)
            x = args.pad + c * (cw + args.pad)
            y = args.pad + r * (ch + args.pad)
            with Image.open(f) as src_im:
                im = src_im.convert("RGBA")
            bb = im.getchannel("A").getbbox()
            body = im.crop(bb) if bb else im
            # 底部居中放进单元，保证帧间脚底在同一水平线
            px = x + (cw - body.width) // 2
            py = y + (ch - body.height)
            sheet.alpha_composite(body, (px, py))
            key = f"{name}_{len(names)}"
            frames_meta[key] = {
                "frame": {"x": px, "y": py, "w": body.width, "h": body.height},
                "rotated": False,
                "trimmed": True,
                "spriteSourceSize": {"x": 0, "y": 0, "w": body.width, "h": body.height},
                "sourceSize": {"w": cw, "h": ch},
                "duration": int(round(1000 / fps.get(name, 8))),
            }
            names.append(key)
            idx += 1

        # offset：让帧单元底部中心落在 poster 主体底部中心
        if args.poster:
            with Image.open(args.poster) as src_im:
                pim = src_im.convert("RGBA")
            pbb = pim.getchannel("A").getbbox()
            PW, PH = pim.width, pim.height
            pcx = (pbb[0] + pbb[2]) / 2
            pbottom = pbb[3]
        elif args.poster_size:
            PW, PH = (int(v) for v in args.poster_size.lower().split("x"))
            pcx, pbottom = PW / 2, PH
        else:
            PW = PH = None

        offset = [0.0, 0.0]
        if PW is not None:
            offset = [round(pcx - cw / 2, 4), round(pbottom - ch, 4)]

        anims[name] = {
            "frames": names,
            "loop": name in ("walk", "idle", "run"),
            "offset": offset,
        }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.quality and args.quality > 0:
        sheet.save(args.out.with_suffix(".webp"), "WEBP", quality=int(args.quality),
                   alpha_quality=int(args.alpha_quality), method=6)
    else:
        sheet.save(args.out.with_suffix(".webp"), "WEBP", lossless=True, method=6)
    doc = {
        "meta": {
            "app": "art2d/pack_atlas",
            "image": args.out.with_suffix(".webp").name,
            "size": {"w": W, "h": H},
            "scale": 1,
            "cell": {"w": cw, "h": ch},
            "posterCanvas": {"w": PW, "h": PH} if PW else None,
            "posterStartAligned": PW is not None,
        },
        "frames": frames_meta,
        "animations": anims,
    }
    args.out.with_suffix(".json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"图集 {W}x{H}，{len(frames_meta)} 帧，动作 {list(anims)}")
    for k, v in anims.items():
        print(f"  {k:<8} frames={len(v['frames'])} loop={v['loop']} offset={v['offset']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
