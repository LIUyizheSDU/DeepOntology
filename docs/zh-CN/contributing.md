# 参与开发

[English](../../CONTRIBUTING.md) · **简体中文**

欢迎用中文或英文提 issue 和 PR。

## 可以从哪些事做起

- **文件读错了。** 用虚构内容做一份能复现问题的小文件，加到测试里。
- **支持其他语言。** 目前有中文和英文。界面文字的译文在 `src/deepontology/locale/`，提示词在 `src/deepontology/build/prompts/`。请先提 issue，一起商量做法。
- **在其他工作区或模型上跑评测。** 主评测只用了运营工作区，早期的小规模实验用过后勤工作区。目前只测了一个模型。效果不理想的评测结果也很有用。

## 搭建环境

```bash
uv sync --extra vector --group bench
uv run pytest -q                                   # 不需要 API 密钥
uv run ruff check && uv run ruff format --check && uv run mypy
```

源码目录和手写图谱的方法见 [development.md](development.md)。

## 提交 PR 前

1. 一次只改一件事，说清楚原来有什么问题、怎么确认已经修好。
2. 加一个测试，去掉这次修改后它应该通不过。
3. 更新说明相关行为的文档。用户能察觉到的改动也要记在 [更新日志](changelog.md) 里。
4. 真实的公司文件、密钥和 `.deepontology/` 目录一律不要提交。示例全部用虚构内容。

## 代码遵守的规则

- 图谱只收录附有原文引文的条目。
- 给 agent 用的工具只读。清单或结果不完整时要说明。
- 用户看到估算之前不花 token。
- 评测数字要附区间、局限和原始数据。改动涉及提示词或排序时，要说明测了什么、没测什么。
