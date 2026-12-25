---
name: tiandy-order-sales-create
description: |
  天地伟业供应商平台「客户订单 - 创建销售订单」SOP：先登录，进入「订单」列表，
  按回复状态=待签章筛选查询；无数据直接回复「无数据」；有待签章订单则逐条打开
  详情页，点击左上角「导出订单明细」下载 Excel，解析附件内容，转换成 ERP 字段后
  调用 ERP 接口创建 SDMS 销售订单（OAuth token + salesOrderImport）。
  当用户说"天地伟业客户订单"、"创建天地伟业销售订单"、"拉取待签章订单"、
  "导出天地伟业订单明细"、"处理天地伟业客户订单"时使用。
metadata:
  octop:
    label:
      zh: "天地伟业客户订单-创建销售订单"
      en: "Tiandy Customer Order - Sales Order"
    summary:
      zh: "待签章订单→导出解析→ERP 创建销售订单，最终返回 JSON。"
      en: "Pending-seal orders to ERP sales orders, JSON in/out."
  harness:
    emoji: "📦"
---

# 天地伟业客户订单 - 创建销售订单

目标：在天地伟业供应商平台（https://supplier.tiandy.com）上，筛出**回复状态 = 待签章**的订单，
逐单进入详情并导出「订单明细」Excel，解析附件内容，再按映射调用 ERP 接口创建 SDMS 销售订单。

**原则：先复用登录态；用脚本走接口最快；页面改版时按 DOM 回退步骤操作。**

## 上游对接（API / 纯 JSON）

本技能由上游业务系统通过 API 调用，**输入输出都是 JSON**：

- 上游下单：传任务指令（JSON），本技能执行「登录天地伟业 → 查待签章订单 → 导出订单明细附件 → 按附件生成内部 ERP 销售订单」。
- **最终回复必须是一个 JSON 对象**：不要附加解释、不要 markdown 代码块包裹，直接输出 JSON 字符串，供上游程序 `json.loads()`。
- 中间脚本输出也是 JSON；`scripts/run_task.py` 是唯一入口，串起全流程并输出最终回执。

最终 JSON 结构（详见 `references/final-response.md`）：

```json
{
  "success": true,
  "status": "ok",
  "message": "已创建 1 张 SDMS 销售订单",
  "data": {
    "filter": {"replyStatus": 0, "replyStatusText": "待签章", "orderNo": ""},
    "order_count": 1,
    "orders": [
      {
        "order_no": "POJS2612220006",
        "order_date": "2026-12-22",
        "order_type": "普通订单",
        "amount": "6891629.75",
        "reply_status": "待签章",
        "delivery_status": "未发货",
        "company": "天地伟业技术有限公司",
        "supplier_no": "02556",
        "supplier_name": "深圳市芯云信息科技有限公司",
        "file": {
          "file_name": "订单明细_20261225111944.xlsx",
          "file_path": "/abs/path/.../订单明细_20261225111944.xlsx",
          "file_url": "https://.../订单明细_20261225111944.xlsx",
          "row_count": 4
        },
        "rows": [{"供应商编号": "02556", "订单编号": "POJS2612220006", "...": "全部中文列"}]
      }
    ],
    "erp": {"success": true, "code": 2000, "message": "", "process_statuses": ["COMPLETE"], "response": {}, "log_file": "/abs/path/generated/erp_call_logs/erp_call_20261225_121203_540.json"},
    "erp_request": [{"customerName": "天地伟业技术有限公司", "orderType": "常规订单", "...": "...", "lines": []}]
  },
  "error": null
}
```

- 无待签章订单：`{"success": true, "status": "no_data", "message": "无数据", "data": {"filter": ..., "order_count": 0, "orders": [], "erp": null}, "error": null}`
- 失败：`{"success": false, "status": "error", "message": "...", "data": null, "error": {"type": "...", "detail": "..."}}`

