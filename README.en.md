# opengamepipeline

[中文](README.md)

opengamepipeline is a configurable game asset pipeline. It turns an image or a prompt into stills and animation atlases that can go into a game. Generation models are replaceable, and the pipeline itself is not tied to one model.

The current module is [art2d](art2d/), for 2D art assets. Other asset types can be added later as sibling directories.

![Cat blink](art2d/docs/media/cat-blink.gif)

## What it does

- Import an existing image, or generate a still from a prompt.
- Remove the background, arrange the composition, and check size, transparency, and subject placement.
- Check the source before animation. Oversized images are scaled down proportionally, and fixable issues are handled first.
- Use the accepted still as the first frame, generate an animation, and extract the requested number of frames.
- Pack a TexturePacker-style atlas and write a GIF preview.
- Choose image and video generators separately: an offline placeholder, ComfyUI, an external command, or your own Python class.

## Layout

```text
opengamepipeline/
├── README.md
├── README.en.md
├── LICENSE
└── art2d/                 2D art asset pipeline
    ├── art2d/             pipeline code
    ├── config/            example configuration
    ├── workflows/         example ComfyUI workflows
    ├── examples/          example requests and external commands
    ├── docs/              usage and configuration guides
    └── tests/             offline unit tests
```

## Install

Python 3.10 or newer. Frame extraction also needs ffmpeg.

```bash
git clone https://github.com/qeho/opengamepipeline.git
cd opengamepipeline/art2d
pip install -e .
```

Optional background-removal dependency:

```bash
pip install -e ".[rembg]"
```

After installation, use `python -m art2d` or the `art2d` command.

## Quick start

The default generator is an offline placeholder and does not need a GPU.

```bash
python -m art2d doctor
python -m art2d stills --input examples/stills.json
python -m art2d animate --input examples/animations.json
```

Outputs go to `art2d/workspace/`.

## Flow

```text
image or prompt
    │
    ▼
stills: import or generate → cut out → arrange composition → inspect
    │
    ▼
pre-animation check: resize, cut out, add padding
    │
    ▼
animation: generate from the accepted still → extract frames → pack atlas and GIF
```

A batch is `passed`, `partial`, or `failed`. Accepted assets can continue. A failed asset only blocks that asset.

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

```bash
python -m art2d stills --input examples/stills.json
```

Each asset uses one source: `source.path`, `source.url`, or `prompt`.

| kind | Use |
|---|---|
| `character` | Character |
| `prop` | Prop |
| `icon` | Icon |
| `effect` | Effect |
| `background` | Background |
| `overlay` | Overlay |

| composition | Meaning |
|---|---|
| `grounded` | A character or prop standing on the ground; checks the bottom gap |
| `centered` | Centered composition |
| `icon` | Icon |
| `peek` | Peeking composition; the subject may touch the bottom edge |

## Animation

```json
{
  "requestId": "anim-1",
  "items": [
    {
      "id": "hero-idle",
      "source": {"asset": "hero"},
      "actions": [
        {"name": "idle", "prompt": "gentle up and down motion", "loop": true, "frames": 8}
      ]
    }
  ]
}
```

```bash
python -m art2d animate --input examples/animations.json
```

`source.asset` refers to an existing still. `source.path` uses a local image. With `loop: true`, the first and last frames use the same source.

## Models

Copy `art2d/config/pipeline.example.json` to `art2d/config/pipeline.json`, then change the image and video generators.

| type | Meaning |
|---|---|
| `mock` | Offline placeholder, the default |
| `comfy` | Submit a ComfyUI workflow |
| `command` | Call an external command |
| `python` | Load your own Python class |

The bundled workflows are examples:

- `art2d/workflows/image-sdxl.json`: SDXL image
- `art2d/workflows/video-minimax-h3.json`: MiniMax H3 video

To use another model, replace the workflow and adjust the bindings. Video generation can also run on ComfyUI on another machine. See [配置与模型](art2d/docs/配置与模型.md).

## Outputs

```text
workspace/
├── assets/<id>.webp
├── assets/<id>.json
├── assets/animations/<id>.webp
├── assets/animations/<id>.json
├── assets/animations/<id>-<action>.gif
├── qa/<id>.json
└── .art2d-ledger.json
```

## Tests

Unit tests run offline and only check that the flow is correct.

```bash
cd art2d
python -m unittest discover -s tests
```

To judge the visual result, run real assets. Local processing can stay on this machine, while video generation can point at ComfyUI on another machine.

## Docs

- [art2d guide](art2d/README.en.md)
- [使用说明](art2d/docs/使用说明.md)
- [配置与模型](art2d/docs/配置与模型.md)

## Author

[qeho](https://github.com/qeho)

## License

[MIT](LICENSE)
