# ERP SDMS 销售订单接口记录（整理版，2026-12-25）

> 环境变量在工作区 `.octop/.env`（由 `write_env_file` 写入，可被 harness 注入或脚本读取）。

## 环境变量

```
ERP_BASE_URL=http://192.168.99.111:8080
ERP_CLIENT_ID=smc_erp
ERP_CLIENT_SECRET=<secret，不要回显>
ERP_CUSTOMER_NAME=天地伟业技术有限公司
ERP_CUSTOMER_CODE=C007193-01
ERP_ORG_CODE=104
ERP_ORG_NAME=深圳市芯云信息科技有限公司
```

## 1. 取 token

```
POST {ERP_BASE_URL}/core/oauth/token?grant_type=client_credentials&client_id={ERP_CLIENT_ID}&client_secret={ERP_CLIENT_SECRET}
```

- 期望响应含 `access_token`（脚本兼容 `data.access_token` / `token`）。
- 实际响应结构未联调确认，首次调用先看原始返回。

## 2. 创建 SDMS 销售订单

```
POST {ERP_BASE_URL}/core/api/srm/so/salesOrderImport
Authorization: Bearer {access_token}
Content-Type: application/json
```

body 是一个数组（每张订单一个对象）：

```json
[
  {
    "customerName": "天地伟业技术有限公司",
    "orderType": "常规订单",
    "orderedDate": "2026-12-25",
    "isAttachment": "Y",
    "comments": "",
    "customerSubCode": "C007193-01",
    "orgCode": "104",
    "orgName": "深圳市芯云信息科技有限公司",
    "lines": [
      {
        "custPoNumber": "POJS2612220006",
        "custPoLine": "10",
        "custItemNum": "1B.30040.020078",
        "orderQuantity": 24864,
        "unitSellingPrice": 45.3832,
        "requestDate": "2026-12-22",
        "factoryLocation": "芯片-视频编解码",
        "custOrderLn": "[SSR930G]-BGA601(17.5x17.5mm)-sigmastar",
        "lineComments": "218865"
      }
    ]
  }
]
```

## 字段映射

### 抬头

| 来源 | ERP 字段 |
|---|---|
| `ERP_CUSTOMER_NAME` | `customerName` |
| `ERP_CUSTOMER_CODE` | `customerSubCode` |
| `ERP_ORG_CODE` | `orgCode` |
| `ERP_ORG_NAME` | `orgName` |
| 写死 | `orderType` = `常规订单` |
| 写死（当天） | `orderedDate` = `YYYY-MM-DD` |
| 写死 | `isAttachment` = `Y` |
| 各行「备注」非空去重拼接，全空 `""` | `comments` |

### 行

| 扫单 JSON / Excel 中文列 | ERP 字段 |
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

其余 ERP 字段不传。

## 成功判定

- 顶层 `code == 2000`
- 且响应里每行 `processStatusCode == COMPLETE`
- 脚本 `erp_sales_order.py` 的 `evaluate()` 就是按这两条判定的：`code_ok and all_lines_complete`

## 脚本

`scripts/erp_sales_order.py`

- `--input <order_export.json> [...]`：输入 `order_pending_export.py` 的输出
- `--payload-file <json>`：直接提交已拼好的数组
- `--dry-run`：只输出 payload，不调 ERP
- `--ordered-date YYYY-MM-DD`：覆盖当天日期

## 调用记录（留痕）

每次实际调用 ERP 自动落盘，目录 `<workspace>/generated/erp_call_logs/`：

- `erp_call_<YYYYMMDD_HHMMSS_mmm>.json` —— 单次调用完整记录
- `calls.jsonl` —— 追加索引，每行 `{"log_time","log_file","success","code"}`

单次记录结构：

```json
{
  "log_time": "2026-12-25 12:12:03",
  "api": "ERP SDMS salesOrderImport",
  "token_call": {
    "step": "oauth_token",
    "method": "POST",
    "url": "http://.../core/oauth/token?grant_type=client_credentials&client_id=smc_erp&client_secret=***",
    "http_status": 200,
    "response_body": {"access_token": "***", "token_type": "bearer", "expires_in": 3600},
    "success": true
  },
  "request": {
    "method": "POST",
    "url": "http://.../core/api/srm/so/salesOrderImport",
    "headers": {"Authorization": "Bearer ***", "Content-Type": "application/json"},
    "body": ["ERP 订单数组（抬头 + lines，完整）"]
  },
  "response": {
    "http_status": 200,
    "body": {"code": 2000, "message": "...", "data": []}
  },
  "evaluation": {
    "code": 2000,
    "message": "...",
    "code_ok": true,
    "process_statuses": ["COMPLETE"],
    "all_lines_complete": true,
    "success": true
  }
}
```

说明：
- 请求地址、请求报文（完整 body）、返回报文（完整 response body）都在同一文件里。
- `ERP_CLIENT_SECRET`、`Authorization`、`access_token` 在日志里打码为 `***`，其余原样保留。
- token 获取失败时也会写一条记录（`token_call: null`、`error` 字段）。
- `--dry-run` 不调用 ERP，不写记录。
- 返回结果里 `log_file` 指向本次记录文件路径（`erp_sales_order.py` 输出顶层 `log_file`；`run_task.py` 输出 `data.erp.log_file`）。

## 待确认（联调前）

1. `comments` 由「各行备注」拼成头级字段：当前规则是**非空去重、用 "; " 连接**，全空为 `""`。
   若一个订单内多行备注不同，是否需要按行分别记录或另有规则？
2. `unitSellingPrice` 取的是含税单价（数量 × 单价 = 价税合计）。ERP 是否要含税价？
   若要未税价，需要税码/税率口径（平台 taxRate=0.1300）。
3. token 接口与 import 接口实际响应结构、错误码（除 success 2000 外）尚未联调，
   首次真调时需记录并补充到本文件。
4. 重复创建：同一 `custPoNumber` 再次提交是否会报错或被 ERP 去重？未确认。
5. `factoryLocation` 按约定填的是「料品名称」（语义上像"工厂地点"而非品名），已按约定执行，
   如接口校验失败优先怀疑此字段类型/字典。