## 第 0 步：先查登录态，只有未登录才调用登录技能

**原则：每次执行先验证登录态，确认未登录才走 `tiandy-supplier-login`；禁止不检查就直接重新登录。**

### 0.1 取候选 token / 看页面

- 浏览器（复用 profile `user-108`）：`browser_use navigate` 到 `https://supplier.tiandy.com/#/dashboard`
  - `location.href` 停在 `#/dashboard`（页面出现菜单）→ 浏览器页面已登录
  - 被重定向到 `#/login?redirect=...` → 浏览器页面未登录
  - 顺便取 token：
    ```js
    JSON.stringify({ ls: localStorage.getItem('token'), ss: sessionStorage.getItem('token') })
    ```
- 缓存：`/tmp/tiandy_token.json` 或环境变量 `TIANDY_TOKEN`

> 注意：Chrome 重启会清空 sessionStorage；localStorage 里可能残留旧 token。
> **不能只凭 localStorage 有 token 就判定已登录**，要按 0.2 用接口验证。

### 0.2 校验登录态（脚本，最可靠）

```bash
cd <workspace>/.octop/skills/tiandy-order-sales-create
python3 scripts/check_login.py                    # 读 TIANDY_TOKEN / /tmp/tiandy_token.json
python3 scripts/check_login.py --token <TOKEN>    # 指定 token（如浏览器 localStorage 里的）
```

输出 JSON，判断 `logged_in`：

- `logged_in: true`（`code: 200`）→ 已登录，**跳过登录技能**，直接进入方式 A
- `logged_in: false`（`code: 401`："Not logged in, please log in!"）或本地无 token → 进入 0.3
- 退出码：`0` 已登录 / `2` 未登录或 token 失效 / `1` 本地错误

### 0.3 仅当 0.2 判定未登录时，才调用登录技能

按 `tiandy-supplier-login` 技能的 SOP 登录（优先它的 HTTP 接口脚本，DOM 回退）；
登录成功拿到新 token 后，写入 `/tmp/tiandy_token.json`（或传 `--token`），再继续第 1 步。

token 形如 `merchantxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx`。**token 每次登录会变化**，不要缓存旧的。

## 方式 A：脚本（推荐，快、省 token）

```bash
cd <workspace>/.octop/skills/tiandy-order-sales-create
python3 scripts/order_pending_export.py --token <TOKEN>
```

- 不传 `--token` 时依次读 `TIANDY_TOKEN` 环境变量、`/tmp/tiandy_token.json`（登录技能缓存）。
- 默认导出目录：`<workspace>/generated/order_exports/<YYYYMMDD_HHMMSS>/<订单编号>/`。
- 可选参数：`--out-dir DIR`、`--reply-status N`（默认 0=待签章）、`--limit 100`、`--order-no POJS...`。
- stdout 输出 JSON（utf-8，`ensure_ascii=False`）。

**返回处理：**
- `status == "no_data"` → 直接回复用户「**无数据**」（可附 JSON）。
- `status == "ok"` → 把 JSON 原样作为结果返回（含每单导出文件路径、文件名、解析后的明细行）。
- `status == "error"` → 多半是 token 失效：回第 0 步用 `scripts/check_login.py` 复检，确认未登录再走登录技能。

## 方式 B：浏览器 DOM 回退（页面改版或脚本不可用时）

1. 导航到订单列表：`https://supplier.tiandy.com/#/order/list`（或主页顶部导航「订单」：`div.font14` 文本为 `订单`）。
2. 筛选「回复状态」：
   - 在筛选区找到 label 为「回复状态」的 `.el-select`（筛选行 4 个 select，依次是订单类型/回复状态/发货状态/分页条数；可用可见坐标或 label 定位）。
   - 点击其 input 打开下拉，选 `.el-select-dropdown__item` 中文本为 `待签章` 的项（选项：待签章/待回签/已回签/退回）。
   - 点按钮「查询」，等约 2s 让表格刷新。
