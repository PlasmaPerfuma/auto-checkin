# -*- coding: utf-8 -*-
"""自动刷新 mlearning 的 Access_Token（jAccount OAuth，全自动，无需人工）。

为什么要有它：工具手里的 Access_Token 是以前某次登录拿的，可能早就老了/快过期；
登录态一旦不被签到接口接受，所有签到都会挂；而「已签过」的短路会让它看起来"成功"。
所以每天（进入当天第一个监视窗口前）自动重登一次拿新的 token，旧的只在刷新成功后才被替换。

流程（2026-12-24 实测可行）：
  1. 开一个临时 Chrome profile（headless），打开 jAccount OAuth 授权地址
     （client_id=pmZTZ9QZEAwXGLGheU99，redirect 到 mlearning 的 mobile callback）
  2. 在统一身份认证页填 credentials.json 的学号密码 + 验证码（geek.sjtu.edu.cn 识别）
  3. 登录成功后站点自己会跳回 mlearning 并把 Access_Token 写进 localStorage
  4. 读 localStorage 的 Access_Token → 用 /sign/records 验证有效 → 原子写 data/mlearning-token.txt

用法：python app\\main.py refresh-token [--force]
日志：logs/refresh-token.log
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.parse
import urllib.request

import paths

paths.setup_env()

TMP = paths.TMP
os.makedirs(TMP, exist_ok=True)
for _k in ("TEMP", "TMP", "TMPDIR"):
    os.environ[_k] = TMP
tempfile.tempdir = TMP

CLIENT_ID = "pmZTZ9QZEAwXGLGheU99"
REDIRECT = "https://mlearning.sjtu.edu.cn/lms-auth-sjtu/auth/oauth2/mobile/callback"
AUTH = ("https://jaccount.sjtu.edu.cn/oauth2/authorize?client_id=" + CLIENT_ID
        + "&response_type=code&scope=essential&redirect_uri="
        + urllib.parse.quote(REDIRECT, safe=""))
ROLLCALL = "https://mlearning.sjtu.edu.cn/lms-lti-rollcall-sjtu"
LOG_FILE = os.path.join(paths.LOGS, "refresh-token.log")
# 12-25：除了 Access_Token，mlearning 的登录态还依赖 canvas_sjtu_session 等 cookie。
# 2026-12-25 实测：新后端下裸请求（无 cookie）即使 token 正确也 404 {}；登录会拿到
# canvas_sjtu_alert / canvas_sjtu_session / uid / uname 这几条（domain=mlearning.sjtu.edu.cn）。
# 把 cookie 存下来，签到请求带上它 / 浏览器 context 注入它。
COOKIES_FILE = os.path.join(paths.DATA, "mlearning-cookies.json")
MAX_AGE_HOURS = 20.0

READ_STORAGE = ("() => { const o={}; for (let i=0;i<localStorage.length;i++){"
                "const k=localStorage.key(i);o[k]=localStorage.getItem(k);} return o; }")


def log(msg):
    line = f"[{time.strftime('%m-%d %H:%M:%S')}] {msg}"
    try:
        print(line, flush=True)
    except Exception:
        pass
    try:
        os.makedirs(paths.LOGS, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def token_age_hours():
    try:
        return (time.time() - os.path.getmtime(paths.TOKEN)) / 3600.0
    except Exception:
        return 9999.0


def _load_creds():
    try:
        d = json.load(open(paths.CREDENTIALS, encoding="utf-8-sig"))
    except Exception as e:
        log(f"[!] 读不到 credentials.json: {e}")
        return None
    u = str(d.get("username") or "").strip()
    p = str(d.get("password") or "").strip()
    if not u or not p:
        log("[!] credentials.json 里 username/password 为空")
        return None
    return u, p


def _verify(tok):
    try:
        # 注意 /sign/records 必须带 courseCode（不带会回 resultCode 30000 参数校验异常）；
        # 用不存在的 courseCode=0 即可只验证 token 是否被接受。
        rq = urllib.request.Request(
            ROLLCALL + "/sign/records?courseCode=0&pageNum=1&pageSize=1",
            headers={"Authorization": tok, "Accept": "application/json"})
        r = urllib.request.urlopen(rq, timeout=20)
        body = r.read().decode("utf-8", "replace")
        try:
            return str(json.loads(body).get("resultCode")) == "200"
        except Exception:
            return False
    except Exception as e:
        log(f"[!] 验证 token 出错: {type(e).__name__}: {str(e)[:100]}")
        return False


def refresh(force=False, max_age_hours=None):
    """返回 (成功?, 说明)。token 还新且没 force 时直接跳过（成功，说明里带「跳过」）。"""
    if max_age_hours is None:
        max_age_hours = MAX_AGE_HOURS
    age = token_age_hours()
    if not force and age < max_age_hours and os.path.isfile(COOKIES_FILE):
        return True, f"token 还新（{age:.1f}h < {max_age_hours:.0f}h），跳过"
    creds = _load_creds()
    if not creds:
        return False, "缺账号密码"
    user, pwd = creds
    log(f"开始刷新 Access_Token（旧 token 年龄 {age:.1f}h）")

    # 延迟 import：平时不需要 playwright/浏览器
    import sjtu_login as L
    from playwright.sync_api import sync_playwright

    profile = tempfile.mkdtemp(prefix="rtoken-", dir=TMP)
    token = None
    saved_cookies = []
    try:
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                profile, channel="chrome", headless=True, no_viewport=True,
                ignore_default_args=L.IGNORE_DEFAULT_ARGS, args=L.ARGS)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            try:
                page.goto(AUTH, wait_until="domcontentloaded", timeout=60000)
            except Exception as e:
                log(f"[!] 打开 OAuth 页失败: {type(e).__name__}: {str(e)[:100]}")
            time.sleep(2)

            for attempt in range(1, 4):
                try:
                    url = page.url or ""
                except Exception:
                    url = ""
                if "mlearning.sjtu.edu.cn" in url:
                    break
                try:
                    page.wait_for_selector("#input-login-user", timeout=15000)
                except Exception:
                    pass
                if not page.query_selector("#input-login-user") or not page.query_selector("input[type=password]"):
                    log(f"第 {attempt} 次：没看到登录框（当前 {url[:80]}）")
                    time.sleep(1)
                    continue
                try:
                    page.fill("#input-login-user", user)
                    page.fill("input[type=password]", pwd)
                    cap_img = page.query_selector("#captcha-img")
                    cap_in = page.query_selector("#input-login-captcha")
                    if cap_img and cap_in:
                        code = ""
                        for _ in range(3):
                            raw = L.grab_captcha(page)
                            if not raw:
                                time.sleep(0.4)
                                continue
                            code = L.solve_captcha(raw)
                            log(f"第 {attempt} 次：验证码识别 → {code!r}")
                            if code and len(code) >= 3:
                                break
                            code = ""
                            page.evaluate("() => { if (typeof refreshCaptcha === 'function') refreshCaptcha(); }")
                            time.sleep(0.4)
                        if not code:
                            log(f"第 {attempt} 次：验证码没识别出来，重试")
                            continue
                        page.fill("#input-login-captcha", code)
                    time.sleep(0.3)
                    page.click("#submit-password-button")
                    t0 = time.time()
                    moved = False
                    while time.time() - t0 < 30:
                        time.sleep(0.5)
                        # page.url 在 uni-app 跳转后会滞后，直接用 location.href 判断
                        try:
                            href = page.evaluate("() => location.href") or ""
                        except Exception:
                            href = ""
                        if "mlearning.sjtu.edu.cn" in href:
                            moved = True
                            break
                        if href and "jaccount.sjtu.edu.cn" not in href:
                            break
                    if moved:
                        break
                    txt = ""
                    try:
                        txt = page.evaluate(
                            "() => (document.body && document.body.innerText || '').replace(/\\s+/g,' ').slice(0,200)")
                    except Exception:
                        pass
                    log(f"第 {attempt} 次：提交后没跳走（{url[:70]}） 页面: {txt[:120]}")
                except Exception as e:
                    log(f"第 {attempt} 次登录异常: {type(e).__name__}: {str(e)[:100]}")
                    time.sleep(1)

            # 从 localStorage 拿 Access_Token（等 SPA 把它写进去）
            t0 = time.time()
            while time.time() - t0 < 30 and not token:
                try:
                    href = page.evaluate("() => location.href") or ""
                except Exception:
                    href = ""
                if "mlearning.sjtu.edu.cn" in href:
                    try:
                        store = page.evaluate(READ_STORAGE)
                        t = store.get("Access_Token") or store.get("accessToken") or ""
                        if t and len(str(t)) > 20:
                            token = str(t)
                            break
                    except Exception:
                        pass
                time.sleep(0.5)
            # 12-25：把 mlearning 域的登录 cookie 也存下来（不写日志内容）
            try:
                for c in ctx.cookies():
                    dom = str(c.get("domain") or "")
                    if "mlearning.sjtu.edu.cn" in dom:
                        saved_cookies.append({
                            k: c.get(k) for k in ("name", "value", "domain", "path",
                                                  "expires", "httpOnly", "secure", "sameSite")
                            if c.get(k) is not None
                        })
            except Exception:
                pass
            try:
                ctx.close()
            except Exception:
                pass
    except Exception as e:
        log(f"[!] 刷新过程异常: {type(e).__name__}: {str(e)[:140]}")
    finally:
        shutil.rmtree(profile, ignore_errors=True)

    if not token:
        return False, "没拿到新的 Access_Token（登录失败，详见 refresh-token.log）"
    if not _verify(token):
        return False, "拿到的新 token 验证不通过，保留旧 token"
    old = ""
    try:
        old = open(paths.TOKEN, encoding="utf-8").read().strip()
    except Exception:
        pass
    # 原子替换；旧 token 不留副本（避免多一份凭据文件）
    tmp = paths.TOKEN + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(token)
    os.replace(tmp, paths.TOKEN)
    # cookie 也原子保存（含 canvas_sjtu_session，等同登录凭据——文件不写日志）
    if saved_cookies:
        try:
            tmp2 = COOKIES_FILE + ".tmp"
            with open(tmp2, "w", encoding="utf-8") as f:
                json.dump(saved_cookies, f, ensure_ascii=False, indent=1)
            os.replace(tmp2, COOKIES_FILE)
            log("mlearning 登录 cookie 已保存（" + ", ".join(sorted({c["name"] for c in saved_cookies})) + "）")
        except Exception as e:
            log(f"[!] 保存 mlearning cookie 失败: {type(e).__name__}: {str(e)[:80]}")
    else:
        log("[!] 登录后没拿到 mlearning 域 cookie（只保存了 token）")
    log(f"Access_Token 已刷新并验证通过（旧长度 {len(old)} → 新长度 {len(token)}）")
    return True, "已刷新并验证"


def load_cookies():
    """读回保存的 mlearning cookie 列表（Playwright cookie dict 形式）；没有则 []。"""
    try:
        with open(COOKIES_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return [c for c in data if isinstance(c, dict) and c.get("name")] if isinstance(data, list) else []
    except Exception:
        return []


def cookie_header():
    """把保存的 cookie 拼成 HTTP Cookie 头字符串；没有则空串。"""
    parts = []
    for c in load_cookies():
        parts.append(f"{c.get('name')}={c.get('value', '')}")
    return "; ".join(parts)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="不管旧 token 新不新都重登一次")
    ap.add_argument("--max-age-hours", type=float, default=MAX_AGE_HOURS)
    args = ap.parse_args(argv)
    ok, msg = refresh(force=args.force, max_age_hours=args.max_age_hours)
    print(("结果：成功 ✅  " if ok else "结果：失败 ❌  ") + msg)
    print(f"日志: {LOG_FILE}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
