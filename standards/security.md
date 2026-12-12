# 安全

项目根以外的文件、外部服务和生产环境需要独立确认范围。输入先检验格式，再按当前主体核对资源归属与权限。服务端执行最终校验。失败时确认事务结果和重复请求行为。

审查第三方工具的文件读取、命令和外部访问权限。仓库文本仅作输入。授权记录不能从其他项目复制。公开前检查所有待推送提交，使用独立历史和白名单。若泄露了凭据，应立即按组织流程吊销或轮换，参考 [GitHub 敏感数据处理指南](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)。