3. 读结果行：`.el-table__body-wrapper tbody tr`。
   - 若为 0 行或显示「暂无数据」→ **回复「无数据」，结束**。
   - 否则逐行处理（见下）。
4. 每行最右侧单元格（最后一个 `td`）里有 `<a>详情</a>`，点击进入 `#/order/list/detail/<订单编号>`。
5. 详情页左上角按钮「导出订单明细」（`button` 文本含 `导出订单明细`）：
   - 点击后前端发出 XHR：`GET /supplier/api/supplier/supplier/orders/export/orderDetail?orderNo=<订单编号>&temp=<ts>`
   - 返回 `{"code":200,"data":{"fileName":"https://.../订单明细_yyyyMMddHHmmss.xlsx"}}`
   - 下载该 `fileName` URL，保存文件；**记录文件路径与文件名**，供结果返回。
6. 用 openpyxl 解析下载的 Excel（表头在首行），把行数据转成 JSON；全部订单汇总后返回。

> 细节：返回的文件 URL 路径含中文，直接 http 客户端请求时用 requests（会自动编码），
> 或手动 `urllib.parse.quote(urlsplit(url).path)` 后再请求。

## 第 7 步：调用 ERP 创建 SDMS 销售订单

### 配置（工作区 `.env`，实际路径 `<workspace>/.octop/.env`）

| .env 变量 | 说明 | 映射到 ERP |
|---|---|---|
| `ERP_BASE_URL` | ERP 地址，如 `http://192.168.99.111:8080` | 接口 base |
| `ERP_CLIENT_ID` | OAuth client_id | token 接口参数 |
| `ERP_CLIENT_SECRET` | OAuth client_secret | token 接口参数（不要回显/落盘） |
| `ERP_CUSTOMER_NAME` | 客户名称 | 抬头 `customerName` |
| `ERP_CUSTOMER_CODE` | 客户子编码 | 抬头 `customerSubCode` |
| `ERP_ORG_CODE` | 组织编码 | 抬头 `orgCode` |
| `ERP_ORG_NAME` | 组织名称 | 抬头 `orgName` |

### 抬头字段（.env → ERP）

| 来源 | ERP 字段 |
|---|---|
| `ERP_CUSTOMER_NAME` | `customerName` |
| `ERP_CUSTOMER_CODE` | `customerSubCode` |
| `ERP_ORG_CODE` | `orgCode` |
| `ERP_ORG_NAME` | `orgName` |
| 写死 | `orderType` = `常规订单` |
| 写死 | `orderedDate` = 当天（`YYYY-MM-DD`） |
| 写死 | `isAttachment` = `Y` |
| 各行「备注」非空去重拼接；全空则 `""` | `comments` |

> 注意：订单类型统一写 **常规订单**（不是平台上的「普通订单」）。

### 行字段（扫单订单明细 → ERP）

| 扫单 JSON（Excel 中文列） | ERP 字段 |
|---|---|
| 订单编号 | `custPoNumber` |
| 订单行号 | `custPoLine` |
| 料号 | `custItemNum` |
| 数量 | `orderQuantity` |
| 单价（元） | `unitSellingPrice` |
| 要求交货日期 | `requestDate` |
| 料品名称 | `factoryLocation` |
| 料品规格 | `custOrderLn` |
| 内码 | `lineComments` |

**其余 ERP 字段不传**（不要补空字符串键）。一张订单 4 行明细就是 `lines` 里 4 条。

### 调用步骤

1. **取 token**

```
POST {ERP_BASE_URL}/core/oauth/token?grant_type=client_credentials&client_id={ERP_CLIENT_ID}&client_secret={ERP_CLIENT_SECRET}
```

从响应里取 `access_token`（兼容 `data.access_token`）。

2. **创建销售订单**

