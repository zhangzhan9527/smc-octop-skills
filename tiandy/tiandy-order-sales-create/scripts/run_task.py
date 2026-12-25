#!/usr/bin/env python3
"""一条命令跑完整任务，输出给上游业务系统的最终 JSON。

流程:
  1) 查询待签章订单 → 导出订单明细 → 下载并解析 xlsx（调用 order_pending_export.py）
  2) 按映射拼 ERP SDMS 销售订单，取 token 并调用 salesOrderImport（调用 erp_sales_order.py）
  3) stdout 只输出一个 JSON（最终回执，给上游 API 用）

用法:
  python3 run_task.py --token <TIANDY_TOKEN>
  python3 run_task.py --token <TIANDY_TOKEN> --dry-run        # 不提交 ERP，只预览 payload
  python3 run_task.py --export-json /path/order_export.json --dry-run   # 跳过平台实时导出

常用参数:
  --token TOKEN         天地伟业平台 token（不传则走 order_pending_export.py 的缺省读取）
  --export-json PATH    已有导出结果 JSON（调试/复跑用）
  --dry-run             只拼 ERP payload，不调 ERP
  --out-dir DIR         导出文件目录（默认 <workspace>/generated/order_exports）
  --reply-status N      默认 0=待签章
  --limit N             默认 100
  --order-no STR        按订单编号筛选（调试）
  --ordered-date DATE   默认当天

最终 JSON 结构:
{
  "success": true|false,
  "status": "ok"|"no_data"|"error",
  "message": "...",
  "data": {
    "filter": {...},
    "order_count": N,
    "orders": [
      {"order_no": "...", "order_date": "...", ...,
       "file": {"file_name": "...", "file_path": "...", "file_url": "...", "row_count": 4},
       "rows": [ {中文列: 值, ...} ] }
    ],
    "erp": {"success": true, "code": 2000, "message": "", "process_statuses": [...], "response": {...}}
  },
  "error": null | {"type": "...", "detail": "..."}
}
"""
import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import erp_sales_order as erp  # noqa: E402
import check_login as login_check  # noqa: E402


def run_export(args) -> dict:
    if args.export_json:
        return json.loads(Path(args.export_json).read_text(encoding="utf-8"))
    cmd = [sys.executable, str(HERE / "order_pending_export.py")]
    if args.token:
        cmd += ["--token", args.token]
    if args.out_dir:
        cmd += ["--out-dir", args.out_dir]
    if args.reply_status is not None:
        cmd += ["--reply-status", str(args.reply_status)]
    if args.limit:
        cmd += ["--limit", str(args.limit)]
    if args.order_no:
        cmd += ["--order-no", args.order_no]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return json.loads(proc.stdout)
    except Exception:
        raise RuntimeError(
            "order_pending_export.py 输出不是 JSON: "
            + (proc.stdout or proc.stderr or "")[:500]
        )


def flatten_rows(order: dict) -> list:
    rows = []
    for sh in ((order.get("export") or {}).get("sheets") or []):
        rows.extend(sh.get("rows") or [])
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description="天地伟业待签章订单 → ERP SDMS 销售订单")
    ap.add_argument("--token", default="")
    ap.add_argument("--export-json", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--reply-status", type=int, default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--order-no", default="")
    ap.add_argument("--ordered-date", default="")
    ap.add_argument("--timeout", type=float, default=30)
    args = ap.parse_args()

    resp = {
        "success": False,
        "status": "error",
        "message": "",
        "data": None,
        "error": None,
    }
    try:
        # 先检查登录态：已登录直接用 token，未登录才提示去走 tiandy-supplier-login 技能
        if not args.export_json:
            tok, src = login_check.load_token(args.token)
            if not tok:
                raise RuntimeError(
                    "未检测到天地伟业登录 token：请先按 tiandy-supplier-login 技能登录后再执行"
                )
            ok, code, msg, _http = login_check.check(tok, args.timeout)
            if not ok:
                raise RuntimeError(
                    f"登录态已失效（code={code}, message={msg}）：请按 tiandy-supplier-login 技能重新登录后再执行"
                )

        exp = run_export(args)

        if exp.get("status") == "no_data":
            resp.update(
                {
                    "success": True,
                    "status": "no_data",
                    "message": "无数据",
                    "data": {
                        "filter": exp.get("filter"),
                        "order_count": 0,
                        "orders": [],
                        "erp": None,
                    },
                }
            )
            print(json.dumps(resp, ensure_ascii=False, indent=2, default=str))
            return 0

        if exp.get("status") == "error" or not exp.get("success"):
            raise RuntimeError(exp.get("message") or "订单导出失败")

        orders_in = exp.get("orders") or []
        data = {
            "filter": exp.get("filter"),
            "order_count": len(orders_in),
            "orders": [],
            "erp": None,
        }
        for o in orders_in:
            e = o.get("export") or {}
            data["orders"].append(
                {
                    "order_no": o.get("order_no"),
                    "order_date": o.get("order_date"),
                    "order_type": o.get("order_type"),
                    "amount": o.get("amount"),
                    "reply_status": o.get("reply_status"),
                    "delivery_status": o.get("delivery_status"),
                    "company": o.get("company"),
                    "supplier_no": o.get("supplier_no"),
                    "supplier_name": o.get("supplier_name"),
                    "file": {
                        "file_name": e.get("file_name"),
                        "file_path": e.get("file_path"),
                        "file_url": e.get("file_url"),
                        "row_count": e.get("row_count"),
                    },
                    "rows": flatten_rows(o),
                }
            )

        env = erp.read_env()
        ordered_date = args.ordered_date or dt.date.today().strftime("%Y-%m-%d")
        payload = erp.build_erp_orders([exp], env, ordered_date)
        if not payload:
            raise RuntimeError("导出结果里没有可提交的明细行")
        data["erp_request"] = payload

        if args.dry_run:
            data["erp"] = {"success": True, "dry_run": True, "submitted": False}
            resp.update(
                {
                    "success": True,
                    "status": "ok",
                    "message": f"dry_run：已生成 {len(payload)} 张订单的 ERP payload（未提交）",
                    "data": data,
                }
            )
            print(json.dumps(resp, ensure_ascii=False, indent=2, default=str))
            return 0

        result = erp.submit(env, payload, args.timeout)
        resp_json = result["response"]
        ev = result["evaluation"]
        data["erp"] = {
            "success": ev["success"],
            "code": ev["code"],
            "message": ev["message"],
            "process_statuses": ev["process_statuses"],
            "response": resp_json,
            "log_file": result.get("log_file"),
        }
        resp.update(
            {
                "success": ev["success"],
                "status": "ok" if ev["success"] else "error",
                "message": (
                    f"已创建 {len(payload)} 张 SDMS 销售订单"
                    if ev["success"]
                    else "ERP 创建销售订单失败"
                ),
                "data": data,
                "error": None
                if ev["success"]
                else {
                    "type": "ERPImportFailed",
                    "detail": f"code={ev['code']} process_statuses={ev['process_statuses']}",
                },
            }
        )
        print(json.dumps(resp, ensure_ascii=False, indent=2, default=str))
        return 0 if ev["success"] else 2
    except Exception as exc:
        resp["success"] = False
        resp["status"] = "error"
        resp["message"] = f"{type(exc).__name__}: {exc}"
        resp["error"] = {"type": type(exc).__name__, "detail": str(exc)}
        print(json.dumps(resp, ensure_ascii=False, indent=2, default=str))
        return 1


if __name__ == "__main__":
    sys.exit(main())
