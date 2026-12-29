---
doc_key: ai-coding.git-policy
doc_type: protocol
stage: delivery
status: active
owner: project-owner
---

# 多仓 Git 交付授权

项目负责人可一次确认多个明确列出的仓库。只处理本次任务实际修改且验证通过的文件。多个组件共用同一仓库时合并范围，每个仓库只交付一次。只读、禁止提交、禁止推送及本次任务的范围缩小优先，临时限制随本次任务结束。请勿从历史推送、账号可写状态、Agent 入口附文或一般问答推断授权。

## 先核对项目

在项目根运行 `mawflow project git-policy --root .`。未采用时显示 `not_adopted`，保留旧项目原有流程。已采用时 `ready` 表示声明及其确认来源通过检查，执行还需要当前设备上授权人的独立确认及当前任务的有效验证。遇到 `blocked` 先核对 `issues`，仅暂停受影响的动作。上下文缺页、旧工具不支持或无法核对时，先补读、升级或由负责人明确决定相关操作。不得降级执行来绕过限制。

1. 核对 `.maw/project.yaml` 中的项目标识、`.maw/code-sources.yaml` 中各独立仓的登记及实际绑定。项目根仓使用 `project`，外部仓使用 `mawsource://code-source/<登记键>`。
2. 核对 `.maw/project-lifecycle.yaml` 的开发、发布分支角色和工作树要求。保留直改限制、任务分支、基线、租约和并行隔离。此策略只覆盖开发交付，不包含发布分支、强推、标签、镜像、部署及初始化。
3. 在每个仓库分别运行 `mawflow project git-policy --root . --destination origin` 获取实际推送目的地摘要。核对远端和归属，不把凭据、带令牌的 URL 或本机路径保存到共享文件。远端改指、协议或 SSH 账号变化时重核目标。

## 形成精确范围

在获准使用的工作区内准备草稿 `grant.json`。下面示例限制在一次任务，替换任务编号、仓库标识、分支及两处摘要。仅当负责人明确同意长期有效，才能将 `duration` 改为 `until_revoked` 并删除 `task_ref`。如果两个仓库需要不同动作或独立撤销，分成两条不同标识的授权。

```json
{
  "id": "delivery",
  "duration": "task",
  "task_ref": "task-1",
  "actions": ["commit", "push_fast_forward"],
  "repositories": [
    {"repository_ref": "project", "remote": "origin", "target_ref": "refs/heads/dev", "destination_hash": "sha256:<主仓摘要>"},
    {"repository_ref": "mawsource://code-source/admin", "remote": "origin", "target_ref": "refs/heads/dev", "destination_hash": "sha256:<管理仓摘要>"}
  ]
}
```

可分别声明 `commit`、`integrate`、`push_fast_forward`。合并、集成仍须走已有受控流程。任务分支仅支持任务级授权且必须匹配已登记的 `task_branch_pattern` 及当前任务标识。使用完整目标引用，禁止通配符。运行 `mawflow project git-policy --root . --scope grant.json` 计算确认范围。范围覆盖项目、授权标识、期限、动作及所有目标。改变任一项或数组顺序后重新预览。

## 记录依据并由负责人启用

1. 在采用项目口径协议的项目中运行 `python3 ops/scripts/manage-project-governance.py read --project-key example`，取实际的 `source_version`。以下 `decision.json` 仅示意输入。使用实际项目名、时间、独立请求号、负责人依据和上一步的完整 `confirmation_scope`。问题键为 `git.` 加授权标识，范围为 `project`。不得由 AI 代替负责人确认。
2. 由具备权限的操作者对照原始授权核实目标、动作和期限。先预览，再按同一操作者和预览指纹写入。旧确认已存在时，用 `base_refs` 显式覆盖相关有效版本。详情见[项目口径规范](project-governance.md)。

```json
{
  "operation": "confirm",
  "request_id": "delivery-01",
  "occurred_at": "2026-12-29T12:00:00+08:00",
  "expected_source_version": "<source_version>",
  "question_key": "git.delivery",
  "scope": "project",
  "question": "本次允许交付哪些仓库？",
  "answer": "task-1 仅对项目仓和管理仓 dev 分支提交并快进推送已验证的本任务变更。",
  "rationale": "限定交付对象、动作及有效期",
  "source_kind": "user_statement",
  "source_ref": "<实际授权依据>",
  "claim_type": "requirement",
  "confirmation_scope": "git-delivery:sha256:<范围摘要>"
}
```

