# 指令：派生项目模板漂移升级

## 元信息

- ID：TINST-026
- 类型：项目指令
- 状态：启用
- 维护位置：`docs/ai-instructions/instructions/derived-template-drift-upgrade.md`
- 触发词：#模版升级、#模板升级、派生项目模板升级、模板漂移升级、当前模板落后多少提交、落后模板仓库多少提交、按模板仓库最新提交升级、模板差异提示词并执行
- 适用范围：派生项目查询模板漂移、预览升级或按已授权计划增量合并。

## 目标与分流

是否指定 commit 不决定在哪个仓库执行。`#模版升级` / `#模板升级` 按当前仓库角色分流。源模板仓库按 TINST-024 生成迁移说明或明确选择的资产。派生项目按本指令核对目标和基线。需要重新评估整组能力取舍时才进入 `#项目升级`。

审计、查询和预览仅给出差异与建议。`operation_mode=read_only`、`authorization_granted=false`，`review_steps` 是复核项，兼容字段 `current_session_prompt` 为空。执行权限只来自实际任务授权。无需特定客户端、源仓专用手册或任务包。仅在用户明确选用时读取指定任务包，不自动读取、复制或执行提示词。

## 取源与诊断

1. 按 `AI_START_HERE.md` 定向读取规则和项目事实，核对 `.maw/template-source.yaml` 的 `source_channel`、`template_source.applied_version` 与项目身份。仅经核验的平台主仓可以从注册绑定的独立 Seed Git 目录读取固定 commit。其它派生项目使用已验证的公共稳定发行 `latest_verified_stable` 和同版本 Kit。未知来源或旧身份先核验并预览迁移，不通过路径、URL 或缺失手册改用私有源。
2. 项目内运行 `python3 ops/scripts/plan-template-drift.py --format json`，也可使用兼容的 `mawflow project drift --root .`。先核对取源涉及的联网与临时目录权限。严格只读且无法保证无临时写入时，仅核对现有本地事实并标明未验证项。
3. 分别报告 `source_binding` 的分支、提交和工作区状态，`registered_candidate` 与 `target_commit` 的来源，实际记录的完整基线 `recorded_applied_version` 和本次比较基线，`capability_adoptions` 的分项采用范围，`seed_contract` 的版本与指纹以及 `runtime_kit_version`。缺失的事实标为未知。`behind_count` 仅为提交距离，不能作为缺失能力数。契约与提交分别判定。
4. `seed_target_mismatch` 时报告 `target_conflicts` 和原始 `template_status`，暂停自动升级。保持绑定、分支、未提交内容及项目基线不变。核对登记候选后，可在已授权绑定上用 `--target-version <40位完整提交>` 只读复查固定对象，记录与当前检出不同之处，不因此授权变更。

## 处置与回退

- `up_to_date` 仍需检查契约。`behind` 按受影响文件和现有采用记录评估增量。`seed_contract_behind` 或契约指纹漂移时先预览契约迁移。`seed_contract_unavailable` 时仅报告未验证原因。
- `baseline_missing` 或 `source_baseline_migration_required` 先查证旧基线和采用范围，预览映射及回退点。不得清空旧值、用任意 HEAD 补齐或直接认定全量采用。遇到 `ahead`、`diverged`、`public_release_behind_project` 或来源校验失败时，保留项目版本，报告待裁决差异。
- 已授权实施时，按通用计划列出取舍、允许路径、文件冲突、验证入口和回退点。对照旧版、目标版及项目当前值三方合并。保留身份、组件、代码、配置、用户规则与本机私有内容。未经授权不外发、不部署、不发布。
- 验证原有调用和受影响入口后，分项采用只更新对应能力记录。完整升级通过验收后才推进完整基线。回读提交、契约和采用情况，失败时只回退本次变更，保留原基线与未完成项。
