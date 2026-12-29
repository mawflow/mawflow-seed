# 模板变更记录

## Unreleased

## v2.19.2（发行候选）

- 指定相同来源、版本和项目参数时，新目录、空目录和空 Git 仓使用同一套入口和规则。建项会核验 Agent 入口，新建本地仓按项目生命周期选择初始分支，已有 Git 分支保持原样。
- 使用 `project init --plan` 检查存量项目时，不在项目中写入迁移计划。正式接管保留已有规则，补齐缺失的模板入口。发现并发变更时保留最新文件。
- Agent 入口诊断区分模板导航与项目附文，缺少必读规则时列出补读项。项目可按仓库、目标引用和动作记录 Git 授权，模板不预授推送或发布权限。

## v2.19.1（开发候选）

- WorkBuddy 桌面与命令行共用独立的 [专用入口](WORKBUDDY.md)，保留团队配置。跨工具接手核对当前授权、输入和未完成项。
- 检查发布目标、测试覆盖、规范意图与规则漂移。必读来源缺失时提示补读。随包升级同步六阶段正文并提示本地冲突。

## v2.19.0（私有开发候选）

- 外部 Git 组件可按完整分支分别绑定本机工作树。省略分支的项目继续使用原共享绑定。
- 已声明分支时，消费者需要识别对应能力，发布回执固定组件来源提交与制品字节摘要。采用步骤见[同仓分支组件升级说明](docs/template-migrations/20261209-component-branch-sources.md)。

## v2.18.0（发行候选）

- 新增组件详情、配置校验、独立源码绑定和可恢复的变更事务。保存组件声明不会执行应用命令。
- 保留本机绑定记录的私有范围，并兼容旧绑定标识。组件能力可按独立指纹验证，Seed Contract 保持 2。

## v2.17.2

- 修复package模板升级遗漏distribution版本、template_version和实际模板树摘要，锁与来源在同一确认/恢复事务更新。
- 同版本也核对并修复残留元数据；正确状态重复执行零写入，离线复用已安装模板。
- 模板树变化使旧预览失效，保留来源身份、自定义字段和项目事实；中断恢复还原两个元数据原文。
- 补充旧版、同版、幂等、预览和中断恢复回归，Git/Kit同版2.17.2、Contract保持2。

## v2.17.1

- WorkBuddy明确身份复用共享AGENTS入口，补齐Seed锁、来源和有界读取导航。
- 明确只读及owned_paths约束覆盖Agent记忆写入，保留越界失败及条件性复验边界。
- 补齐事件输入、稳定证据与可变检查点接续说明，环境准备由控制侧负责。
- Git/Kit同版2.17.1、Contract保持2，增量采用保护项目事实及历史来源。

## v2.17.0（发布候选，隔离验收通过；暂不发布）

- Seed维护发行自动选择并递增语义版本，不再单独确认版本号；中文“到生产”准确解析为production，公开tag保持不可变。

- 口径全文按章节阅读，人工直接新增、编辑和删除；自然语言修订按精确版本批量确认，删除保留历史。
- 新增口径基线初始化、只读审计和漂移修复声明及工具，完整盘点和覆盖缺口不由主题数量推定。
- 档案明确收录、七类分类、固定正文版本、失败续作和受管原件引用；五类交付结构同版提供。
- 动态区分内外表述，明确成员批次冻结与Markdown导出；发布版本绑定候选和目标，结果回读原发布领域。
- 公开执行材料按task/run冻结，保留理解偏差与失败恢复，长材料分段、有来源摘要和缺口声明。
- 来源v4/工作事件v3向后读取历史，新字段不允许旧写器降级；Git/Kit同版，Contract保持2。
- 自然语言理解案例、用户纠偏、精确消费及反馈复用现有口径来源；新会话按范围召回并读取完整案例，候选不自动生效。
- 纳入官方浏览器工具优先与连接恢复边界、Host保存后的批次精确确认修复；Kit分发排除Python字节码缓存。

## v2.16.0（发布候选）

- 新增通用项目口径协议、离线CLI、人机对话、精确版本确认、AI消费声明与固定档案生成；档案实质修订和问答变更采用同一原子来源事件，失败不提前激活新口径。
- 区分人工确认口径和 AI 理解候选，按任务范围记录精确版本消费回执；支持业务/技术问答、待办、疑义和风险确认。
- 交付档案与口径修订共同确认，任务摘要与中文更新动态形成可回溯闭环；通用规范及离线实现随 Git/Kit 同版交付。

## v2.15.0
- 统一跨工具任务生命周期、异常恢复和资源收尾；借用浏览器标签交还控制，临时标签按工具清理，成果/交接保留须可说明。
- 现有任务快照新增可选生命周期扩展与离线校验；执行、验收、部署和资源回收分别判断，旧项目无扩展明确not_adopted。
- Seed/Kit同版分发规范、Schema、例子、Agent触发和增量升级资产；不自动安装Host或批量清理历史资源。

- 新增 TINST-045 配置诊断与修复及分层回执；明确本地工作台是 Seed 规范可视化与 Seed 项目管理的核心消费者。此项纳入 v2.15.0。

## v2.14.0

