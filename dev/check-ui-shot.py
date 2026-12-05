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
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)

        # 展开第一张卡片的详情区
        pg.click(".ccard .ccard-more")
        pg.wait_for_timeout(400)
        pg.screenshot(path=os.path.join(out, "ui-card.png"))
        print("卡片展开:", pg.eval_on_selector("#allRows .ccard", 'e => e.classList.contains("open")'))

        # 点「星期」弹气泡（7 个汉字圆钮），点一个立刻改并收起，再改回来
        day_cell = '#allRows .ccard:nth-child(3) .v[data-f="day"]'
        old_day = pg.eval_on_selector(day_cell, "e => e.textContent.trim()")
        pg.click(day_cell)
        pg.wait_for_timeout(300)
        pg.screenshot(path=os.path.join(out, "ui-pop.png"))
        print("星期气泡圆钮:", pg.eval_on_selector_all(".pop .chip", "e => e.length"))
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(200)
        print("Esc 后气泡收起:", pg.eval_on_selector(".pop", "e => e.hidden"))

        # 点「周次」弹气泡（16 个圆钮，绿=要签到）
        pg.click('#allRows .ccard:nth-child(3) .v[data-f="weeks"]')
        pg.wait_for_timeout(300)
        print("周次气泡圆钮:", pg.eval_on_selector_all(".pop .chip", "e => e.length"))
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(200)

        # 卡片行高在看/改之间不能变
        card = "#allRows .ccard:nth-child(3)"
        h0 = pg.eval_on_selector(card, "e => Math.round(e.getBoundingClientRect().height)")
        pg.click(card + ' .v[data-f="room"]')
        pg.wait_for_timeout(250)
        h1 = pg.eval_on_selector(card, "e => Math.round(e.getBoundingClientRect().height)")
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(200)
        print("点开编辑框时卡片高度:", h0, "->", h1, "(应相等)")
        print("星期仍是:", pg.eval_on_selector(day_cell, "e => e.textContent.trim()"), "(原为", old_day + ")")
        print("前端报错:", errs or "无")
        b.close()
    print("图在", out)


if __name__ == "__main__":
    main()
