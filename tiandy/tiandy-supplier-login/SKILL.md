---
name: tiandy-supplier-login
description: |
  登录天地伟业供应商平台（supplier.tiandy.com）。当用户说"登录天地伟业"、
  "打开供应商后台"、"登录 supplier.tiandy.com"、"进供应商平台"或需要在该
  网站上做任何需要登录的操作时使用。先查登录态（多数时候已登录可直接跳过），
  未登录再走 SOP；优先用 scripts/login_api.py 走 HTTP 接口，DOM 作为回退。
metadata:
  octop:
    label:
      zh: "天地伟业供应商登录"
      en: "Tiandy Supplier Login"
    summary:
      zh: "登录天地伟业供应商平台：先复用登录态，再走接口脚本或 DOM。"
      en: "Log in to Tiandy supplier portal, reusing session or API script."
  harness:
    emoji: "🏢"
---

# 天地伟业供应商平台登录

目标：登录 https://supplier.tiandy.com/（Vue SPA + Element UI）。
**先复用登录态，再考虑重新登录** —— 这是省 token 的第一原则。

## 第 0 步：先查登录态（优先，常可跳过全部登录）

浏览器 profile 已持久化 cookie/localStorage。直接
`browser_use` → `navigate` 到 `https://supplier.tiandy.com/#/dashboard`，
看 `location.href`：若停在 `/dashboard`（未跳回 `/login`）即已登录，
**直接结束，进入业务**。只有被重定向到 `#/login` 时才继续下面 SOP。

## 凭据

从工作区 `.env` 读 `tiandy_account` / `tiandy_password`
（密码**含末尾句点 `.`**，它是密码一部分，勿当标点删掉），或向用户索取。
验证码必须现场识别，不要猜。

## 方式 A：HTTP 接口脚本（快、省 token，改版最易对齐）

```bash
python3 scripts/login_api.py fetch          # 取验证码 + 存图 + 缓存 key/cookie
# 用 read_file 看打印出来的图路径，识别 4 位验证码
python3 scripts/login_api.py submit --pwd "$tiandy_password" --code <4位验证码>
```

接口、AES 加密参数、验证码机制见 `references/tiandy-api.md`。

## 方式 B：浏览器 DOM（脚本不可用时回退）

1. 填表单用原生 setter + input 事件，Element UI 才能同步 v-model。
2. **区分两张图**：`img.login_img`（左上角 90×21）是 logo「天地伟业」，
   **不是验证码**；验证码图是另一张 85×36 的 data:image（表单右侧）。
3. 勾协议必须点 `label.el-checkbox`（内部隐藏 input 点不到，会报「请勾选用户注册协议」）。
4. 点 `button.el-button--primary.el-button--small` 登录。
5. 等 2.5s 检查 `location.href` 是否 `/dashboard`；报错在 `.el-message__content`。

## 常见报错与处置

| 报错 | 原因 | 处置 |
|------|------|------|
| 验证码不正确 | 填了 logo 字 / 过期 / 输错 | 重新 fetch 验证码（方式 A）或重取图（方式 B 第 2 步） |
| 请勾选用户注册协议 | 点了隐藏 input | 点 `label.el-checkbox` |
| 密码错误 | 末尾句点被丢 / 密码已改 | 核对 `.env` 完整密码（含 `.`） |
| 已失效 | 验证码超时 | 重新 fetch |

## 网站改版时的维护

- **接口优先**：接口/加密参数集中在 `references/tiandy-api.md`，改版后先核对路径与字段。
- **选择器集中**：DOM 选择器只在「方式 B」这一处，改版只改这里。
- **自愈**：执行失败按上表回退；确认修好后更新本文件日期并跑一次真实登录验证。
