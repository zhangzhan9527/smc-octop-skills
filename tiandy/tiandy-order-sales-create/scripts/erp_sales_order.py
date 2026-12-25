#!/usr/bin/env python3
"""把天地伟业订单 JSON 转成 ERP SDMS 销售订单，并调用 ERP 接口创建。

流程:
  1. 读工作区 .env（ERP_BASE_URL / ERP_CLIENT_ID / ERP_CLIENT_SECRET /
     ERP_CUSTOMER_NAME / ERP_CUSTOMER_CODE / ERP_ORG_CODE / ERP_ORG_NAME）
  2. 把 order_pending_export.py 的输出（{orders:[...]}）按字段映射转成 ERP 抬头+行
  3. POST {ERP_BASE_URL}/core/oauth/token 取 access_token
  4. POST {ERP_BASE_URL}/core/api/srm/so/salesOrderImport 创建销售订单
  5. 按 code == 2000 且所有 processStatusCode == COMPLETE 判定成功

用法:
  python3 erp_sales_order.py --input /path/order_export.json --dry-run   # 只生成 payload 预览
  python3 erp_sales_order.py --input /path/order_export.json             # 实际调用 ERP
  python3 erp_sales_order.py --payload-file payload.json                 # 直接提交已拼好的数组
  python3 erp_sales_order.py --input a.json b.json                       # 多个导出 JSON 合并提交

可选参数:
  --ordered-date YYYY-MM-DD   缺省为当天
  --timeout S                 默认 30

stdout 输出 JSON：
  {"success":..., "dry_run":..., "payload":[...], "response":..., "process_statuses":[...]}
"""
import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

import requests

TOKEN_PATH = "/core/oauth/token"
IMPORT_PATH = "/core/api/srm/so/salesOrderImport"
ORDER_TYPE = "常规订单"
IS_ATTACHMENT = "Y"


def workspace_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / ".octop").is_dir():
            return parent
    return Path.cwd()


def read_env() -> dict:
    """读工作区 .env（根目录或 .octop/.env），环境变量优先（os.environ 会覆盖 .env）。"""
    vals = {}
    for p in (workspace_root() / ".env", workspace_root() / ".octop" / ".env"):
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            vals[k.strip()] = v.strip().strip('"').strip("'")
    keys = [
        "ERP_BASE_URL",
        "ERP_CLIENT_ID",
        "ERP_CLIENT_SECRET",
        "ERP_CUSTOMER_NAME",
        "ERP_CUSTOMER_CODE",
        "ERP_ORG_CODE",
        "ERP_ORG_NAME",
    ]
    for k in keys:
        if os.environ.get(k):
            vals[k] = os.environ[k]
    missing = [k for k in keys if not vals.get(k)]
    if missing:
        raise RuntimeError("缺少环境变量: " + ", ".join(missing))
    return vals


