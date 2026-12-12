# 技能来源和边界

[来源与目录](sources.toml) 只收录可从固定 Git 提交重建的包。核对 [版本锁](versions.lock.toml) 和 [名称规则](aliases.toml) 后再安装。这里列出的是版本快照，当前上游可能不同。

| 来源 | 锁定版本 | 技能数 | 本机处理 |
|---|---|---:|---|
| [pstack 镜像](https://github.com/backnotprop/pstack) | 0.15.48 | 59 | 使用 pstack- 前缀，和本地约定一致 |
| [Agent Skills](https://github.com/addyosmani/agent-skills) | 0.6.19 | 26 | 使用 agent- 前缀，保留同名本地 TDD 和疑问驱动技能 |
| [Ponytail](https://github.com/DietrichGebert/ponytail) | 5.4.0 | 7 | 保留原名，现有同名入口优先保护，Hooks 由宿主管理 |

三份上游在对应提交均附 MIT 许可。安装时保留来源包的 LICENSE、引用资料及原有调用策略。不上传插件缓存、脚本副本或本机账户配置。启用前检查上游的脚本、工具调用与权限。安装技能不会自动执行上游安装程序或启用 Hooks。

## 需要使用原生安装的扩展

[Superpowers](https://github.com/obra/superpowers)、[gstack](https://github.com/garrytan/gstack)、[OpenAI Skills](https://github.com/openai/skills)、[Playwright CLI](https://github.com/microsoft/playwright-cli)、[Vercel Skills](https://github.com/vercel-labs/skills) 涉及各自的命令、宿主集成或安装约定。保留上游引用，由用户依照对应项目文档选择，不混入自动恢复。避免用多个管理器重复安装同一包。
