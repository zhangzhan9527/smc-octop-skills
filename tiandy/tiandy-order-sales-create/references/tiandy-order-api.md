# 天地伟业供应商平台 —— 订单/导出接口逆向记录（2026-12）

> 改版后先核对本文件里的接口路径、字段名、参数，再改 `SKILL.md` 与 `scripts/order_pending_export.py`。

## 通用

- Base：`https://supplier.tiandy.com/supplier/api`
- 认证请求头：`Authori-zation: <token>`（注意拼写少一个 z，前端就是这么写的）
- token 来源：登录响应 `data.token`，浏览器存在 `localStorage.token`（部分时机也会在 `sessionStorage.token`）
- 前端通常带 `temp=<秒级时间戳>`（缓存破坏），后端不校验可不传

## 1. 订单列表（分页）

```
GET /supplier/supplier/orders/page
    ?orderNo=&replyStatus=0&sendStatus=&orderType=&page=1&limit=10&isPage=true&temp=<ts>
```

参数：
- `orderNo`：订单编号，模糊/精确按前端传空字符串
- `replyStatus`：回复状态数字，**0 = 待签章**，1=待回签，2=已回签，3=退回
- `sendStatus`：发货状态数字，0=未发货，1=部分发货，2=已发货，3=超期未发货
- `orderType`：订单类型数字，0=普通订单，1=直发订单
- `page` / `limit` / `isPage=true`

响应样例（截断）：

```json
{
  "code": 200,
  "message": null,
  "data": {
    "page": 1,
    "limit": 1,
    "totalPage": 1,
    "total": 1,
    "list": [
      {
        "id": 1002612220261879,
        "orderNo": "POJS2612220006",
        "orderType": 0,
        "orderTime": "2026-12-22 00:00:00",
        "company": "天地伟业技术有限公司",
        "supplierNo": "02556",
        "amount": "6891629.75",
        "taxRate": "0.1300",
        "stopFlag": 0,
        "status": 1,
        "replyStatus": 0,
        "sendStatus": 0,
        "supplierName": "深圳市芯云信息科技有限公司"
      }
    ]
  }
}
```

- 无数据时：`total=0, list=[]`。
- `data.limit` 看起来后端固定回 1，但 `list` 实际按请求的 `limit` 返回；循环用 `totalPage` 控制页码。

## 2. 订单详情

```
GET /supplier/supplier/orders/info?orderNo=POJS2612220006&temp=<ts>
```

返回 `data.orderDetailList[]`，字段：`orderRowNo`, `materialNo`, `materialName`, `materialSpec`,
`materialStatus`, `inCode`, `count`, `unit`, `unitPrice`, `priceAndTax`, `requireDeliveryTime`,
`standardDeliveryTime`, `normalDeliveryFlag`, `outstandingNum`, `comment2` 等。

## 3. 导出订单明细

```
GET /supplier/supplier/orders/export/orderDetail?orderNo=POJS2612220006&temp=<ts>
```

响应不是文件流，而是 JSON，`fileName` 为 xlsx 下载 URL：

```json
{
  "code": 200,
  "message": null,
  "data": {
    "fileName": "https://supplier.tiandy.com/crmebimage/downloadf/excel/2026/12/25/订单明细_20261225110154.xlsx"
  }
}
```

- 下载 `fileName` 时 **URL 路径含中文**：python `urllib` 会报 ascii 编码错；用 `requests.get(url)`（自动编码）
  或 `quote(urlsplit(url).path)`。
- 下载无需认证头（静态路径），带上也不影响。

## 4. xlsx 内容（订单明细）

单个 sheet `sheet1`，首列为表头，共 20 列：

```
供应商编号, 供应商名称, 订单编号, 订单行号, 料号, 料品名称, 料品规格, 物料状态, 内码,
数量, 单位, 单价（元）, 价税合计（元）, 要求交货日期, 标准交货日期（天）, 是否满足LT,
供方交期, 欠交数量, 备注, 直发备注
```

注意 openpyxl 读出表头后可能多一个空列（尾部），解析时丢弃「无表头且整列为空」的列。
最终 JSON 中 `columns` 必须输出以上完整 20 列，每行必须带全 20 个中文键（脚本用
`REQUIRED_COLUMNS` 强制补齐，缺列给 `""`）。

示例行（POJS2612220006 / 行 10）：

```
02556 | 深圳市芯云信息科技有限公司 | POJS2612220006 | 10 | 1B.30040.020078 | 芯片-视频编解码 |
[SSR930G]-BGA601(17.5x17.5mm)-sigmastar | A | 218865 | 24864.0 | 个 | 45.3832 | 1128407.88 |
2026-12-22 | 56 | 否 | | 24864.0 | |  是否中性:否;
```

## 5. 页面路由与 DOM 选择器

- 登录后主页：`#/dashboard`；左侧顶部导航「订单」是 `div.font14`（文本 `订单`），点击进入 `#/order/list`。
- 订单列表：`#/order/list`
  - 筛选区：`input.el-input__inner` 可见项为 订单编号(0)、订单类型(1)、回复状态(2)、发货状态(3)、开始日期(4)、结束日期(5)。
  - `.el-select` 可见 4 个：`[订单类型(692,119), 回复状态(320,172), 发货状态(692,172), 分页条数(455,937)]`（坐标随视口变化，仅参考，优先按 label 定位）。
  - 下拉选项容器 `.el-select-dropdown`，选项 `.el-select-dropdown__item`：
    - 订单类型：普通订单 / 直发订单
    - 回复状态：待签章 / 待回签 / 已回签 / 退回
    - 发货状态：未发货 / 部分发货 / 已发货 / 超期未发货
  - 点击后需要等待约 2s 才刷新表格。
  - 表格：`.el-table__body-wrapper tbody tr`；行内单元格顺序：
    （选择框占位）, 订单编号, 日期, 订单类型, 是否终止, 总金额(元), 回复状态, 发货状态, 所属单位, 操作
  - 每行最右侧 `td:last-child` 有 `<a>详情</a>` → 点击进入 `#/order/list/detail/<orderNo>`。
- 订单详情：`#/order/list/detail/<orderNo>`
  - 顶部按钮：`导出订单明细`（左上）、`签章`，附件行有 `下载`。
  - 点击「导出订单明细」会触发 xhr（见上文第 3 节）。
  - 详情文字区：订单编号 / 订单日期 / 回复状态 / 发货状态 / 所属单位 / 订单明细 共N条，价税合计 X 元。

## 6. token 失效表现

- 接口可能返回 `code=401` / 跳登录；页面会被路由守卫重定向回 `#/login?redirect=...`。
- 此时回 `tiandy-supplier-login` 技能重新登录，并重新从 `localStorage.token` 取值。