def to_number(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        f = float(v)
    else:
        s = str(v).strip().replace(",", "")
        if s == "":
            return None
        f = float(s)
    return int(f) if f.is_integer() else f


def to_date10(v) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    return s[:10] if len(s) >= 10 else s


def rows_of(order: dict) -> list:
    """从导出 JSON 里取某张订单的所有明细行（按 sheet 顺序拼接）。"""
    sheets = ((order.get("export") or {}).get("sheets")) or []
    rows = []
    for sh in sheets:
        rows.extend(sh.get("rows") or [])
    return rows


def build_erp_orders(export_docs: list, env: dict, ordered_date: str) -> list:
    erp_orders = []
    for doc in export_docs:
        # 兼容 {"orders":[...]} 与直接订单列表
        orders = doc.get("orders") if isinstance(doc, dict) else doc
        if not isinstance(orders, list):
            raise RuntimeError("输入 JSON 结构不认识：需要 order_pending_export.py 的输出")
        for o in orders:
            rows = rows_of(o)
            if not rows:
                continue
            # 抬头 comments = 各行「备注」非空去重拼接；全空则为 ""
            remarks = []
            for r in rows:
                c = str(r.get("备注") or "").strip()
                if c and c not in remarks:
                    remarks.append(c)
            header = {
                "customerName": env["ERP_CUSTOMER_NAME"],
                "orderType": ORDER_TYPE,
                "orderedDate": ordered_date,
                "isAttachment": IS_ATTACHMENT,
                "comments": "; ".join(remarks),
                "customerSubCode": env["ERP_CUSTOMER_CODE"],
                "orgCode": env["ERP_ORG_CODE"],
                "orgName": env["ERP_ORG_NAME"],
            }
            lines = []
            for r in rows:
                lines.append(
                    {
                        "custPoNumber": str(r.get("订单编号") or ""),
                        "custPoLine": str(r.get("订单行号") or ""),
                        "custItemNum": str(r.get("料号") or ""),
                        "orderQuantity": to_number(r.get("数量")),
                        "unitSellingPrice": to_number(r.get("单价（元）")),
                        "requestDate": to_date10(r.get("要求交货日期")),
                        "factoryLocation": str(r.get("料品名称") or ""),
                        "custOrderLn": str(r.get("料品规格") or ""),
                        "lineComments": str(r.get("内码") or ""),
                    }
                )
            header["lines"] = lines
            erp_orders.append(header)
    return erp_orders


def _mask_token_payload(obj):
    """深拷贝并遮盖 token 相关值（仅用于调用记录）。"""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k.lower() in ("access_token", "refresh_token", "token") and isinstance(v, str) and v:
                out[k] = "***"
            else:
                out[k] = _mask_token_payload(v)
        return out
    if isinstance(obj, list):
        return [_mask_token_payload(x) for x in obj]
    return obj


def save_call_log(log: dict) -> Path:
    """把一次 ERP 调用记录写入 generated/erp_call_logs/。"""
    log_dir = workspace_root() / "generated" / "erp_call_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    p = log_dir / f"erp_call_{ts}.json"
    p.write_text(json.dumps(log, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    with open(log_dir / "calls.jsonl", "a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "log_time": log.get("log_time"),
                    "log_file": str(p),
                    "success": bool((log.get("evaluation") or {}).get("success")),
                    "code": (log.get("evaluation") or {}).get("code"),
                },
                ensure_ascii=False,
            )
            + "\n"
        )
    return p


def get_token(env: dict, timeout: float) -> tuple:
    """取 access_token，同时返回 token 调用的脱敏记录。"""
    url = env["ERP_BASE_URL"].rstrip("/") + TOKEN_PATH
    r = requests.post(
        url,
        params={
            "grant_type": "client_credentials",
            "client_id": env["ERP_CLIENT_ID"],
            "client_secret": env["ERP_CLIENT_SECRET"],
        },
        timeout=timeout,
    )
    try:
        data = r.json()
    except Exception:
        data = {"_raw": r.text[:1000]}
    masked_url = r.url
    if env.get("ERP_CLIENT_SECRET"):
        masked_url = masked_url.replace(env["ERP_CLIENT_SECRET"], "***")
    audit = {
        "step": "oauth_token",
        "method": "POST",
        "url": masked_url,
        "http_status": r.status_code,
        "response_body": _mask_token_payload(data),
    }
    token = None
    if isinstance(data, dict):
        token = data.get("access_token")
        if not token and isinstance(data.get("data"), dict):
            token = data["data"].get("access_token") or data["data"].get("token")
        if not token:
            token = data.get("token")
    audit["success"] = bool(token)
    if not token:
        raise RuntimeError(
            "ERP token 响应里没有 access_token: " + json.dumps(data, ensure_ascii=False)[:300]
        )
    return str(token), audit


def collect_process_statuses(obj) -> list:
    out = []

    def walk(x):
        if isinstance(x, dict):
            if "processStatusCode" in x and x["processStatusCode"] is not None:
                out.append(x["processStatusCode"])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(obj)
    return out


def submit(env: dict, payload: list, timeout: float) -> dict:
    import_url = env["ERP_BASE_URL"].rstrip("/") + IMPORT_PATH
    try:
        token, token_audit = get_token(env, timeout)
    except Exception as exc:
        log = {
            "log_time": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "api": "ERP SDMS salesOrderImport",
            "token_call": None,
            "request": {"method": "POST", "url": import_url, "body": payload},
            "response": None,
            "evaluation": {"success": False, "code": None},
            "error": f"get_token failed: {type(exc).__name__}: {exc}",
        }
        save_call_log(log)
        raise
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    r = requests.post(import_url, headers=headers, data=body, timeout=timeout)
    try:
        resp_json = r.json()
    except Exception:
        resp_json = {"_raw": r.text[:2000]}
    ev = evaluate(resp_json)
    log = {
        "log_time": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "api": "ERP SDMS salesOrderImport",
        "token_call": token_audit,
        "request": {
            "method": "POST",
            "url": import_url,
            "headers": {
                "Authorization": "Bearer ***",
                "Content-Type": "application/json",
            },
            "body": payload,
        },
        "response": {"http_status": r.status_code, "body": resp_json},
        "evaluation": ev,
    }
    log_path = save_call_log(log)
    return {
        "http_status": r.status_code,
        "response": resp_json,
        "evaluation": ev,
        "log_file": str(log_path),
    }


def evaluate(resp_json) -> dict:
    code = None
    message = None
    if isinstance(resp_json, dict):
        code = resp_json.get("code")
        message = resp_json.get("message") or resp_json.get("msg")
    statuses = collect_process_statuses(resp_json)
    code_ok = str(code) == "2000"
    all_complete = bool(statuses) and all(str(s).upper() == "COMPLETE" for s in statuses)
    return {
        "code": code,
        "message": message,
        "code_ok": code_ok,
        "process_statuses": statuses,
        "all_lines_complete": all_complete,
        "success": code_ok and all_complete,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="ERP SDMS 销售订单创建")
    ap.add_argument("--input", nargs="*", default=[], help="order_pending_export.py 输出的 JSON 文件")
    ap.add_argument("--payload-file", default="", help="直接提交已拼好的 ERP 订单数组 JSON")
    ap.add_argument("--dry-run", action="store_true", help="只打印 payload，不调用 ERP")
    ap.add_argument("--ordered-date", default="")
    ap.add_argument("--timeout", type=float, default=30)
    args = ap.parse_args()

    out = {
        "success": False,
        "dry_run": bool(args.dry_run),
        "payload": [],
        "response": None,
        "process_statuses": [],
        "error": None,
    }
    try:
        env = read_env()
        ordered_date = args.ordered_date or dt.date.today().strftime("%Y-%m-%d")

        if args.payload_file:
            payload = json.loads(Path(args.payload_file).read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                payload = [payload]
        elif args.input:
            docs = [
                json.loads(Path(p).read_text(encoding="utf-8"))
                for p in args.input
            ]
            payload = build_erp_orders(docs, env, ordered_date)
        else:
            raise RuntimeError("请用 --input <导出JSON> 或 --payload-file <JSON>")

        out["payload"] = payload
        out["order_count"] = len(payload)
        out["line_count"] = sum(len(o.get("lines") or []) for o in payload)

        if not payload:
            raise RuntimeError("没有可提交的订单（明细为空或输入里没有 orders）")

        if args.dry_run:
            out["success"] = True
            print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
            return 0

        result = submit(env, payload, args.timeout)
        resp_json = result["response"]
        ev = result["evaluation"]
        out["response"] = resp_json
        out["http_status"] = result["http_status"]
        out["process_statuses"] = ev["process_statuses"]
        out["code"] = ev["code"]
        out["message"] = ev["message"]
        out["success"] = ev["success"]
        out["log_file"] = result.get("log_file")
        print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
        return 0 if ev["success"] else 2
    except Exception as exc:
        out["success"] = False
        out["error"] = f"{type(exc).__name__}: {exc}"
        print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
        return 1


if __name__ == "__main__":
    sys.exit(main())
