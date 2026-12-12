# Git 工作区

主仓跟随配置的稳定分支。业务、紧急修复和环境集成各用独立目录。先定位，确实需要隔离时再创建。

```bash
wt list
wt status 10001
wt create 10001 refund api web
dir=$(wt open 10001) && cd "$dir"
wt create --hotfix 10002 retry api
wt qa api
wt qa api --create --branch qa_1.2.0
wt dev web --create --branch dev_2.1.0
```

- 省略仓库名时从 Git common dir 推断。多仓顺序执行，失败保留先前已创建的工作区，复核后重试。同号不同短名、分支占用、目标链接或登记异常要先处理。
- 新需求基于远端稳定分支，已有同名分支保留历史。已检出的目录只复用，不自动快进。集成目录遇到版本切换要先核对历史、未提交及未推送内容。QA 默认优先无版本分支，否则选最高点分版本。Dev 多版本要指定。
- `wt sync --check` 只读本地引用。实际 `wt sync api` 只抓取目标基线，跳过非主分支、暂存、分叉、在途 Git 操作和业务修改。不会自动 stash 或重置。指令变动和删除另行确认。
- 通过宿主创建工作区时检查其根目录和自动归档设置。两种工具优先直接打开已登记的共享路径。迁移请使用 Git 的 worktree move，随后检查依赖脚本中的旧路径。
- 已存在的同路径同内容未跟踪指令在交付检查中单列。实际清理仍保护所有文件。
