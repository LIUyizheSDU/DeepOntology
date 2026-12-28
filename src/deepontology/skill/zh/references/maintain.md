# 更新、修正和排查

## 更新

```bash
deepontology status --json
deepontology build --dry-run --json
```

`changes` 列出尚未反映在图谱中的文件变化，`settings_changed` 表示设置是否改过，`corrections_pending` 是尚未生效的修正数量。更新和第一次建图用同一条命令，只处理变化的部分，同样要先试算、征得同意。预计用量是 0 时，可以直接运行 `deepontology build --yes`。

```bash
deepontology build --stop
```

停止正在运行的构建，已完成的部分都保留。

## 处理互相矛盾的说法

```bash
deepontology conflicts --json
deepontology fix prefer r_1a2b3c
deepontology fix both x_1a2b3c
```

`conflicts` 列出互相矛盾的说法、两边的来源和 agent 暂按哪一种，加 `--all` 连可能有出入的一起列。以哪边为准由用户定：把两边的说法、文件和日期告诉用户，再记下答复。

| 操作 | 用途 |
| --- | --- |
| `prefer` | 以这条为准，写条目 ID。下次建图后，另一边不再出现在图谱里 |
| `both` | 两边都成立，写冲突 ID。以后不再提示 |

## 改正图谱里的错误

```bash
deepontology fix merge 采购申请 请购单
deepontology fix separate 报销 报销单
deepontology fix rename 请购 采购申请
deepontology fix drop 示例公司
deepontology fix wrong b_1a2b3c
deepontology fix current 制度/采购管理办法_v3.docx
deepontology fix list --json
deepontology fix undo 1
```

| 操作 | 用途 |
| --- | --- |
| `merge` | 两个节点是同一个对象，保留前一个名称 |
| `separate` | 两个节点是两回事，不要合并 |
| `rename` | 改名 |
| `drop` | 去掉一个节点 |
| `wrong` | 这条知识有误，写条目 ID，用 `deepontology get 节点ID --json` 查看 |
| `current` | 几个版本里哪一份是现行的 |

- 参数写名称或 ID 都可以。修正在下次建图时生效，并且一直保留。
- 标记有误之前先用 `read` 核对原文。原文本身写错了，应该改原文件，而不是修正图谱。
- 不要直接改 `map.sqlite` 或 `graph.json`，下次建图会被覆盖。

## 排查

| 现象 | 处理 |
| --- | --- |
| 退出码 4 | 需要用户同意花费，加 `--yes` 或 `--max-tokens N` |
| 没有密钥 | 请用户在自己的终端里运行 `deepontology auth set` |
| 另一个构建正在使用 | `deepontology status` 看进度 |
| 模型服务出错或很慢 | `deepontology doctor` 检查；把 `models.default.concurrency` 调低；重新运行会接着做 |
| 某份文件没有内容 | `deepontology files 文件路径`；doc、ppt 需要安装 LibreOffice，扫描件需要能读图的模型 |
| 重要文件没有细读 | `deepontology rule add 文件路径 --read full` |
| 需要完整的错误信息 | 命令前加 `DEEPONTOLOGY_DEBUG=1` |

`.deepontology/report.md` 列出被排除的文件、互相矛盾的说法、核验没通过的结论和各步用量。

退出码：0 成功，1 出错，2 参数不对，3 还没有图谱，4 需要用户同意花费。
