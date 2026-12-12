# 终端工具与 AI Skills 推荐

只装你会用的部分。下列推荐来自日常开发环境。核心 CLI 只需 Python 和 Git，工具及第三方 Skills 均为可选项。第三方代码和许可由上游维护，安装前核对作者、版本、授权范围及脚本。

## 终端工具

| 什么时候用 | 项目 | 实际用法 |
|---|---|---|
| 在多个 JDK、Node 项目间切换 | [mise](https://github.com/jdx/mise) | 在目标目录执行 `mise current`，按项目设置本地版本 |
| 查 GitHub 状态 | [GitHub CLI](https://github.com/cli/cli) | `gh repo view`、`gh pr checks` |
| 从几百个文件查调用方 | [ripgrep](https://github.com/BurntSushi/ripgrep) | `rg -n 'refundReason' src` |
| 筛选需求 | [fzf](https://github.com/junegunn/fzf) | `wt list | fzf`，确认后再打开 |
| 带行号查看文件 | [bat](https://github.com/sharkdp/bat) | `bat -n README.md` |
| 快速了解目录 | [eza](https://github.com/eza-community/eza) | `eza --tree --level=2` |
| 核对 JSON 结构 | [jq](https://github.com/jqlang/jq) | `jq 'keys' example.json`，避免打印整个响应 |
| 任务间存在依赖时 | [Beads](https://github.com/gastownhall/beads) | 已启用的项目使用 `bd ready`。不要为普通编码自动建单 |
| 前端依赖隔离 | [pnpm](https://github.com/pnpm/pnpm) | 按项目锁文件安装，共用 store，各工作区单独保留 node_modules |
| Java 模块验证 | [Maven](https://github.com/apache/maven) | 先查 `mvn -version`，再按模块、测试类缩小验证范围 |

[Homebrew 清单](../bootstrap/macos/Brewfile) 只覆盖第一批基础工具。Node、pnpm、Maven、Beads 等需按实际环境选择。安装多个来源时可用 `type -a bd` 或 `type -a node` 核对优先级。

## 可选第三方 Skills

`v1.1.0` 可通过 [安装指南](Skills安装指南.md) 引用三个锁定上游。参阅 [角色选择](Skills使用场景.md) 和 [通用技能目录](通用技能迁移清单.md)。

| 场景 | 上游 | 建议 |
|---|---|---|
| 架构反例、回归设计与影响评估 | [pstack](https://github.com/backnotprop/pstack) | 选 pstack-architect、pstack-tdd 或 pstack-blast-radius |
| 找到过度设计 | [Ponytail](https://github.com/DietrichGebert/ponytail) | 先查已有实现和依赖，再做最小完整改动。保留必要验证 |
| 需求、评审和调试 | [Agent Skills](https://github.com/addyosmani/agent-skills) | 按需选 spec-driven-development、code-review-and-quality、debugging-and-error-recovery、test-driven-development、git-workflow-and-versioning |
| 浏览器行为回归 | [Playwright CLI](https://github.com/microsoft/playwright-cli) | 在离线测试站点检查用户操作。截图、Trace 和登录态不得随代码发布 |
| 新建、维护和查找 Skills | [OpenAI Skills](https://github.com/openai/skills) · [Vercel Skills](https://github.com/vercel-labs/skills) | 优先读 SKILL.md，检查工具权限、外部请求和执行脚本，再按宿主安装 |

这些上游是参考来源。没有把本机个性化版本、插件缓存或第三方技能目录打包进来。不要同时加载功能相同的多个版本。

## 项目自带的五个原创 Skills

- [需求分析](../skills/workflow-requirements/SKILL.md) 识别验收条件和范围缺口
- [技术设计](../skills/workflow-design/SKILL.md) 将约束映射到可验证的任务
- [代码审查](../skills/workflow-review/SKILL.md) 跨仓查契约与风险
- [故障排查](../skills/workflow-debug/SKILL.md) 先区分当前变更与基线
- [工作区管理](../skills/workflow-workspace/SKILL.md) 找到、交接或收尾工作区

首次安装用 `--choose` 选择 Skills 模块，或在配置中设置 `agents.skills = false`。安装后重开工具会话，尝试“只读检查 10001 的工作区和遗漏仓库”，应先确认范围，不创建目录或删除文件。