- 纳入 CLI P1/P2：工具/项目版本方向、有界上下文、历史路径兼容和只读分发；统一版本/profile、错误码和默认 Doctor 摘要。
- 提供公共 CLI 呈现契约 v1；Git/Kit、catalog、manifest、模板锁与指纹同版，Contract 保持 2。
- 收入已合入的发布全部与逐组件成功基线协议；平台 Host 与账号实现仍由主仓维护。
- 新增默认关闭的可选运行健康协议、原生/独立采集声明示例及离线校验器；已有诊断项目可原生接入，未采用不扣分、不安装服务。
- 配套 Host 0.2.18rc5、Python CLI 0.4.0rc5、npm 0.4.0-rc.6 由主仓隔离构建验收；不代表已发布或其它项目已采用。

## v2.13.0

- 新增六阶段规范导航、26条规范卡和项目适用/任务深度选择；现有权威与编号保留。
- 明确测试授权/范围、目标数据库/候选交付、更新快照、证据复用与失败续跑。
- 新增声明及哈希检查，拒绝空测试、过期/跨环境证据和状态外推；Git/Kit同构，旧项目增量采用。
- 纳入公共资源与经验库接入及来源口径修订；账号内容不进入Seed，公共采用锁定稳定版本。
- Seed Git/Kit同版2.13.0，Contract保持2；Host安装、业务部署和真人验收独立。

## v2.12.0（发布候选，未公开发布）

- 主仓独立 Seed Git 目录与其它派生项目公共稳定升级路线统一到 Seed Kit 计划器。
- 公共升级校验稳定 tag、Payload、Contract 和同版本 Kit 的 hash/manifest；旧内部基线先作迁移预览，较新项目不降级。
- 修复 HTTPS 地址误判 SCP 造成同仓 SSH 工作副本绑定失败。
- 新增设备共享开发资源与远程 Docker 协调，Git 与 Kit 携带同一套规范和工具。
- 对齐 Agent 契约资源哈希与 Git/Kit 发行指纹，避免新增规范后的发行门禁失配。
- 公开载荷显式要求开发资源说明、工具、测试与升级资产，避免出现索引存在但文件缺失的发行包。
- 公开发布、Host 更新和真人验收仍为独立动作。


## v2.11.0

发布日期：2026-10-04。默认模板来源 main 提供更新动态内置指令。

- 新增 Seed 内置 `TINST-043 / #更新动态`，默认最近100条，支持全部已记录历史。
- 日常用户可见变化追加 `.maw/changes` 权威片段，生成长期文档和可选云端分页。
- Git/Kit 同时提供工具、Schema、规范与 Agent 触发，派生项目通过模板升级增量采用，保留已有历史和权限。

## v2.10.0

- 新增业务 key/scope、修订与显式冲突裁决，已确认口径与 AI 提案分别沉淀。
- 新增工作事件收录和回执校验；Git 与 Kit 均携带自动交互触发、业务变化及 AI 过程协议。
- 保留 v1 来源兼容，提供 T2 增量升级资产；原始记录追加更正，历史版本不可覆盖。


## v2.9.0 - 2026-10-02 发布候选

- 增加日常 AI 交互的最小来源收录规范、追加更正与独立状态；Git 和 Kit 同时分发采集工具与 Agent 入口，保留项目事实。
- 从 Host 提取纯文件项目命令，Kit 可独立提供初始化/接入、组件、拓扑、上下文与验证，无 Host/云账号运行依赖。
- 注册式 Test Contract 和结构化证据；首次初始化带空命令注册表，真人验收不自动通过。
- package 模板三方更新保护定制与项目事实，冲突先停；操作系统事务锁与恢复日志支持离线恢复，损坏备份先整体拒绝。
- 升级执行需要宿主入口在线鉴权回调，普通离线命令不鉴权。主仓 CLI 0.4.0rc1 / Host 0.2.17rc1 固定依赖本候选。
- 公开渠道、跨平台真机与真人接受尚未通过，不能据候选版本号宣称正式发布。

## v2.8.3 - 2026-09-07

- 修复派生项目模板提交与 Seed Contract 同时落后时，升级提示只推进模板基线、遗漏契约迁移的问题；当前会话必须完成受控迁移与最终复检。
- 源模板 `.maw/seed.lock` 缺失、损坏或契约字段不完整时返回 `seed_contract_unavailable`，保留独立模板关系，不再误报已对齐；较新的项目 Seed 继续禁止回退。
- 明确模板计划器以源模板为比较目标、工作台以本机 Seed Kit 为比较目标，两条证据分别验收。

## v2.8.2 - 2026-09-06

- 修复公开目录检查把根 `.git` 误报为嵌套 Git 污染的问题；真实 Git clone 与 worktree 均可通过，组件内的 `.git` 文件、空目录及符号链接仍受检查。
- 增加真实 Git checkout 和嵌套 metadata 回归，保留 v2.8.1 反馈报告能力与 Contract 2 兼容。

## v2.8.1 - 2026-09-06

- 补齐 #Seed反馈 / #Seed复盘 / #Seed优化报告，支持有限任务采样、证据分级、脱敏报告与接收评审；复用 TINST-027 台账。
- Git 与 Seed Kit 分发同一指令和报告模板，无 CLI 或历史工具的 Web Agent 也可执行。
- 保持 Contract 2 与 Host 0.2.16 兼容。

## v2.8.0

- 为 Codex、Claude Code、Gemini CLI 提供专用入口；未知 Agent 使用 AI_START_HERE.md。
- 统一共享入口语义、Kit 分发、存量受控迁移和受管区块，保留人工规则。
- 新增独立 Agent 就绪检查与有界上下文导出，补齐空入口、越界、迁移和回滚验证。


