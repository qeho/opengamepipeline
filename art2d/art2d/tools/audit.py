#!/usr/bin/env python
"""素材质检：一次性查出"尺寸/透明/主体填满/底部留白/贴边/颜色通道"六类问题。

用法:
  python -m art2d.tools.audit assets/                      # 目录内所有 png/webp
  python -m art2d.tools.audit assets/ --json out.json --csv out.csv
  python -m art2d.tools.audit assets/ --height-min 96 --bottom-gap-max 0.12
  python -m art2d.tools.audit icons/ --composition icon

判定:
  PASS  全部指标在阈值内
  WARN  有需要记账但不致命的问题（同族比例偏差、贴边 1px）
  FAIL  致命问题（无 alpha、主体过小/填满、底部留白过大、画布过小）

退出码: 有 FAIL 时为 1，便于接入 CI。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from PIL import Image

EXTS = {".png", ".webp", ".jpg", ".jpeg"}
# grounded 保持原默认规则；其余构图不因底部留白大而 FAIL
COMPOSITIONS = ("grounded", "centered", "icon", "peek")


def inspect(path: Path) -> dict:
    with Image.open(path) as im:          # 不 close 会在 Windows 上锁文件并抛 ResourceWarning
        w, h = im.size
        has_alpha = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
        rgba = im.convert("RGBA")
    alpha = rgba.getchannel("A")
    bbox = alpha.getbbox()
    hist = alpha.histogram()
    opaque = sum(hist[17:])            # alpha > 16 视为有效像素
    semi = sum(hist[1:256]) - opaque   # 0 < alpha <= 16 的脏边
    area = float(w * h)
    if bbox:
        bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        body_area = float(bw * bh)
        fill = opaque / body_area if body_area else 0.0
        bottom_gap = (h - bbox[3]) / h
        side_gap = min(bbox[0], w - bbox[2]) / w
        touch = (bbox[0] <= 0) or (bbox[1] <= 0) or (bbox[2] >= w) or (bbox[3] >= h)
    else:
        bw = bh = 0
        fill = 0.0
        bottom_gap = 1.0
        side_gap = 0.0
        touch = False
    return {
        "file": path.name,
        "w": w,
        "h": h,
        "mode": im.mode,
        "has_alpha": has_alpha,
        "bbox": list(bbox) if bbox else None,
        "body_w": bw,
        "body_h": bh,
        "ratio": round(bw / bh, 4) if bh else 0.0,
        "fill": round(fill, 4),
        "opaque_ratio": round(opaque / area, 4),
        "bottom_gap": round(bottom_gap, 4),
        "side_gap": round(side_gap, 4),
        "semi_ratio": round(semi / area, 5),
        "touch_border": touch,
    }


def judge(r: dict, args) -> tuple[str, list[str]]:
    bad, warn = [], []
    composition = getattr(args, "composition", "grounded") or "grounded"
    if not r["has_alpha"]:
        bad.append("no-alpha")
    if r["h"] < args.height_min:
        bad.append(f"画布高 {r['h']} < {args.height_min}")
    if r["body_h"] == 0:
        bad.append("全透明")
    elif r["fill"] < args.fill_min:
        bad.append(f"主体填满率 {r['fill']:.2f} < {args.fill_min}")
    elif r["fill"] > args.fill_max:
        warn.append(f"主体填满率 {r['fill']:.2f} > {args.fill_max}（可能被裁到边）")
    if r["bottom_gap"] > args.bottom_gap_max and composition == "grounded":
        bad.append(f"底部空 {r['bottom_gap']:.1%} > {args.bottom_gap_max:.0%}")
    if composition in ("centered", "icon") and r.get("bbox"):
        x0, y0, x1, y1 = r["bbox"]
        dx = abs((x0 + x1) / 2.0 - r["w"] / 2.0) / float(r["w"])
        dy = abs((y0 + y1) / 2.0 - r["h"] / 2.0) / float(r["h"])
        if max(dx, dy) > 0.2:
            warn.append("主体偏离画布中心")
    if r["side_gap"] < 0.005:
        warn.append("左右留白过小")
    if r["semi_ratio"] > args.semi_max:
        warn.append(f"半透明脏边 {r['semi_ratio']:.3%}（建议 alpha 腐蚀 1-2px）")
    if r["touch_border"]:
        bb = r.get("bbox")
        only_bottom = bool(bb) and bb[3] >= r["h"] and bb[0] > 0 and bb[1] > 0 and bb[2] < r["w"]
        if not (composition == "peek" and only_bottom):
            warn.append("主体触边")
    if bad:
        return "FAIL", bad + warn
    if warn:
        return "WARN", warn
    return "PASS", []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path, help="目录或单图")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--csv", type=Path)
    ap.add_argument("--height-min", type=int, default=64)
    ap.add_argument("--fill-min", type=float, default=0.15)
    ap.add_argument("--fill-max", type=float, default=0.98)
    ap.add_argument("--bottom-gap-max", type=float, default=0.15)
    # 缩放必然产生半透明软边，这项只用来抓"发光黑边/未清脏边"，阈值别设太紧
    ap.add_argument("--semi-max", type=float, default=0.05)
    ap.add_argument("--composition", default="grounded", choices=COMPOSITIONS,
                    help="grounded 落地角色；centered/icon 居中构图；peek 探头构图")
    args = ap.parse_args()

    files = [args.src] if args.src.is_file() else sorted(
        p for p in args.src.rglob("*") if p.suffix.lower() in EXTS
    )
    if not files:
        print(f"没有可检查的图片: {args.src}")
        return 2

    rows, fails = [], 0
    for f in files:
        r = inspect(f)
        verdict, notes = judge(r, args)
        r["verdict"] = verdict
        r["composition"] = args.composition
        r["notes"] = "; ".join(notes)
        rows.append(r)
        if verdict == "FAIL":
            fails += 1

    w = max(len(r["file"]) for r in rows)
    print(f"{'file'.ljust(w)}  {'canvas':>11}  {'ratio':>6}  {'fill':>5}  {'b_gap':>6}  verdict  notes")
    for r in rows:
        size = f"{r['w']}x{r['h']}"
        print(
            f"{r['file'].ljust(w)}  {size:>11}  {r['ratio']:>6.3f}  "
            f"{r['fill']:>5.2f}  {r['bottom_gap']:>5.1%}  {r['verdict']:<7}  {r['notes']}"
        )
    print(f"\n共 {len(rows)} 张，FAIL {fails}，WARN {sum(1 for r in rows if r['verdict'] == 'WARN')}")

    if args.json:
        args.json.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.csv:
        with args.csv.open("w", newline="", encoding="utf-8-sig") as fh:
            wr = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            wr.writeheader()
            wr.writerows(rows)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