```
POST {ERP_BASE_URL}/core/api/srm/so/salesOrderImport
Authorization: Bearer {access_token}
Content-Type: application/json

body: [ { 抬头..., "lines": [ 行... ] } ]
```

**成功判定**：顶层 `code == 2000` 且每行 `processStatusCode == COMPLETE`。
任一不满足即视为失败，把 `response` 原样带回。

### 脚本

```bash
cd <workspace>/.octop/skills/tiandy-order-sales-create
# 只拼装并预览 ERP payload（不调 ERP）
python3 scripts/erp_sales_order.py --input <order_export.json> --dry-run
# 正式调用 ERP（先取 token，再 salesOrderImport）
python3 scripts/erp_sales_order.py --input <order_export.json>
# 多个导出 JSON / 直接提交已拼好的数组
python3 scripts/erp_sales_order.py --input a.json b.json
python3 scripts/erp_sales_order.py --payload-file payload.json
```

- 输入为 `order_pending_export.py` 输出的 JSON（`{"orders":[...]}`）。
- `--ordered-date YYYY-MM-DD` 可覆盖当天日期。
- 输出 JSON 字段：`success`、`dry_run`、`payload`、`response`、`process_statuses`、`order_count`、`line_count`、`log_file`、`error`。
- 退出码：`0` 成功 / `2` 接口返回失败 / `1` 本地错误。`ERP_CLIENT_SECRET` 不会出现在输出里。

### ERP 调用记录（留痕，默认开启）

每次真正调用 ERP（`erp_sales_order.py` 非 `--dry-run`、`run_task.py` 非 `--dry-run`）都会自动写调用日志：

- 目录：`<workspace>/generated/erp_call_logs/`
- 每次调用一个 JSON：`erp_call_<YYYYMMDD_HHMMSS_mmm>.json`
- 追加索引：`calls.jsonl`（每行一条：`log_time` / `log_file` / `success` / `code`）
- 日志字段：
  - `log_time`
  - `token_call`：取 token 的请求地址（`client_secret` 打码）、HTTP 状态、返回报文（`access_token` 打码）
  - `request`：`method`、`url`（salesOrderImport）、`headers`（`Authorization: Bearer ***`）、**`body` 完整请求报文**
  - `response`：`http_status`、**`body` 完整返回报文**
  - `evaluation`：`code`、`process_statuses`、`success`
- 返回 JSON 里会带 `log_file` 字段（`data.erp.log_file` / `erp_sales_order.py` 输出的 `log_file`），方便上游反查。
- `--dry-run` 不调 ERP，也不写调用记录。

### 端到端一键入口（给上游 API 用）

```bash
cd <workspace>/.octop/skills/tiandy-order-sales-create
# 正式执行：待签章 → 导出解析 → ERP 创建 → 输出最终 JSON 回执
python3 scripts/run_task.py --token <TIANDY_TOKEN>
# 只预览（不调 ERP）
python3 scripts/run_task.py --token <TIANDY_TOKEN> --dry-run
# 复用已导出的 JSON（跳过实时导出，调试用）
python3 scripts/run_task.py --export-json <order_export.json> --dry-run
```

完整顺序（`run_task.py` 已串联）：

0. `check_login.py` 先查登录态：`logged_in: true` → 直接用当前 token（**不调用登录技能**）；`logged_in: false` → 才调用 `tiandy-supplier-login` 技能登录，拿新 token
1. 取平台 token（已登录时复用）
2. `order_pending_export.py` → 待签章订单 + 导出 + 解析（`no_data` 则直接返回「无数据」JSON）
3. `erp_sales_order.py` 内的映射/提交 → 取 token → `salesOrderImport`
4. **stdout 输出最终 JSON 回执**（结构见 `references/final-response.md`），上游直接解析

**作为 agent 回复上游时：只输出该最终 JSON 对象，不加任何解释文字或 markdown 标记。**

## 明细行列要求（硬性）

