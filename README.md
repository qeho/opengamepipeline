# opengamepipeline

[English](README.en.md)

opengamepipeline 是一套可配置的游戏资源管线。它把一张图或一段提示词，整理成可以直接放进游戏的静图和动画图集。生成模型可以替换，流程本身不绑定某一个模型。

目前提供 2D 美术资源模块 [art2d](art2d/)。后续如果增加其他资源类型，会放在同一层的新目录里。

![小猫眨眼](art2d/docs/media/cat-blink.gif)

## 能做什么

- 导入已有图片，或用提示词生成静图。
- 抠图、按构图整理，并检查尺寸、透明底和主体位置。
- 动画前验收源图。过大的图会等比例缩小，能自动处理的问题会先处理。
- 以验收后的静图为首帧生成动画，抽出指定数量的帧。
- 打包 TexturePacker 格式的图集，并输出 GIF 预览。
- 图片和视频分别选择生成器：离线占位、ComfyUI、外部命令或自己的 Python 类。

## 目录

```text
opengamepipeline/
├── README.md
├── README.en.md
├── LICENSE
└── art2d/                 2D 美术资源管线
    ├── art2d/             管线代码
    ├── config/            配置示例
    ├── workflows/         ComfyUI 工作流示例
    ├── examples/          请求和外部命令示例
    ├── docs/              使用说明和配置说明
    └── tests/             离线单元测试
```

## 安装

需要 Python 3.10 及以上。抽帧还需要 ffmpeg。

```bash
git clone https://github.com/qeho/opengamepipeline.git
cd opengamepipeline/art2d
pip install -e .
```

可选的抠图依赖：

```bash
pip install -e ".[rembg]"
```

安装后可以用 `python -m art2d`，也可以直接用 `art2d` 命令。

## 快速开始

默认生成器是离线占位，不需要显卡，适合先确认流程。

```bash
python -m art2d doctor
python -m art2d stills --input examples/stills.json
python -m art2d animate --input examples/animations.json
```

产物写在 `art2d/workspace/`。

## 流程

```text
图片或提示词
    │
    ▼
静图：导入或生成 → 抠图 → 按构图整理 → 质检
    │
    ▼
动画前验收：缩放、抠图、补留白
    │
    ▼
动画：以验收后的静图为首帧生成 → 抽帧 → 打包图集和 GIF
```

一批素材的结果是 `passed`、`partial` 或 `failed`。通过的素材可以继续使用，失败的只处理那一张。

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

```bash
python -m art2d stills --input examples/stills.json
```

每张素材的来源三选一：`source.path`、`source.url` 或 `prompt`。

| kind | 用途 |
|---|---|
| `character` | 角色 |
| `prop` | 道具 |
| `icon` | 图标 |
| `effect` | 特效 |
| `background` | 背景 |
| `overlay` | 叠加层 |

| composition | 含义 |
|---|---|
| `grounded` | 落地角色或道具，检查底部留白 |
| `centered` | 居中构图 |
| `icon` | 图标 |
| `peek` | 探头构图，允许底部贴边 |

## 动画

```json
{
  "requestId": "anim-1",
  "items": [
    {
      "id": "hero-idle",
      "source": {"asset": "hero"},
      "actions": [
        {"name": "idle", "prompt": "轻微上下起伏", "loop": true, "frames": 8}
      ]
    }
  ]
}
```

```bash
python -m art2d animate --input examples/animations.json
```

`source.asset` 引用已经做好的静图，`source.path` 直接使用本地图片。`loop: true` 时首帧和尾帧使用同一张源图。

## 接入模型

复制 `art2d/config/pipeline.example.json` 为 `art2d/config/pipeline.json`，再修改图片和视频生成器。

| type | 说明 |
|---|---|
| `mock` | 离线占位，默认 |
| `comfy` | 提交 ComfyUI 工作流 |
| `command` | 调用外部命令 |
| `python` | 加载自己写的 Python 类 |

自带的工作流只是示例：

- `art2d/workflows/image-sdxl.json`：SDXL 图片
- `art2d/workflows/video-minimax-h3.json`：MiniMax H3 视频

换成其他模型时，替换工作流并调整绑定即可。视频生成也可以放在另一台机器上的 ComfyUI。详见 [配置与模型](art2d/docs/配置与模型.md)。

## 输出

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

## 测试

单元测试离线运行，只检查流程是否正确。

```bash
cd art2d
python -m unittest discover -s tests
```

看动画效果时，用真实素材跑一遍。本地处理可以在本机完成，视频生成可以通过配置指向另一台机器上的 ComfyUI。

## 文档

- [art2d 说明](art2d/README.md)
- [使用说明](art2d/docs/使用说明.md)
- [配置与模型](art2d/docs/配置与模型.md)

## 作者

[qeho](https://github.com/qeho)

## 许可

[MIT](LICENSE)
