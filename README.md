# AI 协同开发工作流

给同时维护多个 Git 仓库、需要在 Codex 与 Antigravity 之间接手任务的开发者。用一个需求号找到文档、工作区、差异和最近一次本地验证。换机器时可以重新安装规则和工具。

```text
  需求 10001 · 退款原因
     ├── docs/10001-退款原因/README.md        唯一进度入口
     ├── worktrees/dev_10001_refund/api       后端修改
     └── worktrees/dev_10001_refund/web       前端修改
                         ↓
        核对差异 → 定向验证 → 人工授权交付 → 验收后归档
```

## 第一次使用

面向 macOS，要求 Git 2.39+、Python 3.11+。核心 CLI 只用标准库。可先读 [安装内容和冲突策略](docs/快速开始.md)。安装器会预览或创建文件，遇到已有同名文件会停止。

```bash
git clone https://github.com/byte-smith-ai/ai-dev-workflow.git
cd ai-dev-workflow
./install.sh --dry-run
./install.sh
./install.sh --check
export PATH="$HOME/.local/bin:$PATH"
wt doctor
wt dashboard
```

首次希望逐项选择时，把上面的 `./install.sh` 换成 `./install.sh --choose`。已有工具配置时建议先试 [隔离演示](examples/full-development-cycle/README.md)，无需改动真实 HOME。默认主分支是 `main`，采用 `release` 或其他分支请先设置 [配置](docs/配置说明.md)。

## 开发时怎么用

| 场景 | 命令 | 行为 |
|---|---|---|
| 接手任务 | `wt resume 10001`、`wt summary 10001` | 对照 README、任务、验收和实际 Git 状态 |
| 建立需求 | `wt create 10001 refund api web` | 联网读取分支，写入本地分支和工作区 |
| 导航 | `wt list`、`wt status 10001`、`wt open 10001` | 只读定位真实 checkout |
| 审查 | `wt diff 10001`、`wt review 10001` | 分开已提交、暂存、未暂存、未跟踪 |
| 选验证范围 | `wt verify 10001` | 仅生成计划。指定仓库并加 `--run` 才会执行 |
| 决定是否交付 | `wt delivery 10001` | 只查本地引用，未确认项返回非零 |
| 环境工作区 | `wt qa api`、`wt dev api` | 默认定位，显式 `--create` 才会建立 |
| 收尾 | `wt finish 10001`、`wt cleanup --plan` | 查看遗漏仓库、风险、已有快照和目录大小 |
| 备份 | `wt archive 10001`、`wt restore 10001` | 本机文件副本，恢复到新目录 |
| 主仓维护 | `wt branches`、`wt sync --check`、`wt doctor --monthly` | 离线盘点。实际同步需另行执行 `wt sync api` |

## 从哪里读

- [设计理念](docs/设计理念.md) · [完整 N1–N8 流程](workflows/requirement.md) · [单仓](examples/single-repo/README.md) · [多仓](examples/multi-repo/README.md)
- [工作区管理](workflows/worktree.md) · [AI 交接](workflows/handoff.md) · [验收和交付](workflows/delivery.md) · [归档恢复](workflows/cleanup.md)
- [换机指南](docs/换机指南.md) · [开源工具与 Skills](docs/工具与Skills.md) · [巡检](automation/maintenance.md) · [常见问题](docs/常见问题.md) · [实践建议](docs/最佳实践.md)

本项目不包含业务仓库、组织审批、凭据、个人会话或自动发布。只在可信项目中执行构建命令和 Git 写操作。任何快照均需单独保管。[贡献指南](CONTRIBUTING.md) · [变更记录](CHANGELOG.md) · [MIT](LICENSE)