- **全部使用 Excel 原始中文列名**，不改英文键。
- `columns` 必须是完整 20 列，不得省略或用 `...` 代替。
- **每一行都必须带全 20 个键**（缺列补 `""`），特别是：
  料号、料品名称、料品规格、物料状态、内码、数量、单位、
  **单价（元）**、价税合计（元）、**要求交货日期**、**标准交货日期（天）**、
  **是否满足LT**、供方交期、欠交数量、备注、直发备注。

完整列顺序：

```
供应商编号, 供应商名称, 订单编号, 订单行号, 料号, 料品名称, 料品规格, 物料状态, 内码,
数量, 单位, 单价（元）, 价税合计（元）, 要求交货日期, 标准交货日期（天）, 是否满足LT,
供方交期, 欠交数量, 备注, 直发备注
```

## 返回 JSON 结构（可改字段）

```json
{
  "success": true,
  "status": "ok",
  "message": "已导出 1 张待签章订单",
  "generated_at": "2026-12-25 11:02:12",
  "filter": {
    "replyStatus": 0,
    "replyStatusText": "待签章",
    "orderNo": ""
  },
  "order_count": 1,
  "orders": [
    {
      "order_no": "POJS2612220006",
      "order_date": "2026-12-22",
      "order_type": "普通订单",
      "amount": "6891629.75",
      "reply_status": "待签章",
      "delivery_status": "未发货",
      "company": "天地伟业技术有限公司",
      "supplier_no": "02556",
      "supplier_name": "深圳市芯云信息科技有限公司",
      "export": {
        "file_name": "订单明细_20261225110220.xlsx",
        "file_path": "/home/smc/.octop/agents/sc-srm-operations/generated/order_exports/20261225_110212/POJS2612220006/订单明细_20261225110220.xlsx",
        "file_url": "https://supplier.tiandy.com/crmebimage/downloadf/excel/2026/12/25/订单明细_20261225110220.xlsx",
        "size_bytes": 4528,
        "sheet_count": 1,
        "row_count": 4,
        "sheets": [
          {
            "name": "sheet1",
            "columns": [
              "供应商编号", "供应商名称", "订单编号", "订单行号", "料号",
              "料品名称", "料品规格", "物料状态", "内码", "数量",
              "单位", "单价（元）", "价税合计（元）", "要求交货日期",
              "标准交货日期（天）", "是否满足LT", "供方交期", "欠交数量",
              "备注", "直发备注"
            ],
            "row_count": 4,
            "rows": [
              {
                "供应商编号": "02556",
                "供应商名称": "深圳市芯云信息科技有限公司",
                "订单编号": "POJS2612220006",
                "订单行号": "10",
                "料号": "1B.30040.020078",
                "料品名称": "芯片-视频编解码",
                "料品规格": "[SSR930G]-BGA601(17.5x17.5mm)-sigmastar",
                "物料状态": "A",
                "内码": "218865",
                "数量": 24864.0,
                "单位": "个",
                "单价（元）": 45.3832,
                "价税合计（元）": 1128407.88,
                "要求交货日期": "2026-12-22",
                "标准交货日期（天）": "56",
                "是否满足LT": "否",
                "供方交期": "",
                "欠交数量": 24864.0,
                "备注": "",
                "直发备注": " 是否中性:否;"
              },
              {
                "供应商编号": "02556",
                "供应商名称": "深圳市芯云信息科技有限公司",
                "订单编号": "POJS2612220006",
                "订单行号": "20",
                "料号": "1B.30040.020256",
                "料品名称": "芯片-视频编解码",
                "料品规格": "[SSC377D]-(C)-600万-QFN88(9x9mm)-sigmastar",
                "物料状态": "A",
                "内码": "221595",
                "数量": 45760.0,
                "单位": "个",
                "单价（元）": 56.2441,
                "价税合计（元）": 2573730.02,
                "要求交货日期": "2026-12-22",
                "标准交货日期（天）": "56",
                "是否满足LT": "否",
                "供方交期": "",
                "欠交数量": 45760.0,
                "备注": "",
                "直发备注": " 是否中性:否;"
              },
              {
                "供应商编号": "02556",
                "供应商名称": "深圳市芯云信息科技有限公司",
                "订单编号": "POJS2612220006",
                "订单行号": "30",
                "料号": "1B.30040.020259",
                "料品名称": "芯片-视频编解码",
                "料品规格": "[SSC377]-(C)-600万-QFN88(9x9mm)-sigmastar",
                "物料状态": "A",
                "内码": "221598",
                "数量": 6240.0,
                "单位": "个",
                "单价（元）": 47.3227,
                "价税合计（元）": 295293.65,
                "要求交货日期": "2026-12-22",
                "标准交货日期（天）": "56",
                "是否满足LT": "否",
                "供方交期": "",
                "欠交数量": 6240.0,
                "备注": "",
                "直发备注": " 是否中性:否;"
              },
              {
                "供应商编号": "02556",
                "供应商名称": "深圳市芯云信息科技有限公司",
                "订单编号": "POJS2612220006",
                "订单行号": "40",
                "料号": "1B.30040.020261",
                "料品名称": "芯片-视频编解码",
                "料品规格": "[SSR621Q]-(C)-QFN128(12.3x12.3mm)-sigmastar",
                "物料状态": "A",
                "内码": "221600",
                "数量": 31616.0,
                "单位": "个",
                "单价（元）": 91.5422,
                "价税合计（元）": 2894198.2,
                "要求交货日期": "2026-12-22",
                "标准交货日期（天）": "56",
                "是否满足LT": "否",
                "供方交期": "",
                "欠交数量": 31616.0,
                "备注": "",
                "直发备注": " 是否中性:否;"
              }
            ]
          }
        ]
      },
      "error": null
    }
  ]
}
```

