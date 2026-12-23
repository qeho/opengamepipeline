"""ffmpeg 抽帧和 GIF 预览。"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image


def find_tool(configured: str | None, name: str) -> str:
    if configured:
        found = shutil.which(configured)
        if found:
            return found
        if Path(configured).is_file():
            return str(Path(configured))
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError("找不到 %s。请安装后加入 PATH，或在配置 tools.%s 里指定路径" % (name, name))


def sample_indices(total: int, count: int) -> list[int]:
    """在 total 帧里均匀取 count 个下标，包含首帧和尾帧。"""
    if total <= 0 or count <= 0:
        return []
    if count == 1:
        return [0]
    return [int(round(i * (total - 1) / float(count - 1))) for i in range(count)]


def sample_frames(video: Path, out_dir: Path, count: int, ffmpeg: str) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.png"):
        old.unlink()
    tmp = Path(tempfile.mkdtemp(prefix="art2d_"))
    try:
        proc = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(video), str(tmp / "%05d.png")],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError("抽帧失败：" + proc.stderr[-500:])
        decoded = sorted(tmp.glob("*.png"))
        if not decoded:
            raise RuntimeError("视频里没有可用帧：" + str(video))
        out = []
        for i, idx in enumerate(sample_indices(len(decoded), int(count))):
            dst = out_dir / ("%04d.png" % i)
            shutil.copyfile(decoded[idx], dst)
            out.append(dst)
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def save_gif(frames: list[Path], dst: Path, fps: float = 8.0) -> None:
    images = []
    for path in frames:
        with Image.open(path) as opened:
            im = opened.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        images.append(bg.convert("P", palette=Image.ADAPTIVE, colors=64))
    if not images:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    duration = max(20, int(round(1000.0 / max(fps, 1.0))))
    images[0].save(dst, save_all=True, append_images=images[1:], duration=duration, loop=0, disposal=2)
