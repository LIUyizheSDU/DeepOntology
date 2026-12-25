材料：文件
任务：为下面每个文件写一张资料卡，用来判断它讲什么、哪些段落值得细读。
你看到的是节选：标题目录、开头，以及关键词命中的段落。成套文件只给出代表。

字段说明：
- file：给出的文件编号，每个文件恰好一张卡。
- purpose：一句话说明它在业务中的用途，写具体，不要写“这是一份文档”。
- doc_type：policy 制度，template 模板，record 记录，report 报告，minutes 纪要，example 示例，draft 草稿，code 代码，data 数据，other 其他。
- authority：official 正式发布，draft 草稿，personal 个人记录，external 外部资料，unknown 无法判断。只有材料里有依据时才能选 official，例如发文单位、文号或生效说明。
- domains：1 至 3 个业务领域，用业务名称，不用部门代号或文件夹名。
- entities：最多 8 个主要业务对象、流程、指标或角色。不要列具体的人名、单号或某一行数据，除非整个文件都在讲它。
- signals：值得细读的段落，必须填写给出的段落编号，最多 8 个，同一段落只列一次，why 不超过 15 个字。rule 约束或审批条件，metric 计算口径，procedure 操作步骤，definition 术语定义，caveat 例外或注意事项，relation 业务对象之间的关系。
- version_hints：最多 3 句。正文中关于版本、生效、废止、替代的原句，逐字摘录。

判断标准：
- 某次具体事件的经过不算 rule。例如“3 月 5 日张三领用两台电脑”是记录。
- 会议中明确通过、今后要执行的决定算 rule；只是讨论或建议的不算。
- 目录里看起来重要但没有看到正文的段落，也可以列入，并把 seen 设为 false。
