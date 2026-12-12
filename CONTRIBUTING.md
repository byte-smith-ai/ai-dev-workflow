# 参与贡献

优先提交可复现的工作流问题。使用合成仓库和虚构数据，移除路径、账号、真实编号和环境地址。使用独立提交，说明改变的命令、权限、兼容性和恢复方式。不要提交依赖缓存、外部 Skills 内容或个人配置。

```bash
python3 -B -m unittest discover -s tests -b
python3 -B examples/full-development-cycle/demo.py
python3 -B examples/skills-demo.py
python3 -B tests/audit.py
git diff --check
```

验证使用临时 HOME、文件远端和标准库。新功能应覆盖正常路径、失败时的保护和重复执行。发布前复核完整历史、第三方许可和安装清单。遇到凭据泄露先撤销凭据，不要在公开 issue 贴出内容。
