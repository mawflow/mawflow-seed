---
doc_key: capabilities.seed-component-governance
doc_type: governance
stage: development
status: active
owner: planner
tags: [seed, components, configuration]
project_health:
  dimensions: [project_audit, task_execution]
  evidence_level: canonical
read_contract:
  summary: "Seed 组件详情、生命周期、业务配置和独立 Git 的开发候选能力。"
  health_signal: "能力与写入规则归 Seed；浏览器、人工和发行门禁单独记录。"
  consumes: [packages/mawflow-seed-kit/src/mawflow_seed_kit/resources/contracts/v2/component-governance.json]
  produces: []
  ai_read_hint: "实现消费者、配置适配或迁移前读取；不可把开发候选视为已发布功能。"
---

# Seed 组件治理

`capability_key: seed-component-governance`；状态 `candidate`；归属候选模块 `seed-component-governance`。当前为开发候选能力，未发布；浏览器、人工与发行验收尚未全部完成，不能把下述接口说明视为正式发布回执。

Seed Kit 提供组件事实、配置适配、计划、受控写入与恢复。Host 负责已登记项目解析、本机鉴权、Git 访问配置和页面。项目文件是唯一事实源，Host 不维护第二份组件配置。

2.19.0 的同仓分支组件、旧消费者门禁和实际制品回执见[外部 Git 组件的分支绑定](component-branch-sources.md)。

## 契约与消费者

契约位于 `packages/mawflow-seed-kit/src/mawflow_seed_kit/resources/contracts/v2/component-governance.json`，标识 `mawflow.component_governance.v1`，附内容指纹；基础 Seed Contract 仍为 2。启用显式组件分支的候选包版本为 2.19.0；应检查能力标识、指纹和实际构建提交。正式发行按统一版本族规则执行。

| 消费者组合 | 行为 |
| --- | --- |
| 新 Host + 提供 v1 能力的 Seed Kit | 列表、独立详情、预览、确认、操作状态与恢复可用 |
| 新 Host + 缺少能力的 Seed Kit | 新接口返回 `seed_component_governance_capability_unavailable`；旧只读组件中心继续可用 |
| 旧 Host + 新 Seed Kit | 原有接口保持；独立详情页需要升级 Host；可先通过 Seed CLI 操作 |
| 不支持的配置语法 | 展示只读原因，拒绝保存；不执行 PHP/JS，也不降级为整文件覆盖 |

Python 入口为 `ComponentGovernanceService(root)` 的 `inspect/preview/confirm/operation/cancel/observe`。CLI 与 Host 使用项目被忽略的 `.local/component-governance/` 计划存储，目录 0700、计划和原文恢复材料 0600。公开返回不含本机绝对绑定目录或原文备份。

```sh
mawflow-seed-kit components list --root .
mawflow-seed-kit components show device --root .
mawflow-seed-kit components preview --root . --payload-file operation.json
mawflow-seed-kit components confirm --root . PLAN_KEY --confirm 'PLAN_PHRASE'
mawflow-seed-kit components status --root . PLAN_KEY
mawflow-seed-kit components recover --root . PLAN_KEY
mawflow-seed-kit components cancel --root . PLAN_KEY
mawflow-seed-kit components observe --root . PLAN_KEY
```

`PLAN_KEY` 和 `PLAN_PHRASE` 使用预览实际返回值。已有组件的 payload 必须携带最近详情的 `revision`；创建例子为 `{"action":"component.create","key":"example","name":"示例","type":"custom"}`。新增默认关闭，不自动创建 runtime app。Host CLI 同功能入口为 `mawflow component governance`。

Host API 基路径为 `/local/api/lite/projects/{project_ref}/component-governance`。GET 集合与 `/{component_key}`；POST `/preview`、`/confirm`、`/status`、`/recover`、`/cancel`、`/observe`；GET `/operations/{plan_key}`。确认只接受已保存计划标识和确认语，不接受客户端构造的文件内容、根目录或执行脚本。

新 Host 对实际 Seed 2.8.3 的兼容读取已验证。旧 Seed 缺少 `commands` 时不阻断 Host 启动；初始化、模板来源、迁移和源码接入写操作分别返回能力缺失，继续使用现有只读投影。具备新模块时保持原模块对象身份，Host 不复制迁移或初始化规则。新增表单必须等 Seed 返回可写能力；观察模式的集合也返回 `editable=false`。

`source.git_access_profile_ref` 仅是经过格式校验的本机逻辑引用。详情可附加 Host 的 `host_git_access`：认证、提交身份、网络策略及本地元数据原因分别呈现，不返回身份值、凭据或代理地址，不隐式检查远端。网络计划标为高影响，确认后才执行 Git。

`configuration.component_refs` 为最多 200 个已登记组件标识，明确声明配置依赖。引用视图提供依赖组件、描述符和处理入口；解除前阻止移除。旧生命周期 API 和直接 change-set 与新服务使用相同的类型化检查，确认时重新核对依赖版本。发布目标的 `app_key` 不按名称猜成组件引用；不读业务文件来推断依赖。

