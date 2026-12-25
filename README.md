# SMC Octop Skills

用于集中保存、版本管理和审查 SMC Octop 中创建或迭代的技能包（Skills）。

## 目标

- **统一归档**：Octop 中完成的 Skill，经过整理后同步到本仓库。
- **可追溯**：通过 Git commit 记录每次修改，便于比较版本、定位退化和回滚。
- **可审查**：重点检查 Skill 的适用范围、输入输出、执行约束、异常处理和证据要求。
- **按业务系统组织**：同一系统的登录能力与具体业务操作分开维护；不同业务流程不要混成一个巨型 Skill。

## 目录约定

```text
skills/
  srm/
    tiandy/
      login/
        SKILL.md
      customer-order/
        create/
          SKILL.md
      reconciliation/
        ...
templates/
  SKILL.template.md
docs/
  review-checklist.md
```

目录只是建议的归档结构。实际文件格式和元数据字段以当前 Octop 导出的 Skill 格式为准，不要为了符合模板而破坏 Octop 原生格式。

## 当前首个业务案例

**天地伟业 SRM → 客户订单 → 建单**

- 登录：作为可复用的基础能力单独归档。
- 客户订单建单：作为独立业务 Skill/SOP 归档。
- 后续订单查询、对账等操作按独立业务动作归档。
- 本仓库保存 Skill 文件及必要说明，不保存真实账号、密码、Cookie、Token 或客户敏感数据。

## 提交约定

建议每次从 Octop 导出或整理 Skill 后单独提交，并在 commit message 中写清系统、动作和变更目的，例如：

- `feat(tiandy-srm): add customer order creation skill`
- `fix(tiandy-srm): improve order form validation`
- `docs: record skill review findings`

## 安全要求

禁止提交真实凭据、浏览器用户数据目录、登录态文件、客户订单原始数据及其他生产敏感信息。示例数据必须脱敏或使用虚构数据。
