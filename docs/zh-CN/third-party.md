# 第三方内容

[English](../../THIRD_PARTY.md) · **简体中文**

本项目以 [MIT 许可证](../../LICENSE)发布。仓库里有两处内容来自 [Workspace-Bench](https://github.com/OpenDataBox/Workspace-Bench)，仍按原许可证授权：

| 位置 | 内容 | 许可证 |
| --- | --- | --- |
| `docs/report.html`、`docs/zh-CN/report.html` | 引用的评测题目、评分项和工作区片段，以及由工作区生成的图谱示例 | 数据集 [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) |
| `bench/mcp.patch` | 补丁中的几行上下文代码 | MIT，Copyright (c) 2026 WOLF-Bench |

宣传片的音乐由 [`score.py`](../assets/film/score.py) 合成，音效还用到下列 Freesound 录音的片段，放在 `docs/assets/film/sfx/`。它们都是 [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) 许可，不要求署名，在此感谢录音者。

| 片段 | 录音 | 作者 |
| --- | --- | --- |
| `keys.wav` | [Keyboard Typing](https://freesound.org/s/331656/) | Trollarch2 |
| `page.wav` | [PageTurn.wav](https://freesound.org/s/346835/) | yatoimtop |
| `marker.wav` | [fast and slow marker strokes](https://freesound.org/s/351145/) | MBPiM |
| `whoosh.wav` | [quick woosh](https://freesound.org/s/683101/) | florianreichelt |

依赖包不包含在仓库里，由安装工具下载。2026-12-25，我们在 Linux 上用 Python 3.12 核对了 `uv.lock` 中各个包声明的许可证。它们都属于 MIT、BSD、Apache-2.0、PSF 或 MPL-2.0 这几类，与 MIT 不冲突。有两点要注意：

- certifi、pathspec 和 tqdm 含 MPL-2.0 代码。使用它们不影响本项目的许可证；如果修改并分发这些包本身，改动过的文件要按 MPL-2.0 公开。
- 部分安装包捆绑了底层库，例如 numpy 带有 GPL 加 GCC 运行库例外条款的 libgfortran，该条款允许其他许可证的程序使用它。如果要把依赖一起打包分发（例如 Docker 镜像），请保留各包自带的许可证文件。
