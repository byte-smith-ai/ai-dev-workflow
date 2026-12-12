# 角色套餐与任务场景

建议先运行 `wt skills recommend --profile java` 阅读具体入口，确认适用后再安装。数量不计基础的 5 个工作流技能。

| 套餐 | 数量 | 适用团队 | 来源 |
|---|---:|---|---|
| [minimal](../skill-registry/profiles/minimal.toml) | 3 | 离线试用、写作、回归和精简 | builtin |
| [java](../skill-registry/profiles/java.toml) | 12 | Spring、迁移、领域与代码质量 | builtin、Agent Skills |
| [frontend](../skill-registry/profiles/frontend.toml) | 9 | 前端工程、可访问性、性能和浏览器 | builtin、Agent Skills、pstack |
| [architect](../skill-registry/profiles/architect.toml) | 11 | 边界、选型、系统与契约评审 | builtin、Agent Skills、pstack |
| [full](../skill-registry/profiles/full.toml) | 108 | 明确需要所有已审核技能的空白环境 | 16 个本地通用技能和 92 个上游技能 |
| personal | 按清单 | 需要个人偏好、中文入口和定制差异 | 个人目录中的 skills.toml |

## 一次跨仓退款需求

1. **澄清**。用 `workflow-requirements` 确认旧客户端缺字段、用户重复提交等可判定条件。需要反例时再用 `workflow-assumptions`。
2. **设计**。选 `workflow-design` 拆分开发任务。状态规则不清时选 `workflow-domain-model`，接口边界不清时选 `pstack-architect`。先支持旧客户端，再改前端。
3. **实现**。Spring 事务移动用 `workflow-spring-refactor`。减少不必要的结构时从 `ponytail`、`workflow-simplify` 中选一个。
4. **回归**。用 `workflow-test-first` 聚焦重复请求，或显式选择 `pstack-tdd`。前端交互问题可选 `agent-browser-testing-with-devtools`，执行前核实浏览器和环境授权。
5. **排查与审查**。用 `agent-debugging-and-error-recovery` 定位首个错误边界，用 `workflow-review` 对照跨仓差异。深度复核可以另选 `agent-code-review-and-quality`。
6. **交接与收尾**。用 `workflow-technical-writing` 精简说明，`workflow-workspace` 核对未交付内容。同一阶段按需选一个主技能。交付和清理仍按原授权执行。

示例请求可直接发给代理。

> 使用 workflow-spring-refactor，只读检查订单确认方法拆分后事务边界和重试行为有没有变化。先列出能触发差异的输入，再给最小验证方案。不要推送。

完整示例见 [双仓演示](../examples/full-development-cycle/README.md)。
