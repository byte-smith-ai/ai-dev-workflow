---
name: workflow-workspace
description: 定位、交接或收尾基于 wt 的多仓工作区，核对分支占用、未提交文件、工作树和快照。
---

先运行 `wt list` 和目标 `wt status <编号>`，复用已登记路径。范围不唯一时改用完整组名。交接时核对 README 和工作文件，确认另一写入者已停止。收尾使用 `wt finish <编号>`、`wt cleanup --plan`，分开报告未推送历史、已合入 HEAD、未提交内容和忽略文件。快照需试恢复。回收只列候选，未经明确授权不得删除工作区、分支或 stash。
