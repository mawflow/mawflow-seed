# MAWflow CLI

下面是独立示例，按项目实际选择。已有 Seed 直接检查现有配置，初始化后默认组件为空。`component init` 是兼容入口，同一组件只登记一次。

```bash
# 未接入 Seed 的 Git 仓库先预览，授权后再初始化
mawflow project init --root . --plan
mawflow project init --root .
mawflow project doctor --root .

# 统一添加入口，默认项目内源码
mawflow component add api --type backend

# 一个 MAWflow 项目可登记多个独立子项目
mawflow subproject add customer-portal --name 客户门户 --grouping-basis same_customer

# 同一 Git 仓库登记一次，多个组件共享
mawflow code-source add customer-suite \
  --repository-url https://git.example.com/customer/suite.git \
  --default-branch main
mawflow component add portal-api --type backend --subproject customer-portal \
  --source-mode external_git --repository-ref customer-suite --repository-subpath server
mawflow component add portal-web --type frontend --subproject customer-portal \
  --source-mode external_git --repository-ref customer-suite --repository-subpath web

# 外部 Git 源码：共享仓库只记录远端身份，本机目录与 Profile 留在 .local
mawflow component add worker --type backend --source-mode external_git \
  --repository-url https://git.example.com/team/worker.git \
  --source-directory /path/on/this-device/worker \
  --git-access-profile mawgit://example-profile

# 把已有目录纳入治理，不覆盖源码
mawflow component adopt code/legacy --key legacy --type custom

# 查看、检查、启用和禁用
mawflow component list
mawflow component show api
mawflow component doctor api
mawflow component enable api
mawflow component disable api

# 每台设备可绑定不同的外部目录；解绑和移除均保留磁盘源码
mawflow component source bind worker /path/on/another-device/worker \
  --git-access-profile mawgit://example-profile
mawflow component source unbind worker
mawflow component remove worker

# 新设备补全全部缺失源码；托管 clone 默认放在 .local/code-sources/<source-key>/
mawflow project hydrate --git-access-profile mawgit://example-profile --execute

# 2.4 项目可先审阅再把同仓库的组件级声明归并为共享代码源；不移动源码
mawflow project sources consolidate --plan
```

需要先审阅变更时给写操作加 `--plan`；应用已保存计划使用对应命令的精确确认串。直接执行写操作时，CLI 仍会在内部生成可回滚计划再应用。Git Access Profile 可独立选择继承、直连或 SecretStore 网络路由；共享 Seed 与云端 readiness 不保存代理明文、本机绝对路径、源码内容或未提交改动。

多个线上或生产服务器通过 `.maw/deployments.yaml` 的稳定部署目标配置。服务器资源可复用，但每个目标必须显式选择 `environment_role`、`server_ref`、可选子项目和 `component_refs`；空范围不代表全部组件，生产门禁不能通过自定义环境 key 绕过。

## 通用 Agent 入口与上下文

```bash
mawflow-seed-kit doctor agents .
mawflow-seed-kit context . --agent codex --module <module-key> --max-chars 12000 --format markdown
mawflow-seed-kit context . --agent workbuddy --task-kind review --format json
mawflow-seed-kit context . --agent workbuddy_cli --task-kind review --format json
mawflow-seed-kit context . --agent unknown --task-kind review --format json
```

Agent 身份未知时统一使用 `AI_START_HERE.md`。静态 ready 只证明入口契约，通过真实会话验收后才能声明运行验证通过。

## 模板漂移与授权

`mawflow project drift --root .` 或 `python3 ops/scripts/plan-template-drift.py --format json` 只输出差异与复核项。仅经核验的平台主仓可从注册绑定的独立 Seed Git 目录读取固定提交。其它派生项目采用已验证公共稳定 tag 与同版本 Kit。来源或基线迁移先预览并验证，保留完整基线与单项采用记录。遇到 `seed_target_mismatch` 暂停升级，核对候选、分支和工作副本。按[派生升级指令](docs/ai-instructions/instructions/derived-template-drift-upgrade.md)在授权范围内继续。

## 阶段规范

```bash
python3 ops/scripts/manage-project-standards.py context --phase testing --task-class small_change --task-kind test --format markdown
python3 ops/scripts/manage-project-standards.py check
python3 ops/scripts/manage-project-standards.py render
python3 ops/scripts/manage-project-standards.py validate-task --input docs/standards/examples/small-change.yaml
```

同版Kit也支持 `mawflow-seed-kit standards context --phase testing --task-kind test --format markdown`；这不是Host CLI能力声明。
