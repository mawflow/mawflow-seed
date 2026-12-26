# AI 项目指令

这里记录对 AI 说的意图，不是 Shell 命令。AI 必须先读取 `AI_START_HERE.md` 和 `.maw/agent-entry.yaml`，再把意图映射为可验证的项目操作。

- `初始化项目`：检查 Git 与 Seed 状态，建立项目治理骨架。
- `初始化组件 <key>，类型 <type>`：调用或等价执行 `mawflow component init`，默认不启用。
- `采纳组件 <path>，标识 <key>`：保留现有源码并纳入组件治理。
- `启用组件 <key>` / `禁用组件 <key>`：显式切换组件状态，不删除目录。
- `检查项目` / `检查组件 <key>`：运行 doctor 并解释阻塞项。
- `发布上线`：按项目定义的发布环境与审批边界执行；不自动等同于生产发布。

跨 AI 工具转交任务时使用 `CHATGPT_TO_AI.md` 的通用格式。

- `#Seed反馈` / `#Seed复盘` / `#Seed优化报告`：按 [TINST-042](docs/ai-instructions/instructions/seed-feedback.md) 从可访问的任务经验生成脱敏建议报告；`#Seed反馈：评审 <报告>` 接入既有种子仓回流流程。

- `#更新动态` / `#T043`：按 [TINST-043](docs/ai-instructions/instructions/generate-update-notes.md) 默认生成最近100条；`#更新动态 --all` 或 `#更新动态：全部` 生成全部已记录历史；日常更新追加权威片段，支持云端 Markdown 分页。

- `#模版升级` / `#模板升级` 依照 [TINST-026](docs/ai-instructions/instructions/derived-template-drift-upgrade.md) 只读核对来源、基线、目标、能力采用和契约。派生项目采用已验证公共稳定 tag 与同版本 Kit，仅经核验的平台主仓可使用注册绑定的固定提交。冲突时停止升级，保留项目事实。授权后按通用计划增量合并。

- `#规范` / `#阶段规范` / `#T044`：按 TINST-044 查询六阶段、项目适用规则、任务清单及证据声明；不授予执行或发布权限。

- `#发布全部`：按默认环境和选定部署目标检查全部候选，只发布相对各组件上次成功提交有变化的部分；支持 `#发布全部 到 <env>`。多目标须明确选择。

- `#配置诊断：<症状/入口/环境>`：只读核对配置来源、引用和消费者。
- `#配置修复：<症状/入口/环境>` / `#T045`：按 [TINST-045](docs/ai-instructions/instructions/configuration-repair.md) 预览修复并分层回读。

```text
#配置诊断：已保存的目标在执行入口报缺失；只读定位
#配置修复：修复读取断点，保留目标和凭据，验证原入口和工作台回读
```

本地产品工作台是 Seed 规范可视化和 Seed 项目管理入口，采用版本、Kit/Host 支持和实际验证分别记录。
