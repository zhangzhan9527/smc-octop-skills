# 天地伟业供应商平台 —— 接口逆向记录（2026-12）

> 改版后先核对这里的接口路径、字段名、加密参数，再改 SKILL.md 里的选择器。

## 登录接口

- 登录：`POST https://supplier.tiandy.com/supplier/api/admin/platform/login`
- 验证码：`GET https://supplier.tiandy.com/supplier/api/publicly/validate/code/get?temp=<时间戳>`
  - 响应：`{"code":200,"data":{"key":"<32位hex>","code":"data:image/png;base64,..."}}`

### 请求体

```json
{
  "account": "<tiandy_account>",
  "pwd": "<AES密文>",
  "key": "<验证码接口返回的 key>",
  "code": "<4位验证码明文>"
}
```

登录成功响应含 `token`；失败形如 `{"code":400,"message":"验证码不正确","data":null}`。
校验顺序：先验证码后密码（验证码错时密码错误会被掩盖）。

## 密码加密（前端 secretKey）

- 算法：AES-128-ECB + PKCS7 padding，输出 Base64
- 密钥（前端把十六进制字符串直接当 16 字节 key 用）：`1234567890abcdef`
- 明文密码从工作区 `.env` 的 `tiandy_password` 读取，不要写进仓库。
- 密码可能含末尾句点 `.`，那是密码的一部分，不要当标点删掉。

## 验证码机制

- 验证码图是 80×34 左右的 PNG，4 位彩色小写字母/数字（如 `r9tr`），有干扰色块。
- 每张验证码对应一个 `key`，提交时随 body 一起传；用一次即失效，过期报「已失效」。
- **识别要点**：页面左上角 90×21 的 `img.login_img` 是 logo「天地伟业」，
  不是验证码，勿混淆。验证码图是另一张 data:image。

## 登录态复用

- 登录成功后 `token` 存浏览器 `localStorage`（browser_use profile 已持久化）。
- 下次执行先导航 `#/dashboard`：若未跳回 `#/login` 即已登录，直接跳过登录流程。