## v2.7.0 - 2026-09-04

- 新增 Seed 脚本用途合同，把本地调试、检查验证、配置帮助、发布计划、交付运维和项目扩展脚本分组，供本地/云端工作台复用，不建立第二套 UI 私有分类。
- `npm run dev` 保持规范入口，`local:dev` 按默认应用、前后端、全部可运行或当前设备自定义范围调用组件真实 `dev/start`；新增 `dev:list`、`dev:status` 和 `dev:stop`。
- 当前设备选择与运行记录进入 Git 已忽略的 `.local/.maw/app-runtime.yaml` 和 `.local/run/local-dev/`；未选应用不启动、不探测、不阻塞。
- 本地调试阻塞收敛为选择、真实命令、规范入口和当前范围一次成功后台启动四项；工具链、依赖、编译和发布检查继续作为独立 Seed 规范事实。
- 存量项目通过 T3 增量迁移保留已有业务脚本语义和项目事实，再接入可选择启动器；工作台执行继续使用预览、确认、后台进度、脱敏日志和所属高风险流程。

## v2.6.0 - 2026-09-02

- 新增 `.maw/deployments.yaml`，支持一个线上/生产环境配置多个部署目标，每个目标绑定可复用服务器资产、可选子项目与显式组件列表。
- 生产门禁改按规范 `environment_role` 判断，自定义环境 key 不能绕过审批、健康、备份与回滚要求；组件范围、服务器或策略变化会形成新的范围指纹。
- 发布规划器要求多目标环境精确选择 `deployment_target_key`，状态按目标隔离，并为外部 Git 组件读取当前设备绑定仓库自己的 commit、分支和工作区状态。
- 共享数据库/服务迁移按 `service_ref` 聚合，每个部署目标的一次发布只安排一个组件执行，避免多端重复迁移。
- 旧单服务器与旧发布状态保持只读兼容；空默认组件不再代表全部组件，新组件也不会自动进入生产范围。

## v2.5.0 - 2026-09-02

- 新增 `.maw/subprojects.yaml`，一个 MAWflow 项目可以包含多个彼此独立的子项目；组件继续作为独立的 app_key、构建和发布叶子，并通过 `subproject_ref` 归属子项目。
- 新增共享 `.maw/code-sources.yaml` 与本机 `.local/.maw/code-source-bindings.yaml`：同一 Git 仓库可承载多个前后端或其它端组件，每台设备只需克隆和绑定一次。
- 新设备托管 clone 默认落在项目内的 `.local/code-sources/<source-key>/`；该目录由外层 Git 明确忽略，允许本机嵌套 Git 而不会进入 MAWflow 项目版本库。
- 保留 2.4 组件级外部 Git 声明与绑定兼容，提供显式归并计划复用现有 Git 根目录，不移动或删除源码；云端只同步声明和脱敏 readiness，不同步绝对路径、凭证、源码与未提交改动。

## v2.4.0 - 2026-08-28

- Seed Contract v2 增加 additive `source.*` 与设备本地 component source binding，支持组件源码位于项目外的独立 Git 仓库。
- Seed Kit 支持外部源码仓库身份校验、多设备不同绝对目录、绑定/解绑、doctor 与安全 remove；移除默认保留治理目录和源码目录，并对模块、发布和仓库映射引用失败关闭。
- 新增 `.local/.maw/component-sources.example.yaml`，真实绑定 owner-only 且必须被 Git 忽略。

## v2.3.3 - 2026-08-23

### Seed 漂移闭环与项目自定义稳定键

- 派生项目模板漂移计划同时比较模板 commit 与 `.maw/seed.lock`，模板基线已对齐但 Seed 版本或契约指纹落后时返回 `seed_contract_behind`，不再误报 `up_to_date`。
- 模块确认方与环境角色、Profile、运行模式、部署模式保留标准推荐选项，同时允许符合小写稳定键约束的项目自定义事实；未知格式继续失败关闭。
- Seed Git、Seed Kit 与 Contract 指纹版本族同步推进到 `v2.3.3`，迁移仍采用预览、隔离校验、人工确认、哈希保护和项目事实保留。

## v2.3.2 - 2026-08-20

### 公开载荷地图资产闭环

- 公开 Seed payload 补齐模块候选、能力目录、项目信号、技术地图、changelog 约定及对应校验/提取脚本，真实公开载荷可直接执行地图 smoke 门。
- 根目录地图索引从 Seed Kit 的公开安全空索引物化，避免复制内部种子仓维护事实，同时让新项目初始化获得同一组空索引基线。
- 新增公开载荷回归测试、升级提示词与 T2 迁移说明，并同步推进 Seed Git、Seed Kit 与 Contract 指纹版本族至 `v2.3.2`。

## v2.3.1 - 2026-08-17

### Seed 三项统一版本族

- 从本版本起，公开 Seed Git tag 与 `mawflow-seed-kit` 使用同一个完整 SemVer，Seed Contract 版本固定由该 SemVer 的主版本推导；重大升级必须三者同时推进。
- 新增统一版本校验，覆盖公开 payload、Python 包、Catalog、BOM、lock、模板元数据和契约指纹，并接入分发、开源与公开产物 smoke 门。
- 历史 `v0.2.x` tag 保持不变；`v2.3.1` 是第一条统一候选线，正式公开发布仍由主仓发布流程和外部回读确认。

