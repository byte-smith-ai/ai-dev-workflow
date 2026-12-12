# 多仓示例

假设 api 和 web 分别处理退款原因的保存与输入。先看旧客户端缺字段时的行为，再安排发布先后。

```bash
wt create 10001 refund api web
wt resume 10001
wt review 10001
wt delivery 10001
wt finish 10001
```

多个仓库共用同一组时 open 返回组目录。在仓库子目录执行 Git 命令。delivery 遇到任何一仓未提交或远端引用不一致会返回非零。不能将一仓的提交或测试当作全组完成证据。
