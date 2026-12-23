# art2d

[English](README.en.md)

art2d 是 2D 游戏美术资源管线。它导入或生成静图，完成抠图、构图整理和质检，再以验收后的静图生成动画图集。

生成模型可以替换。默认使用离线占位生成器，不需要显卡。接入 ComfyUI、外部命令或自己的 Python 类，只改配置。

![小猫眨眼](docs/media/cat-blink.gif)
![小猫摇尾巴](docs/media/cat-tail.gif)
![叹号闪动](docs/media/cat-marks.gif)

上面三张是用同一张源图生成的真实动画。源图先缩小到长边 512，再交给视频模型。

## 安装

需要 Python 3.10 及以上。抽帧还需要 ffmpeg。

```bash
cd art2d
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

Windows PowerShell：

```powershell
cd art2d
py -3.10 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

可选的抠图依赖：

```bash
pip install -e ".[rembg]"
```

安装后可以用 `python -m art2d`，也可以直接用 `art2d` 命令。

如果 ffmpeg 不在 PATH 上，在配置里写 `tools.ffmpeg`。

## 快速开始

默认生成器是离线占位，不需要显卡。

```bash
python -m art2d doctor
python -m art2d stills --input examples/stills.json
python -m art2d animate --input examples/animations.json
python -m art2d ledger
```

产物在 `workspace/`。

## 命令

| 命令 | 作用 |
|---|---|
| `python -m art2d doctor` | 检查 Python、Pillow、ffmpeg 和当前生成器 |
| `python -m art2d stills --input examples/stills.json` | 生产或导入一批静图 |
| `python -m art2d animate --input examples/animations.json` | 用已验收源图生成动画 |
| `python -m art2d preflight --input hero.png --out workspace/hero.png --composition grounded` | 单独验收一张源图 |
| `python -m art2d ledger` | 检查台账 |

全局选项写在子命令前面：

- `--config`：指定配置文件
- `--workspace`：指定工作区
- `--generator mock|comfy|command|python`：临时覆盖这一次的生成器

```bash
python -m art2d --config config/pipeline.json --workspace workspace stills --input examples/stills.json
python -m art2d --generator comfy animate --input examples/animations.json
```

## 流程

1. 静图：导入本地图片，或交给配置中的图片生成器。
2. 抠图、按构图整理、质检。能自动处理的问题先处理。
3. 动画前验收源图。
4. 以验收后的源图为首帧生成动画，抽出指定数量的帧。
5. 打包图集，并输出 GIF 预览。

批次结果：

| 状态 | 含义 |
|---|---|
| `passed` | 这一批全部通过 |
| `partial` | 一部分通过，一部分未通过 |
| `failed` | 这一批都未通过 |

未通过的素材会保留文件，并标记 `accepted: false`。同一批里通过的素材可以继续使用。

## 静图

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

| 字段 | 说明 |
|---|---|
| `id` | 素材名，小写字母开头，只含小写字母、数字和短横线 |
| `kind` | `character`、`prop`、`icon`、`effect`、`background`、`overlay` |
| `width`、`height` | 目标画布，默认 512 |
| `source.path` | 本地图片 |
| `source.url` | 远程图片 |
| `prompt` | 交给图片生成器的提示词 |
| `composition` | `grounded`、`centered`、`icon`、`peek` |
| `keepCanvas` | 为 `true` 时保留原构图，只等比例放进目标画布 |
| `overwrite` | 为 `true` 时覆盖同名素材 |

来源三选一：`source.path`、`source.url` 或 `prompt`。

构图：

| composition | 含义 |
|---|---|
| `grounded` | 落地角色或道具，检查底部留白 |
| `centered` | 居中构图 |
| `icon` | 图标 |
| `peek` | 探头构图，允许底部贴边 |

不写 `composition` 时，`icon` 用图标构图，`effect` 用居中构图，其余用落地构图。

静图处理：

- `character`、`prop`、`icon`、`effect`、`overlay` 如果没有透明底，会尝试抠图。
- `background` 直接缩放到目标尺寸，不做质检。
- 质检失败时，会尝试自动抠图；落地构图底部留白过大时，会把主体下移贴底。
- 处理后仍不合格的素材标记为 `rejected`，文件保留。

## 动画前验收

动画开始前会验收源图。自动处理包括：

1. 长边超过 512 时等比例缩小。
2. 长边小于 160 时等比例放大。
3. 没有透明底且边缘是浅色背景时，从边缘抠掉背景。
4. 主体贴边时补透明留白。
5. 落地构图底部留白过大时，把主体下移贴底。