## v0.2.36 - 2026-08-12

### Seed Git 交接入口统一

- 移除根目录历史兼容入口 `CHATGPT_TO_CODEX.md`，当前 Seed、公开仓和派生项目只保留通用 `CHATGPT_TO_AI.md`。
- 零组件基线回归不再假设内置 `server/client`；组件发布命令与模块档案必须在组件创建或采纳后才可解析。
- `mawflow-seed-kit` 仍为 2.3.1，本次只推进公开 Seed Git 版本，不重复发布内容未变化的 Python 包。

## v0.2.35 - 2026-08-12

### Seed Kit 2.3.1

- 修复 package 来源存量项目升级后 `.maw/seed.lock` 已推进、`.maw/template-source.yaml.applied_version` 仍停留旧版本的问题。
- 迁移只更新 `mawflow-seed-kit` package 来源的版本标量，保留项目注释、扩展字段和非 package Git 来源事实；继续使用预览、精确确认、私有备份与哈希保护。

## v0.2.34 - 2026-08-12

### Seed Kit 2.3.0

- 新项目初始化收敛为空组件基线，所有 profile 不再隐式创建 `server/client`，只保留 `code/README.md` 和项目治理骨架。
- 新增组件初始化、存量目录采纳、启用、禁用和目录一致性检查的原子 Seed 能力，默认禁用且禁用不删除源码。
- 初始化产物新增 `MAWFLOW_CLI.md`、`PROJECT_COMMANDS.md` 和 `CHATGPT_TO_AI.md`，明确终端命令、AI 对话指令与跨 AI 交接边界。
- 保留旧 profile 与旧 ChatGPT-to-Codex 文件名的兼容入口；派生项目升级严格保留已有组件事实。

## v0.2.33 - 2026-08-08

### Seed Kit 2.2.0

- 发布 Credential Governance Contract：项目 Requirement 升级到 v2，本机 Binding 升级到 v3，并把资源、租约和 runtime injection 纳入机器可读契约。
- 修复可信私有仓明文兼容漂移：tracked plaintext 在所有上下文默认阻断，旧明文仅允许通过 migration-only 路径进入 SecretStore 或 `.local/**`。
- 新增 `doctor credentials`，默认只扫描受控配置范围，输出脱敏 finding、重复组、资源候选、历史暴露与事务治理建议；源码扫描必须显式开启。
- 旧项目迁移保留业务事实并补齐 v2/v3 结构，应用保持哈希冲突检查、私有备份、校验失败回滚和精确确认串。

## v0.2.32 - 2026-08-06

### Seed Kit 2.1.2

- 新增当前版本契约安全修复规划器：只对能够确定含义的技术栈旧字段生成白名单 ChangeSet，继续要求人工确认、文件哈希冲突保护、应用后完整编译校验和私有备份。
- 修复旧项目迁移保留无效 `.maw/technology.yaml` 的问题；迁移现在会保留注释与项目字段，只归一化 `build_tool`、框架名称以及服务类型/提供方式，并在预览中列出结构修复。
- 明确版本路由边界：项目 Seed 低于当前 Seed 时进入项目内模板升级，高于 Host 支持版本时先升级 Host；工作台契约修复只服务于版本一致的结构错误。

## v0.2.31 - 2026-07-26

### Seed Kit 2.1.1

- 修复旧项目迁移到 Seed Contract v2 时的增量保真：既有业务 `README.md`、项目私有文件、模块名称/类型/注释/扩展字段保持不变，旧模块只补齐缺失的 `doc_status: pending_confirm` 与 `confidence: low`。
- 迁移预览新增受保护路径、模块字段补齐和项目事实保留摘要；最终校验失败继续事务回滚，并允许 Host 展示具体 contract issue，而不是只返回通用错误码。
- 修复 YAML 节点插入与块序列替换的缩进边界，Catalog 增加 `verification.commands` 受控字符串列表操作；Seed Kit、模板 lock、公开 BOM 和契约指纹同步升级。

## v0.2.30 - 2026-07-25

- 修正 Seed 2.1 公开分发清单：根 `PUBLIC_PAYLOAD_MANIFEST.json` 与 `.maw/seed.lock`、Kit 版本和契约指纹保持一致。
- 公开 payload 改为要求 public-safe `.maw/template-source.example.yaml`，并纳入技术定义、六卷手册和 Seed Kit 2.1 完整协议源。

## v0.2.29 - 2026-07-25

### Seed Kit 2.1.0

- 在保持 `contract_version: 2` 的前提下扩展项目定义：新增项目分类与目标、模块依赖/并行/优先级、`.maw/technology.yaml`、local/staging/production 三层环境语义、凭证需求声明和六卷项目手册清单。
- 三种初始化 profile 现在都会生成可编译的技术栈、开发环境和手册骨架；`web-api` / `service` 默认使用容器开发模式，`minimal` 保留宿主机运行模式。
- ChangeSet v2 新增技术语言/框架/服务、凭证需求和手册元数据白名单操作；继续拒绝凭证值、任意路径和未忽略的本机覆盖文件。
- 0.2.x / Seed 2.0 项目迁移现在会增量合并环境、生命周期和技术栈事实，保留旧环境别名与自定义字段，并生成带哈希的私有备份清单；新增显式确认、冲突检查和可验证 rollback API。
- 新增模块依赖缺失、自依赖和循环检测，以及技术栈、凭证需求、六卷手册的编译校验和初始化/变更/迁移回滚回归测试。

