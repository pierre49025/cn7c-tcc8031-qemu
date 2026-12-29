import ctypes, ctypes.wintypes as wt
from PIL import ImageGrab

user32 = ctypes.windll.user32
found = []

def cb(hwnd, _):
    if not user32.IsWindowVisible(hwnd):
        return True
    n = user32.GetWindowTextLengthW(hwnd)
    if n:
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        if "TCC8031" in buf.value:
            found.append((hwnd, buf.value))
    return True

CB = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows(CB(cb), 0)
hwnd = found[0][0]
r = wt.RECT()
user32.GetWindowRect(hwnd, ctypes.byref(r))
user32.SetForegroundWindow(hwnd)

full = ImageGrab.grab()
sx = full.size[0] / user32.GetSystemMetrics(0)
sy = full.size[1] / user32.GetSystemMetrics(1)
box = (int(r.left * sx), int(r.top * sy), int(r.right * sx), int(r.bottom * sy))
print("scale", sx, sy, "box", box)
full.crop(box).save(r"D:\study\2026-12-25-14-53-34\qemu_work\vm_window_clean.png")
print("saved")
