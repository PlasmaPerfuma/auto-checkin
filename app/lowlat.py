# -*- coding: utf-8 -*-
"""lowlat —— 低延迟直播抓帧：用 ffmpeg 直连 HTTP-FLV 取最新帧（绕过浏览器播放器缓冲）。

2026-12-24 新增。背景：auto-checkin 抓到的二维码 token 多次被判 404（过期/不存在），
怀疑点之一是「无头浏览器的播放器帧比现场旧几秒，滚动 token 已失效」。这里直接从
页面请求里拿到的 `.flv` 地址喂给 ffmpeg，只解码出低分辨率 RGB 帧放在内存里，
调用方随时取「最新一帧」解二维码。ffmpeg 不在时由调用方回退到原来的截图路径。

用法：
    src = FlvSource(url, label="screen"); src.start()
    frame, seq, ts = src.latest()          # frame: numpy (H, W, 3) rgb24 或 None
    src.stop()
"""
import os
import shutil
import subprocess
import threading
import time

import numpy as np

W, H = 960, 540
FPS = 5


def ffmpeg_exe():
    """找 ffmpeg：环境变量 FFMPEG → PATH → 本机已知目录 → 项目 tools/ 下。"""
    cands = [os.environ.get("FFMPEG"), shutil.which("ffmpeg"),
             r"D:\Artemis\tools\ffmpeg\bin\ffmpeg.exe"]
    try:
        import paths
        cands += [os.path.join(paths.HOME_DIR, "tools", "ffmpeg", "bin", "ffmpeg.exe"),
                  os.path.join(paths.HOME_DIR, "tools", "ffmpeg.exe")]
    except Exception:
        pass
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


class FlvSource:
    """一条 FLV 流 → 后台 ffmpeg 解码 → 内存里保留最新一帧。"""

    def __init__(self, url, width=W, height=H, fps=FPS, label=""):
        self.url = url
        self.w = int(width)
        self.h = int(height)
        self.fps = float(fps)
        self.label = label
        self._frame = None
        self._seq = 0
        self._lock = threading.Lock()
        self._stop = False
        self._proc = None
        self._thread = None
        self.started_at = time.time()
        self.last_frame_at = 0.0
        self.restarts = 0
        self._size = self.w * self.h * 3

    # ---- 进程管理
    def _cmd(self, exe):
        return [exe, "-hide_banner", "-loglevel", "error",
                # 低延迟关键项（注：不要加 -fflags nobuffer，实测会让解码输出为空）
                "-flags", "low_delay",
                "-probesize", "32768", "-analyzeduration", "100000",
                "-rw_timeout", "10000000",
                "-i", self.url,
                "-an",
                "-vf", f"fps={self.fps},scale={self.w}:{self.h}",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]

    def start(self):
        if self._thread is not None:
            return self
        self._thread = threading.Thread(target=self._run, name=f"flv-{self.label or 'src'}",
                                        daemon=True)
        self._thread.start()
        return self

    def _run(self):
        exe = ffmpeg_exe()
        if not exe:
            return
        n = self._size
        while not self._stop:
            try:
                proc = subprocess.Popen(self._cmd(exe), stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, bufsize=0)
            except Exception:
                time.sleep(2)
                continue
            self._proc = proc
            try:
                buf = bytearray()
                while not self._stop:
                    chunk = proc.stdout.read(n - len(buf))
                    if not chunk:
                        break
                    buf.extend(chunk)
                    if len(buf) == n:
                        arr = np.frombuffer(bytes(buf), dtype=np.uint8).reshape(self.h, self.w, 3).copy()
                        buf = bytearray()
                        with self._lock:
                            self._frame = arr
                            self._seq += 1
                            self.last_frame_at = time.time()
            except Exception:
                pass
            try:
                proc.kill()
            except Exception:
                pass
            if not self._stop:
                self.restarts += 1
                time.sleep(1.0)

    def latest(self):
        """返回 (frame, seq, ts)；还没有帧时 frame 为 None。"""
        with self._lock:
            return self._frame, self._seq, self.last_frame_at

    def stale(self, secs=15.0):
        """启动超过 secs 秒仍没有帧，或最后一帧已老于 secs 秒。"""
        now = time.time()
        if self.last_frame_at:
            return now - self.last_frame_at > secs
        return now - self.started_at > secs

    def stop(self):
        self._stop = True
        p = self._proc
        if p is not None:
            try:
                p.kill()
            except Exception:
                pass
        t = self._thread
        if t is not None and t.is_alive():
            t.join(timeout=3)


# ---- 帧 → 结果（延迟导入图像库，方便单测）
def decode(frame):
    """对 numpy rgb24 帧解二维码，返回文本列表。"""
    try:
        import zxingcpp
        return [r.text for r in zxingcpp.read_barcodes(frame) if getattr(r, "text", "")]
    except Exception:
        return []


def png_bytes(frame):
    """numpy 帧 → PNG bytes（给 output/*.png 用）。"""
    try:
        from PIL import Image
        import io
        buf = io.BytesIO()
        Image.fromarray(frame).save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return b""
