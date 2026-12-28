"""T016 (V0.5.9) · Strict single-window Win32 topmost pin/unpin manager.
- Reuses Windows native user32.SetWindowPos (zero third-party deps, zero global hooks).
- Restricts binding STRICTLY to the self-launched dedicated app process (launched_pid + launched_exe).
  Normal browser windows (even with identical title and win_tag) are ALWAYS rejected.
- Re-verifies PID, executable, live title (title_prefix + win_tag), visibility, and unique match
  on EVERY set_topmost() call to prevent handle reuse, tab navigation, or multi-window ambiguity.
- Tracks changed_by_us: release() only unpins if this manager itself transitioned topmost False->True;
  never overrides a user's pre-existing topmost state.
"""
import ctypes
from ctypes import wintypes
import secrets, sys, threading
from pathlib import Path

VERSION = '0.5.9'
IS_WIN = (sys.platform == 'win32')
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
DEFAULT_EXES = ('msedge.exe', 'chrome.exe')

if IS_WIN:
    _u32 = ctypes.windll.user32
    _k32 = ctypes.windll.kernel32
    _u32.IsWindow.argtypes = [wintypes.HWND]
    _u32.IsWindow.restype = wintypes.BOOL
    _u32.IsWindowVisible.argtypes = [wintypes.HWND]
    _u32.IsWindowVisible.restype = wintypes.BOOL
    _u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _u32.GetWindowTextLengthW.restype = ctypes.c_int
    _u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _u32.GetWindowTextW.restype = ctypes.c_int
    _u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _u32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _u32.GetWindowLongW.restype = ctypes.c_long
    _u32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT
    ]
    _u32.SetWindowPos.restype = wintypes.BOOL
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    _k32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.CloseHandle.restype = wintypes.BOOL
    _ENUM_CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _proc_basename(pid):
    if not IS_WIN or not pid:
        return ''
    h = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not h:
        return ''
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(len(buf))
        if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return Path(buf.value).name.lower()
        return ''
    finally:
        _k32.CloseHandle(h)


def _window_title(hwnd):
    n = _u32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ''
    buf = ctypes.create_unicode_buffer(n + 1)
    _u32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _window_pid(hwnd):
    pid = wintypes.DWORD(0)
    _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def is_topmost(hwnd):
    if not IS_WIN or not hwnd or not _u32.IsWindow(hwnd):
        return False
    return bool(_u32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)


