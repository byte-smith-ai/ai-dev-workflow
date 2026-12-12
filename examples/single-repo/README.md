# 单仓示例

在已经初始化的工作根下，假设 api 的远端主分支与配置一致。只读任务可直接查主仓。需要隔离修改时运行以下命令。

```bash
wt create 10001 refund api
dir=$(wt open 10001) && cd "$dir"
git status --short --branch
wt diff 10001
wt verify 10001
```

同名目录已存在时先核对实际分支。只有一个工作区时 open 输出该仓库路径。
