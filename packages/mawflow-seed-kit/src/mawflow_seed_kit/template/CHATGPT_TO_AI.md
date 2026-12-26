# ChatGPT 到 AI 的通用交接

当 ChatGPT 或其它规划型助手需要把任务交给可执行 AI 时，使用普通 Markdown，至少包含：目标、范围、禁止项、验收标准、已知证据和期望交付物。

接收方 AI 必须先读取本项目 `AI_START_HERE.md`，遵守项目边界，并区分“已修改”“已验证”“已上线”和“已由真人验收”。不得把聊天中的账号、密钥或本机绝对路径写入仓库。

建议格式：

```markdown
# 任务：<一句话目标>

## 范围
- 允许修改：...
- 禁止修改：...

## 验收
- ...

## 已知证据
- ...
```

从 GitHub 等远程仓库接力时，附 owner/repository、branch/ref、commit SHA（不可得时标为未知）、已读路径与内容缺口；接收方先核对版本再实施。只读网页会话没有实际执行的测试、Git 写入和部署均标为未验证。

## 文件接续中的来源验证

接续检查应能在新会话复现。`check-event` 需要原始事件 JSON；来源页的 `content_contract` 是归一化来源契约，不能直接充当原事件输入。若后续需要复用 `check-event`，在允许路径保存最小可复用输入或明确重建步骤，不保存整段聊天。原事件已不可得时如实说明，不编造检查结果。

持续更新的检查点与验证记录避免互相记录哈希：证据引用固定版本文件或快照；可变恢复点用普通引用并在新 run 核对差异。来源冲突/哈希变化需要保留原结果并追加新事件，不能删旧来源页再用同一 ID 重录来绕过幂等保护。不要从来源事件哈希一致推断 Git 提交、所有文件或资源状态未变化，应分别核对。

共享交接命令使用可移植项目相对路径与逻辑解释器名称；机器专用解释器、端口和路径留在忽略的本机配置。某个解释器缺依赖只证明该解释器不可用；可只读检查已有环境，但不自动安装、改全局配置或宣称项目不能开发。

如果尚无 update_note 且动态生成页从未创建，`generate-update-notes.py check` 的缺页结果只说明视图未生成，不证明 Agent 入口损坏。纯内部流水按更新规范判断 not_needed；不要为消除非适用检查的报错越权生成或改写页面。需要更新动态时仍执行完整 record/render/check，不把未生成当已通过。

WorkBuddy文件对话适配验收前，由控制侧核对并准备MAW运行环境；环境缺失或版本过旧时，先按已有授权升级官方稳定环境，再回读健康和真实检查。WorkBuddy任务只复用准备好的运行环境完成文件任务，环境安装/对齐单独处理与记录，不计作其对话适配任务完成度。

## 跨工具交接与独立复验

Codex、WorkBuddy 桌面和 WorkBuddy CLI 双向交接均使用现有任务快照、公开工作记录与执行审阅。新会话无需私人会话文件。MAW 受管任务也要独立核对接收方身份和工作区归属。内部接手沿用原任务，对外交件另走交付授权与验收。

- 交接人列出原始目标、责任方、项目标识、`task_ref`、上一轮 `run_ref`、来源版本、已完成操作、公开结果、失败与恢复、未解决项及下一步。引用变更文件、制品摘要、验证方法及证据，注明独立复验人和待验项。
- 接收人核对模块、commit 或授权资料清单、候选摘要、规范指纹和目标环境。重新核对当前账号的读写模式、允许与禁止路径、命令、外部服务及数据范围。禁止继承其他账号授权。用户目录有未提交改动时保留原状，只能使用获准且已核对摘要的隔离副本。
- 换工具或新会话须新建执行轮次，保留原尝试。通过 `lifecycle.continuation` 关联 `previous_run_ref`、公开检查点 `checkpoint_ref` 和接收端的归属核查引用 `ownership_check_ref`。原生恢复还须同工具、同账号配置、同模型、同任务绑定和同会话。无法核实时停用原生恢复。
- 重启、发送中断或回执丢失时，先从原执行方回读结果和活动任务。结果未知、仍在运行、撤权或输入变化时暂停相关动作，禁止自动重发、静默换服务和重复启动。来源恢复或重新授权后，用最新输入重新预览。
- 只读时直接返回摘要，不写事件、消费记录、记忆或文件。允许写入时才使用原有 preview、apply 和回读。只传公开引用，禁止转移原始聊天、凭据、私人会话标识、用户文件正文或隐藏推理。

### 可选的只读一致性检查

使用支持以下命令的 Seed Kit，接收端通过标准输入传入一份最小 JSON 投影。也可将 `-` 换成已授权的项目相对 JSON 或 YAML 路径。命令不会创建任务、外发、接管目录或恢复会话。

```sh
python3 ops/scripts/manage-project-standards.py preview-handoff --input -
python3 ops/scripts/manage-project-standards.py inspect-handoff --input - --expected-fingerprint "$HANDOFF_FINGERPRINT"
```

第二条命令中的 `HANDOFF_FINGERPRINT` 取第一条命令返回的 `fingerprint`。两次都使用当次回读。按以下来源组装输入，不另设台账。

| 字段 | 核对来源 |
| --- | --- |
| `project_key`、`from_agent`、`to_agent`、`mode` | 项目声明和实际工具。工具标识如 `codex`、`workbuddy`、`workbuddy_cli`。新接手用 `handoff`，原生恢复用 `resume`。 |
| `previous_snapshot`、`receiver_snapshot` | 项目内原轮次和接收轮次的快照路径，均采用生命周期、规范绑定与证据策略。两者同任务、同范围、同候选。原轮次已结束并处理资源，新轮次处于定界或准备阶段。 |
| `readback` | 接收端提供的公开核查结果，含规范化的 `from_agent`、`to_agent`、`project_key`、`task_ref`、`previous_run_ref`、`run_ref`、`ownership_check_ref`、`authorization_ref`（接收方当前授权的 `source_ref`）、`scope_hash`、`candidate` 和原轮次执行审阅的 `input_hash`。检查点采用该轮公开工作记录的 `id@source_hash`，原始目标需有用户来源。 |
| `readback` 内状态 | 只有 `source_status=current`、`authorization_status=active`、`attempt_status=settled` 且 `workspace_status=clean`（仅 commit）或 `isolated_copy` 才能继续核对。未提交候选或制品须用隔离副本。 |
| `readback.resume_binding` | 仅原生恢复提供。由控制端对 `previous` 和 `current` 两组绑定分别给出 `account_config`、`model`、`task_binding`、`session` 的不可逆比较值，格式为 `sha256:` 加 64 位小写十六进制。不得提供原标识、口令或令牌。 |
| `review_snapshot` | 可选，指向独立复验轮次的快照。必须绑定同任务和同候选，核对实际登记的测试及该轮独有的执行回执，禁止复用生产者的测试回执自签。 |

`declaration_validated` 仅表示声明和引用一致。生产者自述、正式测试回执、独立复验和真人验收分别展示。即使有另一轮测试回执，仍需从原控制端独立核实人员身份、实际权限、目录状态及复验结论。旧项目缺少必要绑定时仍可只读说明缺口，不能据此自动接手。
