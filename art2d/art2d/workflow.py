"""把 ComfyUI 的 UI 工作流（带 nodes/links 的画布格式）转换成 API 格式。

为什么需要：ComfyUI 的 `/prompt` 接口只吃 API 格式（{nodeId: {class_type, inputs}}），
而从工作流界面「另存」下来的是画布格式（有位置、有 links 数组）。
从 ComfyUI 界面保存的工作流通常是画布格式，提交前需要转换。

转换靠 `/object_info` 拿每个节点的输入声明顺序，把 widgets_values 顺序填回命名输入，
再把 link 换成 ["<上游节点id>", <输出槽>]。

几个必须处理的坑：
- Note / MarkdownNote 是纯文本节点，没有输出，必须跳过
- Reroute 是透明中继，要顺着它继续往上游找
- PrimitiveNode 是给控件喂值的伪节点，它的值是字面量
- seed 类控件后面常跟一个 control_after_generate（fixed/randomize/increment/decrement），
  它不占命名输入，必须在顺序填充时跳过，否则后面所有参数整体错位
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

SKIP_TYPES = {"Note", "MarkdownNote", "Reroute", "PrimitiveNode"}
CONTROL_VALUES = {"fixed", "randomize", "increment", "decrement"}
WIDGET_TYPES = {"INT", "FLOAT", "STRING", "BOOLEAN", "COMBO"}


def load_object_info(base: str, cache: Path | None = None) -> dict:
    if cache and cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    with urllib.request.urlopen(base.rstrip("/") + "/object_info", timeout=60) as resp:
        info = json.loads(resp.read().decode("utf-8"))
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return info


def _is_widget(spec) -> bool:
    typ = spec[0] if isinstance(spec, (list, tuple)) and spec else spec
    if isinstance(typ, list):
        return True
    return typ in WIDGET_TYPES


def _widget_order(node_info: dict) -> list:
    out = []
    for sect in ("required", "optional"):
        for name, spec in (node_info.get("input", {}).get(sect) or {}).items():
            if _is_widget(spec):
                out.append(name)
    return out


def ui_to_api(ui: dict, object_info: dict) -> tuple:
    """返回 (api_prompt, report)。report 记录跳过与未识别的部分，便于排查。"""
    links = {}
    for l in ui.get("links") or []:
        # [link_id, origin_node, origin_slot, target_node, target_slot, type]
        links[l[0]] = (str(l[1]), int(l[2]))

    nodes = {str(n["id"]): n for n in ui.get("nodes") or []}
    api, skipped, unknown = {}, [], []

    def resolve(link_id, depth=0):
        """顺着 Reroute / PrimitiveNode 找到真正的来源，返回 [id, slot] 或字面量。"""
        if depth > 8 or link_id not in links:
            return None
        src_id, slot = links[link_id]
        src = nodes.get(src_id)
        if src is None:
            return None
        t = src.get("type")
        if t == "Reroute":
            upstream = (src.get("inputs") or [{}])[0].get("link")
            return resolve(upstream, depth + 1) if upstream is not None else None
        if t == "PrimitiveNode":
            vals = src.get("widgets_values") or []
            return vals[0] if vals else None
        return [src_id, slot]

    for nid, n in nodes.items():
        t = n.get("type")
        if t in SKIP_TYPES:
            skipped.append(nid + ":" + str(t))
            continue
        if t not in object_info:
            unknown.append(nid + ":" + str(t))
            continue

        info = object_info[t]
        order = _widget_order(info)
        vals = list(n.get("widgets_values") or [])
        # widget 值里可能夹着 control_after_generate 之类的字符串，先剔掉
        cleaned = []
        for v in vals:
            if isinstance(v, str) and v in CONTROL_VALUES:
                continue
            cleaned.append(v)

        inputs = {}
        for i, name in enumerate(order):
            if i < len(cleaned):
                inputs[name] = cleaned[i]

        for inp in n.get("inputs") or []:
            name, link = inp.get("name"), inp.get("link")
            if link is None:
                continue
            got = resolve(link)
            if got is None:
                continue
            inputs[name] = got

        api[nid] = {"class_type": t, "inputs": inputs}

    report = {"nodes": len(api), "skipped": skipped, "unknown": unknown}
    return api, report


# ---- 参数注入 -------------------------------------------------------------

def fill_placeholders(node, values: dict):
    """替换 {{name}} 占位符。整段就是占位符时保留原类型。"""
    if isinstance(node, dict):
        return {k: fill_placeholders(v, values) for k, v in node.items()}
    if isinstance(node, list):
        return [fill_placeholders(v, values) for v in node]
    if isinstance(node, str):
        if node.startswith("{{") and node.endswith("}}"):
            key = node[2:-2].strip()
            if key in values:
                return values[key]
        out = node
        for key, val in values.items():
            if val is None:
                continue
            out = out.replace("{{" + key + "}}", str(val))
        return out
    return node


def apply_bindings(api: dict, bindings: dict, values: dict) -> list:
    """按配置把参数写进指定节点。

    bindings 形如 {"prompt": {"node": "6", "input": "text"}}。
    值为 None 且 binding.drop 为 true 时，删掉这个输入。
    """
    touched = []
    for key, spec in (bindings or {}).items():
        if key not in values:
            continue
        specs = spec if isinstance(spec, list) else [spec]
        for item in specs:
            nid = str(item.get("node", ""))
            field = item.get("input")
            node = api.get(nid)
            if node is None or not field:
                raise KeyError("工作流里没有绑定的节点输入：%s.%s" % (nid, field))
            inputs = node.setdefault("inputs", {})
            value = values[key]
            if value is None:
                if item.get("drop"):
                    inputs.pop(field, None)
                    touched.append(nid + "." + field)
                continue
            inputs[field] = value
            touched.append(nid + "." + field)
    return touched


def load_workflow(path: Path, base: str, cache: Path | None = None) -> dict:
    """读取 API 格式或画布格式的工作流，统一返回 API 格式。"""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict) and "prompt" in data and isinstance(data["prompt"], dict):
        data = data["prompt"]
    if isinstance(data, dict) and "nodes" in data and isinstance(data["nodes"], list):
        info = load_object_info(base, cache)
        api, _ = ui_to_api(data, info)
        return api
    return {k: v for k, v in data.items() if isinstance(v, dict) and "class_type" in v}