```bash
python3 ops/scripts/manage-project-governance.py preview --project-key example --actor owner --input decision.json
python3 ops/scripts/manage-project-governance.py apply --project-key example --actor owner --input decision.json --work-intent modify --fingerprint '<预览指纹>'
```

3. 将经确认的草稿作为 `.maw/git-policy.yaml` 的一条 `grants` 记录，再填入 `confirmation_ref` 和 `source_hash`，分别取本次回执的 `item_refs[0]` 与 `sha256`。文件顶层只含 `schema_version: 1`、`project_key: example` 和 `grants` 列表。完整结构见 Kit 的 `resources/git-policy.schema.json`。保留其他既有记录，避免多条授权同时覆盖同一动作和目标。
4. 重新查看策略并核对每条 `grant_hash`。由负责人在已授权的本机终端交互执行 `mawflow project git-policy --root . --confirm-grant 'sha256:<授权摘要>'`。这一步绑定本机项目和精确来源版本。授权摘要本身是公开标识，不能作为可复用的授权凭据。更换设备或工作区时重新核验本机凭据。

## 执行与撤销

- 每次提交和推送前，受管执行器重新核对当前任务、分支与目的地、变更归属、候选摘要、验证回执和有效来源。使用 `mawflow project git-policy --root . --request request.json` 可先核对单个动作。请求含 `project_key`、`task_ref`、`operation_mode`、`action`、单个目标的四个字段、`validation_passed` 和 `task_changes_only`。可选 `allowed_actions`、`denied_actions`、`expected_policy_hash`、`expected_grant_hash` 用于缩小范围和复核预览。预览中的自述不替代执行回执。
- 文件模式下按相同字段逐项比对入口、来源、策略与生命周期。没有可验证的授权或工具无法解析时，明确缺项，继续独立的只读工作。任意编辑器或手动 Git 命令不受本检查器自动拦截。
- 各仓单独记录基线、验证、提交号、推送结果和远端回读。出现部分成功时保留成功仓回执，只续作未完成仓。远端前进时先按授权整合、复验并重新预览，禁止强推。
- 任务结束时运行 `mawflow project git-policy --root . --task-ref task-1 --close-task`。撤销使用 `mawflow project git-policy --root . --revoke-grant 'sha256:<授权摘要>'`，并在项目口径中追加 `retire`，覆盖全部有效分支。对其他授权设备也需撤回本机凭据并同步最新记录。离线副本不能感知尚未同步的撤销。
- 修订时先撤销旧授权，保留历史并追加新版本。发生并行确认、来源丢失、固定档案损坏、授权对象变化或版本不符时停止相关动作。无关导航变更单独提示证据新鲜度。升级或回退都应保留撤销记录，不恢复过期授权。

## 使用 Host 执行交付

在支持 `project deliver-git` 的 Host 中，将本轮请求放在工作树外的私有文件。每个目标仓库都要在版本库内登记自己的 `.maw/testing.yaml`，并忽略 `.local/verification/`。测试会执行项目代码，先审核套件和必要资源。以下为单仓请求示例，将基线替换为该仓的实际提交。

```json
{
  "project_key": "example",
  "task_ref": "task-1",
  "operation_mode": "modify",
  "commit_message": "调整登录页",
  "repositories": [{
    "repository_ref": "mawsource://code-source/admin",
    "remote": "origin",
    "target_ref": "refs/heads/dev",
    "baseline": "<完整基线提交号>",
    "paths": ["login.ts"]
  }]
}
```

1. 执行 `mawflow project deliver-git --root . --request request.json`。核对每仓候选文件和基线，把返回的 `candidate_hash` 填入相应仓库。缺少验证时会阻止交付。
2. 对每个目标附加 `--verify-repository <repository_ref>` 预览完整套件，审核后再追加 `--execute --confirm <confirmation_required>` 执行。把通过后取得的 `validation_ref` 填回对应仓库。候选或必读依据变化、验证超出 24 小时均须重新验证。
3. 重新执行步骤一，核对到达的远端、分支和授权，再追加 `--execute --confirm <fingerprint>`。分别核对每仓提交和远端读回。任务结束后执行 `mawflow project git-policy --root . --close-task --task-ref <任务号>`，清理该任务的验证和一次性授权。设备确认只对当前用户和项目位置生效，同一操作系统用户下运行的程序应受信任。