单次查询复用已解析的描述符；缓存不跨查询，下次读取及确认仍能发现外部编辑。缺适配器只使对应字段只读；受支持字段可独立保存，未改的未知声明及扩展原样保留。公开表单保存只合并受支持字段，不能新增或修改未知格式的声明。

项目分支约定从 `.maw/project-lifecycle.yaml` 读取，单独展示日常集成/正式发布；两者同名仅产生诊断，不切换分支、不改写项目规则。设备类型差异同样保留原声明并提示核对。

CLI 文档中的 `status/recover` 可读取已应用计划，`cancel` 接受尚未开始或正在执行的网络计划；取消已接受/完成返回成功退出码。`observe` 要求应用已声明观测入口；未接入时返回 `seed_configuration_observer_not_declared`，不能把保存记成已生效。

## 详情页与写入模型

每个组件有稳定详情入口，包含基础信息、配置值、配置声明、命令、运行声明、源码与 Git、引用与影响、操作记录。声明状态、绑定状态、Git 观测和运行效果分开显示。`optional` 从不按非空字符串解释为启用；身份 key/app_key 不支持普通编辑改名。

根目录采用 `project / governance / worktree / engineering / source` 五类引用。内嵌组件治理目录 C 可与真实工程 E 相差 `src`；旧 `cd src && ...` 命令的 cwd 仍是 C。独立组件的 C 留在治理项目，W/S/E 来自经过 Git 身份校验的本机绑定。来源缺失、描述符非法或未绑定时仍保留可诊断详情。

同一个 `repository_ref` 共享本机绑定，预览列出本项目受影响组件。不同来源 ID 即使 URL 相同，也不合并其工作树身份。支持普通 Git 和 linked worktree；bare、submodule、错误 Git 根、越界和软链路径拒绝受控写入。SSH/HTTPS 默认端口身份可等价，非标准端口参与身份比较。旧解析器产生的精确历史 identity 仅兼容读取，实际 origin 始终按当前规则检查，不隐式重写旧绑定。

读取详情只观测本地 Git。克隆与 fetch 都需单独预览确认，Host 网络执行复用 Git Access Profile。CLI 可使用明确的本地 Git 环境；携带 Host 管理的 profile 时由 Host 执行，Seed CLI 不读取 Host 私有凭据。刷新不 checkout/reset/stash。克隆完成后绑定失败保留源码供重新绑定，失败不会伪装为就绪。取消尚未确认的预览不会克隆。执行中的取消写入持久请求并终止本次 Git 子进程；清理本次未完成临时克隆，已完整检出的源码保留且不建立新绑定。操作记录区分 cancel_requested/cancelled/cancelled_source_retained。

Host 提供本机已登记项目根列表，由 Seed 按实际工作树身份汇总引用；公共结果只有项目/组件/来源标识。绑定候选和当前工作树的引用一起预览，确认前重新扫描。引用变化拒绝旧计划；无法读取的已登记项目明确报告，不能假定没有引用。CLI 未接入注册表时明确标注只扫描当前项目。

组件移除只移除治理注册及预览列出的可联动声明，强引用阻塞；源码和描述符保留。组件、runtime、发布目标、设备应用中同名 `app_key` 按关系类型处理，不执行裸字符串批量替换。

## 声明式业务配置

配置字段写在组件 `.maw.component.yaml` 的 `configuration.items`。最小例子：

```yaml
configuration:
  source_write_paths: [config/application.json]
  items:
    - id: application-name
      label: 应用名称
      format: json
      selector: [name]
      target:
        root_ref: engineering
        relative_path: config/application.json
      value_schema:
        type: string
        maxLength: 120
      effect: restart_required
```

独立仓必须明确 `source_write_paths`，不会把治理目录权限自动扩大到整个源码仓；内嵌组件继续与描述符 allowed/forbidden 路径取交集。`module_key` 可进一步收紧为已登记模块范围，是项目所有者主动缩小本次操作范围的上下文，不是新增的多用户 RBAC 身份机制。

支持 YAML、JSON、JSONC、ENV、properties、INI/CONF、受限 PHP/JS 静态字面量。值类型包括 string/integer/number/boolean/null，以及这些标量组成的扁平列表。列表使用 `value_schema: {type: array, items: {type: string}, maxItems: 200}` 声明，整体替换；YAML/JSON/JSONC/PHP/JS 的静态列表可写，行式配置、复合对象、动态或含内部注释的列表保持只读。空列表 `[]` 与重置本层键语义不同。配置文件不超过 2 MiB，每组件至多 200 字段、每字段至多 16 来源。注释、非目标字段、换行和权限尽量按原字节保留；歧义语法（重复键、YAML 锚点、动态表达式、无法保证无损的转义）显式只读。未知扩展声明保留，不接受执行钩子。

