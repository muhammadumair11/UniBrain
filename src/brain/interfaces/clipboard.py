"""Copy explicitly selected public UI text using the local system clipboard."""

import ctypes
import shutil
import subprocess
import sys
from ctypes import wintypes


def _windows(text: str) -> bool:
    user = ctypes.WinDLL("user32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    user.OpenClipboard.argtypes, user.OpenClipboard.restype = [wintypes.HWND], wintypes.BOOL
    user.EmptyClipboard.restype = wintypes.BOOL
    user.CloseClipboard.restype = wintypes.BOOL
    user.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user.SetClipboardData.restype = wintypes.HANDLE
    kernel.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel.GlobalAlloc.restype = wintypes.HANDLE
    kernel.GlobalLock.argtypes, kernel.GlobalLock.restype = [wintypes.HANDLE], ctypes.c_void_p
    kernel.GlobalUnlock.argtypes = [wintypes.HANDLE]
    kernel.GlobalFree.argtypes, kernel.GlobalFree.restype = [wintypes.HANDLE], wintypes.HANDLE
    user.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        ctypes.c_void_p,
    ]
    user.CreateWindowExW.restype = wintypes.HWND
    user.DestroyWindow.argtypes, user.DestroyWindow.restype = [wintypes.HWND], wintypes.BOOL
    # EmptyClipboard needs a non-null owner for SetClipboardData to succeed.
    # A message-only window supplies an owner without showing a desktop window.
    owner = user.CreateWindowExW(
        0, "STATIC", None, 0, 0, 0, 0, 0, wintypes.HWND(-3), None, None, None
    )  # HWND_MESSAGE
    if not owner:
        return False
    buffer = ctypes.create_unicode_buffer(text)
    handle = kernel.GlobalAlloc(0x0002, ctypes.sizeof(buffer))  # GMEM_MOVEABLE
    if not handle:
        user.DestroyWindow(owner)
        return False
    try:
        pointer = kernel.GlobalLock(handle)
        if not pointer:
            return False
        ctypes.memmove(pointer, buffer, ctypes.sizeof(buffer))
        kernel.GlobalUnlock(handle)
        if not user.OpenClipboard(owner):
            return False
        try:
            if not user.EmptyClipboard():
                return False
            if not user.SetClipboardData(13, handle):  # CF_UNICODETEXT
                return False
            handle = None  # The operating system now owns the allocation.
            return True
        finally:
            user.CloseClipboard()
    finally:
        if handle:
            kernel.GlobalFree(handle)
        user.DestroyWindow(owner)


def copy_text(text: str) -> bool:
    """Return True only when a native clipboard operation reports success."""
    try:
        if sys.platform == "win32":
            return _windows(text)
        candidates = (
            [("pbcopy", [])]
            if sys.platform == "darwin"
            else [
                ("wl-copy", []),
                ("xclip", ["-selection", "clipboard"]),
                ("xsel", ["--clipboard", "--input"]),
            ]
        )
        for name, args in candidates:
            executable = shutil.which(name)
            if executable:
                try:
                    subprocess.run(
                        [executable, *args],
                        input=text,
                        encoding="utf-8",
                        capture_output=True,
                        check=True,
                        timeout=3,
                    )
                    return True
                except (OSError, subprocess.SubprocessError):
                    continue
    except OSError:
        pass
    return False
