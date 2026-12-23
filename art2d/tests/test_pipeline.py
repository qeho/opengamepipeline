import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw

from art2d.config import load_config
from art2d.media import sample_indices
from art2d.pipeline import run_animations, run_stills
from art2d.store import Store
from art2d.tools import audit, preflight
from art2d.workflow import apply_bindings, fill_placeholders


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = load_config()
        self.store = Store(self.root / "workspace")

    def tearDown(self):
        self.tmp.cleanup()

    def test_stills_and_animation(self):
        stills = run_stills(self.store, {"assets": [
            {"id": "hero", "kind": "character", "width": 200, "height": 240, "prompt": "hero"},
            {"id": "coin", "kind": "icon", "width": 128, "height": 128, "prompt": "coin"},
        ]}, self.cfg)
        self.assertEqual(stills["status"], "passed", stills)
        anim = run_animations(self.store, {"items": [{
            "id": "hero-idle",
            "source": {"asset": "hero"},
            "actions": [{"name": "idle", "prompt": "bob", "loop": True, "frames": 8}],
        }]}, self.cfg)
        self.assertEqual(anim["status"], "passed", anim)
        record = anim["results"][0]["record"]
        self.assertEqual(record["actions"]["idle"]["frames"], 8)
        self.assertTrue((self.store.root / record["gifs"]["idle"]).is_file())
        self.assertTrue(self.store.check()["clean"])

    def test_import_and_shrink(self):
        src = self.root / "big.png"
        im = Image.new("RGBA", (1024, 800), (255, 255, 255, 255))
        ImageDraw.Draw(im).ellipse((200, 150, 800, 650), fill=(20, 20, 20, 255))
        im.save(src)
        stills = run_stills(self.store, {"assets": [
            {"id": "cat", "kind": "icon", "width": 1024, "height": 800,
             "source": {"path": str(src)}, "keepCanvas": True},
        ]}, self.cfg)
        self.assertEqual(stills["status"], "passed", stills)
        anim = run_animations(self.store, {"items": [{
            "id": "cat-idle",
            "source": {"asset": "cat"},
            "actions": [{"name": "idle", "prompt": "bob", "frames": 4}],
        }]}, self.cfg)
        self.assertEqual(anim["status"], "passed", anim)
        accepted = json.loads((self.store.root / "qa" / "cat-idle.json").read_text(encoding="utf-8"))
        self.assertLessEqual(max(accepted["canvas"]), 512)
        self.assertEqual(accepted["acceptance"], "repaired")

    def test_partial_batch(self):
        empty = self.root / "empty.png"
        Image.new("RGBA", (64, 64), (0, 0, 0, 0)).save(empty)
        res = run_stills(self.store, {"assets": [
            {"id": "hero", "kind": "character", "prompt": "hero"},
            {"id": "blank", "kind": "overlay", "width": 64, "height": 64, "source": {"path": str(empty)}},
        ]}, self.cfg)
        self.assertEqual(res["status"], "partial", res)
        self.assertEqual(res["released"], ["hero"])
        self.assertFalse(self.store.get("blank")["accepted"])
        self.assertEqual(self.store.ledger["assets/blank.json"]["status"], "rejected")

    def test_command_generators(self):
        root = Path(self.cfg["_root"])
        self.cfg["generators"]["image"]["type"] = "command"
        self.cfg["generators"]["image"]["command"]["argv"] = [
            sys.executable, str(root / "examples" / "command_image.py"),
            "{prompt}", "{width}", "{height}", "{out}",
        ]
        self.cfg["generators"]["video"]["type"] = "command"
        self.cfg["generators"]["video"]["command"]["argv"] = [
            sys.executable, str(root / "examples" / "command_video.py"),
            "{first}", "{last}", "{prompt}", "{frames}", "{out}",
        ]
        stills = run_stills(self.store, {"assets": [
            {"id": "orb", "kind": "icon", "prompt": "orb"},
        ]}, self.cfg)
        self.assertEqual(stills["status"], "passed", stills)
        anim = run_animations(self.store, {"items": [{
            "id": "orb-idle",
            "source": {"asset": "orb"},
            "actions": [{"name": "idle", "prompt": "bob", "frames": 6}],
        }]}, self.cfg)
        self.assertEqual(anim["status"], "passed", anim)
        self.assertEqual(anim["results"][0]["record"]["generator"], "command")

    def test_workflow_injection(self):
        graph = {
            "1": {"class_type": "LoadImage", "inputs": {"image": "{{first}}"}},
            "2": {"class_type": "AnyVideo", "inputs": {"text": "", "seed": 0}},
        }
        values = {"first": "a.png", "prompt": "walk", "seed": 3}
        graph = fill_placeholders(graph, values)
        apply_bindings(graph, {
            "prompt": {"node": "2", "input": "text"},
            "seed": {"node": "2", "input": "seed"},
        }, values)
        self.assertEqual(graph["1"]["inputs"]["image"], "a.png")
        self.assertEqual(graph["2"]["inputs"]["text"], "walk")
        self.assertEqual(graph["2"]["inputs"]["seed"], 3)

    def test_sample_count(self):
        idx = sample_indices(22, 8)
        self.assertEqual(len(idx), 8)
        self.assertEqual(idx[0], 0)
        self.assertEqual(idx[-1], 21)

    def test_centered_composition(self):
        path = self.root / "c.png"
        im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((50, 40, 150, 140), fill=(30, 30, 30, 255))
        im.save(path)
        metrics = audit.inspect(path)
        args = dict(height_min=48, fill_min=0.12, fill_max=0.99, bottom_gap_max=0.16, semi_max=0.06)
        self.assertEqual(audit.judge(metrics, SimpleNamespace(**args, composition="grounded"))[0], "FAIL")
        self.assertNotEqual(audit.judge(metrics, SimpleNamespace(**args, composition="icon"))[0], "FAIL")
        rec = preflight.prepare(path, self.root / "out.png", composition="icon")
        self.assertTrue(rec["accepted"])


if __name__ == "__main__":
    unittest.main()
