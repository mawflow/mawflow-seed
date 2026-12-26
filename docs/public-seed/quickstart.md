# 快速开始

使用 MAWflow CLI 在业务项目目录初始化。要审阅或维护 Seed 源码，请参阅[仓库说明](../../README.md)和[公开发行说明](open-source-release.md)。

## 1. 创建项目

```bash
mkdir my-project && cd my-project
git init
mawflow project init --root . --plan
# 预览并授权后
mawflow project init --root .
mawflow project doctor --root .
```

已有项目先核对身份、迁移范围和回退点，保留业务源码、自有规则和未提交改动。

## 2. 写入项目事实

按需核对生成的共享事实。

- `README.md`：你的项目介绍、启动方式、维护入口。
- `AI_START_HERE.md`：保留 AI 启动顺序和默认边界；可补充项目自己的第一步说明。
- `.maw/agent-entry.yaml`：AI 工作目录入口协议；可按项目事实调整启动文件、禁止路径和收口字段。
- `.maw/project.yaml`：项目 key、项目名称、负责人和协作模式。
- `.maw/subprojects.yaml`：项目内独立客户、部署组或其它子项目。
- `.maw/code-sources.yaml`：多个组件可复用的 Git 仓库声明。
- `.maw/components.yaml`：默认组件为空，按实际 app_key 登记。
- `.maw/modules.yaml`：业务模块树。
- `.maw/app-runtime.yaml`：本地调试入口和测试账号引用。

派生项目升级使用公共稳定发行与同版本 Kit。核对 `.maw/template-source.yaml` 的来源和完整基线，不导入私有源或本机路径。

## 3. 启动 AI 会话

在工作目录打开 WorkBuddy 桌面、CLI 或其它编程工具，按 `AI_START_HERE.md` 的顺序确认项目身份、允许路径、禁止路径和验证方式。上下文截断时定向补读必要规则。只读任务不写入记忆或生成文件。

## 4. 写第一条 Prompt Spec

可参考 Seed 公开仓库的 [Prompt Spec](prompt-spec.md)。派生项目无需复制该文件，可直接按以下清单整理任务。

- 目标。
- 背景和输入资料。
- 允许修改的路径。
- 禁止修改的路径。
- 验收标准。
- 验证命令。
- 收口要求。

## 5. 拆成 Task Pack

简单任务可直接描述目标和边界。复杂任务可按 `CHATGPT_TO_AI.md` 明确任务、依赖、允许路径和验证方式。仅在明确选择任务包时读取指定内容。

## 6. 提交前检查

检查 `git diff --check`、`mawflow project doctor --root .` 和项目声明的验证入口。公开发行的完整性与脱敏检查由发行维护者在对应流程中执行。
