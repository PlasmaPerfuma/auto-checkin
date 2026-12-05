"""给控制台页面拍三张图（本周课表 / 课程管理 / 添加课程抽屉），用于改 UI 后肉眼验收。

用法：
    python dev\\check-ui-shot.py                 # 后端已在跑（默认 8791）
    python dev\\check-ui-shot.py --port 8791

前提：控制台后端在跑（`python app\\main.py dashboard-foreground` 或双击 run-dashboard.cmd），
脚本自己从 logs\\dashboard-url.txt 取 token，输出 tmp\\ui-week.png / ui-all.png / ui-drawer.png。
"""
import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_url(port):
    p = os.path.join(ROOT, "logs", "dashboard-url.txt")
    if not os.path.isfile(p):
        sys.exit("[!] 没找到 logs/dashboard-url.txt —— 控制台后端没在跑？")
    url = io.open(p, encoding="utf-8").read().strip()
    if f":{port}/" not in url:
        print(f"[!] 提示：dashboard-url.txt 里是 {url}，和你给的端口 {port} 不一致")
    return url


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8791)
    args = ap.parse_args()
    url = read_url(args.port)

    from playwright.sync_api import sync_playwright

    out = os.path.join(ROOT, "tmp")
    os.makedirs(out, exist_ok=True)
    errs = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        pg = b.new_page(viewport={"width": 1400, "height": 1000})
        pg.on("console", lambda m: errs.append("console." + m.type + ": " + m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
        pg.goto(url, wait_until="networkidle")
        pg.wait_for_timeout(1200)
        pg.screenshot(path=os.path.join(out, "ui-week.png"))

        pg.click('button[data-view="all"]')
        pg.wait_for_timeout(1000)
        pg.screenshot(path=os.path.join(out, "ui-all.png"))
        print("状态条隐藏:", pg.eval_on_selector(".statusbar", "e => e.hidden"))
        print("课程行数:", pg.eval_on_selector_all("#allRows > div", "e => e.length"))

        pg.click("#btnOpenAdd")
        pg.wait_for_timeout(700)
        pg.screenshot(path=os.path.join(out, "ui-drawer.png"))
        print("抽屉打开:", pg.eval_on_selector("#drawerAdd", 'e => e.classList.contains("open")'))
        print("前端报错:", errs or "无")
        b.close()
    print("图在", out)


if __name__ == "__main__":
    main()
