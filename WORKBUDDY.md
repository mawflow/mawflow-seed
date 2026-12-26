<!-- mawflow:bootstrap:start -->
# WorkBuddy 项目入口

先读取 [AI_START_HERE.md](AI_START_HERE.md)、[入口表](.maw/agent-entry.yaml) 和 [共享规则](.maw/agent-rules.yaml)。
本文件仅补充客户端操作方式。按任务读取项目、组件、模块和阶段权威。入口冲突或必读未完时保持只读，报告来源和待补项。
只读不创建文件、记忆或来源记录。修改前核对授权、允许和禁止路径、可用命令及数据外发范围。不自动读取私有目录、prompts 或归档。

## 桌面端 workbuddy
确认当前文件夹和任务。若未发现入口，显式要求读取项目根的 WORKBUDDY.md。区分文件对话与代码开发。不替用户更改权限、模型或记忆设置。无法核验的后台行为标为未知。

## 命令行 workbuddy_cli
codebuddy 和 cbc 共用本入口。子目录执行先确认项目根。一次性任务关闭会话持久化，单独限制自动记忆、MCP 和工具。只读禁用 Edit、Write 与 Bash。不得把 Seed 身份传给客户端的 --agent，不擅自切换模型或账号。

## 验收和交接
核对实际文件差异、退出状态和测试证据。按 [跨工具交接](CHATGPT_TO_AI.md) 交付公开摘要。换工具新建轮次，重新核对输入、权限和未提交改动。禁止复制私人对话和凭据。生产者声明、独立复验、发布和真人验收分开记录。
<!-- mawflow:bootstrap:end -->
