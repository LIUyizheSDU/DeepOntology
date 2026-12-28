# Third-party content

**English** · [简体中文](docs/zh-CN/third-party.md)

This project is released under the [MIT license](LICENSE). Two places in the repository contain material from [Workspace-Bench](https://github.com/OpenDataBox/Workspace-Bench), which stays under its original license:

| Where | What | License |
| --- | --- | --- |
| `docs/report.html`, `docs/zh-CN/report.html` | Quoted benchmark tasks, rubric items and workspace excerpts, and map examples generated from the workspace | Dataset, [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) |
| `bench/mcp.patch` | A few lines of context in the patch | MIT, Copyright (c) 2026 WOLF-Bench |

The film’s score is synthesised by [`score.py`](docs/assets/film/score.py). Its sound effects also use short excerpts of these Freesound recordings, kept in `docs/assets/film/sfx/`. All are [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/), so no credit is required; thanks to the people who recorded them.

| Excerpt | Recording | By |
| --- | --- | --- |
| `keys.wav` | [Keyboard Typing](https://freesound.org/s/331656/) | Trollarch2 |
| `page.wav` | [PageTurn.wav](https://freesound.org/s/346835/) | yatoimtop |
| `marker.wav` | [fast and slow marker strokes](https://freesound.org/s/351145/) | MBPiM |
| `whoosh.wav` | [quick woosh](https://freesound.org/s/683101/) | florianreichelt |

Dependencies are not part of the repository; the installer downloads them. On 2026-12-25, we checked the licenses declared by the packages in `uv.lock` on Linux with Python 3.12. All fall into the MIT, BSD, Apache-2.0, PSF or MPL-2.0 license families and do not conflict with MIT. Two things to know:

- certifi, pathspec and tqdm contain MPL-2.0 code. Using them does not affect the license of this project. If you change and distribute those packages themselves, the changed files must be published under MPL-2.0.
- Some packages bundle low-level libraries. numpy, for example, ships libgfortran under the GPL with the GCC runtime library exception, which allows use by programs under other licenses. If you distribute the dependencies together with this project, for example in a Docker image, keep the license files that come with each package.
