"""창을 바탕화면 바로 앞(다른 모든 창의 뒤)에 붙여 두는 윈도 전용 처리."""
import ctypes
import os
import sys
import winreg
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes

_u = ctypes.WinDLL("user32", use_last_error=True)
_u.FindWindowW.restype = wintypes.HWND
_u.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
_u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
_u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
_u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]

_u.GetWindow.restype = wintypes.HWND
_u.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
_u.IsWindow.argtypes = [wintypes.HWND]

_u.FindWindowExW.restype = wintypes.HWND
_u.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]

_u.GetForegroundWindow.restype = wintypes.HWND
_u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]

# 작업 표시줄, 두 번째 모니터의 작업 표시줄, 숨겨진 아이콘 칸(윈도 11, 10)
_TASKBAR = ("Shell_TrayWnd", "Shell_SecondaryTrayWnd", "TopLevelWindowForOverflowXamlIsland", "NotifyIconOverflowWindow")
_GWLP_HWNDPARENT = -8
_GW_HWNDPREV, _GW_OWNER = 3, 4
_HWND_TOP = 0
_EVENT_SYSTEM_FOREGROUND = 3
_SWP_NOSIZE, _SWP_NOMOVE, _SWP_NOZORDER, _SWP_NOACTIVATE, _SWP_NOOWNERZORDER = 1, 2, 4, 0x10, 0x200
_WM_WINDOWPOSCHANGING = 0x46


class _WINDOWPOS(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("after", wintypes.HWND),
                ("x", ctypes.c_int), ("y", ctypes.c_int),
                ("cx", ctypes.c_int), ("cy", ctypes.c_int), ("flags", wintypes.UINT)]


def desktop():
    """바탕화면 아이콘을 가진 창. 배경 설정에 따라 Progman이거나 WorkerW 중 하나다."""
    progman = _u.FindWindowW("Progman", None)
    worker = None
    while True:
        worker = _u.FindWindowExW(None, worker, "WorkerW", None)
        if not worker:
            return progman
        if _u.FindWindowExW(worker, None, "SHELLDLL_DefView", None):
            return worker


def _slot(hwnd):
    """바탕화면 바로 앞자리: 이 창의 뒤에 끼워 넣으면 된다."""
    prev = _u.GetWindow(desktop(), _GW_HWNDPREV)
    if prev == hwnd:
        prev = _u.GetWindow(hwnd, _GW_HWNDPREV)
    return prev or _HWND_TOP


def pin(hwnd):
    """바탕화면을 소유 창으로 지정하고 그 바로 앞에 둔다."""
    _u.SetWindowLongPtrW(hwnd, _GWLP_HWNDPARENT, desktop() or 0)
    settle(hwnd)


def settle(hwnd):
    _u.SetWindowPos(hwnd, _slot(hwnd), 0, 0, 0, 0,
                    _SWP_NOSIZE | _SWP_NOMOVE | _SWP_NOACTIVATE | _SWP_NOOWNERZORDER)


def lift(hwnd):
    """다른 창 앞으로 꺼낸다. 소유 창인 바탕화면은 따라 올라오지 않게 한다."""
    _u.SetWindowPos(hwnd, _HWND_TOP, 0, 0, 0, 0, _SWP_NOSIZE | _SWP_NOMOVE | _SWP_NOOWNERZORDER)


def elsewhere():
    """달력도 작업 표시줄도 아닌 다른 창을 쓰고 있는지."""
    hwnd, pid, name = _u.GetForegroundWindow(), wintypes.DWORD(), ctypes.create_unicode_buffer(64)
    _u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    _u.GetClassNameW(hwnd, name, 64)
    return bool(hwnd) and pid.value != os.getpid() and name.value not in _TASKBAR


def keep_bottom(message):
    """nativeEvent에서 부른다. 클릭해도 다른 창 위로 올라오지 않게 한다."""
    msg = wintypes.MSG.from_address(int(message))
    if msg.message == _WM_WINDOWPOSCHANGING:
        pos = _WINDOWPOS.from_address(msg.lParam)
        pos.after = _slot(pos.hwnd)
        pos.flags &= ~_SWP_NOZORDER


_PROC = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
                           wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
_u.SetWinEventHook.restype = wintypes.HANDLE
_u.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, _PROC,
                               wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]


def on_foreground_change(fn):
    """앞에 있는 창이 바뀔 때마다 fn()을 부른다(Win+D 포함). 반환값을 계속 들고 있어야 한다."""
    proc = _PROC(lambda *_: fn())
    _u.SetWinEventHook(_EVENT_SYSTEM_FOREGROUND, _EVENT_SYSTEM_FOREGROUND, None, proc, 0, 0, 0)
    return proc


def is_window(hwnd):
    return bool(_u.IsWindow(wintypes.HWND(hwnd)))


def is_pinned(hwnd):
    """탐색기가 다시 시작되면 바탕화면 창이 바뀌어 False가 된다."""
    return _u.GetWindow(hwnd, _GW_OWNER) == desktop()


_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_NAME = "DeskCalendar"


def packaged():
    """스토어용(MSIX)으로 설치된 달력인지. 다른 스토어 앱이 켠 exe는 아니다."""
    path, n = ctypes.create_unicode_buffer(1024), wintypes.UINT(1024)
    found = ctypes.WinDLL("kernel32").GetCurrentPackagePath(ctypes.byref(n), path) == 0
    return found and sys.executable.lower().startswith(path.value.lower())


def _startup_task(on=None):
    """스토어 앱의 자동 실행을 읽거나 바꾸고, 켜져 있으면 True. TaskId는 build_msix.ps1과 같아야 한다."""
    from winrt.windows.applicationmodel import StartupTask, StartupTaskState as State

    def work():
        task = StartupTask.get_async("DeskCalendar").get()
        if on:
            task.request_enable_async().get()
        elif on is False:
            task.disable()
        return task.state in (State.ENABLED, State.ENABLED_BY_POLICY)
    with ThreadPoolExecutor(1) as pool:         # 화면 스레드에서는 기다릴 수 없다
        return pool.submit(work).result()


def autostart():
    if packaged():
        return _startup_task()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN) as k:
            winreg.QueryValueEx(k, _RUN_NAME)
        return True
    except OSError:
        return False


def set_autostart(on, script):
    """뜻대로 됐으면 True. 스토어 앱은 사용자가 윈도 설정에서 꺼 두면 여기서 켤 수 없다."""
    if packaged():
        return _startup_task(on) == on
    cmd = f'"{sys.executable}"' if getattr(sys, "frozen", False) \
        else f'"{sys.executable}" "{script}"'
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN) as k:
        if on:
            winreg.SetValueEx(k, _RUN_NAME, 0, winreg.REG_SZ, cmd)
        elif autostart():
            winreg.DeleteValue(k, _RUN_NAME)
    return True
