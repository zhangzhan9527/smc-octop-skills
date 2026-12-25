#!/usr/bin/env python3
"""天地伟业供应商平台 —— 待签章订单导出 + 明细解析（HTTP 接口版）。

用法:
  python3 order_pending_export.py --token <TOKEN>
  python3 order_pending_export.py                 # 自动读 TIANDY_TOKEN / /tmp/tiandy_token.json

选项:
  --token TOKEN       登录 token；缺省读环境变量 TIANDY_TOKEN 或 /tmp/tiandy_token.json
  --out-dir DIR       导出文件保存根目录（默认 <workspace>/generated/order_exports）
  --reply-status N    回复状态筛选数字，默认 0（待签章）
  --limit N           分页大小，默认 100
  --order-no STR      额外按订单编号筛选（调试用，默认空）
  --timeout S         单个 HTTP 请求超时秒数，默认 30

输出:
  stdout 打印 JSON（utf-8, ensure_ascii=False）:
    success/status/message/filter/order_count/orders[]
  每张订单里包含导出文件 file_name/file_path/file_url 以及解析后的 sheets[].rows。
  待签章订单为空时 status=no_data，message=无数据。
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

import requests

BASE = "https://supplier.tiandy.com/supplier/api"
STATE_FILE = "/tmp/tiandy_token.json"

REPLY_STATUS = {0: "待签章", 1: "待回签", 2: "已回签", 3: "退回"}
SEND_STATUS = {0: "未发货", 1: "部分发货", 2: "已发货", 3: "超期未发货"}
ORDER_TYPE = {0: "普通订单", 1: "直发订单"}

# 订单明细必填列（每行都必须带全，缺列用空字符串补齐；全部保留中文列名）
REQUIRED_COLUMNS = [
    "供应商编号",
    "供应商名称",
    "订单编号",
    "订单行号",
    "料号",
    "料品名称",
    "料品规格",
    "物料状态",
    "内码",
    "数量",
    "单位",
    "单价（元）",
    "价税合计（元）",
    "要求交货日期",
    "标准交货日期（天）",
    "是否满足LT",
    "供方交期",
    "欠交数量",
    "备注",
    "直发备注",
]


def workspace_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / ".octop").is_dir():
            return parent
    return Path.cwd()


def resolve_token(arg_token: str) -> str:
    if arg_token:
        return arg_token.strip()
    env = os.environ.get("TIANDY_TOKEN", "").strip()
    if env:
        return env
    p = Path(STATE_FILE)
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                inner = data.get("token")
                if isinstance(inner, str) and inner:
                    return inner
                if isinstance(inner, dict) and inner.get("token"):
                    return str(inner["token"])
        except Exception:
            pass
    raise RuntimeError(
        "缺少 token：请先用 tiandy-supplier-login 技能登录，"
        "再从浏览器 localStorage.getItem('token') 取值传给 --token"
    )


class Api:
    def __init__(self, token: str, timeout: float = 30):
        self.timeout = timeout
        self.s = requests.Session()
        self.s.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120 Safari/537.36",
                "Authori-zation": token,
                "Accept": "application/json, text/plain, */*",
            }
        )

    def get_json(self, path: str, params: dict | None = None) -> dict:
        params = dict(params or {})
        params.setdefault("temp", str(int(time.time())))
        r = self.s.get(BASE + path, params=params, timeout=self.timeout)
        r.raise_for_status()
        data = r.json()
        if data.get("code") != 200:
            raise RuntimeError(
                f"接口返回异常 {path}: code={data.get('code')} message={data.get('message')}"
            )
        return data

    def list_orders(self, reply_status: int, order_no: str, limit: int) -> list:
        orders, page = [], 1
        while True:
            data = self.get_json(
                "/supplier/supplier/orders/page",
                {
                    "orderNo": order_no or "",
                    "replyStatus": reply_status,
                    "sendStatus": "",
                    "orderType": "",
                    "page": page,
                    "limit": limit,
                    "isPage": "true",
                },
            )["data"] or {}
            batch = data.get("list") or []
            orders.extend(batch)
            total_page = int(data.get("totalPage") or 1)
            if page >= total_page or not batch:
                break
            page += 1
        return orders

    def export_order_detail(self, order_no: str) -> str:
        data = self.get_json(
            "/supplier/supplier/orders/export/orderDetail", {"orderNo": order_no}
        )["data"] or {}
        url = data.get("fileName")
        if not url:
            raise RuntimeError(f"订单 {order_no} 导出接口未返回 fileName")
        return url

    def download(self, url: str) -> bytes:
        r = self.s.get(url, timeout=max(self.timeout, 60))
        r.raise_for_status()
        return r.content


def normalize_value(v):
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat(sep=" ") if isinstance(v, dt.datetime) else v.isoformat()
    if v is None:
        return ""
    return v


def parse_xlsx(path: str) -> list:
    """把 xlsx 解析成 [{name, columns, row_count, rows:[{列名: 值}]}]。"""
    import warnings

    warnings.filterwarnings("ignore")
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    sheets = []
    try:
        for ws in wb.worksheets:
            it = ws.iter_rows(values_only=True)
            header = next(it, None)
            if header is None:
                continue
            cols = []
            for i, h in enumerate(header):
                name = str(h).strip() if h is not None else ""
                cols.append(name or f"col_{i + 1}")
            # 处理重复列名
            seen = {}
            for i, c in enumerate(cols):
                if c in seen:
                    seen[c] += 1
                    cols[i] = f"{c}_{seen[c]}"
                else:
                    seen[c] = 1
            rows = []
            for r in it:
                if r is None:
                    continue
                if all(v is None or str(v).strip() == "" for v in r):
                    continue
                rows.append(
                    {
                        cols[i]: normalize_value(r[i] if i < len(r) else None)
                        for i in range(len(cols))
                    }
                )
            # 丢弃无表头且整列为空的尾列（导出文件常见空列）
            drop = [
                c
                for c in cols
                if c.startswith("col_") and all(str(r.get(c, "")).strip() == "" for r in rows)
            ]
            if drop:
                cols = [c for c in cols if c not in drop]
                for r in rows:
                    for c in drop:
                        r.pop(c, None)
            # 必填列必须全部存在（缺列补空值），保证每一行都吐全中文列
            for rc in REQUIRED_COLUMNS:
                if rc not in cols:
                    cols.append(rc)
                    for r in rows:
                        r[rc] = ""
            sheets.append(
                {
                    "name": ws.title,
                    "columns": cols,
                    "row_count": len(rows),
                    "rows": rows,
                }
            )
    finally:
        wb.close()
    return sheets


def safe_filename(url: str) -> str:
    name = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
    return name or "order_detail.xlsx"


def main() -> int:
    ap = argparse.ArgumentParser(description="天地伟业待签章订单导出与明细解析")
    ap.add_argument("--token", default="")
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--reply-status", type=int, default=0)
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--order-no", default="")
    ap.add_argument("--timeout", type=float, default=30)
    args = ap.parse_args()

    now = dt.datetime.now()
    result = {
        "success": True,
        "status": "ok",
        "message": "",
        "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "filter": {
            "replyStatus": args.reply_status,
            "replyStatusText": REPLY_STATUS.get(args.reply_status, str(args.reply_status)),
            "orderNo": args.order_no,
        },
        "order_count": 0,
        "orders": [],
    }

    try:
        token = resolve_token(args.token)
        api = Api(token, args.timeout)

        orders = api.list_orders(args.reply_status, args.order_no, args.limit)
        result["order_count"] = len(orders)

        if not orders:
            result["status"] = "no_data"
            result["message"] = "无数据"
            print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
            return 0

        root = Path(args.out_dir).expanduser().resolve() if args.out_dir else (
            workspace_root() / "generated" / "order_exports"
        )
        run_dir = root / now.strftime("%Y%m%d_%H%M%S")

        for o in orders:
            order_no = str(o.get("orderNo") or "")
            item = {
                "order_no": order_no,
                "order_date": str(o.get("orderTime") or "")[:10],
                "order_type": ORDER_TYPE.get(o.get("orderType"), str(o.get("orderType"))),
                "amount": o.get("amount"),
                "reply_status": REPLY_STATUS.get(o.get("replyStatus"), str(o.get("replyStatus"))),
                "delivery_status": SEND_STATUS.get(
                    o.get("sendStatus"), str(o.get("sendStatus"))
                ),
                "company": o.get("company"),
                "supplier_no": o.get("supplierNo"),
                "supplier_name": o.get("supplierName"),
                "export": None,
                "error": None,
            }
            try:
                file_url = api.export_order_detail(order_no)
                blob = api.download(file_url)
                fname = safe_filename(file_url)
                order_dir = run_dir / order_no
                order_dir.mkdir(parents=True, exist_ok=True)
                fpath = order_dir / fname
                fpath.write_bytes(blob)
                sheets = parse_xlsx(str(fpath))
                item["export"] = {
                    "file_name": fname,
                    "file_path": str(fpath),
                    "file_url": file_url,
                    "size_bytes": len(blob),
                    "sheet_count": len(sheets),
                    "row_count": sum(s["row_count"] for s in sheets),
                    "sheets": sheets,
                }
            except Exception as exc:  # 单张订单失败不影响其他订单
                item["error"] = f"{type(exc).__name__}: {exc}"
                result["success"] = False
            result["orders"].append(item)

        if not result["success"]:
            result["status"] = "partial"
            result["message"] = "部分订单导出失败，详见 orders[].error"
        else:
            result["message"] = f"已导出 {len(orders)} 张待签章订单"
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 0
    except Exception as exc:
        result["success"] = False
        result["status"] = "error"
        result["message"] = f"{type(exc).__name__}: {exc}"
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 1


if __name__ == "__main__":
    sys.exit(main())
