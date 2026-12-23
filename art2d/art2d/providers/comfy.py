"""ComfyUI 生成器。具体模型由工作流文件和配置里的绑定决定。"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from PIL import Image

from ..config import resolve_path
from ..media import find_tool, sample_frames, sample_indices
from ..tools import cutout
from ..tools.preflight import model_canvas
from ..workflow import apply_bindings, fill_placeholders, load_workflow
from .base import ImageProvider, ProviderError, VideoProvider


class ComfyClient:
    def __init__(self, url: str, timeout: int = 600, output_dir: str | None = None):
        self.url = url.rstrip("/")
        self.timeout = int(timeout)
        self.output_dir = Path(output_dir) if output_dir else None

    def _json(self, path: str, payload: dict | None = None) -> dict:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.url + path, data=data,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:800]
            raise ProviderError("ComfyUI 请求失败 %s：%s %s" % (path, exc, detail)) from exc
        except Exception as exc:  # noqa: BLE001
            raise ProviderError("ComfyUI 请求失败 %s：%s" % (path, exc)) from exc
        return json.loads(body.decode("utf-8")) if body else {}

    def available(self) -> bool:
        try:
            self._json("/system_stats")
            return True
        except ProviderError:
            return False

    def upload(self, path: Path) -> str:
        boundary = "----art2d" + uuid.uuid4().hex
        body = b""
        body += ("--" + boundary + "\r\n").encode()
        body += ('Content-Disposition: form-data; name="image"; filename="' + path.name + '"\r\n').encode()
        body += b"Content-Type: application/octet-stream\r\n\r\n" + path.read_bytes() + b"\r\n"
        body += ("--" + boundary + "\r\n").encode()
        body += b'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n'
        body += ("--" + boundary + "--\r\n").encode()
        req = urllib.request.Request(self.url + "/upload/image", data=body,
                                     headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))["name"]

    def run(self, graph: dict) -> dict:
        resp = self._json("/prompt", {"prompt": graph, "client_id": "art2d"})
        pid = resp.get("prompt_id")
        if not pid:
            raise ProviderError("ComfyUI 没有返回任务编号：" + json.dumps(resp)[:400])
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            entry = self._json("/history/" + pid).get(pid)
            if entry:
                status = entry.get("status") or {}
                if status.get("status_str") == "error":
                    raise ProviderError("ComfyUI 执行失败：" + json.dumps(status)[:800])
                if entry.get("outputs"):
                    return entry["outputs"]
            time.sleep(1.0)
        raise ProviderError("等待 ComfyUI 超时：" + pid)

    def download(self, item: dict, dst: Path) -> Path:
        query = urllib.parse.urlencode({
            "filename": item.get("filename", ""),
            "subfolder": item.get("subfolder", ""),
            "type": item.get("type", "output"),
        })
        dst.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(self.url + "/view?" + query, timeout=120) as resp:
            dst.write_bytes(resp.read())
        return dst


def _outputs(outputs: dict, keys: tuple) -> list[dict]:
    found = []
    for node in outputs.values():
        for key in keys:
            val = node.get(key)
            if isinstance(val, list):
                found.extend(v for v in val if isinstance(v, dict))
            elif isinstance(val, dict):
                found.append(val)
    return found


def _drop_last(graph: dict, section: dict) -> None:
    """没有尾帧时，断开尾帧节点及其引用。"""
    binding = (section.get("bindings") or {}).get("last") or {}
    last_id = str(binding.get("node") or "last")
    graph.pop(last_id, None)
    for node in graph.values():
        inputs = node.get("inputs") or {}
        for key, val in list(inputs.items()):
            linked = isinstance(val, list) and val and str(val[0]) == last_id
            if val is None or val == "{{last}}" or linked:
                inputs.pop(key)


def _prepare_graph(cfg: dict, section: dict, values: dict) -> dict:
    workflow = resolve_path(cfg, section.get("workflow"))
    if workflow is None or not workflow.is_file():
        raise ProviderError("找不到工作流：" + str(section.get("workflow")))
    cache = Path(cfg["_root"]) / ".cache" / "object_info.json"
    graph = load_workflow(workflow, section.get("url", "http://127.0.0.1:8188"), cache)
    graph = fill_placeholders(graph, values)
    try:
        apply_bindings(graph, section.get("bindings") or {}, values)
    except KeyError as exc:
        raise ProviderError(str(exc)) from exc
    for nid, extra in (section.get("overrides") or {}).items():
        node = graph.get(str(nid))
        if node is None:
            raise ProviderError("overrides 指向不存在的节点：" + str(nid))
        node.setdefault("inputs", {}).update(extra)
    return graph


class ComfyImage(ImageProvider):
    name = "comfy"

    def __init__(self, cfg: dict, section: dict):
        self.cfg = cfg
        self.section = section
        self.client = ComfyClient(section.get("url", "http://127.0.0.1:8188"),
                                  section.get("timeout", 600), section.get("outputDir"))

    def generate(self, spec: dict, out: Path) -> dict:
        values = {
            "prompt": spec.get("prompt") or "",
            "negative": spec.get("negative") or self.section.get("negative") or "",
            "width": int(spec.get("width") or 512),
            "height": int(spec.get("height") or 512),
            "seed": int(spec.get("seed") or 7),
        }
        values.update(self.section.get("params") or {})
        graph = _prepare_graph(self.cfg, self.section, values)
        outputs = self.client.run(graph)
        images = _outputs(outputs, ("images",))
        if not images:
            raise ProviderError("ComfyUI 没有输出图片")
        self.client.download(images[0], out)
        return {"provider": self.name}


class ComfyVideo(VideoProvider):
    name = "comfy"

    def __init__(self, cfg: dict, section: dict):
        self.cfg = cfg
        self.section = section
        self.client = ComfyClient(section.get("url", "http://127.0.0.1:8188"),
                                  section.get("timeout", 1800), section.get("outputDir"))

    def animate(self, first: Path, out_dir: Path, prompt: str, frames: int,
                last: Path | None = None, seed: int = 7) -> list[Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        multiple = int(self.section.get("sizeMultiple", 32))
        max_side = int((self.cfg.get("acceptance") or {}).get("maxSide", 512))
        with Image.open(first) as opened:
            canvas = model_canvas(opened.convert("RGBA"), max_side=max_side, multiple=multiple)
        first_in = out_dir / "first.png"
        canvas.save(first_in, "PNG")
        first_name = self.client.upload(first_in)
        last_name = None
        if last is not None:
            with Image.open(last) as opened:
                last_canvas = model_canvas(opened.convert("RGBA"), max_side=0, multiple=multiple)
            if last_canvas.size != canvas.size:
                last_canvas = last_canvas.resize(canvas.size, Image.LANCZOS)
            last_in = out_dir / "last.png"
            last_canvas.save(last_in, "PNG")
            last_name = self.client.upload(last_in)

        suffix = self.section.get("promptSuffix") or ""
        values = {
            "first": first_name,
            "last": last_name,
            "prompt": prompt + suffix,
            "negative": self.section.get("negative") or "",
            "width": canvas.width,
            "height": canvas.height,
            "length": int(self.section.get("length", max(17, frames * 3))),
            "seed": int(seed),
        }
        values.update(self.section.get("params") or {})
        graph = _prepare_graph(self.cfg, self.section, values)
        if last_name is None:
            _drop_last(graph, self.section)
        outputs = self.client.run(graph)
        video_items = _outputs(outputs, ("videos", "video", "gifs", "images"))
        video_items = [v for v in video_items if str(v.get("filename", "")).lower().endswith((".mp4", ".webm", ".mov"))]
        if not video_items:
            image_items = _outputs(outputs, ("images",))
            if image_items and all(str(v.get("filename", "")).lower().endswith((".png", ".webp")) for v in image_items):
                raw = []
                for i, item in enumerate(image_items):
                    raw.append(self.client.download(item, out_dir / "decoded" / ("%04d.png" % i)))
                picked = []
                frame_dir = out_dir / "frames"
                frame_dir.mkdir(parents=True, exist_ok=True)
                for i, idx in enumerate(sample_indices(len(raw), frames)):
                    dst = frame_dir / ("%04d.png" % i)
                    dst.write_bytes(raw[idx].read_bytes())
                    picked.append(dst)
                return self._finish(picked)
            raise ProviderError("ComfyUI 没有输出视频")
        motion = self.client.download(video_items[0], out_dir / "motion.mp4")
        tools = self.cfg.get("tools") or {}
        ffmpeg = find_tool(tools.get("ffmpeg"), "ffmpeg")
        picked = sample_frames(motion, out_dir / "frames", frames, ffmpeg)
        return self._finish(picked)

    def _finish(self, frames: list[Path]) -> list[Path]:
        if not self.section.get("cutout", True):
            return frames
        tolerance = int((self.cfg.get("cutout") or {}).get("floodTolerance", 30))
        for path in frames:
            with Image.open(path) as opened:
                im = cutout.clean_alpha(cutout.flood_cut(opened.convert("RGBA"), tolerance), 1)
            im.save(path, "PNG")
        return frames