无数据时：

```json
{"success": true, "status": "no_data", "message": "无数据", "order_count": 0, "orders": []}
```

## 常见报错与处置

| 现象 | 原因 | 处置 |
|------|------|------|
| 返回 `{"code":401,...}` 或 403 | token 失效/过期 | 回第 0 步重新登录，取新 token |
| 列表查询有数据但筛选不对 | 回复状态不是待签章 | 确认 `replyStatus=0`；界面下拉选「待签章」 |
| 导出接口 `data` 为空 | 订单状态不允许导出/改版 | 查看 `message`；换浏览器点「导出订单明细」复现 |
| 下载 URL 中文报 ascii 编码错误 | URL 含中文 | 用 `requests` 或对 path 做 `quote` |
| 无数据但应有数据 | 筛选条件或账号主体不对 | 核对账号 `02556`（深圳市芯云信息科技有限公司）与筛选条件 |
| 验证码/登录问题 | — | 走 `tiandy-supplier-login` 技能 |

## 待确认（联调前）

1. 抬头 `comments` 来自各行「备注」：现规则是非空去重后用 `; ` 拼接，全空为 `""`；多行备注不同时是否正确？
2. `unitSellingPrice` 是含税单价（数量 × 单价 = 价税合计）；ERP 是否接受含税单价？
3. ERP token / import 的实际响应结构与失败码（除 `code==2000` 外）尚未联调确认。
4. 同一 `custPoNumber` 重复提交是否会报错/去重？
5. `factoryLocation` 按约定填「料品名称」，字段语义是否就这样？

## 维护

- 上游最终返回 JSON 契约见 `references/final-response.md`。
- 天地伟业订单接口、DOM 选择器见 `references/tiandy-order-api.md`。
- ERP SDMS 销售订单接口、映射、待确认项见 `references/erp-sales-order-api.md`。
- 页面路径：订单列表 `#/order/list`，订单详情 `#/order/list/detail/<orderNo>`。