多来源用 `sources`、`merge_strategy: first_match | last_wins` 和 `write_source`，展示每层值和有效来源。修改低优先级文件只表示该文件保存；重置删除当前层键，随后重新设置可以重新建立覆盖。动态或无法解析的高优先级来源显示未知，不把低优先级值冒充最终值；已经读取的静态值不会因缺少写入权限而变为未知。

计划预览列出影响级别、命令及逻辑工作目录、配置字段及有序来源、独立源码授权范围。旧命令编辑会把原有隐式工程根保留为明确声明并列入计划，避免命令格式变化使业务配置改指治理目录。

秘密字段隐藏且只读，新秘密使用既有凭证引用机制。含明文凭据的旧命令保留原文并只读；修改其他命令不会回写掩码。命令保存只更新声明，shell/manual/external_tool 分开，HBuilderX 人工步骤不会送入 shell。

## 并发、恢复和运行效果

30 分钟有效的计划冻结项目/来源身份、HEAD、描述符/引用指纹及目标摘要。确认时重新校验根、权限和字段声明，先核对全部目标再写入。事务使用物理文件锁和项目操作锁，CLI 与 Host 同时操作也遵守同一边界；同一计划确认幂等。

跨文件/跨仓写入有逐文件 journal。公开操作状态与恢复结果中的每个文件携带 `root_ref: project | worktree`、相对路径与状态；不暴露物理绝对目录，旧消费者可忽略新增的根标识。写入失败只撤回摘要仍匹配本次操作的文件；外部新改动保留并报告 `recovery_required`。进程中断后从操作记录恢复。已完成保存不会因重试覆盖后来修改；成功保存不提供任意历史版本覆盖式回滚。

业务配置保存成功返回 `effect_status: persisted`，操作记录附文件回读时间。不会因此重启应用、触发设备/OTA/发布，也不自动 commit/push。页面“检查本次配置运行效果”或 CLI `observe` 只读取已登记本机应用，不能提交自报的 verified 或任意探测 URL。

应用需主动接入 `mawflow.component_configuration.observation.v1`：在 `configuration.observer_app_key` 选择同组件运行应用；使用其 `local_url` 的 loopback HTTP 主机/端口及 `healthcheck_path`。不跟随跳转、不使用代理或凭据、不接受远端地址。没有适配应用时保留 persisted，不把普通 HTTP 200 当作生效证据。

响应例子（配置 ID 与声明一致，值来自进程实际加载结果）：

```json
{"schema":"mawflow.component_configuration.observation.v1","instance_id":"local-process-1","loaded_at":"2026-09-27T13:00:00+00:00","configuration":{"application-name":"示例"},"checks":[{"key":"consumer-ready","passed":true}]}
```

Seed 比较本次文件摘要、声明 revision、带类型的实际消费值及加载时间。加载时间不得早于持久化，也不得虚构未来时间；条件满足才记 applied，非空指定检查全部通过才记 verified。每步附操作 ID、时间和进程身份，公共回执不记录配置原文。后续文件/声明改变会拒绝重用旧保存进行新观测。既有证据是对应操作当时的历史记录，不能替代另一环境或后来版本的验收。

业务项可声明 `runtime_index: {app_key: example, field: api_base_path, scope: local}`，支持五种入口/路径字段的明确同值关联。页面显示业务真源与调试索引差异；`configuration.index.repair` 只生成业务值到索引的单向计划，确认前复核业务文件摘要。独立编辑索引不覆盖业务文件，也不推进运行效果状态。

## 增量升级与验证

客户交付映射不改变组件的源码模式。显式声明 `customer_code_mirror.forbid_nested_git_metadata`，或仓库映射声明 `plain_directory_no_nested_git` / `forbid_nested_git_repository` 时，映射目录内禁止绑定独立 Git，即使该子目录已被外层 Git 忽略。仓库、发布和环境的 `.d/*.yaml` 分片参与引用预检；绑定与配置编辑不会改写客户分支或镜像映射。

1. 先升级/选择具有能力指纹的 Seed Kit 候选构建，再升级相容 Host 消费方；只读发现不迁移项目。
2. 保留 app_key、模块、环境/profile、客户映射和真实工程。为需要编辑的静态字段逐项增加声明，独立来源先绑定本机工作树。
3. 旧内联 source 可显式执行 `source.consolidate`。旧组件绑定与既存共享绑定的目录/Profile 有冲突，或多个既存同身份 source 无法唯一匹配时阻塞；相同绑定保留 canonical 原文与时间；检查预览后才应用。
4. 重复确认原计划幂等；中断通过原计划状态恢复。不要整包覆盖派生项目，不复制其他设备的真实 `.local`。
5. 运行 `tests/test_component_governance.py`、`tests/test_component_governance_matrix.py`、`tests/test_component_governance_actmp.py`、`tests/test_seed_kit_v2.py`、公开 payload 检查，以及干净安装后的 `tests/component_governance_distribution_smoke.py`。公开载体测试必须按 manifest 实际物化后运行；源码 CLI 不要求预先存在 wheel 安装元数据。E4 浏览器、E5 应用消费、E6 人工/发行证据分别登记。
