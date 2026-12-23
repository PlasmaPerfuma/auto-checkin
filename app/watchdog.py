# -*- coding: utf-8 -*-
"""看门狗：每 5 分钟检查一次 autowatch，死了就立刻拉起来。

不需要用户手动双击：控制台点「启动监控」时由 dashboard.ensure_watchdog() 一起拉起，
安装包勾了「开机自启」后登录时也会由 HKCU Run 自动启动（见 installer\auto-checkin.iss）。
`start-watchdog.cmd` 只在源码调试时偶尔用，正常流程用不到。

为什么需要它：autowatch 已经两次在长休眠里静默消失，而开机自启只在登录时
跑一次。白天死了就没人管，第二天早八直接错过。

日志：logs/watchdog.log（只在"检查到死掉并拉起"时写，平时安静）。
"""
import datetime
import os
import sys
import time

import paths

paths.setup_env()

try:
    import dashboard as d
except Exception:
    sys.exit(1)

GAP = 300  # 秒；5 分钟一次
LOG = os.path.join(paths.LOGS, "watchdog.log")
LOCK_FILE = os.path.join(paths.LOGS, "watchdog.lock")
PID_FILE = os.path.join(paths.LOGS, "watchdog.pid")
_LOCK_FH = None


def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def acquire_single_instance():
    """同一时刻只允许一个 watchdog：控制台按钮、登录自启、手动脚本都可能拉起它。"""
    global _LOCK_FH
    try:
        os.makedirs(paths.LOGS, exist_ok=True)
        fh = open(LOCK_FILE, "a+b")
        import msvcrt
        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            fh.close()
            return None
        fh.seek(0)
        fh.truncate()
        fh.write(str(os.getpid()).encode("ascii"))
        fh.flush()
        _LOCK_FH = fh
        return fh
    except Exception:
        return None


def write_pid():
    try:
        os.makedirs(paths.LOGS, exist_ok=True)
        with open(PID_FILE, "w") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass


def remove_pid():
    try:
        if d.read_json_text(PID_FILE) == os.getpid():
            os.remove(PID_FILE)
    except Exception:
        pass


def main():
    if acquire_single_instance() is None:
        return           # 已经有一个在跑，安静退出
    write_pid()
    log("watchdog 启动 pid=%d，每 %d 秒检查一次" % (os.getpid(), GAP))
    try:
        while True:
            try:
                pid = d.read_json_text(os.path.join(paths.LOGS, "autowatch.pid"))
                if not d.pid_alive(pid):
                    log("autowatch 不在（pid=%s），重新拉起…" % pid)
                    ok, msg = d.start_autowatch()
                    log("  → %s / %s" % (ok, msg))
            except BaseException as e:      # 看门狗自己绝不能死
                log("检查时异常：%r" % (e,))
            time.sleep(GAP)
    finally:
        remove_pid()


if __name__ == "__main__":
    main()
