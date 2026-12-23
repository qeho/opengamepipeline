"""素材记录和台账。"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

LEDGER = ".art2d-ledger.json"
ID_RE = re.compile(r"^[a-z][a-z0-9-]*$")


def valid_id(value) -> bool:
    return isinstance(value, str) and bool(ID_RE.match(value))


def read_json(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.assets = self.root / "assets"
        self.ledger_path = self.root / LEDGER
        self.ledger = read_json(self.ledger_path, {}) or {}

    def record_path(self, asset_id: str) -> Path:
        return self.assets / (asset_id + ".json")

    def get(self, asset_id: str) -> dict | None:
        return read_json(self.record_path(asset_id))

    def save(self, record: dict, overwrite: bool = False) -> dict:
        path = self.record_path(record["id"])
        old = read_json(path)
        if old is not None and old != record and not overwrite:
            return {"ok": False, "conflict": True, "record": old}
        write_json(path, record)
        key = rel(path, self.root)
        self.ledger[key] = {
            "hash": digest(path),
            "status": "accepted" if record.get("accepted") else "rejected",
        }
        write_json(self.ledger_path, self.ledger)
        return {"ok": True, "conflict": False, "record": record}

    def check(self) -> dict:
        missing, stale, rejected = [], [], []
        for key, item in self.ledger.items():
            path = self.root / key
            if not path.is_file():
                missing.append(key)
            elif digest(path) != item.get("hash"):
                stale.append(key)
            if item.get("status") == "rejected":
                rejected.append(key)
        on_disk = {rel(p, self.root) for p in self.assets.glob("*.json")} if self.assets.is_dir() else set()
        unregistered = sorted(on_disk - set(self.ledger))
        return {
            "missing": missing,
            "stale": stale,
            "unregistered": unregistered,
            "rejected": rejected,
            "clean": not missing and not stale and not unregistered,
        }


def batch_status(released: list, blocked: list) -> str:
    if not released:
        return "failed"
    if blocked:
        return "partial"
    return "passed"