## v2.0.0

- 将仓库重新定位为 Seed Contract、Seed Kit、profiles、默认模板与公开分发 BOM 的唯一开发源，不再把整仓复制视为项目升级机制。
- 新增 `mawflow-seed-kit 2.0.0`，统一提供 Schema/UI/Operation Catalog、Project Definition 编译器、ChangeSet v2、一次性 0.2.x 迁移和 `web-api` / `service` / `minimal` 项目初始化 profile。
- 新项目和迁移项目通过 `.maw/seed.lock` 固定 contract version、Seed Kit 版本与契约指纹；无有效 lock 的项目只读，不允许本地工作台直接写配置。
- 本机覆盖统一写入被 Git 忽略的 `.local/.maw/`，共享 `.maw/` 和本机配置均由本地工作台按同一 Catalog 可视化维护。
- 移除长期双写和整包覆盖兼容策略；0.2.x 只允许通过 preview/confirm/rollback 一次性迁移到 Contract v2。

- 统一本机文件规范目录：配置 overlay 和安全示例收敛到 `.local/.maw/`，运行状态收敛到 `.local/maw/`；旧 `.maw/*.local.*` 只保留兼容读取。同步补齐 Git Access Profile/Commit Identity 引用 Schema、T3 迁移任务包和公开 Seed 的安全示例放行门禁。
- 新增双端工作台与项目生命周期治理 V3：新项目使用 `main` / `dev`，生产来源检查要求 commit/tag 位于 `origin/main` 历史；新增 Schema 字段元数据、成员分支/worktree/租约边界、任务片段确定性聚合、证据化项目手册和 preview-first 幂等迁移工具。
- 新增可选 Mawflow Agent Skills 集成协议、派生项目升级资产和兼容检查；Skill 只负责发现与 CLI/MCP 适配，不替代项目规则或成为运行依赖。
- 加固无 Skill、兼容 Skill、卸载 Skill、旧版 Skill 四场景验收：兼容/旧版场景真实加载 bundle manifest 与四个最小 `SKILL.md`，正式分发候选可通过 `--skill-root` 接入同一检查器。

## v0.2.27 - 2026-07-11

- 将开源入口 `README.md` 改为全中文说明，仅保留产品名、命令、文件名和 URL 等必要英文内容；保持 Seed 定位、产品关系、快速开始、仓库结构、升级路径和安全边界不变。

## v0.2.26 - 2026-07-10

- 修复主仓公开 payload 对 `.maw`、`.maw-template`、`.github` 等根级隐藏目录规则失效的问题，公开发布改由单一 release gate 清单驱动物化。
- 新增 `PUBLIC_PAYLOAD_MANIFEST.json`、公开 workdir 自检脚本和产物级 smoke，要求真实物化 payload 的核心入口、配置、文档、任务包模板、CI 和安全边界全部可验证。
- 修复种子仓 CI 遗留 Ruby 入口并改为自动发现完整测试；公开 payload CI 使用独立 smoke，内部种子开发仓继续运行 source-only 完整 gate。
- 将仓库级镜像脚本的 Bash 4 `mapfile` 改为兼容 macOS 默认 Bash 3.2 的读取循环。
- 统一 Seed 产品定位、种子仓/派生项目 README 所有权和公开任务包示例，公开候选不再携带内部来源或私有文件存储地址。

## v0.2.25 及更早版本