结论是 `accepted`、`repaired` 或 `rejected`。只有无法打开、全空或没有主体时才拒绝这一张。

```bash
python -m art2d preflight --input hero.png --out workspace/hero.png --composition peek
```

## 动画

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
        {"name": "idle", "prompt": "轻微上下起伏", "loop": true, "frames": 8, "seed": 7}
      ]
    }
  ]
}
```

| 字段 | 说明 |
|---|---|
| `source.asset` | 引用已有静图 |
| `source.path` | 直接使用本地图片 |
| `actions[].name` | 动作名 |
| `actions[].prompt` | 这个动作的提示词 |
| `actions[].frames` | 帧数，默认 8。抽出的帧数与要求一致，包含首帧和尾帧 |
| `actions[].loop` | 为 `true` 时，首帧和尾帧使用同一张源图 |
| `actions[].end` | 为 `return` 时，即使不是循环，也把尾帧设回源图 |
| `actions[].seed` | 随机种子，默认 7 |
| `fps` | 预览帧率，默认 8 |

一个动画可以包含多个动作。每个动作单独生成，最后打进同一张图集。

## 输出

```text
workspace/
├── assets/<id>.webp                         静图
├── assets/<id>.json                         静图记录
├── assets/animations/<id>.webp              动画图集
├── assets/animations/<id>.json              TexturePacker 图集
├── assets/animations/<id>-<action>.gif      GIF 预览
├── qa/<id>.json                             动画前验收记录
└── .art2d-ledger.json                       台账
```

图集 JSON 使用 TexturePacker 格式，并带有 `animations` 和 `meta.actions`。

台账记录每个素材的哈希。`ledger` 会报告缺失、过期和未登记的文件。

## 配置

查找顺序：

1. `--config`
2. 环境变量 `ART2D_CONFIG`
3. 当前目录的 `config/pipeline.json`
4. 仓库自带的 `config/pipeline.example.json`

自定义配置会合并到默认配置上，只写需要改的字段即可。

```bash
cp config/pipeline.example.json config/pipeline.json
```

图片和视频可以分别选择生成器。

| type | 说明 |
|---|---|
| `mock` | 离线占位，默认 |
| `comfy` | 提交 ComfyUI 工作流 |
| `command` | 调用外部命令 |
| `python` | 加载自己写的 Python 类 |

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

工作流里的 `{{prompt}}`、`{{seed}}` 这类占位符会被替换。也可以在配置的 `bindings` 里指定节点输入。

视频生成可以放在另一台机器上。把 `generators.video.comfy.url` 指到那台机器的 ComfyUI。如果对方只监听本机地址，可以先转发端口：

```bash
ssh -N -L 8188:127.0.0.1:8188 user@gpu-host
```

抠图、验收、抽帧和图集打包仍然在运行 art2d 的这台机器上完成。

### 外部命令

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

图片命令需要写出 `{out}`。视频命令需要在 `{out}` 目录里写出指定数量的帧，或一个视频文件。

### Python 类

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

类的构造参数是 `(cfg, section)`。图片类实现 `generate(spec, out)`，视频类实现 `animate(first, out_dir, prompt, frames, last=None, seed=7)`。

### 常用配置

| 配置 | 默认 | 说明 |
|---|---|---|
| `acceptance.maxSide` | 512 | 动画源图长边上限 |
| `acceptance.minSide` | 160 | 动画源图长边下限 |
| `cutout.mode` | `auto` | `auto`、`rembg` 或 `none` |
| `cutout.floodTolerance` | 30 | 边缘洪水填充抠图的容差 |
| `animation.fps` | 8 | 动画预览帧率 |
| `animation.quality` | 90 | 图集质量 |
| `tools.ffmpeg` | `ffmpeg` | ffmpeg 路径 |

## 独立工具

这些工具也可以单独运行：

```bash
python -m art2d.tools.cutout raw/ -o cut/
python -m art2d.tools.standardize raw/ -o assets/ --height 512
python -m art2d.tools.audit assets/
python -m art2d.tools.preflight src.png -o out.png
python -m art2d.tools.pack_atlas frames/ -o out/hero
python -m art2d.tools.contactsheet assets/ -o review.png
```

## 测试

单元测试离线运行，只检查流程是否正确。

```bash
python -m unittest discover -s tests
```

看动画效果时，用真实素材跑一遍。

## 文档

- [使用说明](docs/使用说明.md)
- [配置与模型](docs/配置与模型.md)

## 作者

[qeho](https://github.com/qeho)

## 许可

[MIT](LICENSE)
