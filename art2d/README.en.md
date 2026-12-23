# art2d

[中文](README.md)

art2d is a 2D game art pipeline. It imports or generates stills, removes backgrounds, arranges the composition, inspects the result, and turns accepted stills into animation atlases.

Generation models are replaceable. The default generator is an offline placeholder and does not need a GPU. To use ComfyUI, an external command, or your own Python class, change the configuration.

![Cat blink](docs/media/cat-blink.gif)
![Cat tail](docs/media/cat-tail.gif)
![Flashing marks](docs/media/cat-marks.gif)

These three animations come from the same source image. The source was scaled so its long side was 512 before it was sent to the video model.

## Install

Python 3.10 or newer. Frame extraction also needs ffmpeg.

```bash
cd art2d
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

Windows PowerShell:

```powershell
cd art2d
py -3.10 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

Optional background-removal dependency:

```bash
pip install -e ".[rembg]"
```

After installation, use `python -m art2d` or the `art2d` command.

If ffmpeg is not on `PATH`, set `tools.ffmpeg` in the configuration.

## Quick start

The default generator is an offline placeholder and does not need a GPU.

```bash
python -m art2d doctor
python -m art2d stills --input examples/stills.json
python -m art2d animate --input examples/animations.json
python -m art2d ledger
```

Outputs go to `workspace/`.

## Commands

| Command | Purpose |
|---|---|
| `python -m art2d doctor` | Check Python, Pillow, ffmpeg, and the current generators |
| `python -m art2d stills --input examples/stills.json` | Produce or import a batch of stills |
| `python -m art2d animate --input examples/animations.json` | Generate animations from an accepted source |
| `python -m art2d preflight --input hero.png --out workspace/hero.png --composition grounded` | Check one source image |
| `python -m art2d ledger` | Check the ledger |

Global options go before the subcommand:

- `--config`: configuration file
- `--workspace`: workspace directory
- `--generator mock|comfy|command|python`: override the generator for this run

```bash
python -m art2d --config config/pipeline.json --workspace workspace stills --input examples/stills.json
python -m art2d --generator comfy animate --input examples/animations.json
```

## Flow

1. Stills: import a local image, or send a prompt to the configured image generator.
2. Remove the background, arrange the composition, and inspect the result. Fixable issues are handled first.
3. Check the source before animation.
4. Use the accepted still as the first frame, generate the animation, and extract the requested number of frames.
5. Pack an atlas and write a GIF preview.

Batch status:

| Status | Meaning |
|---|---|
| `passed` | Every asset in the batch passed |
| `partial` | Some assets passed and some did not |
| `failed` | No asset in the batch passed |

A failed asset is kept and marked `accepted: false`. Accepted assets in the same batch can continue.

## Stills

