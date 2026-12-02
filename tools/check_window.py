import ctypes
import ctypes.wintypes
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXE = ROOT / "dist" / "MoYueReader" / "MoYueReader.exe"
DATA = ROOT / "package_gui_data"
DATA.mkdir(parents=True, exist_ok=True)

user32 = ctypes.windll.user32
EnumWindows = user32.EnumWindows
EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
GetWindowThreadProcessId = user32.GetWindowThreadProcessId
GetWindowTextLengthW = user32.GetWindowTextLengthW
GetWindowTextW = user32.GetWindowTextW
IsWindowVisible = user32.IsWindowVisible


def all_windows():
    result = []

    def callback(hwnd, lparam):
        length = GetWindowTextLengthW(hwnd)
        if length:
            buffer = ctypes.create_unicode_buffer(length + 1)
            GetWindowTextW(hwnd, buffer, length + 1)
            pid = ctypes.wintypes.DWORD()
            GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            result.append((hwnd, buffer.value, bool(IsWindowVisible(hwnd)), pid.value))
        return True

    EnumWindows(EnumWindowsProc(callback), 0)
    return result


before = {item[0] for item in all_windows()}
proc = subprocess.Popen(
    [str(EXE), "--data-dir", str(DATA)],
    cwd=str(ROOT),
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
    stdin=subprocess.DEVNULL,
)
print("PID", proc.pid, flush=True)
target = None
deadline = time.time() + 30
while time.time() < deadline:
    if proc.poll() is not None:
        print("EXITED_EARLY", proc.returncode, flush=True)
        sys.exit(1)
    windows = [item for item in all_windows() if "墨阅" in item[1]]
    for item in windows:
        print("WINDOW", item, flush=True)
    if windows:
        target = windows[0]
        break
    time.sleep(0.3)

if target is None:
    print("NO_MOYUE_WINDOW", flush=True)
    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    sys.exit(1)

WM_CLOSE = 0x0010
user32.PostMessageW(target[0], WM_CLOSE, 0, 0)
try:
    proc.wait(timeout=12)
    print("CLOSED", proc.returncode, flush=True)
except subprocess.TimeoutExpired:
    print("PARENT_STILL_RUNNING", flush=True)
    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    time.sleep(1)
    remaining = [item for item in all_windows() if "墨阅" in item[1]]
    print("REMAINING", remaining, flush=True)
    sys.exit(1 if remaining else 0)

print("NORMAL_LAUNCH_OK", flush=True)
sys.exit(0)