- 升级到 `v0.2.25`，对当前 Mawflow Seed 种子开发仓状态做定版发布：承接 `v0.2.24` 已完成的开源仓 README 口径重构、公开 payload 准入和镜像同步结果，提升 `TEMPLATE_VERSION`，形成新的 `release/v0.2.25` / `v0.2.25` 开发仓版本基线。
- 升级到 `v0.2.24`，重构 MAWflow Seed 公开仓 README 口径：将根 `README.md` 调整为面向公开 GitHub 首页的正式说明，明确 Seed 是开源 AI 项目导航系统，校准 Seed / Host Base / Project Space / Studio / Enterprise 的产品关系，补齐正式目录结构、升级路径、联系方式和 MIT License 说明，并避免把 Seed 写成普通脚手架、云端平台或 AI 自动开发承诺。
- 升级到 `v0.2.23`，新增 AI 工作目录入口协议：把 Mawflow Seed 的公开定位收敛为安装在 AI 编程工作目录里的开源辅助系统，新增 `AI_START_HERE.md`、`.maw/agent-entry.yaml` 和 `.maw/agent-rules.yaml`，让 Codex、Claude Code、Gemini CLI、Cursor Agent 等本地 AI coding tools 进入目录后先读取项目事实、模块边界、禁止路径、验证入口和收口协议；同步公开 Seed 说明、能力索引、项目信号、迁移说明、升级提示词和分发/开源检查。
- 升级到 `v0.2.22`，修复 Mawflow Seed 公开候选密钥策略阻塞：`.maw/README.md` 不再鼓励公开项目提交真实 `.maw/secrets*.yaml`，明确公开 Seed 只导出示例密钥文件，真实凭证应进入 `.local/`、环境变量、宿主机密钥管理或 mawsec / mawlocal / mawproxy 引用；同时保留受信任私有派生项目按自身安全策略使用 secrets 文件的兼容说明。
- 升级到 `v0.2.21`，对修复后的 Mawflow Seed 公开候选 payload 边界做种子开发仓定版发布：承接 `v0.2.20` 的 public-safe `.maw/template-source.example.yaml`、公开 payload allowlist 和 admission gate 结果，形成新的 `release/v0.2.21` / `v0.2.21` 开发仓版本基线。
- 升级到 `v0.2.20`，对当前 Mawflow Seed 种子开发仓状态做定版发布：延续 `v0.2.19` 已完成的 public-safe Seed payload、公开发布契约和镜像同步能力，提升 `TEMPLATE_VERSION`，形成新的 `release/v0.2.20` / `v0.2.20` 开发仓版本基线。
- 修复 `v0.2.20` 公开候选 payload 审计阻塞：公开导出不再依赖内部开发源 `.maw/template-source.yaml`，新增 public-safe `.maw/template-source.example.yaml`，并在公开快速开始、开源发布清单和 `.maw` 说明中补齐公开来源文件边界。
- 升级到 `v0.2.19`，修复 Mawflow Seed 公开 payload 发布阻塞项：根 `README.md` 改为 public-safe Seed 入口，业务项目 README 模板迁入 `docs/public-seed/template-project-readme.md`；公开导出的 AI 指令、任务包说明、模块模板、健康上下文示例和开源发布说明清理内部来源标记、私有命名空间、本机用户标记和固定 PM 系统字段；补齐 public payload 相对链接，并让公开 payload gate 达到 `internal_keyword_hits=0`、`secret_pattern_hits=0`。
- 升级到 `v0.2.18`，新增发布镜像手动发布能力：`repository_publish_mirrors` 独立于普通 `repository_mirrors` 自动同步，支持私有开发仓定版后人工发布到公开仓；新增 `ops/scripts/publish-repository-mirror.sh`，默认 plan、显式 `publish --execute` 才写远端，支持 `same_git_history` 和 `export_sanitized_tree` 两种模式，并串联版本、tag、分发就绪、开源就绪、本机边界和 code 交付检查；新增 `#发布公开镜像` / `TINST-039`、配置指南、能力档案和升级资产。
- 升级到 `v0.2.17`，新增 FTP/FTPS 覆盖部署通道与仓库级多镜像同步：`environments.<env>.remote_server.deployment` 支持 `ftp/ftps`、`full_overwrite/managed_sync`、保留路径和计划先行；新增 `ops/scripts/deploy-via-ftp.py`，可信私有项目配置可明文保存 FTP URL 但发布记录、日志、诊断包、客户同步和外部交付必须脱敏；`repository_mirrors.default_targets` 支持多个整仓 mirror target，`sync-repository-mirror.sh` 支持 `--all`。
- 升级到 `v0.2.16`，新增项目健康上下文标准：用 `.maw/health/` 保存可被 Mawflow 主项目、Codex、ChatGPT 和其它 AI Agent 读取的健康问题、需求事实、决策记录、普通健康待办、审计缺口、调研会话摘要和验收缺口；新增 `#项目健康` / `TINST-038`、`project-health-context` 能力、项目信号、`ops/scripts/check-project-health-context.py`、迁移说明和派生项目升级提示词。`.maw/health/` 不替代正式需求、测试、部署手册、模块档案、项目评审报告或跨模块待办事实源，AI 推断必须和用户确认事实区分。
- 升级到 `v0.2.15`，新增项目评审与审计治理：`#项目评审` 让 AI 作为需求评审会主讲人，基于 docs 复述项目目标、业务流程、验收目标和口径冲突；评审报告存档到 `docs/project-review-audits/rounds/<review_id>/review.md`，并固定给出 `#项目审计：<评审报告路径>` 接续调用；`#项目审计` 基于评审报告审计实现程度、证据、缺口和后续推进建议，未经人工确认的 AI 评审结论不得直接回写 docs。
- 统一本地测试、线上发布和测试服务器回退口径：本地测试默认指本地调试模式，改动应尽量即改即生效；线上发布本质是编译后的测试/联调环境，部署包和运行环境按发布生产对齐；默认本地和线上可连接同一个数据库；`remote_test_server` 配置缺失或为空时从 `remote_staging_server` 读取同名字段。
- 升级到 `v0.2.14`，增强模块地图治理：`#模块地图` 增加初始化、检查、审计、查漏补缺、清理过期、变更影响和发布前检查子模式；模块模板、一级索引、页面/后端审计页和追踪矩阵新增 `doc_status`、`confidence`、`last_verified_commit`、`source_paths`、`last_audit_id` 等证据字段；新增 `docs/modules/_audits/` 审计报告模板和 `module_map_score` 评分维度，支持定期查漏补缺、标记 `stale/deprecated` 文档并保持渐进式补全。
- 升级到 `v0.2.13`，修复种子仓测试与脚本契约开箱体验：根 pytest 自动加入项目根导入路径，配置测试隔离本机 `.local` overlay；`run-project-tests.py` 不再把只有 `.gitkeep` 的占位 tests 目录误判为 pytest 命令，并把 pytest “no tests ran” 视为 skipped；`download-task-pack-url.py`、`maw-git-credential.py`、`write-session-brief.py` 补齐 `--format json|markdown|text`；同步升级资产、迁移说明和派生项目提示词。
- 增加默认简化收口与详细收口展开策略：`TINST-020` 默认只展示结论、关键变更、验证结论、入口/发布影响和必要下一步，用户要求 `#详细收口`、展开验证或遇到验证异常/高风险/审计/交接场景时再展开命令明细和完整技术元数据；新增 `final-closeout-response-protocol` 能力、项目信号、迁移说明和派生项目升级提示词。
- 升级到 `v0.2.12`，新增模块地图协议：一级模块可维护 `route-api-index.md` 快速把页面 URL/API/命令定位到二级模块，二级模块继续以 `module.md` 为事实源，并按需维护 `pages/`、`backend/`、`traceability.md` 审计页；新增 `#模块地图` / `TINST-036`、模板文件、能力/项目信号、迁移说明和派生项目升级提示词，保持渐进式补全和 `pending_confirm` 兼容。
- 增加直接 fork 派生项目模板升级路由防护：仓库身份检测要求源模板仓的 Git `origin` 匹配 `template_source.git_url`，避免 fork 项目继承 `seed_repository` 声明后把 `#模板升级/#模版升级` 误路由到 `TINST-024`；同步更新 `TINST-024/TINST-026/TINST-031`、迁移说明、升级提示词和回归测试。
- 新增最近会话概要能力：用 `docs/ai-session-briefs/` 保存可跨设备同步的一会话一文件概要，新增 `recent-session-briefs` 能力、`#会话概要` / `TINST-034`、`ops/scripts/recent-session-briefs.py` 和 `ops/scripts/write-session-brief.py`，任务开始只读轻量候选，命中相关后再细读具体概要或 `SESSION_STATE.md`。
- 新增文档写读契约与文档索引能力：用 `.maw/doc-taxonomy.yaml`、front matter 和 `doc-read-contract` 约束新写产品/需求/设计/模块/计划文档的可读元数据，新增 `extract-doc-index.py`、`check-doc-read-contract.py`、`TINST-033` / `#文档索引`、模板迁移说明和派生项目升级提示词；历史文档默认 warning-only，当前模板已对 `docs/design`、`docs/modules`、`docs/planning`、`docs/requirements` 和关键入口文档完成首轮基线补齐。
- 增加测试契约漂移防护：当产品口径、PM 源称谓、API 摘要、状态标签或静态 UI 文案调整时，要求同步搜索并更新 pytest/static 断言，运行聚焦 pytest 与相关测试入口，避免 CI 因旧字面量断言反复失败；新增 `test-contract-drift-guard` 能力、项目信号、经验条目、迁移说明和派生项目升级提示词。
- 升级到 `v0.2.11`，强化派生项目反向升级种子仓库闭环：增强 `#种子仓库升级` / `TINST-027`，新增自动发现信号、S0-S4 候选分级、`needs_more_evidence` 状态和 `prompts/codex/seed-repository-upgrade-prompts/` 反向提示词目录，登记 `seed-repository-feedback-loop` 能力、项目信号、迁移说明和派生项目升级提示词。
- 升级到 `v0.2.10`，新增 AI Python 脚本规范：用 `ai-python-script-contract` 约束 AI 可复用脚本的结构化输出、长日志落盘、可恢复状态、多环境兼容和退出码，新增 `#脚本规范` / `TINST-032`、`ops/templates/ai-python-script.py`、`ops/scripts/check-ai-python-script-contract.py`、迁移说明和派生项目升级提示词；旧脚本默认兼容保留，按审计结果分批升级。
- 升级到 `v0.2.9`，新增宿主机项目 MCP 绑定治理：用 `.maw/environments.yaml` 的 `host_project_binding` 记录 `ownership_type`、`binding_type`、`source_access_mode` 和 `mcp_exposure_profile` 值域，扩展 `#MCP服务诊断`、`host-project-mcp-governance` 能力、项目信号、`extract-project-metadata.py --section host-project-mcp`、迁移说明和升级提示词；保持 MCP 默认关闭，旧项目缺失绑定字段时按 unknown/not_applicable 兼容。
- 升级到 `v0.2.8`，新增仓库身份地图：用 `.maw/repository-identity.yaml` 记录 primary_role、roles、角色检测规则和基础边界，用 `.maw/repository-identity.d/<role>/*.yaml` 维护角色差异化约束覆盖，新增 `#仓库身份` / `TINST-031`、`repository_identity_update_status`、`ops/scripts/check-repository-identity.sh` 和 `extract-project-metadata.py --section repository-identity`，为种子仓、主仓、平台项目仓、客户项目仓、混合仓和历史未分类仓提供可检测、可覆盖、可审计的统一身份口径。
- 升级到 `v0.2.7`，新增技术地图、公共能力索引和项目提示元数据：用 `.maw/capabilities.yaml` 维护可复用 API/基类/脚本/治理能力，用 `.maw/project-signals.yaml` 结构化沉淀待办、澄清、缺口、口径变更、风险和 AI 前置条件，并新增 `ops/scripts/extract-project-metadata.py` 给项目审计、巡检和数据大屏提取 JSON/Markdown。
- 升级到 `v0.2.6`，新增宿主机用途模式、本地项目级 MCP 接入协议、`#MCP服务诊断` / `TINST-029`、能力凭证变量矩阵和客户用途限制；本次只包含模板协议、AI 指令、示例配置、迁移说明和检查脚本，不包含 MultiAgentWorker 主仓平台实现代码。
- 升级到 `v0.2.5`，增强发布指令：按环境和 app_key 记录已发布 commit，新增 `ops/scripts/plan-release-components.py` 根据发布状态与组件路径差异计算实际发布名单，并要求 `发布上线` / `发布生产` 前本地候选 commit 必须等于发布来源远端分支；`发布测试` 不强制该最新代码门。
- 升级到 `v0.2.4`，新增待办任务治理能力：用 `docs/planning/todos/` 记录被当前业务闭环依赖但暂不实现、先假设已完成的跨模块缺口，并新增 `#待办任务` / `TINST-028`、`todo_task_update_status` 收口字段、模块档案 TODO-ID 回链规则和模板升级资产。
- 统一环境服务器命名口径：`test` 默认指本地调试/本地测试环境，`remote_test_server` 仅在显式远端测试机或旧脚本兼容时使用；新增 `remote_staging_server` / `remote_production_server` 口径和本机宿主机能力缺失 warning policy。
- 统一配置工具链为 Python：新增 `ops/scripts/maw-config-merge.py`，移除旧脚本入口，并将同步脚本中的 JSON 解析改为 Python。
- 升级到 `v0.2.3`，统一“种子仓库/模板仓库”口径，新增 `#种子仓库升级`、候选记录台账和收口字段，支持派生项目把可复用优化回流到种子仓库并保持历史项目兼容。
- 增加可选 AI 模块上下文规则：复杂模块可按需创建 `ai-context.md` 并用 `ai_doc` 指向，默认不批量复制 `_ai` 模块副本，保持 `module.md` 为单一事实源。
- 增加客户仓库分支角色模型，支持 `INTERNAL_DEV`、`INTERNAL_RELEASE`、`CUSTOMER_BASE`、`CUSTOMER_DELIVERY`、`CUSTOMER_INTEGRATION` 与客户单分支兼容配置，并内置客入、客主、客出、客户合主指令和脚本入口。
- 优化任务完成后的 git 推送原则：先独立提交并推送本次任务改动，随后仅允许将 `code/**` 之外且非禁提交范围的剩余变动作为补充提交推送，`code/**` 组件业务变动不得顺手带入。
- 增加 `repository_mirrors` 仓库级镜像配置和 `ops/scripts/sync-repository-mirror.sh`，项目仓库 push 成功后可按 `auto_sync_after_project_push` 默认自动同步整仓 mirror。
- 优化发布收口字段：明确“本轮修改了哪个 app_key、需要发布哪个组件才会生效”，提供按组件可复制 `#发布` 指令，并在末尾询问是否全部发布。
- 增加 `docs/ai-instructions/lessons/release/` 发布经验目录，并新增 FastAdmin 服务端发布参考经验，供 fork 项目按需改造。
- 升级到 `v0.2.2`，新增 AI 执行经验候选台账，支持记录错误尝试后的正确方法、触发场景和验证方式。
- 升级到 `v0.2.1`，新增任务关键词学习循环和经验候选台账，支持从任务提示词、用户澄清、说明和纠偏中持续沉淀项目关键词与可复用经验。
- 升级到 `v0.2.0`，新增 `.maw/modules.yaml`、`docs/modules/`、模块档案维护规则、迭代与模块拆分说明、历史归档禁读边界和模板模块文档检查脚本。
- 增加 `docs/requirements/raw/`，用于归档用户原始需求资料。
- 增加 `prompts/external-analysis/`，用于保存外部 AI 或人工分析产出的任务提示词。
- 增加 `release/` 和 `release/rules.yaml`，用于描述各端发布随带文件的覆盖规则。
- 增加 `docs/ai-coding/`，用于约束 AI 编码边界、代码风格、工程目录说明和初始化待办清单。
- 增加 `.maw/` 和 `.maw-template/` 骨架，补齐项目控制配置和模板元信息。
- 增加 `docs/template-repository-design.md` 和 `docs/template-usage-guide.md`，说明模板设计与使用方式。
- 增加文档同步判断约束，要求 AI 在新增或调整内容后判断是否需要更新相关文档。
- 增加 MAW 配置读取协议，兼容 `.maw/<domain>.yaml` 单文件，并自动聚合 `.maw/<domain>.d/*.yaml`，独立文件优先级更高。
- 调整密钥策略：受信任私有 git 可提交 `.maw/secrets.yaml`、`.maw/secrets.dev.yaml`、`.maw/secrets.pro.yaml`，local 覆盖不提交。
- 增加 dev/pro/local profile 配置读取、远程测试服务器配置模板和 git 凭证获取指南。
- 增加实际 `.maw/secrets.yaml` 最小集，并扩展 `.maw/secrets.example.yaml` 为完整注释示例。
- 增加 `.maw/app-runtime.yaml`，按 app_key 维护 AI 调试运行索引；明确业务配置权威来源在 `code/<app_key>/`。
- 增加仓库根 `.ssh/` 作为可选 SSH key 存放目录，真实 key 文件被 git 忽略。
- 增强 `external_mapped` 仓库模式：支持 `code/` 下每个组件独立配置客户仓库，组件目录保持无嵌套 `.git`，并提供人工显式 `plan/pull/push` 同步脚本与完整同步指南。
- 增加 `docs/ai-instructions/`，用于沉淀项目内可被 Codex 精准命中的指令、专有名词和经验总结。

## v0.1.0

- 初始化 MultiAgentWorker 项目模板仓库。
- 支持 internal_only 与 external_mapped 两种仓库模式。
- 增加 Codex 上下文、脱敏策略、发布配置和多端目录。
