# 从空仓或已有项目开始

## 1. 确认当前仓库的角色

- 开发业务项目时，在自己的 Git 仓库初始化。默认组件为空，不创建任何默认组件。已有项目先只读盘点身份、分支、未提交内容、组件和自有规则。
- 维护 Seed 时，使用独立源码仓审阅 [当前版本](TEMPLATE_VERSION)。公开发行由平台主仓按独立授权办理，初始化和模板升级都不触发公开发布。
- [公开仓](https://github.com/mawflow/mawflow-seed) 可查通用协议与示例。不要将源仓目录整体覆盖到已有项目。

## 2. 初始化并核对项目

已安装兼容 MAWflow CLI 时，在项目根目录按需分步执行。新建空目录先运行 `git init`。预览可能保存本地计划，只读审计直接检查现有文件。

```bash
mawflow project init --root . --plan
# 核对预览并获准初始化后
mawflow project init --root .
mawflow project doctor --root .
```

已有 Seed 或历史版本先核对迁移兼容性和回退点，不重复初始化。核对 `.maw/project.yaml` 的项目身份，按需登记代码源和子项目。只在确认真实交付边界后添加组件，例如 `mawflow component add api --type backend`。按 `.maw/modules.yaml` 登记模块，group 用于归组，leaf 记录具体职责、代码和验证入口。

## 3. 进入工作目录

从 [AI_START_HERE.md](AI_START_HERE.md) 定位规则和项目事实。WorkBuddy 桌面和 CLI 分别核对身份与加载结果，无法识别时走通用入口。没有 CLI 也可按文件审阅。命令参见 [MAWFLOW_CLI.md](MAWFLOW_CLI.md)，对话指令参见 [PROJECT_COMMANDS.md](PROJECT_COMMANDS.md)。

`#交接任务` 复用 [CHATGPT_TO_AI.md](CHATGPT_TO_AI.md) 的交接格式。仅在明确选用 `#任务包` 或指定具体输入后按授权载入，不自动扫描任务包目录。

## 4. 选择合适的升级入口

- `#模版升级` / `#模板升级` 按仓库角色分流。源仓生成迁移说明或所选资产。派生项目先只读核对差异，获准实施后才按通用计划增量合并。
- `#项目升级` 用于按取舍矩阵评估和选择能力。`#模板化` 用于现有项目首次接入，需要保留项目事实、用户规则和业务文件。
- 先核对 `.maw/template-source.yaml` 中的 `source_channel` 和 `template_source.applied_version`。仅身份核验通过的平台主仓可按注册绑定使用独立 Seed 仓的固定提交。其它派生项目使用公共稳定发行与同版 Kit。来源不明、目标冲突或基线缺失时只给出诊断和补齐办法。
- 历史交接字段 `源模板本机路径：<源模板本机路径>` 仅供识别。输入路径不改变取源权限，不写入共享事实。

## 5. 验证和交付

检查范围、组件及模块差异、受影响入口与回退方案。发布先核对环境、目标及其组件范围，多目标须显式选择。分别报告已修改、已验证、已发布和真人验收状态。
