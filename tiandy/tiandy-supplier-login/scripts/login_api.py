#!/usr/bin/env python3
"""天地伟业供应商平台 —— HTTP 登录脚本（省 token 版）。

用法:
  python3 login_api.py fetch                              # 取验证码 + 存图 + 缓存 key/cookie
  python3 login_api.py submit --pwd "$tiandy_password" --code <captcha>

fetch 会把验证码 key 和 session cookies 缓存在 /tmp/.tiandy_login.json，
submit 复用该缓存完成登录并打印响应（含 token）。
"""
import argparse, base64, json, os, sys
import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

BASE = "https://supplier.tiandy.com/supplier/api"
AES_KEY = b"1234567890abcdef"   # 前端 secretKey（十六进制字符串当 16 字节 key）
STATE = "/tmp/.tiandy_login.json"


def encrypt_pwd(pwd: str) -> str:
    return base64.b64encode(
        AES.new(AES_KEY, AES.MODE_ECB).encrypt(pad(pwd.encode(), 16))
    ).decode()


def fetch_captcha(sess, out):
    r = sess.get(BASE + "/publicly/validate/code/get", params={"temp": "1"}, timeout=15)
    r.raise_for_status()
    d = r.json()["data"]
    img = base64.b64decode(d["code"].split(",", 1)[1])
    with open(out, "wb") as f:
        f.write(img)
    json.dump({"key": d["key"], "cookies": sess.cookies.get_dict()},
              open(STATE, "w"))
    return d["key"], os.path.abspath(out)


def submit(account, pwd, key, code):
    sess = requests.Session()
    sess.headers.update({"User-Agent": "Mozilla/5.0"})
    if os.path.exists(STATE):
        st = json.load(open(STATE))
        if not key:
            key = st.get("key", "")
        sess.cookies.update(st.get("cookies", {}))
    payload = {"account": account, "pwd": encrypt_pwd(pwd), "key": key, "code": code}
    r = sess.post(BASE + "/admin/platform/login", json=payload, timeout=15)
    return r.status_code, r.text


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--out", default="/tmp/tiandy_captcha.png")
    s = sub.add_parser("submit")
    s.add_argument("--account", default="02556")
    s.add_argument("--pwd", required=True)
    s.add_argument("--key", default="")
    s.add_argument("--code", required=True)
    a = ap.parse_args()

    if a.cmd == "fetch":
        key, path = fetch_captcha(requests.Session(), a.out)
        print(json.dumps({"key": key, "image": path}, ensure_ascii=False))
    else:
        st, text = submit(a.account, a.pwd, a.key, a.code)
        print(json.dumps({"status": st, "body": text[:500]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
