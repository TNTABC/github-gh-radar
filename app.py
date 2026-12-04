# -*- coding: utf-8 -*-
"""
GH 雷达 · 桌面版

双击桌面快捷方式（或本文件）即可：
  1. 在后台起一个只监听 127.0.0.1 的数据服务（复用 server.py）
  2. 打开一个原生窗口（WebView2）显示界面，没有地址栏、没有标签页、没有黑窗口
  3. 关掉窗口 = 退出程序，后台服务一并停止

只用本机资源：项目数据由 server.py 抓取并缓存在 .cache/，
翻译默认走内置词表 + 在线接口；想更准可在设置里接本机 Ollama 或云端接口。
"""

import ctypes
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
from ctypes import wintypes

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

APP_TITLE = "GH 雷达"
APP_ID = "GHRadar.Desktop.1"
ICON = os.path.join(ROOT, "radar.ico")
CACHE = os.path.join(ROOT, ".cache")
STATE_FILE = os.path.join(CACHE, "window.json")
LOG_FILE = os.path.join(CACHE, "app.log")
LOCK_PORT = 8915           # 单实例锁，仅本机
FALLBACK_PORTS = range(8899, 8912)

os.makedirs(CACHE, exist_ok=True)
BACKEND = None             # 指向 server 模块，退出时用来通知后台线程停手


# ------------------------------------------------------------------ 基础设施
def log(msg):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


class Tee:
    """pythonw 下没有控制台，把 stdout/stderr 落到日志文件，方便排错。"""

    def __init__(self, path):
        self.f = open(path, "a", encoding="utf-8", errors="replace")

    def write(self, s):
        try:
            self.f.write(s)
            self.f.flush()
        except Exception:
            pass

    def flush(self):
        try:
            self.f.flush()
        except Exception:
            pass


def msgbox(text, title=APP_TITLE, kind=0x10):
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, kind)
    except Exception:
        pass


# ------------------------------------------------------------------ 窗口工具
user32 = ctypes.WinDLL("user32", use_last_error=True)
EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _windows():
    found = []

    def cb(hwnd, _):
        n = user32.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            found.append((hwnd, buf.value))
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return found


def focus_existing():
    """已经开着的话，把那个窗口叫到前面来，而不是再开一个。"""
    for hwnd, title in _windows():
        if title == APP_TITLE:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)          # SW_RESTORE
            user32.ShowWindow(hwnd, 5)              # SW_SHOW
            user32.SetForegroundWindow(hwnd)
            return True
    return False


def dpi_scale():
    """系统缩放比例（144 DPI → 1.5）。窗口尺寸用的是逻辑像素，要和物理像素区分开。"""
    try:
        return ctypes.windll.user32.GetDpiForSystem() / 96.0
    except Exception:
        return 1.0


def work_area():
    """屏幕可用区域，换算成逻辑像素。"""
    r = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
    s = dpi_scale()
    return int((r.right - r.left) / s), int((r.bottom - r.top) / s)


def load_state():
    """读取上次的窗口尺寸，并夹到屏幕范围内，避免多屏/高 DPI 下开出屏幕。"""
    ww, wh = work_area()
    max_w, max_h = ww - 40, wh - 40
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            s = json.load(f)
        w, h = int(s.get("width", 0)), int(s.get("height", 0))
    except Exception:
        w, h = 0, 0
    if not (800 <= w <= max_w):
        w = min(1400, max_w)
    if not (560 <= h <= max_h):
        h = min(900, max_h)
    return w, h


def save_state(width, height):
    """只记住「正常」尺寸；最大化/超出屏幕时的尺寸不记，否则下次会开成怪尺寸。"""
    ww, wh = work_area()
    if not (800 <= width <= ww - 20 and 560 <= height <= wh - 20):
        return
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump({"width": int(width), "height": int(height)}, f)
    except Exception:
        pass


# ------------------------------------------------------------------ 服务
def start_server():
    """起 HTTP 服务，返回 (httpd, port)。复用 server.py 的 Handler 与抓取逻辑。"""
    global BACKEND
    import server as backend
    BACKEND = backend

    port = backend.pick_port()
    if port is None:
        raise RuntimeError("8899–8911 端口都被占用了，请关掉占用的程序再试。")

    from http.server import ThreadingHTTPServer

    httpd = ThreadingHTTPServer((backend.HOST, port), backend.Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    threading.Thread(target=backend.auto_loop, daemon=True).start()
    log(f"服务已启动 127.0.0.1:{port}")
    return httpd, port


# ------------------------------------------------------------------ 降级方案
def find_browser():
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


def run_browser_app(url, width, height):
    """pywebview 不可用时的兜底：Edge/Chrome 的 --app 模式，同样是独立窗口、无地址栏。"""
    exe = find_browser()
    if not exe:
        import webbrowser
        log("找不到 Edge/Chrome，退回默认浏览器")
        webbrowser.open(url)
        while True:
            time.sleep(3600)

    profile = os.path.join(CACHE, "app-profile")
    os.makedirs(profile, exist_ok=True)
    log(f"降级为浏览器应用窗口：{exe}")
    proc = subprocess.Popen([
        exe, f"--app={url}",
        f"--window-size={width},{height}",
        f"--user-data-dir={profile}",
        "--no-first-run", "--no-default-browser-check",
        "--disable-features=Translate,AutofillServerCommunication",
    ])
    proc.wait()


# ------------------------------------------------------------------ 主流程
def main():
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    try:
        ctypes.windll.user32.SetProcessDPIAware()      # 先声明 DPI 感知，尺寸计算才准
    except Exception:
        pass

    # 单实例：端口能占住说明我是第一个
    lock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        lock.bind(("127.0.0.1", LOCK_PORT))
        lock.listen(1)
    except OSError:
        for _ in range(12):
            if focus_existing():
                log("已有实例在运行，已切到前台")
                return 0
            time.sleep(0.25)
        log("已有实例在运行，但没找到窗口")
        return 0

    httpd = None
    try:
        httpd, port = start_server()
        url = f"http://127.0.0.1:{port}/index.html?app=1"
        width, height = load_state()
        save_state(width, height)          # 把夹紧后的尺寸写回去，记录不会一直留着怪值

        try:
            import webview
        except Exception as exc:
            log(f"pywebview 不可用（{exc}），走浏览器应用窗口")
            run_browser_app(url, width, height)
            return 0

        try:
            win = webview.create_window(
                APP_TITLE,
                url,
                width=width,
                height=height,
                min_size=(900, 620),
                background_color="#f3f4f6",
                text_select=True,
                zoomable=True,
                confirm_close=False,
            )

            def on_resized(w, h):
                if w and h and w > 400:
                    save_state(w, h)

            try:
                win.events.resized += on_resized
            except Exception:
                pass

            webview.start(icon=ICON if os.path.exists(ICON) else None)
            log("窗口已关闭")
        except Exception as exc:
            log("原生窗口启动失败：\n" + traceback.format_exc())
            run_browser_app(url, width, height)
        return 0
    except Exception:
        log("启动失败：\n" + traceback.format_exc())
        msgbox("GH 雷达启动失败，详情见：\n" + LOG_FILE, kind=0x10)
        return 1
    finally:
        if httpd is not None:
            try:
                if BACKEND is not None:
                    BACKEND.STOP.set()         # 让后台抓取线程尽快收手
            except Exception:
                pass
            try:
                httpd.shutdown()
            except Exception:
                pass
        try:
            lock.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.stdout = Tee(LOG_FILE)
    sys.stderr = Tee(LOG_FILE)
    sys.exit(main())