```json
{
  "requestId": "batch-1",
  "assets": [
    {
      "id": "hero",
      "kind": "character",
      "width": 256,
      "height": 320,
      "source": {"path": "hero.png"},
      "composition": "grounded"
    },
    {
      "id": "coin",
      "kind": "icon",
      "width": 128,
      "height": 128,
      "prompt": "a gold coin"
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `id` | Asset name. Starts with a lowercase letter and contains only lowercase letters, digits, and hyphens |
| `kind` | `character`, `prop`, `icon`, `effect`, `background`, `overlay` |
| `width`, `height` | Target canvas. Default 512 |
| `source.path` | Local image |
| `source.url` | Remote image |
| `prompt` | Prompt for the image generator |
| `composition` | `grounded`, `centered`, `icon`, `peek` |
| `keepCanvas` | When `true`, keep the original composition and only fit it into the target canvas |
| `overwrite` | When `true`, replace an existing asset with the same id |

Use one source: `source.path`, `source.url`, or `prompt`.

| composition | Meaning |
|---|---|
| `grounded` | A character or prop standing on the ground; checks the bottom gap |
| `centered` | Centered composition |
| `icon` | Icon |
| `peek` | Peeking composition; the subject may touch the bottom edge |

If `composition` is omitted, `icon` uses the icon composition, `effect` uses the centered composition, and the others use the grounded composition.

Still processing:

- `character`, `prop`, `icon`, `effect`, and `overlay` are cut out when the image has no transparency.
- `background` is resized to the target size and is not inspected.
- If inspection fails, the pipeline tries to cut out the background. If a grounded subject has too much space below it, the subject is moved down.
- An asset that still fails is marked `rejected`, and its file is kept.

## Pre-animation check

The source is checked before animation. Automatic handling includes:

1. Scale down proportionally when the long side is over 512.
2. Scale up proportionally when the long side is under 160.
3. Remove a light background from the edges when the image has no transparency.
4. Add transparent padding when the subject touches an edge.
5. Move a grounded subject down when the bottom gap is too large.

The result is `accepted`, `repaired`, or `rejected`. An asset is rejected only when it cannot be opened, is empty, or has no subject.

```bash
python -m art2d preflight --input hero.png --out workspace/hero.png --composition peek
```

## Animation

```json
{
  "requestId": "anim-1",
  "items": [
    {
      "id": "hero-idle",
      "source": {"asset": "hero"},
      "composition": "grounded",
      "fps": 8,
      "actions": [
        {"name": "idle", "prompt": "gentle up and down motion", "loop": true, "frames": 8, "seed": 7}
      ]
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `source.asset` | An existing still |
| `source.path` | A local image |
| `actions[].name` | Action name |
| `actions[].prompt` | Prompt for this action |
| `actions[].frames` | Frame count. Default 8. The extracted count matches the request and includes the first and last frames |
| `actions[].loop` | When `true`, the first and last frames use the same source |
| `actions[].end` | When `return`, the last frame is the source even if the action is not a loop |
| `actions[].seed` | Random seed. Default 7 |
| `fps` | Preview frame rate. Default 8 |

One animation can contain several actions. Each action is generated separately and packed into the same atlas.

## Outputs

```text
workspace/
├── assets/<id>.webp                         still
├── assets/<id>.json                         still record
├── assets/animations/<id>.webp              animation atlas
├── assets/animations/<id>.json              TexturePacker atlas
├── assets/animations/<id>-<action>.gif      GIF preview
├── qa/<id>.json                             pre-animation check
└── .art2d-ledger.json                       ledger
```

The atlas JSON uses the TexturePacker format and includes `animations` and `meta.actions`.

The ledger stores a hash for each asset. `ledger` reports missing, stale, and unregistered files.

## Configuration

Lookup order:

1. `--config`
2. The `ART2D_CONFIG` environment variable
3. `config/pipeline.json` in the current directory
4. The bundled `config/pipeline.example.json`

A custom configuration is merged onto the defaults, so it only needs the fields that change.

```bash
cp config/pipeline.example.json config/pipeline.json
```

Image and video generators are chosen separately.

| type | Meaning |
|---|---|
| `mock` | Offline placeholder, the default |
| `comfy` | Submit a ComfyUI workflow |
| `command` | Call an external command |
| `python` | Load your own Python class |

### ComfyUI

```json
{
  "generators": {
    "image": {
      "type": "comfy",
      "comfy": {
        "url": "http://127.0.0.1:8188",
        "workflow": "workflows/image-sdxl.json"
      }
    },
    "video": {
      "type": "comfy",
      "comfy": {
        "url": "http://127.0.0.1:8188",
        "workflow": "workflows/video-minimax-h3.json"
      }
    }
  }
}
```

Placeholders such as `{{prompt}}` and `{{seed}}` in a workflow are filled in. Bindings in the configuration can also name a node input.

Video generation can run on another machine. Point `generators.video.comfy.url` at that machine's ComfyUI. If it listens only on localhost, forward the port first:

```bash
ssh -N -L 8188:127.0.0.1:8188 user@gpu-host
```

Cutout, acceptance, frame extraction, and atlas packing still run on the machine that runs art2d.

### External command

```json
{
  "generators": {
    "video": {
      "type": "command",
      "command": {
        "argv": ["python", "my_video.py", "{first}", "{last}", "{prompt}", "{frames}", "{out}"]
      }
    }
  }
}
```

An image command must write `{out}`. A video command must write the requested frames, or one video file, into the `{out}` directory.

### Python class

```json
{
  "generators": {
    "video": {
      "type": "python",
      "python": {"class": "my_provider:MyVideo"}
    }
  }
}
```

The constructor is `(cfg, section)`. An image class implements `generate(spec, out)`. A video class implements `animate(first, out_dir, prompt, frames, last=None, seed=7)`.

### Common settings

| Setting | Default | Meaning |
|---|---|---|
| `acceptance.maxSide` | 512 | Maximum long side of an animation source |
| `acceptance.minSide` | 160 | Minimum long side of an animation source |
| `cutout.mode` | `auto` | `auto`, `rembg`, or `none` |
| `cutout.floodTolerance` | 30 | Tolerance for edge flood-fill cutout |
| `animation.fps` | 8 | Animation preview frame rate |
| `animation.quality` | 90 | Atlas quality |
| `tools.ffmpeg` | `ffmpeg` | Path to ffmpeg |

## Standalone tools

These tools can also be run on their own:

```bash
python -m art2d.tools.cutout raw/ -o cut/
python -m art2d.tools.standardize raw/ -o assets/ --height 512
python -m art2d.tools.audit assets/
python -m art2d.tools.preflight src.png -o out.png
python -m art2d.tools.pack_atlas frames/ -o out/hero
python -m art2d.tools.contactsheet assets/ -o review.png
```

## Tests

Unit tests run offline and only check that the flow is correct.

```bash
python -m unittest discover -s tests
```

To judge the visual result, run real assets.

## Docs

- [使用说明](docs/使用说明.md)
- [配置与模型](docs/配置与模型.md)

## Author

[qeho](https://github.com/qeho)

## License

[MIT](LICENSE)
