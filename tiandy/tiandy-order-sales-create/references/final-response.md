# 最终返回 JSON 契约（给上游业务系统）

上游通过 API 调用本技能，输入输出都是 JSON。**最终答复必须是一个 JSON 对象**
（不要 markdown 代码块、不要前后解释文字），上游直接 `json.loads()`。

入口脚本：`scripts/run_task.py`（stdout 只输出该 JSON）。

## 顶层字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `success` | bool | 整单任务是否成功（导出成功且 ERP 创建成功） |
| `status` | string | `ok` / `no_data` / `error` |
| `message` | string | 人类可读结果，例如 `已创建 1 张 SDMS 销售订单` |
| `data` | object / null | 成功或 no_data 时有值，error 时为 `null` |
| `error` | object / null | 失败时 `{"type":"...","detail":"..."}` |

## data 字段

| 字段 | 说明 |
|---|---|
| `filter` | 查询条件：`replyStatus`、`replyStatusText`、`orderNo` |
| `order_count` | 待签章订单数量 |
| `orders[]` | 每张订单：订单头摘要 + `file`（导出文件信息）+ `rows`（附件全部行，中文列全量 20 列） |
| `erp` | ERP 调用结果：`success`、`code`、`message`、`process_statuses`、`response`、`log_file` |
| `erp_request` | 实际发送/将要发送给 ERP 的 payload 数组（便于对账；dry_run 时也给出） |

### orders[] 字段

`order_no`、`order_date`、`order_type`、`amount`、`reply_status`、`delivery_status`、
`company`、`supplier_no`、`supplier_name`、`file`、`rows`

- `file`：`file_name`、`file_path`、`file_url`、`row_count`
- `rows[]`：Excel 原始中文列，每行必须带全 20 个键：
  `供应商编号`、`供应商名称`、`订单编号`、`订单行号`、`料号`、`料品名称`、`料品规格`、
  `物料状态`、`内码`、`数量`、`单位`、`单价（元）`、`价税合计（元）`、`要求交货日期`、
  `标准交货日期（天）`、`是否满足LT`、`供方交期`、`欠交数量`、`备注`、`直发备注`

## 示例 1：成功（status=ok）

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
          "file_path": "/home/smc/.octop/agents/sc-srm-operations/generated/order_exports/20261225_111936/POJS2612220006/订单明细_20261225111944.xlsx",
          "file_url": "https://supplier.tiandy.com/crmebimage/downloadf/excel/2026/12/25/订单明细_20261225111944.xlsx",
          "row_count": 4
        },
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
          }
        ]
      }
    ],
    "erp": {
      "success": true,
      "code": 2000,
      "message": null,
      "process_statuses": ["COMPLETE", "COMPLETE", "COMPLETE", "COMPLETE"],
      "response": {},
      "log_file": "/home/smc/.octop/agents/sc-srm-operations/generated/erp_call_logs/erp_call_20261225_121203_540.json"
    },
    "erp_request": [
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
  },
  "error": null
}
```

> 示例里 `rows` 与 `lines` 只画了第 1 行以节省篇幅；**实际输出会包含全部 4 行**，
> 且 `rows` 每行 20 个中文键齐全。

## 示例 2：无数据（status=no_data）

```json
{
  "success": true,
  "status": "no_data",
  "message": "无数据",
  "data": {
    "filter": {"replyStatus": 0, "replyStatusText": "待签章", "orderNo": ""},
    "order_count": 0,
    "orders": [],
    "erp": null
  },
  "error": null
}
```

## 示例 3：失败（status=error）

```json
{
  "success": false,
  "status": "error",
  "message": "RuntimeError: ...",
  "data": null,
  "error": {"type": "RuntimeError", "detail": "..."}
}
```

- 平台 token 失效 / ERP token 拿不到 / 接口非 2000 / 任一行 `processStatusCode != COMPLETE` 都归为失败。
- ERP 已响应但校验失败时（`run_task.py` 的 ERP 失败分支）：`data` 保留（含 `erp.response` 原始响应），
  `error.detail` 写明 `code` 与 `process_statuses`，便于上游排查。
