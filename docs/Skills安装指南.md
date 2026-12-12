# Skills 安装指南

适用分支为 `v1.1.0`。Git 2.39+、Python 3.11+，以 macOS 为主要环境。核心 CLI 无额外 Python 依赖。首次使用前先看 [包来源与许可证](../skill-registry/README.md)。

## 1. 已有环境先盘点

在源码根目录运行以下命令。即使 PATH 里的 wt 是其他项目提供的，也能用分支内的版本检查。

```bash
python3 -B bin/wt skills list
python3 -B bin/wt skills doctor
python3 -B bin/wt skills recommend
python3 -B bin/wt skills install --profile minimal --dry-run
```

`doctor` 对同名、失效、摘要不一致和版本偏差返回非零。先核对冲突来源，保留现有工作成果。已有原生插件时避免同时由另一个安装器注册。可按 [冲突与优先级](Skills冲突与优先级.md) 缩小选择。

## 2. 选择安装方式

### 新电脑

在空白环境执行 [README 快速安装](../README.md)。安装器默认提供 5 个基础技能和命令入口，第三方包需要后续明确选择。已用本项目管理的旧版本先在同一克隆中切换分支，执行 `./update.sh --dry-run`，核对后执行 `./update.sh`。若存在同名外部入口，安装器会停止。

### 单独试用

仅需可选技能时，在源码根目录使用 `python3 -B bin/wt skills ...` 替代下文的 `wt skills ...`，无需覆盖现有 wt。若只想体验基础操作，可在一次性 HOME 运行离线试用。

```bash
python3 -B examples/skills-demo.py
```

### 从小套餐开始

```bash
wt skills recommend --profile minimal
wt skills install --profile minimal --dry-run
wt skills install --profile minimal
wt skills doctor
```

只装 16 个通用技能可用 `wt skills install builtin`，不联网。完整安装某一个上游包用下列命令，按需选择一条即可。

```bash
wt skills install pstack
wt skills install agent-skills
wt skills install ponytail
```

[角色套餐与场景](Skills使用场景.md) 支持仅注册部分技能。工具下载锁定提交的必要目录以保留相对引用，只有选中的入口会链接到宿主目录。目录共用同一份文件。不要直接编辑软链接指向的源文件。

## 3. 自选清单和个人恢复

创建一个 UTF-8 TOML 文件，例如 `~/skills.toml`。使用 [来源清单](../skill-registry/sources.toml) 中的上游原名，builtin 使用 [通用技能清单](通用技能迁移清单.md) 中的新技能名。`["*"]` 表示选中整个包。

```toml
[packages]
pstack = ["architect", "tdd"]
agent-skills = ["code-review-and-quality"]
builtin = ["workflow-test-first"]
```

```bash
wt skills restore --from ~/skills.toml --dry-run
wt skills restore --from ~/skills.toml
wt skills list
wt skills doctor
```

已用 `./install.sh --profile ~/private-workflow` 导入个人配置时，直接执行 `wt skills restore --dry-run` 和 `wt skills restore`。也可用 `wt skills install --profile personal`。未指定个人配置时，默认查找 `~/.config/ai-dev-workflow/skills.toml`。清单选择是**增量**的，缩小清单不会删除现有技能。

## 4. 导出和换机

```bash
wt skills export --to ~/skills-export.toml
wt skills export --discover
```

默认导出由此工具管理的选择、版本锁和差异摘要。省略 --to 时输出 TOML，指定文件时拒绝覆盖。--discover 新增识别已知别名和已启用的三个同源插件，按本项目锁定版本生成建议，不能证明当前插件实际版本、已启用范围或本地差异。它不会导出任意用户目录、脚本或凭据。

普通清单复制到新电脑后用 --from 恢复。带有 [overrides] 的清单需同时保留原有同级 overrides/ 目录和许可说明，摘要无法还原正文。保留对应工作流版本，尤其是 builtin 的内容摘要。个性化差异只存入私有位置。

## 5. 更新与边界

```bash
wt skills outdated
wt skills outdated --remote
wt skills update pstack --dry-run
wt skills update pstack
```

默认只比较安装记录和工作流版本锁。加 --remote 查询已安装包上游 HEAD，出现差异仅供审核。更新命令以当前审核通过的锁为上限，不自动跟随 HEAD。先从已审核的工作流分支更新源码，再执行 ./update.sh 刷新运行副本。个人定制要同步更新基线和摘要，必要时用 `wt skills update pstack --from ~/skills.toml`。

管理记录位于 `~/.local/share/ai-dev-workflow/skill-packs/installed.json`。安装器与技能包各自管理生命周期。工作流的卸载与回滚不会删除已选技能、旧版本目录或手工维护的插件。没有自动清理、执行第三方脚本或修改 Hook 的步骤。更换版本时仅切换核对过的托管链接。

## 6. 验证宿主

重启目标工具或开启新会话，检查技能列表。让代理“只读使用 workflow-test-first 解释这个回归用例缺了什么”，核对所选技能名及回答范围。文件安装检查无法证明客户端已加载、自动触发或外部依赖可用。
