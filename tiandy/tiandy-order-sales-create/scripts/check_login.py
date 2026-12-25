#!/usr/bin/env python3
"""检查天地伟业供应商平台登录态（先查再决定是否走登录技能）。

用法:
  python3 check_login.py --token <TOKEN>
  python3 check_login.py              # 读 TIANDY_TOKEN / /tmp/tiandy_token.json

原理：用 token 调一个需要登录的轻量接口
GET /supplier/api/supplier/supplier/orders/page?page=1&limit=1&isPage=true
- 返回 code == 200 → 已登录（logged_in=true）
- 返回 code == 401 / 其他 → 未登录或 token 失效（logged_in=false）

stdout: JSON {"logged_in": bool, "code":..., "message":..., "token_source":..., "token_preview":...}
退出码: 0=已登录, 2=未登录/失效, 1=本地错误
"""
import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

import requests

BASE = "https://supplier.tiandy.com/supplier/api"
STATE_FILE = "/tmp/tiandy_token.json"


def load_token(arg_token: str):
    """返回 (token, source)。"""
    if arg_token and arg_token.strip():
        return arg_token.strip(), "arg"
    env = os.environ.get("TIANDY_TOKEN", "").strip()
    if env:
        return env, "env:TIANDY_TOKEN"
    p = Path(STATE_FILE)
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                inner = data.get("token")
                if isinstance(inner, str) and inner:
                    return inner, str(p)
                if isinstance(inner, dict) and inner.get("token"):
                    return str(inner["token"]), str(p)
                if data.get("access_token"):
                    return str(data["access_token"]), str(p)
        except Exception:
            pass
    return "", "none"


def check(token: str, timeout: float = 20) -> tuple:
    """返回 (logged_in, code, message, http_status)。"""
    r = requests.get(
        BASE + "/supplier/supplier/orders/page",
        params={
            "orderNo": "",
            "replyStatus": 0,
            "sendStatus": "",
            "orderType": "",
            "page": 1,
            "limit": 1,
            "isPage": "true",
        },
        headers={"Authori-zation": token, "User-Agent": "Mozilla/5.0"},
        timeout=timeout,
    )
    try:
        data = r.json()
    except Exception:
        data = {"_raw": r.text[:200]}
    code = data.get("code") if isinstance(data, dict) else None
    message = data.get("message") if isinstance(data, dict) else None
    return str(code) == "200", code, message, r.status_code


def main() -> int:
    ap = argparse.ArgumentParser(description="检查天地伟业平台登录态")
    ap.add_argument("--token", default="")
    ap.add_argument("--timeout", type=float, default=20)
    args = ap.parse_args()

    out = {
        "logged_in": False,
        "code": None,
        "message": "",
        "token_source": "none",
        "token_preview": "",
        "checked_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    try:
        token, source = load_token(args.token)
        out["token_source"] = source
        if not token:
            out["message"] = "没有可用 token：请先按 tiandy-supplier-login 技能登录"
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 2
        out["token_preview"] = token[:12] + "..." if len(token) > 12 else token
        logged_in, code, message, http_status = check(token, args.timeout)
        out.update(
            {
                "logged_in": logged_in,
                "code": code,
                "message": message,
                "http_status": http_status,
            }
        )
        if not logged_in:
            out["message"] = message or out["message"] or "token 已失效"
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if logged_in else 2
    except Exception as exc:
        out["message"] = f"{type(exc).__name__}: {exc}"
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    sys.exit(main())
