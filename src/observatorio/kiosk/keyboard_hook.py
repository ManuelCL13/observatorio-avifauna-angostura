"""Low-level keyboard hook (``WH_KEYBOARD_LL``) that swallows the keys a visitor could use
to leave the kiosk: Win, Alt+Tab, Alt+Esc, Alt+F4, Alt+Space, Ctrl+Esc, Ctrl+Shift+Esc.
Works as a normal user. Ctrl+Alt+Del cannot be blocked by any app (Phase 10).

The hook runs on its own thread with its own Win32 message loop: Windows silently removes
a low-level hook whose thread does not answer within ~1 s, and the GUI thread may be busy.
``should_block`` is pure logic, testable anywhere.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

from PySide6.QtCore import QThread

log = logging.getLogger(__name__)

VK_TAB = 0x09
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_F4 = 0x73
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_CONTROL = 0x11

WH_KEYBOARD_LL = 13
HC_ACTION = 0
LLKHF_ALTDOWN = 0x20
WM_QUIT = 0x0012


def should_block(vk: int, alt: bool, ctrl: bool) -> bool:
    if vk in (VK_LWIN, VK_RWIN):  # Start menu and every Win+ shortcut (Win+D, Win+Tab...)
        return True
    if alt and vk in (VK_TAB, VK_ESCAPE, VK_F4, VK_SPACE):  # switch / close / window menu
        return True
    return ctrl and vk == VK_ESCAPE  # Start menu; with Shift, the Task Manager


class _KbdLLHookStruct(ctypes.Structure):
    _fields_ = (
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    )


class KeyboardHook(QThread):
    """``start()`` installs the hook, ``stop()`` removes it (call before quitting)."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("KeyboardHook")
        self._thread_id = 0
        self.blocked = 0  # count, for the log and the tests

    def run(self) -> None:
        if sys.platform != "win32":
            log.warning("Keyboard hook is only available on Windows")
            return
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        lresult = ctypes.c_ssize_t
        hook_proc_type = ctypes.WINFUNCTYPE(lresult, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.SetWindowsHookExW.argtypes = (
            ctypes.c_int,
            hook_proc_type,
            wintypes.HINSTANCE,
            wintypes.DWORD,
        )
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        user32.CallNextHookEx.argtypes = (
            wintypes.HHOOK,
            ctypes.c_int,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )
        user32.CallNextHookEx.restype = lresult
        user32.UnhookWindowsHookEx.argtypes = (wintypes.HHOOK,)
        user32.GetAsyncKeyState.restype = ctypes.c_short
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        def proc(code: int, wparam: int, lparam: int) -> int:
            if code == HC_ACTION:
                key = ctypes.cast(lparam, ctypes.POINTER(_KbdLLHookStruct)).contents
                alt = bool(key.flags & LLKHF_ALTDOWN)
                ctrl = bool(user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
                if should_block(key.vkCode, alt, ctrl):
                    self.blocked += 1
                    return 1  # swallowed: neither Windows nor the app see it
            return int(user32.CallNextHookEx(None, code, wparam, lparam))

        callback = hook_proc_type(proc)  # must stay referenced while the hook is installed
        hook = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, callback, kernel32.GetModuleHandleW(None), 0
        )
        if not hook:
            log.error("Could not install the keyboard hook (error %d)", ctypes.get_last_error())
            return
        self._thread_id = kernel32.GetCurrentThreadId()
        log.info("Kiosk keyboard hook installed")
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:  # until WM_QUIT
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.UnhookWindowsHookEx(hook)
        log.info("Kiosk keyboard hook removed (%d key events blocked)", self.blocked)

    def stop(self) -> None:
        if self._thread_id and sys.platform == "win32":
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self.wait(2000)
