# 定向验证

```bash
wt verify 10001
wt verify 10001 --repo api
wt verify 10001 --repo api --run
```

前两条只列计划。执行前查看命令、测试选择和项目脚本，确认隔离。工具不会提供沙箱，Maven 离线模式也无法限制测试代码的网络访问。

- Java 优先使用 mise.local.toml、mise.toml，再查 POM 和本地父 POM。macOS 按版本选择具有 javac 的 JDK，其他系统使用匹配的 JAVA_HOME。选择影响模块及同名测试。缺少精确匹配时仅 test-compile。检查实际测试数和跳过项。
- 前端根据 pnpm 锁与项目脚本选择变更的 Vitest 文件或 type-check。独立安装依赖。交互变化补充浏览器验证。
- 项目范围不明时手动选命令。跨仓需要发布本地 SNAPSHOT 时，获准后可用 `wt guard 10001 api -- mvn -o install`。每个需求共享单独缓存，首次可能缺少依赖。普通 verify 不自动安装产物。
- `--run` 在 Git 管理目录写入最近验证的时间、类型、退出码和版本摘要。HEAD、基线、暂存或工作文件变化会使记录失效。环境变量、忽略文件、外部依赖和系统配置可能改变结果，仍需核实。
- 测试命令成功、编译成功和业务验收分别记录。提交前复用条件未变的证据。
