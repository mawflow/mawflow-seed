# 外部 Git 组件的分支绑定

Seed Kit 2.19.0 开发候选在 Seed Contract 2 内增加可选能力 `component_source_branch_ref_v1`。它让同一 Git 仓库中的不同组件各自选择分支、绑定本机工作树、交付独立制品。项目可以继续使用原有嵌入式目录和共享代码源。

## 声明两个组件

在 `.maw/code-sources.yaml` 登记代码源。示例地址仅用于说明，执行时使用本项目已获授权的仓库。

```yaml
schema_version: 2
code_sources:
  work-products:
    name: Work products
    type: git
    repository_url: https://example.org/team/work-products.git
    visibility: private
```

以下是在 `.maw/components.yaml` 中登记两个组件的完整示例。为现有组件指定分支时，在对应记录中更新 `source`，保留项目已有的组件身份与路径。

```yaml
schema_version: 2
components:
  - key: reporting
    app_key: reporting
    name: Reporting
    type: custom
    path: code/reporting
    enabled: true
    source:
      mode: external_git
      ref: mawsource://code-source/work-products
      repository_ref: work-products
      branch_ref: refs/heads/product/reporting
  - key: analysis
    app_key: analysis
    name: Analysis
    type: custom
    path: code/analysis
    enabled: true
    source:
      mode: external_git
      ref: mawsource://code-source/work-products
      repository_ref: work-products
      branch_ref: refs/heads/product/analysis
```

直接在组件上声明 `source.repository_url` 和 `source.branch_ref` 时，将 `source.ref` 填为 `mawsource://component/<key>`，其中 `<key>` 是组件的 `key`。使用已登记代码源时，`repository_ref` 指向本项目的 registry key。选择工作树时仍使用组件 key 与完整分支名。组件的仓内子目录仍由 `repository_subpath` 限定。

`branch_ref` 接受通过 Git 引用格式检查的完整 `refs/heads/<name>`。短名、标签、远端跟踪引用、提交表达式和无效 Git 引用均拒绝。工作树须为用户为该组件确认的 Git 根目录，且当前 symbolic HEAD 精确等于声明分支。分离 HEAD、分支不匹配或目录边界不符时，保留原检出与本地改动，返回具体原因。

## 采用与兼容

| 项目事实 | 绑定与消费 |
| --- | --- |
| 旧项目省略 `branch_ref` | 保留原 source URI、共享绑定键和 `default_branch` 的历史语义。可直接升级 Kit，无需补填分支。 |
| 两个组件共同引用代码源，各自声明不同的 `branch_ref` | 在本机私有 `component_sources` 中按组件 key 分别保存明确确认的 Git 根目录。切换其中一个组件不改变另一个已绑定目录。 |
| 旧 Host、CLI 或发布连接器不能确认该能力 | 在该消费者开始绑定、检出、执行及发行之前拒绝本次动作，提示升级并重新预览。只会读 Contract 2 或能展示 YAML 的客户端不足以证明分支支持。 |
| 退出新能力 | 先暂停使用该组件的新动作，保留绑定、工作树、在途结果和历史回执。负责人另行确认迁回共享绑定及其目录与基线。运行旧消费者前再次检查项目实际声明。 |

能力可从 Kit 对外的 `component_governance.branch_source_refs.capability` 与资源指纹核对。升级工具要保留项目原来源和已有本机绑定；导入空模板、集中 checkout 或覆盖绑定均不属于此升级。私有仓库仍由原凭证 owner 授权，证据只记录逻辑引用、实际提交及产物摘要。

## 交付凭据

发布 owner 在明确选择的组件工作树核对仓库身份、精确分支与 HEAD，再从实际产物计算 SHA-256。一次回执同时记录组件 key、代码源身份、`branch_ref`、`source_head_sha` 和 `artifact_sha256`。同分支后续移动时仍能依据旧提交与旧制品摘要复验。工作树绑定、拉取成功及 Kit wheel 的摘要各自证明不同对象；项目制品的摘要必须取自实际交付字节。

发行方保存 Kit wheel 的文件名、SHA-256、构建源提交及其正式发布状态。案例、域名、端口、账号和凭证留在各项目自身的部署配置或本机私有环境。

项目发布规划器按组件工作树生成候选，在实际交付成功并已回读后，以 `--record-success --successful-component APP_KEY --artifact-file APP_KEY=FILE` 记录源提交和交付文件 SHA-256。多组件在同一次记录前逐项核对文件，缺少分支绑定或制品时保留上一次成功记录。
