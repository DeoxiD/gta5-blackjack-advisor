"""Screenshots of GTA for debugging the advisor. Captures only while GTA5 is the
foreground window, so other windows are never saved. Never sends input.
Usage: python snap.py [count=1] [seconds between=2] [max wait=90]
"""
import ctypes
import os
import sys
import time
from ctypes import wintypes

import mss
import mss.tools

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
KEEP = 60  # oldest shots beyond this are deleted
user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def foreground_exe():
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
    ok = kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
    kernel32.CloseHandle(handle)
    return os.path.basename(buf.value).lower() if ok else ""


def main(count=1, gap=2.0, wait=90.0):
    user32.SetProcessDPIAware()
    os.makedirs(OUT, exist_ok=True)
    grabber, deadline, taken = mss.mss(), time.time() + wait, 0
    while taken < count and time.time() < deadline:
        if foreground_exe() != "gta5.exe":
            time.sleep(0.5)
            continue
        shot = grabber.grab(grabber.monitors[1])
        if foreground_exe() != "gta5.exe":  # switched away during the grab
            continue
        path = os.path.join(OUT, time.strftime("%Y%m%d_%H%M%S") + f"_{taken:02}.png")
        mss.tools.to_png(shot.rgb, shot.size, output=path)
        print(path, flush=True)
        taken += 1
        if taken < count:
            time.sleep(gap)
    for old in sorted(f for f in os.listdir(OUT) if f.endswith(".png"))[:-KEEP]:
        os.remove(os.path.join(OUT, old))
    if not taken:
        sys.exit("GTA was not in the foreground; nothing captured")


if __name__ == "__main__":
    main(*(t(a) for t, a in zip((int, float, float), sys.argv[1:])))
