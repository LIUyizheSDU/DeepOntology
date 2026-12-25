# 第三方内容

本项目以 [MIT 许可证](LICENSE)发布。仓库里有两处内容来自 [Workspace-Bench](https://github.com/OpenDataBox/Workspace-Bench)，仍按原许可证授权：

| 位置 | 内容 | 许可证 |
| --- | --- | --- |
| `docs/report.html` | 引用的评测题目、评分条和工作区片段，以及由工作区生成的图谱示例 | 数据集 [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) |
| `bench/mcp.patch` | 补丁中的几行上下文代码 | MIT，Copyright (c) 2026 WOLF-Bench |

依赖包不包含在仓库里，由安装工具下载。2026-12-25 按 `uv.lock` 在 Linux、Python 3.12 上核对了每个包声明的许可证，都是 MIT、BSD、Apache-2.0、PSF、MPL-2.0 这类，与 MIT 不冲突。两点需要知道：

- certifi、pathspec 和 tqdm 含 MPL-2.0 代码。引用它们不影响本项目的许可证；如果修改并分发这些包本身，改动过的文件要按 MPL-2.0 公开。
- 部分安装包捆绑了底层库，例如 numpy 带有 GPL 加 GCC 运行库例外条款的 libgfortran，该条款允许其他许可证的程序使用它。如果要把依赖一起打包分发（例如 Docker 镜像），请保留各包自带的许可证文件。