class WindowPinManager:
    def __init__(self, win_tag=None, title_prefix='小苏的每日任务', allowed_exes=DEFAULT_EXES):
        self.win_tag = win_tag or ('W-' + secrets.token_hex(4).upper())
        self.title_prefix = title_prefix
        self.allowed_exes = tuple(x.lower() for x in allowed_exes)
        self.launched_pid = 0
        self.launched_exe = ''
        self.hwnd = 0
        self.changed_by_us = False
        self._lock = threading.Lock()

    def register_launched(self, pid, exe_name):
        with self._lock:
            exe = Path(str(exe_name)).name.lower()
            if self.allowed_exes and exe not in self.allowed_exes:
                raise ValueError(f'不支持的独立窗口进程：{exe}')
            self.launched_pid = int(pid)
            self.launched_exe = exe
            self.hwnd = 0
            self.changed_by_us = False

    def _find_unique_owned(self):
        if not IS_WIN:
            raise ValueError('仅支持 Windows 原生窗口置顶')
        if not self.launched_pid:
            raise ValueError('仅允许置顶由白板自行启动的独立应用窗口，普通浏览器窗口不予置顶')
        matches = []

        @_ENUM_CB
        def cb(hwnd, _lp):
            if not _u32.IsWindowVisible(hwnd):
                return True
            pid = _window_pid(hwnd)
            if pid != self.launched_pid:
                return True
            exe = _proc_basename(pid)
            if exe != self.launched_exe:
                return True
            title = _window_title(hwnd)
            if self.title_prefix in title and self.win_tag in title:
                matches.append(int(hwnd))
            return True

        _u32.EnumWindows(cb, 0)
        if len(matches) == 0:
            raise ValueError('未定位到本实例启动的唯一白板独立窗口（可能已切换页面或为普通浏览器），未修改任何窗口层级')
        if len(matches) > 1:
            raise ValueError(f'检测到 {len(matches)} 个同实例匹配窗口，为防误置顶已拒绝操作')
        hwnd = matches[0]
        if self.hwnd and self.hwnd != hwnd:
            raise ValueError('检测到窗口句柄变化或复用，为防误操作已拒绝并需重新启动白板')
        return hwnd

    def _bound_alive(self):
        if not IS_WIN or not self.hwnd or not self.launched_pid:
            return False
        if not _u32.IsWindow(self.hwnd) or not _u32.IsWindowVisible(self.hwnd):
            return False
        if _window_pid(self.hwnd) != self.launched_pid:
            return False
        if _proc_basename(self.launched_pid) != self.launched_exe:
            return False
        return True

    def status(self):
        with self._lock:
            if not self._bound_alive():
                return dict(
                    supported=IS_WIN,
                    launched=bool(self.launched_pid),
                    bound=False,
                    topmost=False,
                    changed_by_us=False,
                    version=VERSION,
                )
            return dict(
                supported=IS_WIN,
                launched=True,
                bound=True,
                topmost=is_topmost(self.hwnd),
                changed_by_us=self.changed_by_us,
                exe=self.launched_exe,
                version=VERSION,
            )

    def set_topmost(self, enable):
        enable = bool(enable)
        with self._lock:
            # Always re-verify PID + exe + live title+win_tag + unique match on EVERY operation
            hwnd = self._find_unique_owned()
            self.hwnd = hwnd
            was_topmost = is_topmost(hwnd)
            if enable == was_topmost:
                return dict(
                    supported=True,
                    launched=True,
                    bound=True,
                    topmost=was_topmost,
                    changed_by_us=self.changed_by_us,
                    exe=self.launched_exe,
                    message='白板独立窗口已处于置顶状态（未重复变更）' if was_topmost else '白板独立窗口已处于普通层级',
                )
            insert_after = HWND_TOPMOST if enable else HWND_NOTOPMOST
            ok = _u32.SetWindowPos(hwnd, insert_after, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
            if not ok:
                raise OSError('Windows SetWindowPos 调用失败')
            actual = is_topmost(hwnd)
            if actual != enable:
                raise RuntimeError('系统窗口层级未按预期生效，已保留原状态')
            if enable and not was_topmost:
                self.changed_by_us = True
            elif not enable:
                self.changed_by_us = False
            return dict(
                supported=True,
                launched=True,
                bound=True,
                topmost=actual,
                changed_by_us=self.changed_by_us,
                exe=self.launched_exe,
                message='白板独立窗口已置顶（仅限本独立窗口）' if actual else '已取消置顶，恢复普通窗口层级',
            )

    def release(self):
        with self._lock:
            if not self._bound_alive():
                self.hwnd = 0
                self.changed_by_us = False
                return dict(released=True, restored=False, topmost=False)
            restored = False
            if self.changed_by_us and is_topmost(self.hwnd):
                _u32.SetWindowPos(self.hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
                restored = not is_topmost(self.hwnd)
            actual = is_topmost(self.hwnd)
            self.changed_by_us = False
            self.hwnd = 0
            return dict(released=True, restored=restored, topmost=actual)

    def handle(self, b):
        act = b.get('action', 'status')
        if act == 'status':
            return self.status()
        if act == 'set':
            return self.set_topmost(b.get('pinned') is True)
        if act == 'toggle':
            cur = self.status().get('topmost', False)
            want = (not cur) if 'pinned' not in b else (b.get('pinned') is True)
            return self.set_topmost(want)
        if act == 'release':
            return self.release()
        raise ValueError('不支持的置顶操作')
