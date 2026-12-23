# art2d 协作说明

- 处理 2D 美术资源时使用本目录。
- 模型接入只改配置、工作流或生成器实现，不要在流程代码里写死某个模型节点。
- 单元测试离线运行，只检查流程是否正确：`python -m unittest discover -s tests`
- 看动画效果时，用真实素材跑一遍。本地处理可以在本机完成，视频生成可以通过配置指向另一台机器上的 ComfyUI。
- 不要提交 `workspace/`、`.cache/` 和 `config/pipeline.json`。
