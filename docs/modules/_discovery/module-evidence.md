---
doc_key: docs.modules.discovery.evidence
doc_type: module_design
stage: discovery
status: active
owner: planner
tags:
  - modules
  - evidence
project_health:
  dimensions:
    - product_module_design
  evidence_level: canonical
read_contract:
  summary: "模块发现证据清单。"
  health_signal: "用于项目健康判断模块拆分证据是否足够。"
  consumes: []
  produces: []
  ai_read_hint: "评估候选模块是否可升级为正式模块时读取。"
---

# 模块证据表

候选模块进入正式模块树前，应保留足够证据，方便人工和后续 AI 复核。

| 日期 | module_candidate | 证据类型 | 证据摘要 | 来源路径或来源说明 | 置信度 | 复核人/来源 |
| --- | --- | --- | --- | --- | --- | --- |
|  |  | user_statement / requirement / page_path / api_path / table_name / code_path / task_history / release_boundary |  |  | low / medium / high |  |
| 2026-06-15 | template-secret-governance | user_statement | 用户要求当前仓库作为 `maw-project-template` 种子仓完成敏感配置治理第一阶段模板协议升级。 | 当前会话用户输入 | high | user |
| 2026-06-15 | template-secret-governance | task_history | 任务包将该能力定义为模板协议、示例、Git 凭证脚本、文档和派生项目升级资产，不实现主仓服务。 | prompts/codex/task-packs/maw-secret-governance-template-phase1-codex-tasks/PLAN.md | medium | task-pack |

## 证据使用规则

- 2026-09-27：`seed-component-governance`；用户明确增强 Seed，以 lbdevice 为主验收，并要求隔离分支；实现入口 `packages/mawflow-seed-kit/src/mawflow_seed_kit/governance_service.py`，验收基线 `docs/planning/seed-component-governance/acceptance-matrix.md`。源码/自动化证据与产品/真人验收分开，后者尚未完成。

- 用户明确命名和边界说明优先级最高，但仍需与当前代码、`.maw` 配置和 active 文档交叉验证。
- 页面、API、数据表、配置和发布边界能提升置信度。
- 一次性任务标题只能作为弱证据，不能单独支撑 confirmed leaf。
- 历史归档和旧方案只能作为参考，不作为当前事实来源。

- 2026-09-27 补验：已登录隔离工作台完成 lbdevice 六组件七字段页面/文件/CLI 回读与精确恢复，修复 JS 引号和刷新残留草稿；扁平列表整体编辑与继承重置加入候选能力。见实施记录及脱敏浏览器摘要；其余原 AC 和真人门禁继续保留。

- 2026-09-27：候选 seed-component-governance 补齐跨项目源码引用、持久网络取消、应用配置观测和调试索引单向修复；修复 runtime 本机覆盖移除和 YAML 根级元数据保留。Seed 累计 147 项及 2 子测试，应用生效与索引 E4/E5 已补；完整发行/真人门禁仍按执行台账。
