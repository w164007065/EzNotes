#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PeekRead - 无边界悬浮阅读器 (Windows)
====================================
把本地 EPUB / TXT 变成屏幕上的一块"无边文字区域": 无边框、无标题栏、
不进任务栏, 可以压在任何窗口上层(也可取消置顶垫在下面)。需要时扫一眼,
不需要时几乎不占用屏幕, 不影响正在写的文档、正在开的会、正在跑的代码。

- 只读本地文件, 不联网、不上传、不弹通知
- 支持 EPUB(含图片) / TXT(自动识别编码并按「第X章」分章)
- 排版按中文习惯避头尾, 不会出现"一行只剩一个标点"
- 阅读进度按"章内字符位置"保存, 换窗口尺寸、换字号都不会读丢
- 与番茄小说下载器 Tomato-Novel-Downloader 配合使用体验最佳

默认热键 (全部可在托盘「快捷键设置」里改, 也可以改 peekread.json):
  ` (反引号)              老板键: 隐藏 / 显示
  Ctrl+E / Ctrl+Q         下一页 / 上一页
  Ctrl+PageDown / PageUp  下一章 / 上一章
  鼠标滚轮                 翻页
  Ctrl+Alt+方向键          移动窗口 (轻点 3px, 按住持续加速)
  Ctrl+Alt+Shift+上/下     字号放大 / 缩小 (整条等比缩放)
  Ctrl+Alt+= / Ctrl+Alt+-  增加 / 减少显示行数 (字号不变)
  Ctrl+Alt+L              切换底色
  Ctrl+Alt+P              锁定 / 解锁位置
  Ctrl+Alt+M              章节目录 (每 50 章一组折叠)
  Ctrl+R                  预览当前页图片 (再按 / Esc 关闭, 可拖动·滚轮缩放)
  Ctrl+Alt+O              打开书籍
  Ctrl+Alt+Q              保存进度并退出

鼠标交互 (解锁状态):
  中间拖动          移动窗口
  拖左右边框        调显示宽度 (每行字数), 字号不变
  拖上下边框        调显示行数 (吸附到整行), 字号不变
  拖右下角          整条等比缩放: 字号变, 宽高同比变, 图片自适应
  三种尺寸调整都不会改变阅读位置

作者: PeekRead contributors
许可: 免费公开使用与修改, 禁止商业用途 (见 LICENSE)
"""
import os
import re
import sys
import math
import json
import html
import time
import bisect
import ctypes
import shutil
import datetime
import posixpath
import zipfile
from io import BytesIO
from urllib.parse import unquote
from html.parser import HTMLParser
from ctypes import wintypes
from collections import OrderedDict

from PIL import Image, ImageDraw, ImageFont, ImageChops

APP_NAME = 'PeekRead'
FROZEN = bool(getattr(sys, 'frozen', False))
if FROZEN:
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    RES_DIR = getattr(sys, '_MEIPASS', BASE_DIR)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    RES_DIR = BASE_DIR
CFG_FILE = os.path.join(BASE_DIR, 'peekread.json')
LOG_FILE = os.path.join(BASE_DIR, 'peekread.log')
ICO_FILE = os.path.join(RES_DIR, 'peekread.ico')
if not os.path.exists(ICO_FILE):
    ICO_FILE = os.path.join(BASE_DIR, 'peekread.ico')

u32 = ctypes.WinDLL('user32', use_last_error=True)
k32 = ctypes.WinDLL('kernel32', use_last_error=True)
g32 = ctypes.WinDLL('gdi32', use_last_error=True)
shell32 = ctypes.WinDLL('shell32', use_last_error=True)
comdlg32 = ctypes.WinDLL('comdlg32', use_last_error=True)
msimg32 = ctypes.WinDLL('msimg32', use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT,
                             wintypes.WPARAM, wintypes.LPARAM)


# ================= Win32 结构体 =================
class RECT(ctypes.Structure):
    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                ('right', ctypes.c_long), ('bottom', ctypes.c_long)]


class POINT(ctypes.Structure):
    _fields_ = [('x', ctypes.c_long), ('y', ctypes.c_long)]


class SIZE(ctypes.Structure):
    _fields_ = [('cx', ctypes.c_long), ('cy', ctypes.c_long)]


class LOGFONTW(ctypes.Structure):
    _fields_ = [('lfHeight', ctypes.c_long), ('lfWidth', ctypes.c_long),
                ('lfEscapement', ctypes.c_long), ('lfOrientation', ctypes.c_long),
                ('lfWeight', ctypes.c_long), ('lfItalic', wintypes.BYTE),
                ('lfUnderline', wintypes.BYTE), ('lfStrikeOut', wintypes.BYTE),
                ('lfCharSet', wintypes.BYTE), ('lfOutPrecision', wintypes.BYTE),
                ('lfClipPrecision', wintypes.BYTE), ('lfQuality', wintypes.BYTE),
                ('lfPitchAndFamily', wintypes.BYTE),
                ('lfFaceName', ctypes.c_wchar * 32)]


class NONCLIENTMETRICSW(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.UINT), ('iBorderWidth', ctypes.c_int),
                ('iScrollWidth', ctypes.c_int), ('iScrollHeight', ctypes.c_int),
                ('iCaptionWidth', ctypes.c_int), ('iCaptionHeight', ctypes.c_int),
                ('lfCaptionFont', LOGFONTW), ('iSmCaptionWidth', ctypes.c_int),
                ('iSmCaptionHeight', ctypes.c_int), ('lfSmCaptionFont', LOGFONTW),
                ('iMenuWidth', ctypes.c_int), ('iMenuHeight', ctypes.c_int),
                ('lfMenuFont', LOGFONTW), ('iStatusWidth', ctypes.c_int),
                ('iStatusHeight', ctypes.c_int), ('lfStatusFont', LOGFONTW),
                ('iMessageWidth', ctypes.c_int), ('iMessageHeight', ctypes.c_int),
                ('lfMessageFont', LOGFONTW)]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [('hdc', wintypes.HDC), ('fErase', wintypes.BOOL),
                ('rcPaint', RECT), ('fRestore', wintypes.BOOL),
                ('fIncUpdate', wintypes.BOOL), ('rgbReserved', ctypes.c_byte * 32)]


class MSG(ctypes.Structure):
    _fields_ = [('hwnd', wintypes.HWND), ('message', wintypes.UINT),
                ('wParam', wintypes.WPARAM), ('lParam', wintypes.LPARAM),
                ('time', wintypes.DWORD), ('pt', POINT)]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.UINT), ('style', wintypes.UINT),
                ('lpfnWndProc', WNDPROC), ('cbClsExtra', ctypes.c_int),
                ('cbWndExtra', ctypes.c_int), ('hInstance', wintypes.HINSTANCE),
                ('hIcon', wintypes.HICON), ('hCursor', wintypes.HANDLE),
                ('hbrBackground', wintypes.HBRUSH), ('lpszMenuName', wintypes.LPCWSTR),
                ('lpszClassName', wintypes.LPCWSTR), ('hIconSm', wintypes.HICON)]


class NIF_DATA(ctypes.Structure):
    """标准 Win32 NOTIFYICONDATAW 结构体布局"""
    class _TIMEOUT_VER(ctypes.Union):
        _fields_ = [('uTimeout', wintypes.UINT), ('uVersion', wintypes.UINT)]

    _anonymous_ = ('_tv',)
    _fields_ = [('cbSize', wintypes.DWORD), ('hWnd', wintypes.HWND),
                ('uID', wintypes.UINT), ('uFlags', wintypes.UINT),
                ('uCallbackMessage', wintypes.UINT), ('hIcon', wintypes.HICON),
                ('szTip', wintypes.WCHAR * 128), ('dwState', wintypes.DWORD),
                ('dwStateMask', wintypes.DWORD), ('szInfo', wintypes.WCHAR * 256),
                ('_tv', _TIMEOUT_VER), ('szInfoTitle', wintypes.WCHAR * 64),
                ('dwInfoFlags', wintypes.DWORD), ('guidItem', ctypes.c_ubyte * 16),
                ('hBalloonIcon', wintypes.HICON)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [('BlendOp', wintypes.BYTE), ('BlendFlags', wintypes.BYTE),
                ('SourceConstantAlpha', wintypes.BYTE), ('AlphaFormat', wintypes.BYTE)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', wintypes.DWORD), ('biWidth', wintypes.LONG),
                ('biHeight', wintypes.LONG), ('biPlanes', wintypes.WORD),
                ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD),
                ('biSizeImage', wintypes.DWORD), ('biXPelsPerMeter', wintypes.LONG),
                ('biYPelsPerMeter', wintypes.LONG), ('biClrUsed', wintypes.DWORD),
                ('biClrImportant', wintypes.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [('bmiHeader', BITMAPINFOHEADER),
                ('bmiColors', wintypes.DWORD * 3)]


class TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('dwFlags', wintypes.DWORD),
                ('hwndTrack', wintypes.HWND), ('dwHoverTime', wintypes.DWORD)]


class OPENFILENAME(ctypes.Structure):
    _fields_ = [('lStructSize', wintypes.DWORD), ('hwndOwner', wintypes.HWND),
                ('hInstance', wintypes.HINSTANCE), ('lpstrFilter', wintypes.LPCWSTR),
                ('lpstrCustomFilter', wintypes.LPWSTR), ('nMaxCustFilter', wintypes.DWORD),
                ('nFilterIndex', wintypes.DWORD), ('lpstrFile', wintypes.LPWSTR),
                ('nMaxFile', wintypes.DWORD), ('lpstrFileTitle', wintypes.LPWSTR),
                ('nMaxFileTitle', wintypes.DWORD), ('lpstrInitialDir', wintypes.LPCWSTR),
                ('lpstrTitle', wintypes.LPCWSTR), ('Flags', wintypes.DWORD),
                ('nFileOffset', wintypes.WORD), ('nFileExtension', wintypes.WORD),
                ('lpstrDefExt', wintypes.LPCWSTR), ('lCustData', wintypes.LPARAM),
                ('lpfnHook', ctypes.c_void_p), ('lpTemplateName', wintypes.LPCWSTR),
                # 这三个字段漏掉会让 lStructSize 偏小, GetOpenFileNameW 直接静默失败
                ('pvReserved', ctypes.c_void_p), ('dwReserved', wintypes.DWORD),
                ('FlagsEx', wintypes.DWORD)]


# ================= Win32 API 签名声明 (64 位下防止句柄截断) =================
def _declare():
    u32.DefWindowProcW.restype = LRESULT
    u32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT,
                                   wintypes.WPARAM, wintypes.LPARAM]
    u32.RegisterClassExW.argtypes = [ctypes.c_void_p]
    u32.RegisterClassExW.restype = wintypes.ATOM
    u32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                    wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                    wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    u32.CreateWindowExW.restype = wintypes.HWND
    u32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    u32.FindWindowW.restype = wintypes.HWND
    u32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    u32.RegisterHotKey.restype = wintypes.BOOL
    u32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    u32.UnregisterHotKey.restype = wintypes.BOOL
    u32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    u32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                 wintypes.UINT]
    u32.SetWindowPos.restype = wintypes.BOOL
    u32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    u32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.DWORD,
                                               wintypes.BYTE, wintypes.DWORD]
    u32.SetLayeredWindowAttributes.restype = wintypes.BOOL
    u32.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC,
                                        ctypes.c_void_p, ctypes.c_void_p,
                                        wintypes.HDC, ctypes.c_void_p,
                                        wintypes.DWORD, ctypes.c_void_p,
                                        wintypes.DWORD]
    u32.UpdateLayeredWindow.restype = wintypes.BOOL
    u32.CreatePopupMenu.argtypes = []
    u32.CreatePopupMenu.restype = wintypes.HMENU
    u32.DestroyMenu.argtypes = [wintypes.HMENU]
    u32.DestroyMenu.restype = wintypes.BOOL
    u32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, wintypes.HWND, ctypes.c_void_p]
    u32.TrackPopupMenu.restype = wintypes.BOOL
    u32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t,
                                wintypes.LPCWSTR]
    u32.AppendMenuW.restype = wintypes.BOOL
    u32.CheckMenuItem.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
    u32.CheckMenuItem.restype = wintypes.DWORD
    msimg32.AlphaBlend.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wintypes.HDC,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, BLENDFUNCTION]
    msimg32.AlphaBlend.restype = wintypes.BOOL
    g32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                           ctypes.c_int, ctypes.c_int, wintypes.HDC,
                           ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    g32.BitBlt.restype = wintypes.BOOL
    u32.GetMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    u32.GetMessageW.restype = wintypes.BOOL
    u32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
    u32.TranslateMessage.restype = wintypes.BOOL
    u32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
    u32.DispatchMessageW.restype = LRESULT
    u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u32.PostMessageW.restype = wintypes.BOOL
    u32.PostQuitMessage.argtypes = [ctypes.c_int]
    u32.PostQuitMessage.restype = None
    g32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    g32.CreateCompatibleDC.restype = wintypes.HDC
    g32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                     ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE,
                                     wintypes.DWORD]
    g32.CreateDIBSection.restype = wintypes.HBITMAP
    g32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    g32.SelectObject.restype = wintypes.HGDIOBJ
    g32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    g32.DeleteObject.restype = wintypes.BOOL
    g32.DeleteDC.argtypes = [wintypes.HDC]
    g32.DeleteDC.restype = wintypes.BOOL
    g32.GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
    g32.GetDeviceCaps.restype = ctypes.c_int
    g32.GetStockObject.argtypes = [ctypes.c_int]
    g32.GetStockObject.restype = wintypes.HGDIOBJ
    g32.CreateFontIndirectW.argtypes = [ctypes.POINTER(LOGFONTW)]
    g32.CreateFontIndirectW.restype = wintypes.HFONT
    u32.GetDC.argtypes = [wintypes.HWND]
    u32.GetDC.restype = wintypes.HDC
    u32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    u32.ReleaseDC.restype = ctypes.c_int
    u32.SetCursor.argtypes = [wintypes.HANDLE]
    u32.SetCursor.restype = wintypes.HANDLE
    u32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    u32.LoadCursorW.restype = wintypes.HANDLE
    u32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                               ctypes.c_int, ctypes.c_int, wintypes.UINT]
    u32.LoadImageW.restype = wintypes.HANDLE
    u32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    u32.LoadIconW.restype = wintypes.HANDLE
    u32.DestroyIcon.argtypes = [wintypes.HICON]
    u32.DestroyIcon.restype = wintypes.BOOL
    u32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                 ctypes.c_size_t, ctypes.c_void_p]
    u32.SendMessageW.restype = ctypes.c_ssize_t
    u32.GetSystemMetrics.argtypes = [ctypes.c_int]
    u32.GetSystemMetrics.restype = ctypes.c_int
    u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    u32.GetWindowTextLengthW.restype = ctypes.c_int
    u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u32.GetWindowTextW.restype = ctypes.c_int
    u32.SetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
    u32.SetWindowTextW.restype = wintypes.BOOL
    u32.DestroyWindow.argtypes = [wintypes.HWND]
    u32.DestroyWindow.restype = wintypes.BOOL
    u32.IsWindow.argtypes = [wintypes.HWND]
    u32.IsWindow.restype = wintypes.BOOL
    u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u32.ShowWindow.restype = wintypes.BOOL
    u32.SetForegroundWindow.argtypes = [wintypes.HWND]
    u32.SetForegroundWindow.restype = wintypes.BOOL
    u32.SetFocus.argtypes = [wintypes.HWND]
    u32.SetFocus.restype = wintypes.HWND
    u32.AdjustWindowRectEx.argtypes = [ctypes.c_void_p, wintypes.DWORD,
                                       wintypes.BOOL, wintypes.DWORD]
    u32.AdjustWindowRectEx.restype = wintypes.BOOL
    u32.GetClientRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
    u32.GetClientRect.restype = wintypes.BOOL
    u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    u32.GetWindowRect.restype = wintypes.BOOL
    u32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
    u32.GetCursorPos.restype = wintypes.BOOL
    u32.GetForegroundWindow.argtypes = []
    u32.GetForegroundWindow.restype = wintypes.HWND
    u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    u32.GetWindowThreadProcessId.restype = wintypes.DWORD
    u32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    u32.AttachThreadInput.restype = wintypes.BOOL
    u32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
    u32.SetTimer.restype = ctypes.c_size_t
    u32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
    u32.KillTimer.restype = wintypes.BOOL
    u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    u32.GetAsyncKeyState.restype = ctypes.c_short
    u32.GetKeyState.argtypes = [ctypes.c_int]
    u32.GetKeyState.restype = ctypes.c_short
    u32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT,
                                          ctypes.c_void_p, wintypes.UINT]
    u32.SystemParametersInfoW.restype = wintypes.BOOL
    u32.BeginPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
    u32.BeginPaint.restype = wintypes.HDC
    u32.EndPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
    u32.EndPaint.restype = wintypes.BOOL
    u32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
    u32.InvalidateRect.restype = wintypes.BOOL
    u32.FillRect.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.HBRUSH]
    u32.FillRect.restype = ctypes.c_int
    u32.GetCapture.argtypes = []
    u32.GetCapture.restype = wintypes.HWND
    u32.SetCapture.argtypes = [wintypes.HWND]
    u32.SetCapture.restype = wintypes.HWND
    u32.ReleaseCapture.argtypes = []
    u32.ReleaseCapture.restype = wintypes.BOOL
    u32.TrackMouseEvent.argtypes = [ctypes.POINTER(TRACKMOUSEEVENT)]
    u32.TrackMouseEvent.restype = wintypes.BOOL
    k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    k32.GetModuleHandleW.restype = wintypes.HINSTANCE
    k32.GetCurrentThreadId.argtypes = []
    k32.GetCurrentThreadId.restype = wintypes.DWORD
    k32.GetTickCount.argtypes = []
    k32.GetTickCount.restype = wintypes.DWORD
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.c_void_p]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL
    comdlg32.GetOpenFileNameW.argtypes = [ctypes.POINTER(OPENFILENAME)]
    comdlg32.GetOpenFileNameW.restype = wintypes.BOOL
    comdlg32.CommDlgExtendedError.argtypes = []
    comdlg32.CommDlgExtendedError.restype = wintypes.DWORD


_declare()


def _enable_dpi_awareness():
    """启用高 DPI 感知, 让 125%/150%/200% 缩放下字体清晰不发虚"""
    try:
        fn = u32.SetProcessDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = wintypes.BOOL
        if fn(ctypes.c_void_p(-4)):  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
            return
    except Exception:
        pass
    try:
        u32.SetProcessDPIAware.argtypes = []
        u32.SetProcessDPIAware.restype = wintypes.BOOL
        u32.SetProcessDPIAware()
    except Exception:
        pass


# ---- 常量 ----
WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
WS_CLIPCHILDREN = 0x02000000
WS_EX_LAYERED = 0x00080000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
GWL_STYLE = -16
GWL_EXSTYLE = -20
WM_DESTROY, WM_CLOSE, WM_COMMAND = 0x0002, 0x0010, 0x0111
WM_ENDSESSION = 0x0016
WM_CANCELMODE, WM_CAPTURECHANGED = 0x001F, 0x0215
WM_HOTKEY, WM_TRAY, WM_PAINT = 0x0312, 0x8000 + 1, 0x000F
WM_LOAD = 0x8000 + 20    # 自定义: 首次加载书
WM_WAKE = 0x8000 + 21    # 自定义: 二次启动唤醒已有实例
WM_LBUTTONDOWN, WM_MOUSEMOVE, WM_LBUTTONUP = 0x0201, 0x0200, 0x0202
WM_MOUSEWHEEL, WM_MOUSELEAVE = 0x020A, 0x02A3
WM_RBUTTONUP = 0x0205
WM_DPICHANGED = 0x02E0
WM_DISPLAYCHANGE = 0x007E
WM_KEYDOWN, WM_SYSKEYDOWN = 0x0100, 0x0104
WM_SETCURSOR, WM_LBUTTONDBLCLK = 0x0020, 0x0203
WM_TIMER = 0x0113
TME_LEAVE = 0x00000002
ULW_ALPHA = 0x00000002
AC_SRC_OVER, AC_SRC_ALPHA = 0, 1
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 1, 2, 4, 0x10
NIIF_INFO = 1
TPM_RIGHTBUTTON = 0x0002
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 1, 2, 4, 0x4000
CS_DBLCLKS = 8
MF_STRING, MF_GRAYED, MF_CHECKED = 0x0, 0x1, 0x8
MF_POPUP, MF_SEPARATOR = 0x10, 0x800
LB_ADDSTRING, LB_RESETCONTENT, LB_SETCURSEL, LB_GETCURSEL = 0x0180, 0x0184, 0x0186, 0x0188
LB_SETTOPINDEX, WM_SETFONT = 0x0197, 0x0030
LB_NOTIFY_DBLCLK = 2
ES_AUTOHSCROLL, WS_BORDER, WS_VSCROLL = 0x0080, 0x00800000, 0x00200000
WS_CHILD, WS_CAPTION, WS_SYSMENU, WS_TABSTOP = 0x40000000, 0x00C00000, 0x00080000, 0x00010000
IDC_ARROW, IDC_SIZEWE, IDC_SIZENS, IDC_SIZEALL = 32512, 32644, 32645, 32646
IDC_SIZENWSE = 32642
SM_CXSCREEN, SM_CYSCREEN = 0, 1
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79
MOVE_TIMER_ID = 1
SAVE_TIMER_ID = 2
VK_UP, VK_DOWN, VK_LEFT, VK_RIGHT = 0x26, 0x28, 0x25, 0x27

VK_MAP = {}
for _c in 'abcdefghijklmnopqrstuvwxyz0123456789':
    VK_MAP[_c] = ord(_c.upper())
for _i in range(1, 13):
    VK_MAP['f%d' % _i] = 0x70 + _i - 1
VK_MAP.update({'up': 0x26, 'down': 0x28, 'left': 0x25, 'right': 0x27,
               'pageup': 0x21, 'pagedown': 0x22, 'home': 0x24, 'end': 0x23,
               'esc': 0x1B, 'space': 0x20, 'tab': 0x09, '`': 0xC0, '·': 0xC0,
               'oem_3': 0xC0, '-': 0xBD, '=': 0xBB, '[': 0xDB, ']': 0xDD,
               '\\': 0xDC, ';': 0xBA, "'": 0xDE, ',': 0xBC, '.': 0xBE, '/': 0xBF})
MODNAME = {'ctrl': MOD_CONTROL, 'alt': MOD_ALT, 'shift': MOD_SHIFT, 'win': 8}

# 虚拟键 -> 规格字符串 (用于快捷键捕获时反查按键名)
VK_REV = {}
for _name, _vk in VK_MAP.items():
    if _name in ('·', 'oem_3'):
        continue
    if _vk not in VK_REV or len(_name) < len(VK_REV[_vk]):
        VK_REV[_vk] = _name


def pretty_hotkey(spec):
    if not spec:
        return '未设置'
    s = spec.replace('oem_3', '`').replace('·', '`')
    parts = [p.strip() for p in s.lower().split('+') if p.strip()]
    if not parts:
        return '未设置'
    order = ['ctrl', 'alt', 'shift', 'win']
    mods = sorted({m for m in parts[:-1] if m in order}, key=order.index)
    key = parts[-1]
    name = {'pagedown': 'PageDown', 'pageup': 'PageUp', 'left': '←', 'right': '→',
            'up': '↑', 'down': '↓', 'oem_3': '`'}.get(
                key, key.upper() if len(key) == 1 else key)
    if not mods:
        return name        # 无修饰键 (如老板键 `) 不要多余的前导 +
    return '+'.join(m.capitalize() for m in mods) + '+' + name


def parse_hotkey(s):
    parts = [p.strip() for p in str(s).lower().replace('·', '`').split('+') if p.strip()]
    if not parts:
        raise ValueError('空快捷键')
    mods = 0
    for m in parts[:-1]:
        if m not in MODNAME:
            raise ValueError('未知修饰键: ' + m)
        mods |= MODNAME[m]
    key = parts[-1]
    if key not in VK_MAP:
        raise ValueError('未知按键: ' + key)
    return mods, VK_MAP[key]


def log(msg):
    try:
        with open(LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(datetime.datetime.now().strftime('%m-%d %H:%M:%S ') + str(msg) + '\n')
    except Exception:
        pass


def dpi_scale(hwnd=None):
    dc = u32.GetDC(hwnd)
    try:
        dpi = g32.GetDeviceCaps(dc, 88) if dc else 96  # LOGPIXELSX
    finally:
        if dc:
            u32.ReleaseDC(hwnd, dc)
    return (dpi / 96.0) if dpi and dpi > 0 else 1.0


def virtual_screen_rect():
    """返回多屏虚拟桌面边界 (left, top, right, bottom)"""
    vx = u32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = u32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = u32.GetSystemMetrics(SM_CXVIRTUALSCREEN) or u32.GetSystemMetrics(SM_CXSCREEN) or 1920
    vh = u32.GetSystemMetrics(SM_CYVIRTUALSCREEN) or u32.GetSystemMetrics(SM_CYSCREEN) or 1080
    return vx, vy, vx + vw, vy + vh


def clamp_window_pos(x_px, y_px, w_px, h_px, keep_px=40):
    """确保窗口至少有 keep_px 留在可视桌面内, 防止拖飞或换屏后找不到"""
    vl, vt, vr, vb = virtual_screen_rect()
    min_x = vl - max(0, w_px - keep_px)
    max_x = vr - min(w_px, keep_px)
    min_y = vt
    max_y = vb - min(h_px, keep_px)
    return max(min_x, min(x_px, max_x)), max(min_y, min(y_px, max_y))


def truncate_lines(text, font, max_w, max_lines=2):
    """按像素宽度截断文本为最多 max_lines 行, 超出末尾加省略号"""
    lines, cur = [], ''
    ellipsis_w = font.getlength('…')
    for idx, ch in enumerate(text):
        if font.getlength(cur + ch) > max_w and cur:
            if len(lines) + 1 >= max_lines:
                while cur and font.getlength(cur) + ellipsis_w > max_w:
                    cur = cur[:-1]
                lines.append(cur + '…')
                return lines
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur and len(lines) < max_lines:
        lines.append(cur)
    return lines or ['']


# ================= 底色主题 =================
THEMES = {
    'transparent': {'bg': (0, 0, 0, 0), 'fg': (38, 38, 38, 255),
                    'stroke': (255, 255, 255, 235), 'stroke_w': 2,
                    'border': None, 'name': '透明(深字白边)'},
    'paper': {'bg': (247, 244, 234, 255), 'fg': (56, 54, 50, 255),
              'border': (220, 214, 198, 255), 'name': '米白'},
    'white': {'bg': (255, 255, 255, 255), 'fg': (46, 46, 46, 255),
              'border': (224, 226, 230, 255), 'name': '纯白'},
    'dark': {'bg': (30, 32, 37, 255), 'fg': (206, 208, 212, 255),
             'border': (58, 62, 72, 255), 'name': '夜间'},
}
THEME_ORDER = ['transparent', 'paper', 'white', 'dark']
# 透明底专用: 用户可在托盘菜单里切换文字颜色 / 白边
TEXT_COLORS = {'black': (32, 32, 32, 255), 'white': (255, 255, 255, 255),
               'gray': (150, 150, 150, 255)}
TEXT_COLOR_ORDER = [('black', '黑色'), ('white', '白色'), ('gray', '灰色')]

# ================= 外观参数 =================
MARGIN = 9           # 96dpi 下的内边距 (文字贴边框)
EDGE = 5             # 边缘命中宽度, 用于拖动缩放 (比 MARGIN 小, 免得压到文字)

FONT_CHOICES = [
    ('微软雅黑 (系统默认)', 'msyh.ttc'),
    ('等线', 'Deng.ttf'),
    ('黑体', 'simhei.ttf'),
    ('宋体', 'simsun.ttc'),
    ('楷体', 'simkai.ttf'),
    ('仿宋', 'simfang.ttf'),
    ('思源黑体', 'SourceHanSansSC-Regular.otf'),
    ('Noto Sans SC', 'NotoSansSC-VF.ttf'),
]
FONT_DEFAULT = FONT_CHOICES[0][0]
LINE_GAPS = [1.0, 1.15, 1.3, 1.45, 1.6, 1.85, 2.1]
ROW_CHOICES = [2, 3, 4, 5, 6, 8, 10, 12]

# ================= 界面语言 (中文 / English) =================
# 纯显示层翻译: 只作用于菜单/按钮/自绘文字等 UI 出口, 不触碰排版、锚点与正文。
# 中文模式下 tr() 原样返回, 因此漏译或字典缺项都不会影响中文使用。
_LANG = 'zh'

_I18N_EN = {
    # ---- 托盘菜单 / 快捷键动作名 ----
    '上一页': 'Previous page',
    '下一页': 'Next page',
    '预览当前页图片': 'Preview image',
    '上一章': 'Previous chapter',
    '下一章': 'Next chapter',
    '章节目录...': 'Chapters...',
    '章节目录': 'Chapters',
    '书库...': 'Library...',
    '历史': 'History',
    '底色': 'Theme',
    '字体': 'Font',
    '行距': 'Line spacing',
    '行数': 'Rows',
    '字号': 'Font size',
    '快捷键设置': 'Hotkeys',
    '锁定位置 (不可拖动)': 'Lock position',
    '窗口置顶 (总在最前)': 'Always on top',
    '打开书籍...': 'Open book...',
    '打开书籍': 'Open book',
    '隐藏': 'Hide',
    '显示': 'Show',
    '退出': 'Quit',
    '文字白边 (透明底)': 'Text outline',
    '增加行数': 'More rows',
    '减少行数': 'Fewer rows',
    '恢复默认快捷键...': 'Reset hotkeys...',
    '未设置': 'Not set',
    '老板键 (隐藏/显示)': 'Boss key (hide/show)',
    '上移窗口': 'Move up',
    '下移窗口': 'Move down',
    '左移窗口': 'Move left',
    '右移窗口': 'Move right',
    '字号放大': 'Font larger',
    '字号缩小': 'Font smaller',
    '切换底色': 'Switch theme',
    '锁定/解锁位置': 'Lock/unlock',
    # ---- 动态模板 ----
    '%d 行': '%d rows',
    '当前行数 %d 行': 'Current: %d rows',
    '当前字号 %d px': 'Current: %d px',
    '%.2f 倍': '%.2fx',
    '自定义行距... (当前 %.2f)': 'Custom spacing... (now %.2f)',
    '· 第%d章': '· Ch.%d',
    '⚠文件缺失': '⚠ file missing',
    '第%d章 · 第%d页': 'Ch.%d · p.%d',
    '在读 · ': 'Reading · ',
    '已选 %d 本': '%d selected',
    '第 %d 章 / 共 %d 章': 'Ch.%d / %d',
    '第 %d-%d 章': 'Ch.%d-%d',
    '%d 章': '%d ch.',
    '%s 第 %d-%d 章  (%d章)': '%s Ch.%d-%d (%d)',
    '当前: %s': 'Current: %s',
    # ---- 主题 / 字色 / 字体名 ----
    '透明(深字白边)': 'Transparent',
    '米白': 'Cream',
    '纯白': 'White',
    '夜间': 'Dark',
    '黑色': 'Black',
    '白色': 'White',
    '灰色': 'Gray',
    '微软雅黑 (系统默认)': 'Microsoft YaHei (default)',
    '等线': 'DengXian',
    '黑体': 'SimHei',
    '宋体': 'SimSun',
    '楷体': 'KaiTi',
    '仿宋': 'FangSong',
    '思源黑体': 'Source Han Sans',
    # ---- 书库窗口 ----
    '书库': 'Library',
    '0 本': '0 books',
    '书库暂无书籍 · 右键托盘「打开书籍」添加':
        'No books yet · right-click tray → Open book',
    '！文件缺失 · 点击重定位': '! Missing · click to relocate',
    '单击打开 · 长按卡片多选 · 滚轮翻页':
        'Click to open · long-press to select · wheel to scroll',
    '置顶所选': 'Pin',
    '删除所选': 'Delete',
    '取消': 'Cancel',
    '确认删除?': 'Confirm?',
    '确定': 'OK',
    # ---- 章节窗口 ----
    '0 章': '0 ch.',
    '没有章节': 'No chapters',
    '滚轮 / 拖动 滑动 · 点组名折叠 · 点章节跳转 · Esc 关闭':
        'Wheel/drag to scroll · click group to fold · click chapter to jump · Esc to close',
    # ---- 弹窗 ----
    '暂无阅读记录': 'No history yet',
    '点分组展开/折叠 · 双击章节跳转':
        'Click group to expand · double-click to jump',
    '章号': 'No.',
    '跳转': 'Go',
    '请按下新的组合键…（老板键可用单键 `，Esc 取消）':
        'Press new hotkey... (single ` allowed; Esc to cancel)',
    '请按下新的组合键…（需含 Ctrl/Alt/Shift，Esc 取消）':
        'Press new hotkey... (Ctrl/Alt/Shift required; Esc to cancel)',
    '恢复默认快捷键': 'Reset hotkeys',
    '所有快捷键将恢复为出厂默认值，\n你自定义的按键会被覆盖。':
        'All hotkeys will be restored to defaults.\nYour custom bindings will be overwritten.',
    '恢复默认': 'Reset',
    '设置快捷键 · ': 'Set hotkey · ',
    # ---- 图片预览 ----
    '图片预览': 'Image preview',
    '图片解码失败': 'Image decode failed',
    # ---- 文件对话框 ----
    '书籍': 'Books',
    '全部': 'All files',
    '选择书籍 (EPUB / TXT)': 'Open book (EPUB / TXT)',
}


def set_lang(lang):
    global _LANG
    _LANG = 'en' if lang == 'en' else 'zh'


def get_lang():
    return _LANG


def tr(s):
    """把中文 UI 文案翻成当前语言; 无对应项则原样返回 (中文模式必然原样)。"""
    if _LANG == 'en':
        return _I18N_EN.get(s, s)
    return s


def _fonts_dir():
    return os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts')


def font_file(name):
    """字体名/文件名 -> 实际字体路径, 找不到就回落系统默认"""
    fd = _fonts_dir()
    for label, fn in FONT_CHOICES:
        if name in (label, fn):
            p = os.path.join(fd, fn)
            if os.path.exists(p):
                return p
    for fn in ('msyh.ttc', 'simhei.ttf', 'simsun.ttc',
               'segoeui.ttf', 'arial.ttf'):
        p = os.path.join(fd, fn)
        if os.path.exists(p):
            return p
    return os.path.join(fd, 'msyh.ttc')


_MENU_FONT_FILE = None
_MENU_FONT_CACHE = {}
_UI_HFONT_CACHE = {}


def menu_font_file():
    """系统默认 UI 菜单字体文件 (中文系统多为微软雅黑), 缓存结果"""
    global _MENU_FONT_FILE
    if _MENU_FONT_FILE:
        return _MENU_FONT_FILE
    face = ''
    try:
        ncm = NONCLIENTMETRICSW()
        ncm.cbSize = ctypes.sizeof(NONCLIENTMETRICSW)
        if u32.SystemParametersInfoW(0x0029, ncm.cbSize,
                                     ctypes.byref(ncm), 0):  # SPI_GETNONCLIENTMETRICS
            face = ncm.lfMenuFont.lfFaceName or ''
    except Exception as e:
        log('读取系统菜单字体失败: %r' % e)
    # 仅映射含中文字形的系统字体, 避免英文 Windows 下选到 Segoe UI 导致中文变方块
    mapping = {
        '微软雅黑': 'msyh.ttc', 'Microsoft YaHei': 'msyh.ttc',
        'Microsoft YaHei UI': 'msyh.ttc',
        '等线': 'Deng.ttf', 'DengXian': 'Deng.ttf',
        '宋体': 'simsun.ttc', 'SimSun': 'simsun.ttc',
        '黑体': 'simhei.ttf', 'SimHei': 'simhei.ttf',
    }
    fd = _fonts_dir()
    fn = mapping.get(face)
    if fn and os.path.exists(os.path.join(fd, fn)):
        path = os.path.join(fd, fn)
    else:
        path = os.path.join(fd, 'msyh.ttc')
        for fb in ('msyh.ttc', 'Deng.ttf', 'simhei.ttf', 'simsun.ttc',
                   'segoeui.ttf', 'arial.ttf'):
            cand = os.path.join(fd, fb)
            if os.path.exists(cand):
                path = cand
                break
    _MENU_FONT_FILE = path
    return path


def menu_font(size):
    """给自绘界面用的系统默认字体 (带缓存)"""
    sz = max(8, int(round(size)))
    f = _MENU_FONT_CACHE.get(sz)
    if f is not None:
        return f
    try:
        f = ImageFont.truetype(menu_font_file(), sz)
    except Exception:
        f = ImageFont.load_default()
    _MENU_FONT_CACHE[sz] = f
    return f


def get_ui_hfont(scale=1.0):
    """获取原生控件用的系统 UI HFONT (避免传字面量 17 导致退化成锯齿粗体)"""
    key = round(scale, 2)
    hf = _UI_HFONT_CACHE.get(key)
    if hf:
        return hf
    try:
        ncm = NONCLIENTMETRICSW()
        ncm.cbSize = ctypes.sizeof(NONCLIENTMETRICSW)
        if u32.SystemParametersInfoW(0x0029, ncm.cbSize, ctypes.byref(ncm), 0):
            lf = ncm.lfMessageFont
            lf.lfHeight = -max(12, int(round(13 * scale)))
            hf = g32.CreateFontIndirectW(ctypes.byref(lf))
            if hf:
                _UI_HFONT_CACHE[key] = hf
                return hf
    except Exception as e:
        log('创建系统 UI 字体失败: %r' % e)
    return g32.GetStockObject(17)  # DEFAULT_GUI_FONT


def cleanup_ui_hfonts():
    for hf in list(_UI_HFONT_CACHE.values()):
        try:
            g32.DeleteObject(hf)
        except Exception:
            pass
    _UI_HFONT_CACHE.clear()


# ================= EPUB / TXT 解析 =================
_IMG_EXT = ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp')


def _norm_zip_path(base, rel):
    """拼接并归一化 EPUB 内部路径, 去掉前导斜杠与 ./"""
    rel = html.unescape(rel).split('#', 1)[0].split('?', 1)[0].strip()
    joined = posixpath.join(base, rel) if base else rel
    norm = posixpath.normpath(joined).lstrip('/')
    if norm.startswith('./'):
        norm = norm[2:]
    return norm


class _XHTMLParser(HTMLParser):
    """把 xhtml 抽成块列表: ('text', s) / ('img', 相对src); 跳过 head/style/script"""
    BLOCK = {'p', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'blockquote',
             'tr', 'td', 'section', 'article', 'figcaption', 'pre'}
    SKIP = {'head', 'style', 'script', 'title'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self.buf = []
        self.img_src = None
        self._skip_depth = 0

    def flush(self):
        if self.img_src is not None:
            self.blocks.append(('img', self.img_src))
            self.img_src = None
        text = ''.join(self.buf).strip()
        self.buf = []
        if text:
            self.blocks.append(('text', text))

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SKIP:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        ad = {k.lower(): v for k, v in attrs}
        if tag == 'img' or (tag == 'image' and ('xlink:href' in ad or 'href' in ad)):
            src = ad.get('src') or ad.get('xlink:href') or ad.get('href') or ''
            if src and not src.startswith('data:'):
                self.flush()
                self.img_src = src
        elif tag in self.BLOCK or tag == 'br':
            self.flush()

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if tag in self.BLOCK or tag == 'br' or tag == 'img':
            self.flush()

    def handle_data(self, data):
        if self._skip_depth > 0:
            return
        if data:
            self.buf.append(data)

    def close(self):
        super().close()
        self.flush()


class Book:
    """统一的书籍接口: epub 或 txt。chapters = [(标题, href_or_text)]"""

    def __init__(self, path):
        self.path = path
        self.title = os.path.splitext(os.path.basename(path))[0]
        self.ext = os.path.splitext(path)[1].lower()
        self._zip = None
        self._zip_names = {}        # 精确名 -> 实际名
        self._zip_lower = {}        # 小写名 -> 实际名
        self.chapters = []          # [(title, href_or_text)]
        self.images = OrderedDict()  # (归一化路径, max_w) -> PIL.Image (LRU)
        self.img_cap = 24
        self.cover_href = None       # epub 内嵌封面
        self._covers = {}
        try:
            if self.ext == '.epub':
                self._load_epub()
            else:
                self._load_txt()
        except Exception:
            self.close()
            raise

    # ---- EPUB ----
    def _zipf(self):
        if self._zip is None:
            self._zip = zipfile.ZipFile(self.path, 'r')
            names = self._zip.namelist()
            self._zip_names = {n: n for n in names}
            self._zip_lower = {n.lower(): n for n in names}
        return self._zip

    def _resolve_zip_name(self, name):
        """依次尝试精确匹配、URL 解码匹配、忽略大小写匹配"""
        self._zipf()
        if not name:
            return None
        candidates = [name, unquote(name)]
        for c in candidates:
            if c in self._zip_names:
                return self._zip_names[c]
            cl = c.lower()
            if cl in self._zip_lower:
                return self._zip_lower[cl]
        return None

    def _read_zip(self, name):
        real = self._resolve_zip_name(name)
        if not real:
            raise KeyError(name)
        return self._zipf().read(real)

    def _parse_toc_titles(self, nav_href, ncx_href):
        """解析目录标题映射 (优先 EPUB3 nav.xhtml, 其次 EPUB2 toc.ncx)"""
        toc = {}
        # 1. 先读 EPUB3 nav.xhtml (优先级更高)
        if nav_href:
            try:
                raw = self._read_zip(nav_href).decode('utf-8', 'ignore')
                base = posixpath.dirname(nav_href)
                nav_m = re.search(r'<nav\b[^>]*epub:type=["\'][^"\']*toc[^"\']*["\'][^>]*>(.*?)</nav>',
                                  raw, re.S | re.I)
                block = nav_m.group(1) if nav_m else raw
                for m in re.finditer(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
                                     block, re.S | re.I):
                    href = _norm_zip_path(base, m.group(1))
                    real = self._resolve_zip_name(href) or href
                    ttl = re.sub(r'<[^>]+>', '', m.group(2))
                    ttl = re.sub(r'\s+', ' ', html.unescape(ttl)).strip()
                    if ttl and real not in toc:
                        toc[real] = ttl
            except Exception as e:
                log('解析 NAV 目录失败: %r' % e)
        # 2. 再读 EPUB2 toc.ncx 补全缺失项
        if ncx_href:
            try:
                raw = self._read_zip(ncx_href).decode('utf-8', 'ignore')
                base = posixpath.dirname(ncx_href)
                for m in re.finditer(
                        r'<navPoint\b[^>]*>.*?<text[^>]*>(.*?)</text>.*?<content\b[^>]*src=["\']([^"\']+)["\']',
                        raw, re.S | re.I):
                    ttl = re.sub(r'\s+', ' ', html.unescape(m.group(1))).strip()
                    href = _norm_zip_path(base, m.group(2))
                    real = self._resolve_zip_name(href) or href
                    if ttl and real not in toc:
                        toc[real] = ttl
            except Exception as e:
                log('解析 NCX 目录失败: %r' % e)
        return toc

    def _load_epub(self):
        z = self._zipf()
        container = self._read_zip('META-INF/container.xml').decode('utf-8', 'ignore')
        m = re.search(r'full-path=["\']([^"\']+)["\']', container)
        if not m:
            raise ValueError('container.xml 里找不到 OPF')
        opf_path = _norm_zip_path('', m.group(1))
        opf = self._read_zip(opf_path).decode('utf-8', 'ignore')
        base = posixpath.dirname(opf_path)
        t = re.search(r'<dc:title[^>]*>([^<]+)</dc:title>', opf, re.I)
        if t:
            self.title = html.unescape(t.group(1)).strip() or self.title

        # EPUB2 封面 meta 声明: <meta name="cover" content="cover-img-id"/>
        meta_cover_id = None
        for mm in re.finditer(r'<meta\b[^>]*/?>', opf, re.I):
            tag = mm.group(0)
            if re.search(r'\bname=["\']cover["\']', tag, re.I):
                cm = re.search(r'\bcontent=["\']([^"\']+)["\']', tag, re.I)
                if cm:
                    meta_cover_id = cm.group(1)
                    break

        # id -> href (manifest); 图片只登记到 image_set, 绝不当章节
        idmap = {}
        image_set = set()
        nav_href = None
        ncx_href = None
        for it in re.finditer(r'<item\b[^>]*/?>', opf, re.I):
            tag = it.group(0)
            h = re.search(r'\bhref=["\']([^"\']+)["\']', tag, re.I)
            i = re.search(r'\bid=["\']([^"\']+)["\']', tag, re.I)
            mt = re.search(r'\bmedia-type=["\']([^"\']+)["\']', tag, re.I)
            if not h:
                continue
            href = _norm_zip_path(base, h.group(1))
            iid = i.group(1) if i else ''
            mtype = mt.group(1).lower() if mt else ''
            if iid:
                idmap[iid] = href
            is_img = mtype.startswith('image/') or href.lower().endswith(_IMG_EXT)
            if is_img:
                image_set.add(href.lower())
                if self.cover_href is None and (
                        (meta_cover_id and iid == meta_cover_id)
                        or re.search(r'properties\s*=\s*["\'][^"\']*cover-image', tag, re.I)
                        or re.search(r'\bid\s*=\s*["\'][^"\']*cover', tag, re.I)):
                    self.cover_href = href
            if nav_href is None and re.search(r'properties\s*=\s*["\'][^"\']*\bnav\b', tag, re.I):
                nav_href = href
            if ncx_href is None and (mtype == 'application/x-dtbncx+xml'
                                     or href.lower().endswith('.ncx')):
                ncx_href = href

        # 如果 meta_cover_id 指向图片, 优先采用
        if meta_cover_id and meta_cover_id in idmap:
            cand = idmap[meta_cover_id]
            if cand.lower() in image_set:
                self.cover_href = cand

        toc_titles = self._parse_toc_titles(nav_href, ncx_href)

        # spine 顺序: 只要正文文档(xhtml/html), 图片/样式一律排除
        order = []
        seen = set()
        sp = re.search(r'<spine[^>]*>(.*?)</spine>', opf, re.S | re.I)
        if sp:
            for ir in re.finditer(r'<itemref\b[^>]*/?>', sp.group(1), re.I):
                i = re.search(r'\bidref=["\']([^"\']+)["\']', ir.group(0), re.I)
                if not i or i.group(1) not in idmap:
                    continue
                hr = idmap[i.group(1)]
                low = hr.lower()
                if low in image_set or low.endswith(_IMG_EXT):
                    continue
                if not low.endswith(('.xhtml', '.html', '.htm', '.xml')):
                    continue
                if hr not in seen:
                    seen.add(hr)
                    order.append(hr)
        if not order:  # 兜底: 扫全部 xhtml/html
            order = sorted(n for n in z.namelist()
                           if n.lower().endswith(('.xhtml', '.html', '.htm'))
                           and not n.lower().endswith(('toc.xhtml', 'toc.html', 'nav.xhtml')))
        for h in order:
            real = self._resolve_zip_name(h)
            if not real:
                continue
            ttl = toc_titles.get(real) or toc_titles.get(h) or ''
            if not ttl:
                try:
                    raw = z.read(real).decode('utf-8', 'ignore')
                except KeyError:
                    continue
                m_ttl = (re.search(r'<h[12][^>]*>(.*?)</h[12]>', raw, re.S | re.I)
                         or re.search(r'<title[^>]*>([^<]*)</title>', raw, re.I))
                if m_ttl:
                    ttl = re.sub(r'<[^>]+>', '', m_ttl.group(1))
                    ttl = re.sub(r'\s+', ' ', html.unescape(ttl)).strip()
            if not ttl:
                ttl = '第 %d 节' % (len(self.chapters) + 1)
            self.chapters.append((ttl, real))
        if not self.chapters:
            raise ValueError('EPUB 里没解析到章节')

    def _load_txt(self):
        with open(self.path, 'rb') as f:
            raw = f.read()
        # 先检测 UTF-16 BOM, 避免被 gb18030 误判
        if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
            encs = ('utf-16', 'utf-8-sig', 'gb18030')
        else:
            encs = ('utf-8-sig', 'gb18030', 'big5', 'utf-16')
        for enc in encs:
            try:
                text = raw.decode(enc)
                break
            except (UnicodeDecodeError, UnicodeError):
                continue
        else:
            text = raw.decode('utf-8', 'ignore')
        text = text.replace('\r\n', '\n').replace('\r', '\n')
        pat = re.compile(r'^\s*(第[0-9一二三四五六七八九十百千两零〇]+\s*[章卷节回部]|'
                         r'(序章|楔子|前言|后记|尾声|终章|番外)\s*.*?)[\s。:：,，]?.*$', re.M)
        hits = list(pat.finditer(text))
        if len(hits) >= 3:
            # 保留第一章之前的前言/简介(如果有实质内容)
            pre = text[:hits[0].start()].strip()
            if len(pre) >= 20:
                self.chapters.append(('前言', pre))
            for i, m in enumerate(hits):
                end = hits[i + 1].start() if i + 1 < len(hits) else len(text)
                body = text[m.start():end].rstrip()
                lines = body.split('\n', 1)
                ttl = lines[0].strip()[:40]
                self.chapters.append((ttl, body))
        else:
            self.chapters.append((self.title, text))

    # ---- 块获取 ----
    def chapter_blocks(self, idx):
        ttl, href = self.chapters[idx]
        if self.ext != '.epub':
            body = href  # txt 存的是文本
            blocks = []
            for para in body.split('\n'):
                para = para.strip()
                if para and (not blocks or blocks[-1][1] != para):
                    blocks.append(('text', para))
            return ttl, blocks
        try:
            raw = self._read_zip(href).decode('utf-8', 'ignore')
        except (KeyError, zipfile.BadZipFile, OSError) as e:
            log('读取章节失败 %s: %r' % (href, e))
            return ttl, [('text', '（本章内容读取失败）')]
        p = _XHTMLParser()
        p.feed(raw)
        p.close()
        base = posixpath.dirname(href)
        out = []
        for kind, val in p.blocks:
            if kind == 'text':
                val = re.sub(r'\s+', ' ', val).strip()
                # 抓取站点的 epub 常把章节标题在 h1/p 里各写一遍, 相邻重复只留一条
                if val and not (out and out[-1][0] == 'text' and out[-1][1] == val):
                    out.append(('text', val))
            else:
                tgt = _norm_zip_path(base, val)
                out.append(('img', tgt))
        return ttl, out

    def image(self, name, max_w, cache=True):
        max_w = max(1, int(max_w))
        key = (name, max_w)   # 宽度必须进 key, 否则窗口缩放后拿到旧尺寸图
        if cache and key in self.images:
            self.images.move_to_end(key)
            return self.images[key]
        img = None
        if self.ext == '.epub':
            try:
                data = self._read_zip(name)
                with Image.open(BytesIO(data)) as im:
                    im.load()
                    img = im.convert('RGBA')
            except Exception as e:
                log('图片解码失败 %s: %s' % (name, e))
                img = None
        if img is not None and img.width > max_w:
            nh = max(1, round(img.height * max_w / img.width))
            img = img.resize((max_w, nh), Image.LANCZOS)
        if cache:
            while len(self.images) >= self.img_cap:
                self.images.popitem(last=False)
            self.images[key] = img
        return img

    def cover_image(self, w=48, h=64, custom=None):
        """书库卡片用封面: 仅用 epub 内嵌封面 > 书名占位封"""
        w, h = max(16, int(w)), max(16, int(h))
        key = (w, h, custom or '')
        if key in self._covers:
            return self._covers[key]
        img = None
        if custom and os.path.exists(custom):
            try:
                with Image.open(custom) as im:
                    im.load()
                    img = im.convert('RGB')
            except Exception as e:
                log('自定义封面解码失败: %s' % e)
                img = None
        if img is None and self.cover_href and self.ext == '.epub':
            try:
                data = self._read_zip(self.cover_href)
                with Image.open(BytesIO(data)) as im:
                    im.load()
                    img = im.convert('RGB')
            except Exception as e:
                log('封面解码失败 %s: %s' % (self.cover_href, e))
                img = None
        if img is None:
            img = Image.new('RGB', (240, 320))
            dr = ImageDraw.Draw(img)
            for y in range(320):
                dr.line([(0, y), (240, y)],
                        fill=(34 + y // 16, 44 + y // 12, 62 + y // 9))
            dr.rectangle([10, 10, 229, 309], outline=(90, 108, 136), width=2)
            try:
                f = ImageFont.truetype(font_file(FONT_DEFAULT), 23)
                lines = truncate_lines(self.title, f, 196, max_lines=4)
                for i, ln in enumerate(lines):
                    dr.text((22, 46 + i * 34), ln, font=f, fill=(242, 245, 250))
            except Exception:
                pass
        ratio = max(w / img.width, h / img.height)
        img = img.resize((max(w, round(img.width * ratio)),
                          max(h, round(img.height * ratio))), Image.LANCZOS)
        left, top = (img.width - w) // 2, (img.height - h) // 2
        img = img.crop((left, top, left + w, top + h)).convert('RGBA')
        self._covers[key] = img
        return img

    def close(self):
        if self._zip:
            try:
                self._zip.close()
            except Exception:
                pass
            self._zip = None


# ================= 分页排版 =================
FONT_FILE = os.path.join(_fonts_dir(), 'msyh.ttc')
if not os.path.exists(FONT_FILE):
    FONT_FILE = os.path.join(_fonts_dir(), 'simhei.ttf')

# 中文标点 (不并入西文单词)
CJK_PUNCT = '，。！？；：“”‘’（）《》、…—·～％'
# 避头尾: 不能出现在行首的收尾类标点
NO_LINE_START = '，。、；：！？）》」』】〕”’·…‥％%,.;:!?)]}»'
# 避头尾: 不能出现在行尾的起首类符号
NO_LINE_END = '（《「『【〔“‘([{«'


class Layout:
    """把一章排成若干页 (仅描述, 渲染时再画), 章节缓存带 LRU 上限防内存膨胀"""

    def __init__(self, book, w, h, font_px, margin, line_gap=1.32,
                 font_path=None):
        self.book = book
        self.w, self.h = max(40, int(w)), max(20, int(h))
        self.font_px = max(8, int(font_px))
        self.margin = max(2, int(margin))
        self.line_gap = max(0.9, float(line_gap))
        self.font_path = font_path or FONT_FILE
        self.line_h = max(1, int(round(self.font_px * self.line_gap)))
        self.content_w = max(20, self.w - self.margin * 2)
        self.font = self._font(self.font_px)
        self.title_font = self._font(int(self.font_px * 1.15))
        self._pages = OrderedDict()
        # 每页的"章内字符偏移"锚点: 换排版(改宽度/行数/字号)后仍能回到同一段文字
        self._anchors = OrderedDict()
        self._pages_cap = 16

    def _font(self, px):
        px = max(8, int(px))
        try:
            return ImageFont.truetype(self.font_path, px)
        except Exception:
            try:
                return ImageFont.truetype(FONT_FILE, px)
            except Exception:
                return ImageFont.load_default()

    def invalidate(self):
        self._pages.clear()
        self._anchors.clear()

    def _atoms(self, s, font):
        """切成不可再分的排版单元: 中文单字 / 西文单词 / 单个空格"""
        out, buf = [], ''
        for ch in s:
            if ch in ' \t\xa0':
                if buf:
                    out.append(buf)
                    buf = ''
                out.append(' ')
                continue
            if ord(ch) < 0x2E80 and ch not in CJK_PUNCT:
                buf += ch
                continue
            if buf:
                out.append(buf)
                buf = ''
            out.append(ch)
        if buf:
            out.append(buf)
        # 比整行还宽的单元 (长 URL / 分隔线) 拆成单字, 绝不溢出右边界
        atoms = []
        for a in out:
            if len(a) > 1 and font.getlength(a) > self.content_w:
                atoms.extend(list(a))
            else:
                atoms.append(a)
        return atoms

    def _wrap(self, s, font):
        """按宽度折行 + 中文避头尾: 行首不放收尾标点, 行尾不留起首符号。

        没有避头尾时, 一行刚好排满会把 \"，\" 这类标点挤到下一行开头,
        段落到此结束就变成\"孤零零一个标点占一行\"。
        """
        limit = self.content_w
        lines, cur, cur_w = [], [], 0.0
        for atom in self._atoms(s, font):
            if atom == ' ' and not cur:
                continue                    # 行首不留空格
            w = font.getlength(atom)
            if cur_w + w <= limit or not cur:
                cur.append((atom, w))
                cur_w += w
                continue
            # 断行位置需要避头尾: 把行末的字带到下一行去
            carry = []
            if atom[0] in NO_LINE_START and len(cur) > 1:
                carry.append(cur.pop())     # 收尾标点不占行首 -> 前一个字一起下移
            while len(cur) > 1 and cur[-1][0][-1] in NO_LINE_END:
                carry.insert(0, cur.pop())  # 起首符号不留在行尾
            while len(cur) > 1 and cur[-1][0] == ' ':
                cur.pop()                   # 行尾不留空格
            lines.append(''.join(a for a, _ in cur))
            cur = carry + [(atom, w)]
            cur_w = sum(x[1] for x in cur)
        if cur:
            lines.append(''.join(a for a, _ in cur).rstrip())
        return [ln for ln in lines if ln] or ['']

    def pages(self, idx):
        if idx in self._pages and idx in self._anchors:
            self._pages.move_to_end(idx)
            self._anchors.move_to_end(idx)
            return self._pages[idx]
        ttl, blocks = self.book.chapter_blocks(idx)
        pages = []
        anchors = []          # 与 pages 一一对应: 该页首字的"章内字符偏移"
        cur = []
        page_start = 0        # 当前页首字的偏移
        pos = 0               # 已排入的章内字符数
        y = self.margin
        first = True
        max_body_h = max(1, self.h - self.margin * 2)
        for kind, val in blocks:
            if kind == 'text':
                # 首块较短时视作章标题放大, 超长正文段不误当标题
                is_heading = first and len(val) <= 45
                font = self.title_font if is_heading else self.font
                lh = int(self.line_h * 1.2) if is_heading else self.line_h
                for ln in self._wrap(val, font):
                    if y + lh > self.h - self.margin and cur:
                        pages.append(cur)
                        anchors.append(page_start)
                        cur, y = [], self.margin
                        page_start = pos
                        font = self.font
                        lh = self.line_h
                    if not cur:
                        page_start = pos
                    cur.append(('text', ln, y, font))
                    y += lh
                    pos += len(ln)
                pos += 1                      # 段间隙占一位, 相邻段落不同锚点
                y += int(self.line_h * 0.45)  # 段间距
                first = False
            else:  # 图片
                img = self.book.image(val, self.content_w)
                if img is None:
                    continue
                # 等比塞进 "内容宽 x 可用高", 绝不超过可视内容高度
                avail_h = max(min(self.line_h, max_body_h),
                              max_body_h - int(self.line_h * 0.35))
                k = min(self.content_w / float(max(1, img.width)),
                        avail_h / float(max(1, img.height)), 2.5)
                if abs(k - 1.0) > 0.03:
                    nw = max(1, min(self.content_w, int(round(img.width * k))))
                    nh = max(1, min(max_body_h, int(round(img.height * k))))
                    img = img.resize((nw, nh), Image.LANCZOS)
                if cur:
                    y += int(self.line_h * 0.25)
                if y + img.height > self.h - self.margin and cur:
                    pages.append(cur)
                    anchors.append(page_start)
                    cur, y = [], self.margin
                    page_start = pos
                if not cur:
                    page_start = pos
                cur.append(('img', val, y, img))
                y += img.height + int(self.line_h * 0.25)
                pos += 1
                first = False
        if cur or not pages:
            pages.append(cur)
            anchors.append(page_start)
        while len(self._pages) >= self._pages_cap:
            evicted_idx, _ = self._pages.popitem(last=False)
            self._anchors.pop(evicted_idx, None)
        self._pages[idx] = pages
        self._anchors[idx] = anchors
        return pages

    def page_anchor(self, idx, page_no):
        """该页首字在整章文本里的字符偏移 (用来在换排版后找回同一段文字)"""
        anchors = self._anchors.get(idx)
        if anchors is None:
            self.pages(idx)
            anchors = self._anchors.get(idx) or [0]
        if not anchors:
            return 0
        return anchors[max(0, min(int(page_no), len(anchors) - 1))]

    def page_of_anchor(self, idx, anchor):
        """给出字符偏移, 反查它落在第几页 (取不超过该偏移的最后一页)"""
        anchors = self._anchors.get(idx)
        if anchors is None:
            self.pages(idx)
            anchors = self._anchors.get(idx) or [0]
        if not anchors:
            return 0
        a = max(0, int(anchor))
        i = bisect.bisect_right(anchors, a) - 1
        return max(0, min(i, len(anchors) - 1))

    def page_count(self, idx):
        return len(self.pages(idx))


# ================= GDI 辅助 =================
def blit_rgba(hdc, x, y, img, bg_rgb=(32, 34, 40)):
    """把 RGBA 图预混到不透明底后 BitBlt 到目标 HDC, 严格配对释放 GDI 句柄"""
    if img.mode != 'RGBA':
        img = img.convert('RGBA')
    w, h = img.size
    if w <= 0 or h <= 0:
        return
    base = Image.new('RGBA', (w, h), (*bg_rgb, 255))
    base.alpha_composite(img)
    data = base.tobytes('raw', 'BGRA')
    hdcMem = g32.CreateCompatibleDC(hdc)
    if not hdcMem:
        return
    hbmp = None
    old = None
    try:
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0
        pvbits = ctypes.c_void_p()
        hbmp = g32.CreateDIBSection(hdcMem, ctypes.byref(bmi), 0,
                                    ctypes.byref(pvbits), None, 0)
        if not hbmp or not pvbits:
            return
        ctypes.memmove(pvbits, data, len(data))
        old = g32.SelectObject(hdcMem, hbmp)
        g32.BitBlt(hdc, x, y, w, h, hdcMem, 0, 0, 0x00CC0020)
    finally:
        if old:
            g32.SelectObject(hdcMem, old)
        if hbmp:
            g32.DeleteObject(hbmp)
        g32.DeleteDC(hdcMem)


# ================= 主程序 =================
class App:
    HOTKEYS_DEFAULT = {
        'boss': '`',
        'next': 'ctrl+e',
        'prev': 'ctrl+q',
        'chap_next': 'ctrl+pagedown',
        'chap_prev': 'ctrl+pageup',
        'move_up': 'ctrl+alt+up',
        'move_down': 'ctrl+alt+down',
        'move_left': 'ctrl+alt+left',
        'move_right': 'ctrl+alt+right',
        'font_up': 'ctrl+alt+shift+up',
        'font_down': 'ctrl+alt+shift+down',
        'rows_up': 'ctrl+alt+=',
        'rows_down': 'ctrl+alt+-',
        'theme': 'ctrl+alt+l',
        'lock': 'ctrl+alt+p',
        'chapters': 'ctrl+alt+m',
        'preview': 'ctrl+r',
        'open': 'ctrl+alt+o',
        'quit': 'ctrl+alt+q',
    }
    HK_ORDER = ['boss', 'next', 'prev', 'chap_next', 'chap_prev',
                'move_up', 'move_down', 'move_left',
                'move_right', 'font_up', 'font_down', 'rows_up', 'rows_down',
                'theme', 'lock',
                'chapters', 'preview', 'open', 'quit']
    HK_LABELS = {
        'boss': '老板键 (隐藏/显示)', 'next': '下一页', 'prev': '上一页',
        'chap_next': '下一章', 'chap_prev': '上一章',
        'move_up': '上移窗口', 'move_down': '下移窗口',
        'move_left': '左移窗口', 'move_right': '右移窗口',
        'font_up': '字号放大', 'font_down': '字号缩小',
        'rows_up': '增加行数', 'rows_down': '减少行数',
        'theme': '切换底色', 'lock': '锁定/解锁位置',
        'chapters': '章节目录', 'preview': '预览当前页图片',
        'open': '打开书籍', 'quit': '退出',
    }

    def __init__(self, mutex_handle=None):
        self.scale = dpi_scale()
        self.cfg = self._load_cfg()
        set_lang(self.cfg.get('lang', 'zh'))   # 启动即同步全局语言状态
        self.hwnd = None
        self.hidden = False
        self.dg = None           # 拖动状态 (move / zoom / rows)
        self._geom_anchor = None  # 拖拽期间锁定的字符锚点 (防逐帧漂移)
        self.book = None
        self.layout = None
        self.chap = 0
        self.page = 0
        self.wndproc_ref = None  # 保引用防 GC
        self._cover_cache = {}
        self._hist_items = []
        self._move_dir = None    # 长按加速: 当前方向 (dx, dy)
        self._move_vk = 0        # 长按加速: 当前热键对应的虚拟键码
        self._move_t0 = 0        # 按下起始 tick
        self._move_step = 0      # 当前步长
        self._cur_cursor = IDC_ARROW
        self._save_pending = False
        self._teardown_done = False
        self._lib_win = None
        self._chap_win = None
        self._preview_win = None   # 当前页图片预览窗 (无则 None)
        self._mutex = mutex_handle
        self._tray_icon_owned = False
        self._wnd_icon_owned = None
        self.hk_ids = {}
        self.hk_failed = []
        self.nid = None
        # 复用分层窗口 DIB 缓存, 避免拖拽/翻页高频创建销毁 GDI 对象
        self._dib_dc = None
        self._dib_bmp = None
        self._dib_old = None
        self._dib_bits = None
        self._dib_size = (0, 0)
        self._alpha_white = None  # 缓存 (W, H) 白色 L 通道用于预乘加速
        self._hint_font_cache = {}
        fp, lh, m, W, H = self.metrics()
        self.W, self.H = W, H

    # ---- 配置 ----
    def _load_cfg(self):
        d = {'x': 60, 'y': 60, 'font': 16, 'cols': 24, 'rows': 3,
             'line_gap': 1.35, 'font_family': FONT_DEFAULT, 'theme': 'paper',
             'locked': False, 'show_pageno': True, 'ontop': True,
             'text_color': 'black', 'stroke_on': True,
             'hotkeys': dict(self.HOTKEYS_DEFAULT), 'books': {},
             'library': {}, 'history': [], 'lang': 'zh'}
        raw = {}
        if os.path.exists(CFG_FILE):
            try:
                with open(CFG_FILE, encoding='utf-8') as f:
                    raw = json.load(f)
            except Exception as e:
                log('配置文件读取失败, 已备份并使用默认配置: %r' % e)
                try:
                    shutil.copy2(CFG_FILE, CFG_FILE + '.bak')
                except Exception:
                    pass
        if isinstance(raw, dict):
            # 老配置迁移: 只有 w/h, 按当前字号折算成 每行字数 / 行数
            if 'cols' not in raw and raw.get('w'):
                try:
                    raw['cols'] = max(8, min(80, round(
                        (float(raw['w']) - MARGIN * 2) / max(8.0, float(raw.get('font', 15))))))
                except Exception:
                    pass
            d.update(raw)
        hk = d.get('hotkeys')
        d['hotkeys'] = {**self.HOTKEYS_DEFAULT, **(hk if isinstance(hk, dict) else {})}
        try:
            xv, yv = float(d.get('x', 60)), float(d.get('y', 60))
            lg = float(d.get('line_gap', 1.35))
            d['x'] = xv if math.isfinite(xv) else 60.0
            d['y'] = yv if math.isfinite(yv) else 60.0
            d['rows'] = max(1, min(40, int(d.get('rows', 3))))
            d['cols'] = max(8, min(80, int(d.get('cols', 24))))
            d['font'] = max(8, min(48, int(d.get('font', 16))))
            d['line_gap'] = max(0.9, min(2.6, lg if math.isfinite(lg) else 1.35))
        except Exception:
            d.update({'x': 60.0, 'y': 60.0, 'rows': 3, 'cols': 24, 'font': 16, 'line_gap': 1.35})
        if not isinstance(d.get('font_family'), str) or not d['font_family']:
            d['font_family'] = FONT_DEFAULT
        if d.get('theme') not in THEMES:
            d['theme'] = 'paper'
        books = d.get('books') if isinstance(d.get('books'), dict) else {}
        d['books'] = {k: v for k, v in books.items() if isinstance(k, str) and isinstance(v, dict)}
        # 老配置只有 books(进度), 自动升级成书库 + 历史
        raw_lib = d.get('library') if isinstance(d.get('library'), dict) else {}
        lib = {k: v for k, v in raw_lib.items() if isinstance(k, str) and isinstance(v, dict)}
        for p in d['books']:
            if p not in lib:
                lib[p] = {'title': os.path.splitext(os.path.basename(p))[0],
                          'cover': '', 'added': 0}
        d['library'] = lib
        hist = d.get('history') if isinstance(d.get('history'), list) else []
        hist = [p for p in hist if p in lib][:30]
        last = d.get('last_book')
        if last and last in lib and last not in hist:
            hist.insert(0, last)
        d['history'] = hist
        if d.get('text_color') not in dict(TEXT_COLOR_ORDER):
            d['text_color'] = 'black'
        d['stroke_on'] = bool(d.get('stroke_on', True))
        d['ontop'] = bool(d.get('ontop', True))
        if d.get('lang') not in ('zh', 'en'):
            d['lang'] = 'zh'
        return d

    def save_cfg(self):
        """原子写入配置 (先写临时文件再替换), 防止异常中断损坏 JSON"""
        self._save_pending = False
        if self.hwnd:
            u32.KillTimer(self.hwnd, SAVE_TIMER_ID)
        tmp = CFG_FILE + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, CFG_FILE)
        except Exception as e:
            log('保存配置失败: ' + str(e))
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass

    def schedule_save(self, delay_ms=800):
        """高频翻页时防抖落盘, 减少磁盘 IO 抖动"""
        self._save_pending = True
        if self.hwnd:
            u32.SetTimer(self.hwnd, SAVE_TIMER_ID, delay_ms, None)
        else:
            self.save_cfg()

    # ---- 尺寸/排版 ----
    def metrics(self):
        """由 字号/每行字数/行数/行距 推出 像素字号、行高、边距、窗口宽高"""
        s = self.scale
        fp = max(8, int(round(self.cfg['font'] * s)))
        lh = max(1, int(round(fp * self.cfg['line_gap'])))
        m = max(4, int(round(MARGIN * s)))
        W = max(80, int(self.cfg['cols'] * fp + m * 2))
        H = max(24, int(lh * int(self.cfg['rows']) + m * 2))
        return fp, lh, m, W, H

    def rebuild_layout(self, keep_page=True, anchor=None):
        """按当前配置重建排版; 尺寸变化后必须调用

        关键: 页码是"第几页", 排版一变就指向别的内容了。所以改用"当前页首字的
        章内字符偏移"来定位, 重建后按这个偏移找回对应的页, 这样拖动改宽度/行数/
        字号时阅读位置不会被甩走。anchor 由调用方传进来可避免逐帧累积漂移。
        """
        fp, lh, m, W, H = self.metrics()
        self.W, self.H = W, H
        if not self.book:
            self.layout = None
            return
        old_page = self.page
        if anchor is None and keep_page and self.layout is not None:
            try:
                anchor = self.layout.page_anchor(self.chap, old_page)
            except Exception:
                anchor = None
        self.layout = Layout(self.book, W, H, fp, m, self.cfg['line_gap'],
                             font_file(self.cfg['font_family']))
        if anchor is not None and keep_page:
            self.page = self.layout.page_of_anchor(self.chap, anchor)
        else:
            total = self.layout.page_count(self.chap)
            self.page = max(0, min(old_page if keep_page else 0, total - 1))

    def apply_geometry(self):
        """尺寸变了 -> 重建排版并立刻重绘/重定位 (位置尺寸都由分层窗口自己设)

        _geom_anchor 记住"改排版之前读者停在哪", 连续改(拖拽/连按字号)一直用它,
        所以不会每帧重算页首而一页页往前漂; 翻页或跳章时才在 page_step/goto 里重置。
        """
        if self._geom_anchor is None and self.book and self.layout is not None:
            try:
                self._geom_anchor = self.layout.page_anchor(self.chap, self.page)
            except Exception:
                self._geom_anchor = None
        self.rebuild_layout(anchor=self._geom_anchor)
        self._clamp_pos()
        self.refresh()
        # 排版变了页码含义也变了, 顺手把当前字符锚点写回, 免得下次用旧页码
        if self.book:
            self.save_progress()

    def line_h_px(self):
        s = self.scale
        return max(1, int(round(int(round(self.cfg['font'] * s)) *
                                self.cfg['line_gap'])))

    def _clamp_pos(self):
        px, py = int(round(self.cfg['x'] * self.scale)), int(round(self.cfg['y'] * self.scale))
        cx, cy = clamp_window_pos(px, py, self.W, self.H)
        if cx != px or cy != py:
            self.cfg['x'] = cx / self.scale
            self.cfg['y'] = cy / self.scale

    def move_by(self, dx_px, dy_px, save=True):
        """移动窗口: 只改 cfg 坐标并夹紧到可视屏幕内, 交给 UpdateLayeredWindow 定位"""
        nx = float(self.cfg['x']) * self.scale + dx_px
        ny = float(self.cfg['y']) * self.scale + dy_px
        cx, cy = clamp_window_pos(int(round(nx)), int(round(ny)), self.W, self.H)
        self.cfg['x'] = cx / self.scale
        self.cfg['y'] = cy / self.scale
        if save:
            self.save_cfg()
        self.refresh()

    # ---- 键盘长按加速移动 ----
    def _move_begin(self, name):
        """按下方向键: 立即走一小步, 起 40fps 定时器做顺滑长按加速"""
        d = {'up': (0, -1), 'down': (0, 1),
             'left': (-1, 0), 'right': (1, 0)}[name[5:]]
        self._move_dir = d
        fallback_vk = (VK_UP if d[1] < 0 else VK_DOWN if d[1] > 0 else
                       VK_LEFT if d[0] < 0 else VK_RIGHT)
        try:
            _, self._move_vk = parse_hotkey(self.cfg['hotkeys'].get(name, ''))
        except Exception:
            self._move_vk = fallback_vk
        self._move_t0 = k32.GetTickCount()
        self._move_step = 3
        self.move_by(d[0] * self._move_step * self.scale,
                     d[1] * self._move_step * self.scale, save=False)
        u32.SetTimer(self.hwnd, MOVE_TIMER_ID, 25, None)

    def _move_tick(self):
        """定时器回调: 键还按着就平滑加速移动, 松开即停"""
        if not self._move_dir:
            return
        vk = self._move_vk or (VK_UP if self._move_dir[1] < 0 else
                               VK_DOWN if self._move_dir[1] > 0 else
                               VK_LEFT if self._move_dir[0] < 0 else VK_RIGHT)
        if not (u32.GetAsyncKeyState(vk) & 0x8000):
            self._move_end()
            return
        held = (k32.GetTickCount() - self._move_t0) & 0xFFFFFFFF
        if held < 180:
            return  # 轻点缓冲期, 避免单次按键多走一步
        # 平滑二次加速曲线: 3px -> 最高约 40px/步
        t = min(1.0, (held - 180) / 1100.0)
        self._move_step = 3 + int(round(37 * (t * t)))
        dx, dy = self._move_dir
        self.move_by(dx * self._move_step * self.scale,
                     dy * self._move_step * self.scale, save=False)

    def _move_end(self):
        if self.hwnd:
            u32.KillTimer(self.hwnd, MOVE_TIMER_ID)
        if self._move_dir:
            self._move_dir = None
            self.save_cfg()   # 长按过程不写盘, 松开时落一次

    # ---- 分层窗口 DIB 缓存 ----
    def _ensure_dib(self, w, h):
        if self._dib_dc and self._dib_bmp and self._dib_size == (w, h):
            return True
        self._release_dib()
        hdcScreen = u32.GetDC(None)
        if not hdcScreen:
            return False
        try:
            hdcMem = g32.CreateCompatibleDC(hdcScreen)
        finally:
            u32.ReleaseDC(None, hdcScreen)
        if not hdcMem:
            return False
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0
        pvbits = ctypes.c_void_p()
        hbmp = g32.CreateDIBSection(hdcMem, ctypes.byref(bmi), 0,
                                    ctypes.byref(pvbits), None, 0)
        if not hbmp or not pvbits:
            g32.DeleteDC(hdcMem)
            return False
        old = g32.SelectObject(hdcMem, hbmp)
        self._dib_dc = hdcMem
        self._dib_bmp = hbmp
        self._dib_old = old
        self._dib_bits = pvbits
        self._dib_size = (w, h)
        self._alpha_white = Image.new('L', (w, h), 255)
        return True

    def _release_dib(self):
        if self._dib_dc:
            if self._dib_old:
                g32.SelectObject(self._dib_dc, self._dib_old)
            if self._dib_bmp:
                g32.DeleteObject(self._dib_bmp)
            g32.DeleteDC(self._dib_dc)
        self._dib_dc = None
        self._dib_bmp = None
        self._dib_old = None
        self._dib_bits = None
        self._dib_size = (0, 0)
        self._alpha_white = None

    # ---- 窗口 ----
    def run(self):
        self.hinst = k32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.style = CS_DBLCLKS
        wc.lpfnWndProc = WNDPROC(self._wndproc)
        self.wndproc_ref = wc.lpfnWndProc
        wc.hInstance = self.hinst
        wc.lpszClassName = 'PeekReadWnd'
        wc.hCursor = u32.LoadCursorW(None, IDC_ARROW)
        if os.path.exists(ICO_FILE):
            ico = u32.LoadImageW(None, ICO_FILE, 1, 0, 0,
                                 0x10 | 0x40)    # LR_LOADFROMFILE | LR_DEFAULTSIZE
            if ico:
                wc.hIcon = ico
                wc.hIconSm = ico
                self._wnd_icon_owned = ico
        if not u32.RegisterClassExW(ctypes.byref(wc)):
            raise OSError('RegisterClass 失败: err=%d' % ctypes.get_last_error())

        s = self.scale
        fp, lh, m, W, H = self.metrics()
        self.W, self.H = W, H
        self._clamp_pos()
        x, y = int(round(self.cfg['x'] * s)), int(round(self.cfg['y'] * s))
        self.hwnd = u32.CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOOLWINDOW
            | (WS_EX_TOPMOST if self.cfg.get('ontop', True) else 0),
            'PeekReadWnd', APP_NAME, WS_POPUP | WS_VISIBLE,
            x, y, W, H, None, None, self.hinst, None)
        if not self.hwnd:
            raise OSError('CreateWindow 失败: err=%d' % ctypes.get_last_error())
        self._add_tray()
        self._register_hotkeys()
        # 先画占位, 让窗口立刻可见; 大书解析放到消息循环里做(避免"未响应")
        self.refresh()
        u32.PostMessageW(self.hwnd, WM_LOAD, 0, 0)
        msg = MSG()
        while True:
            r = u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if r is None or r <= 0:
                break
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))

    def _register_hotkeys(self):
        self.hk_ids = {}
        self.hk_failed = []
        for i, name in enumerate(self.HK_ORDER):
            spec = self.cfg['hotkeys'].get(name)
            if not spec:
                continue
            try:
                mods, vk = parse_hotkey(spec)
            except Exception as e:
                log('热键解析失败 %s=%s: %s' % (name, spec, e))
                continue
            if u32.RegisterHotKey(self.hwnd, i + 1, mods | MOD_NOREPEAT, vk):
                self.hk_ids[i + 1] = name
            else:
                err = ctypes.get_last_error()
                self.hk_failed.append((name, spec, err))
                log('热键注册失败 %s=%s err=%d (1409=已被其他程序占用)'
                    % (name, spec, err))
        if self.hk_failed:
            names = ', '.join(pretty_hotkey(s) for _, s, _ in self.hk_failed)
            self.notify('以下热键被其他程序占用，未能生效：\n' + names +
                        '\n可在托盘「快捷键设置」里修改')

    def _add_tray(self):
        nid = NIF_DATA()
        nid.cbSize = ctypes.sizeof(NIF_DATA)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAY
        nid.szTip = APP_NAME
        if os.path.exists(ICO_FILE):
            ico = u32.LoadImageW(None, ICO_FILE, 1, 0, 0, 0x10)
            if ico:
                nid.hIcon = ico
                self._tray_icon_owned = True
            else:
                nid.hIcon = u32.LoadIconW(None, 32512)
        else:
            nid.hIcon = u32.LoadIconW(None, 32512)
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        self.nid = nid

    def show_chapter_menu(self):
        """打开章节列表窗口 (10 行窗口, 滚轮/拖动上下滑, 单击跳转)"""
        self._cancel_active_gestures()
        if not self.book:
            log('章节: 还没有打开书籍')
            return
        win = getattr(self, '_chap_win', None)
        if win and win.hwnd and u32.IsWindow(win.hwnd):
            win._foreground()
            return
        try:
            win = ChapterWindow(self)
            self._chap_win = win
            try:
                win.show()
            finally:
                if self._chap_win is win:
                    self._chap_win = None
        except Exception as e:
            log('打开章节窗口失败: %r' % e)

    def _hk_hint(self, name):
        spec = self.cfg['hotkeys'].get(name)
        return pretty_hotkey(spec) if spec else ''

    def _menu(self):
        self._cancel_active_gestures()
        m = u32.CreatePopupMenu()
        if not m:
            return
        try:
            def add(h, mid, label, checked=False, enabled=True):
                flags = MF_STRING
                if checked:
                    flags |= MF_CHECKED
                if not enabled:
                    flags |= MF_GRAYED
                u32.AppendMenuW(h, flags, mid, label)

            def add_sep(h):
                u32.AppendMenuW(h, MF_SEPARATOR, 0, None)

            def add_sub(h, label, builder, enabled=True):
                sm = builder()
                if not sm:
                    return
                if not u32.AppendMenuW(h, MF_POPUP | (0 if enabled else MF_GRAYED), sm, label):
                    u32.DestroyMenu(sm)

            def build_theme():
                sm = u32.CreatePopupMenu()
                for i, key in enumerate(THEME_ORDER):
                    add(sm, 310 + i, tr(THEMES[key]['name']),
                        checked=(self.cfg['theme'] == key))
                add_sep(sm)
                add(sm, 380, tr('文字白边 (透明底)'),
                    checked=bool(self.cfg.get('stroke_on', True)))
                for i, (key, label) in enumerate(TEXT_COLOR_ORDER):
                    txt = tr(label) if _LANG == 'en' else label + '字'
                    add(sm, 381 + i, txt,
                        checked=(self.cfg.get('text_color') == key))
                return sm

            def build_font():
                sm = u32.CreatePopupMenu()
                for i, (label, fn) in enumerate(FONT_CHOICES):
                    ok = os.path.exists(os.path.join(_fonts_dir(), fn))
                    add(sm, 320 + i, tr(label),
                        checked=(self.cfg['font_family'] == label), enabled=ok)
                return sm

            def build_gap():
                sm = u32.CreatePopupMenu()
                cur = float(self.cfg['line_gap'])
                for i, g in enumerate(LINE_GAPS):
                    add(sm, 330 + i, tr('%.2f 倍') % g,
                        checked=abs(cur - g) < 0.01)
                add_sep(sm)
                add(sm, 339, tr('自定义行距... (当前 %.2f)') % cur)
                return sm

            def build_rows():
                sm = u32.CreatePopupMenu()
                add(sm, 348, tr('增加行数') + '\t' + self._hk_hint('rows_up'))
                add(sm, 349, tr('减少行数') + '\t' + self._hk_hint('rows_down'))
                add_sep(sm)
                for i, r in enumerate(ROW_CHOICES):
                    add(sm, 340 + i, tr('%d 行') % r,
                        checked=(int(self.cfg['rows']) == r))
                add_sep(sm)
                add(sm, 350, tr('当前行数 %d 行') % int(self.cfg['rows']),
                    enabled=False)
                return sm

            def build_font_size():
                sm = u32.CreatePopupMenu()
                add(sm, 351, tr('放大') + '\t' + self._hk_hint('font_up'))
                add(sm, 352, tr('缩小') + '\t' + self._hk_hint('font_down'))
                add_sep(sm)
                add(sm, 353, tr('当前字号 %d px') % self.cfg['font'],
                    enabled=False)
                return sm

            def build_hotkeys():
                sm = u32.CreatePopupMenu()
                for i, name in enumerate(self.HK_ORDER):
                    spec = self.cfg['hotkeys'].get(name)
                    label = '%s\t%s' % (tr(self.HK_LABELS.get(name, name)),
                                        pretty_hotkey(spec) if spec else tr('未设置'))
                    add(sm, 390 + i, label)
                add_sep(sm)
                add(sm, 389, tr('恢复默认快捷键...'))
                return sm

            def build_lang():
                sm = u32.CreatePopupMenu()
                add(sm, 700, '中文', checked=(_LANG == 'zh'))
                add(sm, 701, 'English', checked=(_LANG == 'en'))
                return sm

            def build_history():
                sm = u32.CreatePopupMenu()
                lib = self.cfg.get('library', {})
                self._hist_items = list(self.cfg.get('history', []))[:25]
                if not self._hist_items:
                    add(sm, 699, tr('暂无阅读记录'), enabled=False)
                for i, p in enumerate(self._hist_items):
                    e = lib.get(p, {})
                    title = (e.get('title') or os.path.splitext(
                        os.path.basename(p))[0]).replace('&', '&&')
                    prog = self.cfg.get('books', {}).get(p, {})
                    label = '%d. %s' % (i + 1, title[:24])
                    if not os.path.exists(p):
                        label += '  ' + tr('⚠文件缺失')
                    elif 'chap' in prog:
                        label += '  ' + tr('· 第%d章') % (int(prog['chap']) + 1)
                    add(sm, 600 + i, label)
                return sm

            has = bool(self.book)
            add(m, 201, tr('上一页') + '\t' + self._hk_hint('prev'), enabled=has)
            add(m, 202, tr('下一页') + '\t' + self._hk_hint('next'), enabled=has)
            add(m, 208, tr('预览当前页图片') + '\t' + self._hk_hint('preview'),
                enabled=has)
            add_sep(m)
            add(m, 203, tr('上一章') + '\t' + self._hk_hint('chap_prev'), enabled=has)
            add(m, 204, tr('下一章') + '\t' + self._hk_hint('chap_next'), enabled=has)
            add(m, 207, tr('章节目录...') + '\t' + self._hk_hint('chapters'),
                enabled=has)
            add_sep(m)
            add(m, 206, tr('书库...'))
            add_sub(m, tr('历史'), build_history)
            add_sep(m)
            add_sub(m, tr('底色'), build_theme)
            add_sub(m, tr('字体'), build_font)
            add_sub(m, tr('行距'), build_gap)
            add_sub(m, tr('行数'), build_rows)
            add_sub(m, tr('字号'), build_font_size)
            add_sep(m)
            add_sub(m, tr('快捷键设置'), build_hotkeys, enabled=True)
            add_sub(m, 'Language', build_lang)
            add_sep(m)
            add(m, 360, tr('锁定位置 (不可拖动)') + '\t' + self._hk_hint('lock'),
                checked=bool(self.cfg.get('locked')))
            add(m, 361, tr('窗口置顶 (总在最前)'),
                checked=bool(self.cfg.get('ontop', True)))
            add(m, 371, tr('打开书籍...') + '\t' + self._hk_hint('open'))
            add_sep(m)
            boss_h = self._hk_hint('boss')
            add(m, 373, (tr('显示') if self.hidden else tr('隐藏')) + '\t' + boss_h)
            add(m, 374, tr('退出') + '\t' + self._hk_hint('quit'))
            pt = POINT()
            u32.GetCursorPos(ctypes.byref(pt))
            u32.SetForegroundWindow(self.hwnd)
            u32.TrackPopupMenu(m, TPM_RIGHTBUTTON, pt.x, pt.y, 0, self.hwnd, None)
            # Win32 官方规范: 托盘弹出菜单结束后投递空消息确保菜单及时消隐
            u32.PostMessageW(self.hwnd, 0, 0, 0)
        finally:
            u32.DestroyMenu(m)

    # ---- 书籍 ----
    def _autopen(self):
        last = self.cfg.get('last_book')
        if last and os.path.exists(last):
            try:
                self.open_book(last)
                return
            except Exception as e:
                log('自动打开失败: ' + str(e))
        self.notify(APP_NAME + ' 已启动\n右键托盘图标打开书籍')

    def register_book(self, path, title='', cover=None):
        """打开过的书进书库, 并置顶到历史列表"""
        lib = self.cfg.setdefault('library', {})
        e = lib.setdefault(path, {'title': os.path.splitext(os.path.basename(path))[0],
                                  'cover': '', 'added': 0})
        if title:
            e['title'] = title
        if cover:
            e['cover'] = cover
        if not e.get('added'):
            e['added'] = time.time()
        hist = [p for p in self.cfg.get('history', []) if p != path]
        hist.insert(0, path)
        self.cfg['history'] = hist[:30]

    def open_book(self, path):
        self.close_preview()
        new_book = Book(path)
        old_book = self.book
        if old_book is not None:
            try:
                old_book.close()
            except Exception:
                pass
        raw_prog = self.cfg['books'].get(path)
        prog = raw_prog if isinstance(raw_prog, dict) else {}
        self.book = new_book
        self.layout = None          # 旧书的排版不能用来算新书的锚点
        self._geom_anchor = None
        try:
            chap_v = int(prog.get('chap', 0))
        except Exception:
            chap_v = 0
        try:
            page_v = int(prog.get('page', 0))
        except Exception:
            page_v = 0
        self.chap = max(0, min(chap_v, len(self.book.chapters) - 1))
        self.page = max(0, page_v)
        saved_anchor = prog.get('anchor')
        self.rebuild_layout()
        if saved_anchor is not None:
            try:
                # 继续用存下来的字符位置当锚点: 之后拖窗口也不会退回"页首"而少读几行
                self._geom_anchor = int(saved_anchor)
                self.page = self.layout.page_of_anchor(self.chap, self._geom_anchor)
            except Exception:
                self._geom_anchor = None
        self.cfg['last_book'] = path
        self.register_book(path, self.book.title)
        self.save_cfg()
        self.refresh()
        self.notify('%s\n%d 章' % (self.book.title[:28], len(self.book.chapters)))

    def save_progress(self, immediate=False):
        if self.book:
            rec = {'chap': self.chap, 'page': self.page}
            anchor = self._geom_anchor
            if anchor is None and self.layout is not None:
                try:
                    # anchor = 读者所在位置的章内字符偏移; 页码会随排版漂移, 它不会
                    anchor = int(self.layout.page_anchor(self.chap, self.page))
                except Exception:
                    anchor = None
            if anchor is not None:
                rec['anchor'] = int(anchor)
            self.cfg['books'][self.book.path] = rec
            e = self.cfg.get('library', {}).get(self.book.path)
            if e is not None:
                e['last'] = dict(rec)
        if immediate:
            self.save_cfg()
        else:
            self.schedule_save()

    # ---- 书库: 打开 / 置顶 / 移除 / 重新定位 ----
    def open_library(self):
        """打开书库自绘窗口 (防止重复创建多个实例)"""
        self._cancel_active_gestures()
        if self._lib_win and self._lib_win.hwnd and u32.IsWindow(self._lib_win.hwnd):
            self._lib_win._foreground()
            return
        try:
            win = LibraryWindow(self)
            self._lib_win = win
            try:
                win.show()
            finally:
                if self._lib_win is win:
                    self._lib_win = None
        except Exception as e:
            log('打开书库窗口失败: %r' % e)
            self.notify('打开书库失败: %s' % e)

    def _open_lib(self, path):
        """从书库/历史打开; 文件不在则弹 移除/重新定位 选择框"""
        if os.path.exists(path):
            try:
                self.open_book(path)
            except Exception as e:
                log('打开失败: %r' % e)
                self.notify('打开失败: %s' % e)
            return
        title = self.cfg.get('library', {}).get(path, {}).get('title') or \
            os.path.splitext(os.path.basename(path))[0]
        hint = ('找不到这本书的文件:\n'
                + str(title)[:22] + '\n'
                + str(path)[:46])
        choice = MiniDialog.confirm(
            self.hwnd, '文件位置已变化', hint,
            [(1, '重新定位'), (2, '移除记录'), (3, '取消')],
            scale=self.scale)
        if choice == 1:
            self.relocate_book(path)
        elif choice == 2:
            self.remove_book(path)

    def relocate_book(self, old):
        """重新选文件并迁移全部记录(进度/置顶/历史)到新路径"""
        new = self.file_dialog('书籍\0*.epub;*.txt\0全部\0*.*\0',
                               '为「%s」重新定位' %
                               str(os.path.splitext(os.path.basename(old))[0])[:20])
        if not new or new == old:
            return
        cfg = self.cfg
        lib = cfg.setdefault('library', {})
        entry = lib.pop(old, None) or {}
        lib[new] = entry
        prog = cfg.setdefault('books', {}).pop(old, None)
        if prog is not None:
            cfg['books'][new] = prog
        hist = []
        for p in cfg.get('history', []):
            np = new if p == old else p
            if np not in hist:
                hist.append(np)
        cfg['history'] = hist
        if cfg.get('last_book') == old:
            cfg['last_book'] = new
        for k in [k for k in self._cover_cache if k[0] == old]:
            self._cover_cache.pop(k, None)
        self.save_cfg()
        try:
            self.open_book(new)
            self.notify('已重新定位到新文件')
        except Exception as e:
            log('重新定位打开失败: %r' % e)
            self.notify('打开失败: %s' % e)

    def remove_book(self, path, notify=True):
        """清空该书全部记录: 书库 / 历史 / 进度 / 封面缓存"""
        cfg = self.cfg
        cfg.setdefault('library', {}).pop(path, None)
        cfg['history'] = [p for p in cfg.get('history', []) if p != path]
        cfg.setdefault('books', {}).pop(path, None)
        for k in [k for k in self._cover_cache if k[0] == path]:
            self._cover_cache.pop(k, None)
        if cfg.get('last_book') == path:
            cfg['last_book'] = None
        if self.book and self.book.path == path:
            self.close_preview()
            try:
                self.book.close()
            except Exception:
                pass
            self.book = None
            self.layout = None
            self._geom_anchor = None
            self.chap = self.page = 0
        self.save_cfg()
        self.refresh()
        if notify:
            self.notify('已从书库移除并清空记录')

    def goto(self, chap, page):
        if not self.book or not self.layout:
            return
        self.close_preview()          # 换页/换章后原图已不是"当前这张", 关掉预览
        self.chap = max(0, min(chap, len(self.book.chapters) - 1))
        self.page = max(0, min(page, self.layout.page_count(self.chap) - 1))
        self._geom_anchor = None     # 跳页后以新页首为准
        self.save_progress()
        self.refresh()

    def goto_chapter(self, idx):
        if not self.book:
            return
        self.goto(max(0, min(idx, len(self.book.chapters) - 1)), 0)

    def chap_step(self, d):
        if not self.book:
            return
        self.goto_chapter(self.chap + d)

    def page_step(self, d):
        if not self.book or not self.layout:
            return
        self.close_preview()          # 翻页即离开这张图, 预览同步关闭, 避免看到过期图片
        p = self.page + d
        if p < 0:
            if self.chap > 0:
                self.goto(self.chap - 1, self.layout.page_count(self.chap - 1) - 1)
            return
        if p >= self.layout.page_count(self.chap):
            if self.chap + 1 < len(self.book.chapters):
                self.goto(self.chap + 1, 0)
            return
        self.page = p
        self._geom_anchor = None     # 翻页后以新页首为准
        self.save_progress()
        self.refresh()

    # ---- 图片预览 (只预览"此刻翻到的这一页"里的图, 不误触发) ----
    def current_page_image_name(self):
        """返回当前显示页里面积最大的那张图片名; 没有图片则 None。

        只读 self.chap / self.page 指向的这一页的排版块 —— 所以按快捷键时
        弹出来的永远是"读者正看着的那一张", 不会串到上一页或别的章节。
        """
        if not (self.book and self.layout):
            return None
        try:
            pages = self.layout.pages(self.chap)
            if not pages:
                return None
            pg = pages[min(self.page, len(pages) - 1)]
        except Exception as e:
            log('取当前页图片失败: %r' % e)
            return None
        best, best_area = None, 0
        for it in pg:
            if it[0] == 'img' and it[1] and it[3] is not None:
                area = max(1, it[3].width) * max(1, it[3].height)
                if area > best_area:
                    best, best_area = it[1], area
        return best

    def toggle_preview(self):
        """预览热键: 当前页有图 -> 弹出大图; 已弹出 -> 关闭; 无图 -> 什么都不做"""
        w = getattr(self, '_preview_win', None)
        if w is not None and getattr(w, 'hwnd', None) and u32.IsWindow(w.hwnd):
            w.close()
            self._preview_win = None
            return
        self._preview_win = None
        if self._lib_win or self._chap_win:
            return                    # 书库/目录弹窗打开时不叠加预览
        name = self.current_page_image_name()
        if not name:
            self.notify('当前页没有图片可预览')
            return
        try:
            win = ImagePreviewWindow(self, name)
            win.show()
            self._preview_win = win
        except Exception as e:
            log('打开图片预览失败: %r' % e)
            self._preview_win = None
            self.notify('图片预览打开失败: %s' % e)

    def close_preview(self):
        w = getattr(self, '_preview_win', None)
        self._preview_win = None
        if w is not None:
            try:
                w.close()
            except Exception:
                pass

    # ---- 渲染 ----
    def _hint_font(self, px):
        key = (self.cfg['font_family'], px)
        f = self._hint_font_cache.get(key)
        if f is None:
            try:
                f = ImageFont.truetype(font_file(self.cfg['font_family']), px)
            except Exception:
                f = ImageFont.load_default()
            self._hint_font_cache[key] = f
        return f

    def render_page(self):
        """返回 RGBA PIL 页面图 (非透明底带微圆角与柔和细边)"""
        th = THEMES[self.cfg['theme']]
        fg, stroke, sw = th['fg'], th.get('stroke'), th.get('stroke_w', 0)
        is_transparent = (self.cfg['theme'] == 'transparent')
        if is_transparent:
            fg = TEXT_COLORS.get(self.cfg.get('text_color'), th['fg'])
            if self.cfg.get('stroke_on', True):
                stroke, sw = (255, 255, 255, 235), 2
            else:
                stroke, sw = None, 0
        s = self.scale
        if is_transparent:
            img = Image.new('RGBA', (self.W, self.H), (0, 0, 0, 0))
            dr = ImageDraw.Draw(img)
        else:
            img = Image.new('RGBA', (self.W, self.H), (0, 0, 0, 0))
            dr = ImageDraw.Draw(img)
            rad = max(4, int(round(6 * s)))
            dr.rounded_rectangle([0, 0, self.W - 1, self.H - 1], radius=rad,
                                 fill=th['bg'], outline=th.get('border'), width=1)
        if self.book and self.layout:
            try:
                pages = self.layout.pages(self.chap)
                pg = pages[min(self.page, len(pages) - 1)]
                for item in pg:
                    if item[0] == 'text':
                        _, ln, y, font = item
                        if stroke:
                            dr.text((self.layout.margin, y), ln, font=font,
                                    fill=fg, stroke_width=sw,
                                    stroke_fill=stroke)
                        else:
                            dr.text((self.layout.margin, y), ln, font=font,
                                    fill=fg)
                    else:
                        _, name, y, im = item
                        if im:
                            x = (self.W - im.width) // 2
                            if not is_transparent:
                                dr.rectangle([x - 1, y - 1, x + im.width, y + im.height],
                                             fill=(0, 0, 0, 24))
                            img.paste(im, (x, y), im)
            except Exception as e:
                log('渲染异常: ' + str(e))
                dr.text((8, 8), '渲染出错: %s' % e, fill=(255, 80, 80, 255))
        else:
            f = self._hint_font(max(10, int(round(13 * s))))
            kw = {'stroke_width': sw, 'stroke_fill': stroke} if stroke else {}
            m = max(4, int(round(MARGIN * s)))
            dr.text((m, m), '右键托盘图标 → 打开书籍', font=f, fill=fg, **kw)
        # 未锁定时画一圈细虚线边框, 提示"可以拖动/缩放"
        if not self.cfg.get('locked'):
            edge = (128, 132, 140, 150) if not is_transparent else (240, 244, 250, 155)
            r0, r1 = 1, self.W - 2
            t0, b1 = 1, self.H - 2
            dash = max(4, int(round(4 * s)))
            step = dash * 2
            x = r0
            while x < r1:
                dr.line([x, t0, min(x + dash, r1), t0], fill=edge)
                dr.line([x, b1, min(x + dash, r1), b1], fill=edge)
                x += step
            y = t0
            while y < b1:
                dr.line([r0, y, r0, min(y + dash, b1)], fill=edge)
                dr.line([r1, y, r1, min(y + dash, b1)], fill=edge)
                y += step
            # 右下角手柄: 拖它只改「每行字数 + 行数」, 字号不动
            gc = (150, 154, 162, 190) if not is_transparent else (245, 248, 252, 200)
            gx, gy = self.W - max(4, int(round(5 * s))), self.H - max(4, int(round(5 * s)))
            for i in range(3):
                off = int(round((4 + i * 4) * s))
                if off < gx and off < gy:
                    dr.line([gx - off, gy, gx, gy - off], fill=gc)
        return img

    def refresh(self):
        if not self.hwnd or not u32.IsWindow(self.hwnd):
            return
        img = self.render_page()
        if os.environ.get('BOOK_DEBUG'):
            img.convert('RGB').save(os.path.join(BASE_DIR, 'debug_refresh.png'))
        if img.mode != 'RGBA':
            img = img.convert('RGBA')
        if not self._ensure_dib(self.W, self.H):
            log('DIB 缓冲区初始化失败')
            return
        # 预乘 alpha: 用 ImageChops 让 C 层做, 复用白色通道缓存
        r, g, b, a = img.split()
        a3 = Image.merge('RGBA', (a, a, a, self._alpha_white))
        data = ImageChops.multiply(img, a3).tobytes('raw', 'BGRA')
        ctypes.memmove(self._dib_bits, data, len(data))
        hdcScreen = u32.GetDC(None)
        if not hdcScreen:
            return
        try:
            pptDst = POINT(int(round(self.cfg['x'] * self.scale)),
                           int(round(self.cfg['y'] * self.scale)))
            psize = SIZE(self.W, self.H)
            pptSrc = POINT(0, 0)
            blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
            ok = u32.UpdateLayeredWindow(self.hwnd, hdcScreen, ctypes.byref(pptDst),
                                         ctypes.byref(psize), self._dib_dc,
                                         ctypes.byref(pptSrc), 0,
                                         ctypes.byref(blend), ULW_ALPHA)
            if not ok:
                log('UpdateLayeredWindow 失败: %d' % ctypes.get_last_error())
        finally:
            u32.ReleaseDC(None, hdcScreen)

    # ---- 消息处理 ----
    def _wndproc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_HOTKEY:
                name = self.hk_ids.get(wp)
                self._hotkey(name)
            elif msg == WM_LOAD:
                try:
                    self._autopen()
                except Exception as e:
                    log('WM_LOAD 异常: %r' % e)
                self.refresh()
            elif msg == WM_WAKE:
                self.set_hidden(False)
                self.notify(APP_NAME + ' 已在运行中')
                return 0
            elif msg == WM_DPICHANGED:
                new_dpi = wp & 0xFFFF
                if new_dpi > 0:
                    self.scale = new_dpi / 96.0
                    self._cover_cache.clear()
                    self.apply_geometry()
                return 0
            elif msg == WM_DISPLAYCHANGE:
                self._clamp_pos()
                self.refresh()
                pw = getattr(self, '_preview_win', None)
                if pw and pw.hwnd and u32.IsWindow(pw.hwnd):
                    pw._move_to(pw.x, pw.y)
                return 0
            elif msg == WM_COMMAND:
                self._action(wp & 0xFFFF)
            elif msg == WM_TRAY:
                if lp == 0x0205:  # WM_RBUTTONUP (避免按下+抬起各弹一次菜单)
                    self._menu()
                elif lp == 0x0203:  # WM_LBUTTONDBLCLK
                    self.set_hidden(not self.hidden)
            elif msg == WM_SETCURSOR:
                if (lp & 0xFFFF) == 1:  # HTCLIENT
                    u32.SetCursor(u32.LoadCursorW(None, self._cur_cursor))
                    return 1
            elif msg == WM_LBUTTONDOWN:
                self._drag_begin(hwnd, lp)
            elif msg == WM_MOUSEMOVE:
                if self.dg:
                    try:
                        self._drag_move()
                    except Exception:
                        self._drag_end(save=False)
                        raise
                else:
                    self._update_cursor(lp)
            elif msg == WM_LBUTTONUP:
                self._drag_end(save=True)
            elif msg in (WM_CAPTURECHANGED, WM_CANCELMODE):
                self._drag_end(save=True, release=False)
            elif msg == WM_MOUSEWHEEL:
                delta = ctypes.c_short((wp >> 16) & 0xFFFF).value
                if delta != 0:
                    self.page_step(1 if delta > 0 else -1)
            elif msg == WM_TIMER:
                if wp == MOVE_TIMER_ID:
                    self._move_tick()
                elif wp == SAVE_TIMER_ID:
                    self.save_cfg()
            elif msg == WM_ENDSESSION:
                if wp:
                    self._teardown()
                return 0
            elif msg == WM_DESTROY:
                self._teardown()
                u32.PostQuitMessage(0)
                return 0
            elif msg == WM_CLOSE:
                self._teardown()
                u32.DestroyWindow(hwnd)
                return 0
            return u32.DefWindowProcW(hwnd, msg, wp, lp)
        except Exception as e:
            log('wndproc 异常: %r' % e)
            return u32.DefWindowProcW(hwnd, msg, wp, lp)

    def _lib_cover(self, path, entry, w=48, h=64):
        key = (path, int(w), int(h))
        if key in self._cover_cache:
            return self._cover_cache[key]
        img = None
        if os.path.exists(path):
            try:
                own = bool(self.book and self.book.path == path)
                b = self.book if own else Book(path)
                try:
                    # 只用书内自带封面, 不再读自定义封面
                    img = b.cover_image(w, h)
                finally:
                    if not own:
                        b.close()
            except Exception as e:
                log('书库封面失败 %s: %s' % (path, e))
        self._cover_cache[key] = img
        return img

    def _action(self, mid):
        if mid == 201:
            self.page_step(-1)
        elif mid == 202:
            self.page_step(1)
        elif mid == 203:
            self.chap_step(-1)
        elif mid == 204:
            self.chap_step(1)
        elif mid == 206:
            self.open_library()
        elif mid == 207:
            self.show_chapter_menu()
        elif mid == 208:
            self.toggle_preview()
        elif 310 <= mid < 310 + len(THEME_ORDER):
            self.set_theme(THEME_ORDER[mid - 310])
        elif 320 <= mid < 320 + len(FONT_CHOICES):
            self.set_font_family(FONT_CHOICES[mid - 320][0])
        elif 330 <= mid < 330 + len(LINE_GAPS):
            self.set_line_gap(LINE_GAPS[mid - 330])
        elif mid == 339:
            self.ask_line_gap()
        elif 340 <= mid < 340 + len(ROW_CHOICES):
            self.set_rows(ROW_CHOICES[mid - 340])
        elif mid == 348:
            self.set_rows(int(self.cfg['rows']) + 1)
        elif mid == 349:
            self.set_rows(int(self.cfg['rows']) - 1)
        elif mid == 351:
            self.font_step(1)
        elif mid == 352:
            self.font_step(-1)
        elif mid == 360:
            self.toggle_lock()
        elif mid == 361:
            self.toggle_ontop()
        elif mid == 371:
            self.pick_book()
        elif 390 <= mid < 390 + len(self.HK_ORDER):
            self.edit_hotkey(self.HK_ORDER[mid - 390])
        elif mid == 389:
            self.reset_hotkeys()
        elif mid == 700:
            self._set_lang('zh')
        elif mid == 701:
            self._set_lang('en')
        elif mid == 380:
            self.cfg['stroke_on'] = not bool(self.cfg.get('stroke_on', True))
            self.save_cfg()
            self.refresh()
        elif 381 <= mid <= 383:
            self.cfg['text_color'] = TEXT_COLOR_ORDER[mid - 381][0]
            self.save_cfg()
            self.refresh()
        elif 600 <= mid < 600 + len(self._hist_items):
            self._open_lib(self._hist_items[mid - 600])
        elif mid == 373:
            self.set_hidden(not self.hidden)
        elif mid == 374:
            self._teardown()
            u32.PostQuitMessage(0)

    # ---- 外观设置 ----
    def set_theme(self, key):
        if key not in THEMES:
            return
        self.cfg['theme'] = key
        self.save_cfg()
        self.refresh()

    def set_font_family(self, label):
        self.cfg['font_family'] = label
        self.save_cfg()
        self.apply_geometry()

    def set_line_gap(self, g):
        self.cfg['line_gap'] = max(0.9, min(2.6, float(g)))
        self.save_cfg()
        self.apply_geometry()

    def ask_line_gap(self):
        v = MiniDialog.input(self.hwnd, '自定义行距',
                             '行距倍数 (0.90 ~ 2.60，1.0 = 紧贴)',
                             '%.2f' % self.cfg['line_gap'],
                             scale=self.scale)
        if not v:
            return
        try:
            g = float(v)
        except Exception:
            self.notify('行距要填数字，例如 1.4')
            return
        self.set_line_gap(g)

    def set_rows(self, n):
        n = max(1, min(40, int(n)))
        if n == int(self.cfg['rows']):
            return          # 已在上下限，避免空跑写盘与重排
        self.cfg['rows'] = n
        self.save_cfg()
        self.apply_geometry()

    def toggle_lock(self):
        self._drag_end(save=False)
        self.cfg['locked'] = not bool(self.cfg.get('locked'))
        self.save_cfg()
        self.refresh()
        self.notify('已锁定：窗口不能拖动' if self.cfg['locked']
                    else '已解锁：可拖动窗口，拖边框可调行数/字号')

    # ---- 快捷键自定义 ----
    def toggle_ontop(self):
        """窗口置顶开关: 关掉后会被其它窗口盖住 (看文档、看网页时用)"""
        self.cfg['ontop'] = not bool(self.cfg.get('ontop', True))
        self.apply_ontop()
        self.save_cfg()
        self.notify('窗口已置顶' if self.cfg['ontop'] else '窗口已取消置顶')

    def apply_ontop(self):
        if not (self.hwnd and u32.IsWindow(self.hwnd)):
            return
        on = bool(self.cfg.get('ontop', True))
        target = HWND_TOPMOST if on else HWND_NOTOPMOST
        try:
            u32.SetWindowPos(self.hwnd, ctypes.c_void_p(target),
                             0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        except Exception as e:
            log('切换置顶失败: %r' % e)

    def _unregister_hotkeys(self):
        for i in list(self.hk_ids):
            u32.UnregisterHotKey(self.hwnd, i)
        self.hk_ids = {}

    def _reregister_hotkeys(self):
        self._unregister_hotkeys()
        self._register_hotkeys()

    def edit_hotkey(self, name):
        label = tr(self.HK_LABELS.get(name, name))
        cur = self.cfg['hotkeys'].get(name) or ''
        self._unregister_hotkeys()
        try:
            spec = MiniDialog.capture_hotkey(
                self.hwnd, tr('设置快捷键 · ') + label,
                tr('当前: %s') % (pretty_hotkey(cur) if cur else tr('未设置')),
                allow_bare=(name == 'boss'), scale=self.scale)
            if not spec:
                return
            try:
                new_parsed = parse_hotkey(spec)
            except Exception:
                new_parsed = None
            for k, v in self.cfg['hotkeys'].items():
                if k == name or not v:
                    continue
                same = v.lower() == spec.lower()
                if not same and new_parsed is not None:
                    try:
                        same = parse_hotkey(v) == new_parsed
                    except Exception:
                        pass
                if same:
                    self.notify('该组合已被「%s」占用' % self.HK_LABELS.get(k, k))
                    return
            self.cfg['hotkeys'][name] = spec
            self.save_cfg()
            self.notify('%s 已设为 %s' % (label, pretty_hotkey(spec)))
        finally:
            self._register_hotkeys()

    def reset_hotkeys(self):
        if MiniDialog.confirm(self.hwnd, tr('恢复默认快捷键'),
                              tr('所有快捷键将恢复为出厂默认值，\n'
                                 '你自定义的按键会被覆盖。'),
                              [(1, tr('恢复默认')), (2, tr('取消'))],
                              scale=self.scale) != 1:
            return
        self.cfg['hotkeys'] = dict(self.HOTKEYS_DEFAULT)
        self.save_cfg()
        self._reregister_hotkeys()
        self.notify('已恢复默认快捷键')

    def _set_lang(self, lang):
        """切换界面语言: 存盘 + 关闭已开的自绘窗口(下次打开即新语言), 不主动重弹菜单"""
        self.cfg['lang'] = 'en' if lang == 'en' else 'zh'
        set_lang(self.cfg['lang'])
        self.save_cfg()
        for attr in ('_chap_win', '_lib_win'):
            w = getattr(self, attr, None)
            if w and getattr(w, 'hwnd', None) and u32.IsWindow(w.hwnd):
                u32.PostMessageW(w.hwnd, WM_CLOSE, 0, 0)
        self.refresh()

    # ---- 拖动 / 缩放 ----
    def _cancel_active_gestures(self):
        """切菜单/弹窗/隐藏前复位拖动与长按移动状态, 防止状态污染"""
        self._drag_end(save=True)
        self._move_end()

    def _zone(self, cx, cy):
        e = max(5, int(round(EDGE * self.scale)))
        cs = max(14, int(round(24 * self.scale)))
        # 右下角: 整条等比缩放 (改字号, 宽高同比变)
        if cx >= self.W - cs and cy >= self.H - cs:
            return 'corner'
        if cx <= e or cx >= self.W - e:
            return 'zoom'
        if cy <= e or cy >= self.H - e:
            return 'rows'
        return 'move'

    def _update_cursor(self, lp):
        if self.cfg.get('locked'):
            self._cur_cursor = IDC_ARROW
            u32.SetCursor(u32.LoadCursorW(None, IDC_ARROW))
            return
        cx = ctypes.c_short(lp & 0xFFFF).value
        cy = ctypes.c_short((lp >> 16) & 0xFFFF).value
        z = self._zone(cx, cy)
        cid = {'zoom': IDC_SIZEWE, 'rows': IDC_SIZENS, 'corner': IDC_SIZENWSE,
               'move': IDC_SIZEALL}[z]
        self._cur_cursor = cid
        u32.SetCursor(u32.LoadCursorW(None, cid))

    def _drag_begin(self, hwnd, lp):
        self._move_end()
        if self.cfg.get('locked'):
            now = k32.GetTickCount()
            if ((now - getattr(self, '_hint_at', 0)) & 0xFFFFFFFF) > 3000:
                self._hint_at = now
                self.notify('窗口已锁定，%s 可解锁' % (self._hk_hint('lock') or 'Ctrl+Alt+P'))
            return
        cx = ctypes.c_short(lp & 0xFFFF).value
        cy = ctypes.c_short((lp >> 16) & 0xFFFF).value
        z = self._zone(cx, cy)
        edge = ''
        if z == 'zoom':
            edge = 'left' if cx <= self.W // 2 else 'right'
        elif z == 'rows':
            edge = 'top' if cy <= self.H // 2 else 'bottom'
        elif z == 'corner':
            edge = 'corner'
        pt = POINT()
        u32.GetCursorPos(ctypes.byref(pt))
        self.dg = {'mode': z, 'edge': edge, 'sx': pt.x, 'sy': pt.y,
                   'x0': float(self.cfg['x']), 'y0': float(self.cfg['y']),
                   'font0': int(self.cfg['font']), 'w0': self.W, 'h0': self.H}
        u32.SetCapture(hwnd)

    def _drag_end(self, save=True, release=True):
        if not self.dg:
            return
        self.dg = None
        if release and u32.GetCapture() == self.hwnd:
            u32.ReleaseCapture()
        if save:
            self.save_cfg()

    def _drag_move(self):
        d = self.dg
        if not d:
            return
        pt = POINT()
        u32.GetCursorPos(ctypes.byref(pt))
        dx, dy = pt.x - d['sx'], pt.y - d['sy']
        if d['mode'] == 'move':
            nx = int(round(d['x0'] * self.scale + dx))
            ny = int(round(d['y0'] * self.scale + dy))
            cx, cy = clamp_window_pos(nx, ny, self.W, self.H)
            self.cfg['x'] = cx / self.scale
            self.cfg['y'] = cy / self.scale
            self.refresh()
        elif d['mode'] == 'zoom':
            # 左右拖 = 只改每行字数(显示宽度范围), 字号不动
            s = self.scale
            fp = max(8, int(round(self.cfg['font'] * s)))
            m = max(4, int(round(MARGIN * s)))
            sign = 1 if d['edge'] == 'right' else -1
            new_w = max(80, d['w0'] + sign * dx)
            ncols = int(round((new_w - 2 * m) / float(max(1, fp))))
            scr_w = u32.GetSystemMetrics(SM_CXSCREEN) or 1920
            cap_c = int((scr_w * 0.95 - 2 * m) / float(max(1, fp)))
            ncols = max(8, min(80, ncols, max(8, cap_c)))
            if ncols == int(self.cfg['cols']):
                return
            self.cfg['cols'] = ncols
            fp2, lh2, m2, W, H = self.metrics()
            if d['edge'] == 'left':   # 钉住右边缘
                self.cfg['x'] = d['x0'] + (d['w0'] - W) / self.scale
            self.apply_geometry()
        elif d['mode'] == 'corner':
            # 右下角拖 = 整条等比缩放(改字号), 宽高跟着字号同比变
            # 以拖动位移较大的一轴为准, 斜着拖也跟手
            rw = (d['w0'] + dx) / float(max(1, d['w0']))
            rh = (d['h0'] + dy) / float(max(1, d['h0']))
            ratio = rw if abs(rw - 1.0) >= abs(rh - 1.0) else rh
            ratio = max(0.3, min(4.0, ratio))
            nf = max(8, min(48, int(round(d['font0'] * ratio))))
            scr_w = u32.GetSystemMetrics(SM_CXSCREEN) or 1920
            m = max(4, int(round(MARGIN * self.scale)))
            cap = int((scr_w * 0.95 - 2 * m) / max(1, int(self.cfg['cols']) * self.scale))
            nf = max(8, min(nf, max(8, cap)))
            if nf == self.cfg['font']:
                return
            self.cfg['font'] = nf
            self.apply_geometry()
        elif d['mode'] == 'rows':
            sign = 1 if d['edge'] == 'bottom' else -1
            s = self.scale
            m = max(4, int(round(MARGIN * s)))
            lh = self.line_h_px()
            new_h = d['h0'] + sign * dy
            nr = max(1, min(40, int(round((new_h - 2 * m) / float(lh)))))
            if nr == self.cfg['rows']:
                return
            self.cfg['rows'] = nr
            fp, lh2, m2, W, H = self.metrics()
            if d['edge'] == 'top':    # 钉住底边
                self.cfg['y'] = d['y0'] + (d['h0'] - H) / s
            self.apply_geometry()

    def _hotkey(self, name):
        if not name:
            return
        if name == 'boss':
            self.set_hidden(not self.hidden)
        elif name == 'next':
            self.page_step(1)
        elif name == 'prev':
            self.page_step(-1)
        elif name == 'chap_next':
            self.chap_step(1)
        elif name == 'chap_prev':
            self.chap_step(-1)
        elif name == 'theme':
            cur = THEME_ORDER.index(self.cfg['theme'])
            self.set_theme(THEME_ORDER[(cur + 1) % len(THEME_ORDER)])
        elif name == 'lock':
            self.toggle_lock()
        elif name == 'chapters':
            self.show_chapter_menu()
        elif name == 'preview':
            self.toggle_preview()
        elif name == 'font_up':
            self.font_step(1)
        elif name == 'font_down':
            self.font_step(-1)
        elif name == 'rows_up':
            self.set_rows(int(self.cfg['rows']) + 1)
        elif name == 'rows_down':
            self.set_rows(int(self.cfg['rows']) - 1)
        elif name == 'open':
            self.pick_book()
        elif name == 'quit':
            self._teardown()
            u32.PostQuitMessage(0)
        elif name.startswith('move_'):
            self._move_begin(name)

    def font_step(self, d):
        f = max(8, min(48, int(self.cfg['font']) + d))
        if f == self.cfg['font']:
            return
        self.cfg['font'] = f
        self.save_cfg()
        self.apply_geometry()

    def set_hidden(self, hidden):
        if hidden:
            self._cancel_active_gestures()
            self.close_preview()      # 老板键连大图一起藏起来
        self.hidden = hidden
        if hidden:
            u32.ShowWindow(self.hwnd, 0)
        else:
            self._clamp_pos()
            u32.ShowWindow(self.hwnd, 8)  # SW_SHOWNA
            self.refresh()

    def file_dialog(self, filt, title):
        """原生文件选择框; 悬浮窗 TOPMOST 会挡住对话框, 打开时临时撤掉"""
        self._cancel_active_gestures()
        buf = ctypes.create_unicode_buffer(4096)
        ofn = OPENFILENAME()
        ofn.lStructSize = ctypes.sizeof(OPENFILENAME)
        ofn.hwndOwner = self.hwnd
        ofn.lpstrFilter = filt
        ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
        ofn.nMaxFile = 4096
        ofn.lpstrTitle = title
        # FILEMUSTEXIST | PATHMUSTEXIST | EXPLORER | HIDEREADONLY | NOCHANGEDIR
        ofn.Flags = 0x1000 | 0x800 | 0x80000 | 0x4 | 0x8
        if self.hwnd and u32.IsWindow(self.hwnd):
            u32.SetWindowPos(self.hwnd, ctypes.c_void_p(HWND_NOTOPMOST),
                             0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        try:
            ok = bool(comdlg32.GetOpenFileNameW(ctypes.byref(ofn)))
        except Exception as e:
            log('GetOpenFileNameW 异常: %r' % e)
            ok = False
        finally:
            self.apply_ontop()
        if not ok:
            err = comdlg32.CommDlgExtendedError()
            if err:
                log('文件对话框错误码: %d' % err)
            return None
        return buf.value or None

    def pick_book(self):
        filt = '%s\0*.epub;*.txt\0%s\0*.*\0' % (tr('书籍'), tr('全部'))
        path = self.file_dialog(filt, tr('选择书籍 (EPUB / TXT)'))
        if not path:
            return
        try:
            self.open_book(path)
        except Exception as e:
            log('打开书籍失败: %r' % e)
            self.notify('打开失败: %s' % e)

    def _teardown(self):
        if self._teardown_done:
            return
        self._teardown_done = True
        try:
            self.close_preview()
        except Exception:
            pass
        try:
            self._drag_end(save=False)
            self._move_end()
        except Exception:
            pass
        try:
            if self.hwnd:
                u32.KillTimer(self.hwnd, SAVE_TIMER_ID)
            self.save_progress(immediate=True)
        except Exception:
            pass
        try:
            if self.nid is not None:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self.nid))
                if self._tray_icon_owned and self.nid.hIcon:
                    u32.DestroyIcon(self.nid.hIcon)
                    self._tray_icon_owned = False
        except Exception:
            pass
        if self._wnd_icon_owned:
            try:
                u32.DestroyIcon(self._wnd_icon_owned)
            except Exception:
                pass
            self._wnd_icon_owned = None
        for i in list(self.hk_ids):
            try:
                u32.UnregisterHotKey(self.hwnd, i)
            except Exception:
                pass
        self.hk_ids.clear()
        if self.book:
            try:
                self.book.close()
            except Exception:
                pass
            self.book = None
        self._release_dib()
        cleanup_ui_hfonts()
        if self._mutex:
            try:
                k32.CloseHandle(self._mutex)
            except Exception:
                pass
            self._mutex = None

    # ---- 提示 (只记日志, 不弹右下角气泡) ----
    def notify(self, text, *a, **kw):
        try:
            log('[提示] ' + str(text).replace('\n', ' / '))
        except Exception:
            pass


# ================= 书库窗口 (自绘: 5 本/页, 滚轮翻页, 单击打开, 长按多选) =================
_LIB_INST = {}
_LIB_CLS_READY = False
_LIB_WNDPROC = None


def _lib_dispatch(hwnd, msg, wp, lp):
    try:
        w = _LIB_INST.get(hwnd)
        if w is None:
            return u32.DefWindowProcW(hwnd, msg, wp, lp)
        return w._proc(hwnd, msg, wp, lp)
    except Exception as e:
        log('书库分发异常: %r' % e)
        return u32.DefWindowProcW(hwnd, msg, wp, lp)


class LibraryWindow:
    VISIBLE = 5
    TIMER = 3
    LONG_MS = 450

    def __init__(self, app):
        self.app = app
        self.scale = app.scale
        s = self.scale
        self.PAD = int(round(12 * s))
        self.HEADER = int(round(36 * s))
        self.CARD_H = int(round(78 * s))
        self.GAP = int(round(6 * s))
        self.WIDTH = int(round(408 * s))
        self.FOOTER = int(round(48 * s))
        self.hwnd = None
        self.items = []
        self.scroll = 0
        self.multi = False
        self.sel = set()
        self.hover = -1
        self.press = -1
        self.press_xy = (0, 0)
        self.long_fired = False
        self.del_confirm = False
        self.btns = {}
        self._was_active = False
        self._tracking_leave = False
        self._load()

    def _load(self):
        lib = self.app.cfg.get('library', {})
        items = list(lib.keys())
        items.sort(key=lambda p: (0 if lib.get(p, {}).get('pin') else 1,
                                  -(lib.get(p, {}).get('added', 0) or 0)))
        self.items = items
        self.scroll = max(0, min(self.scroll, max(0, len(items) - self.VISIBLE)))

    # ---- 布局 ----
    def _size(self):
        list_h = self._list_h()
        w = self.WIDTH
        h = self.PAD + self.HEADER + list_h + self.GAP + self.FOOTER + self.PAD
        return w, h

    def _list_top(self):
        return self.PAD + self.HEADER

    def _list_h(self):
        return self.VISIBLE * self.CARD_H + (self.VISIBLE - 1) * self.GAP

    def _card_rect(self, vis_i):
        y = self._list_top() + vis_i * (self.CARD_H + self.GAP)
        right_pad = int(round(8 * self.scale)) if len(self.items) > self.VISIBLE else 0
        return self.PAD, y, self.WIDTH - 2 * self.PAD - right_pad, self.CARD_H

    def _hit(self, x, y):
        if not (self.PAD <= x <= self.WIDTH - self.PAD):
            return -1
        top = self._list_top()
        if y < top or y >= top + self._list_h():
            return -1
        step = self.CARD_H + self.GAP
        rel_y = y - top
        if (rel_y % step) >= self.CARD_H:
            return -1  # 点在卡片间距缝隙里不触发
        vis = rel_y // step
        if vis >= self.VISIBLE:
            return -1
        idx = self.scroll + vis
        return idx if 0 <= idx < len(self.items) else -1

    # ---- 显示 ----
    def show(self):
        self._ensure_class()
        w, h = self._size()
        pt = POINT()
        u32.GetCursorPos(ctypes.byref(pt))
        vl, vt, vr, vb = virtual_screen_rect()
        x = max(vl, min(pt.x - w + int(24 * self.scale), vr - w))
        y = max(vt, min(pt.y - h + int(24 * self.scale), vb - h))
        self.hwnd = u32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW, 'PeekReadLibWnd', tr('书库'),
            WS_POPUP | WS_CLIPCHILDREN, x, y, w, h, self.app.hwnd, None,
            k32.GetModuleHandleW(None), None)
        if not self.hwnd:
            log('书库窗口创建失败')
            return
        _LIB_INST[self.hwnd] = self
        try:
            self._create_buttons()
            u32.ShowWindow(self.hwnd, 8)
            self._foreground()
            self._redraw()
            self._modal()
        finally:
            _LIB_INST.pop(self.hwnd, None)
            self.hwnd = None

    def _create_buttons(self):
        w, h = self._size()
        s = self.scale
        by = h - self.PAD - self.FOOTER + int(round(10 * s))
        gap = int(round(8 * s))
        bw = (w - 2 * self.PAD - 2 * gap) // 3
        bh = int(round(30 * s))
        hfont = get_ui_hfont(s)
        specs = [(21, tr('置顶所选')), (22, tr('删除所选')), (23, tr('取消'))]
        for i, (cid, label) in enumerate(specs):
            hh = u32.CreateWindowExW(
                0, 'BUTTON', label, WS_CHILD | WS_TABSTOP,
                self.PAD + i * (bw + gap), by, bw, bh,
                self.hwnd, cid, k32.GetModuleHandleW(None), None)
            u32.SendMessageW(hh, WM_SETFONT, hfont or 0, ctypes.c_void_p(1))
            self.btns[cid] = hh
        self._show_buttons(False)

    def _show_buttons(self, show):
        for hh in self.btns.values():
            u32.ShowWindow(hh, 5 if show else 0)  # SW_SHOW / SW_HIDE

    def _foreground(self):
        attached = False
        tid_fg = 0
        tid_me = k32.GetCurrentThreadId()
        try:
            fg = u32.GetForegroundWindow()
            tid_fg = u32.GetWindowThreadProcessId(fg, None) if fg else 0
            if tid_fg and tid_fg != tid_me:
                attached = bool(u32.AttachThreadInput(tid_me, tid_fg, True))
            u32.SetForegroundWindow(self.hwnd)
            u32.SetFocus(self.hwnd)
        except Exception as e:
            log('书库前台失败: %r' % e)
        finally:
            if attached:
                u32.AttachThreadInput(tid_me, tid_fg, False)

    def _ensure_class(self):
        global _LIB_CLS_READY, _LIB_WNDPROC
        if _LIB_CLS_READY:
            return
        _LIB_WNDPROC = WNDPROC(_lib_dispatch)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = _LIB_WNDPROC
        wc.hInstance = k32.GetModuleHandleW(None)
        wc.lpszClassName = 'PeekReadLibWnd'
        wc.hCursor = u32.LoadCursorW(None, IDC_ARROW)
        wc.hbrBackground = g32.GetStockObject(0)
        u32.RegisterClassExW(ctypes.byref(wc))
        _LIB_CLS_READY = True

    def _modal(self):
        msg = MSG()
        while self.hwnd and u32.IsWindow(self.hwnd):
            r = u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if r is None or r < 0:
                break
            if r == 0:
                u32.PostQuitMessage(int(msg.wParam))
                break
            if msg.message == WM_KEYDOWN:
                vk = int(msg.wParam)
                if vk == 0x1B:  # Esc: 多选时先退出多选, 否则关闭书库
                    if self.multi:
                        self._cancel_multi()
                    else:
                        self._close()
                    continue
                if vk == 0x28:  # Down
                    self._scroll_by(1)
                    continue
                if vk == 0x26:  # Up
                    self._scroll_by(-1)
                    continue
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))

    def _scroll_by(self, d):
        mx = max(0, len(self.items) - self.VISIBLE)
        ns = max(0, min(self.scroll + d, mx))
        if ns != self.scroll:
            self.scroll = ns
            self._redraw()

    def _redraw(self):
        if self.hwnd and u32.IsWindow(self.hwnd):
            u32.InvalidateRect(self.hwnd, None, False)

    def _close(self):
        if self.hwnd and u32.IsWindow(self.hwnd):
            u32.KillTimer(self.hwnd, self.TIMER)
            u32.DestroyWindow(self.hwnd)

    def _reset_del_confirm(self):
        if self.del_confirm:
            self.del_confirm = False
            hh = self.btns.get(22)
            if hh:
                u32.SetWindowTextW(hh, tr('删除所选'))

    # ---- 绘制 ----
    def _render(self):
        w, h = self._size()
        s = self.scale
        img = Image.new('RGBA', (w, h), (28, 30, 36, 255))
        dr = ImageDraw.Draw(img)
        # 精致外框与顶部细分隔线
        dr.rectangle([0, 0, w - 1, h - 1], outline=(64, 70, 82, 255), width=1)
        f_title = menu_font(15 * s)
        f_sub = menu_font(11.5 * s)
        f_head = menu_font(14 * s)
        f_btn = menu_font(12 * s)
        lib = self.app.cfg.get('library', {})
        cur_path = self.app.book.path if self.app.book else None
        # 顶部标题
        total = len(self.items)
        if total:
            rng = '%d-%d / %d' % (min(self.scroll + 1, total),
                                  min(self.scroll + self.VISIBLE, total), total)
        else:
            rng = tr('0 本')
        title_txt = tr('书库')
        dr.text((self.PAD, self.PAD), title_txt, font=f_head,
                fill=(240, 243, 248, 255))
        # 标题宽度动态换算, 避免英文 'Library' 更宽时压住右侧计数
        tx = self.PAD + int(round(f_head.getlength(title_txt))) + int(round(10 * s))
        dr.text((tx, self.PAD + int(round(3 * s))),
                rng, font=f_sub, fill=(154, 162, 176, 255))
        if self.multi:
            dr.text((w - self.PAD - int(round(70 * s)), self.PAD + int(round(2 * s))),
                    tr('已选 %d 本') % len(self.sel), font=f_btn,
                    fill=(120, 178, 255, 255))
        sep_y = self._list_top() - int(round(6 * s))
        dr.line([self.PAD, sep_y, w - self.PAD, sep_y], fill=(50, 54, 64, 255))

        # 空书库提示
        if total == 0:
            msg = tr('书库暂无书籍 · 右键托盘「打开书籍」添加')
            mw = f_sub.getlength(msg)
            dr.text(((w - mw) / 2, self._list_top() + self._list_h() // 2 - int(8 * s)),
                    msg, font=f_sub, fill=(140, 148, 162, 255))

        cov_w, cov_h = int(round(48 * s)), int(round(64 * s))
        rad = max(6, int(round(8 * s)))
        # 卡片列表
        for vis in range(self.VISIBLE):
            idx = self.scroll + vis
            if idx >= total:
                break
            path = self.items[idx]
            entry = lib.get(path, {})
            x, y, cw, chh = self._card_rect(vis)
            selected = idx in self.sel
            hovered = (idx == self.hover)
            is_cur = (path == cur_path)
            if selected:
                bg = (52, 82, 126, 255)
                bd = (104, 156, 232, 255)
            elif hovered:
                bg = (50, 54, 63, 255)
                bd = (86, 94, 110, 255)
            else:
                bg = (39, 42, 50, 255)
                bd = (54, 58, 68, 255)
            dr.rounded_rectangle([x, y, x + cw - 1, y + chh - 1], rad,
                                 fill=bg, outline=bd, width=1)
            # 正在阅读的书籍左侧高亮指示条
            if is_cur:
                bar_pad = int(round(12 * s))
                dr.rounded_rectangle([x + 2, y + bar_pad,
                                      x + max(4, int(round(4 * s))), y + chh - bar_pad],
                                     2, fill=(104, 172, 255, 255))
            # 多选勾选框
            tx = x + int(round(10 * s))
            if self.multi:
                bsz = int(round(18 * s))
                bx0 = tx
                by0 = y + (chh - bsz) // 2
                box = (bx0, by0, bx0 + bsz, by0 + bsz)
                if selected:
                    dr.rounded_rectangle(box, max(3, int(round(4 * s))),
                                         fill=(88, 152, 244, 255),
                                         outline=(152, 194, 255, 255), width=1)
                    dr.line([bx0 + int(4 * s), by0 + int(9 * s),
                             bx0 + int(8 * s), by0 + bsz - int(4 * s)],
                            fill=(255, 255, 255, 255), width=max(2, int(round(2 * s))))
                    dr.line([bx0 + int(8 * s), by0 + bsz - int(4 * s),
                             bx0 + bsz - int(3 * s), by0 + int(5 * s)],
                            fill=(255, 255, 255, 255), width=max(2, int(round(2 * s))))
                else:
                    dr.rounded_rectangle(box, max(3, int(round(4 * s))),
                                         outline=(146, 152, 166, 255),
                                         width=1, fill=(22, 24, 30, 140))
                tx = x + int(round(38 * s))
            # 封面
            cy = y + (chh - cov_h) // 2
            cover = self.app._lib_cover(path, entry, cov_w, cov_h)
            if cover:
                img.alpha_composite(cover, (tx, cy))
                dr.rectangle([tx - 1, cy - 1, tx + cov_w, cy + cov_h],
                             outline=(180, 186, 198, 130))
                text_x = tx + cov_w + int(round(12 * s))
            else:
                text_x = tx + int(round(4 * s))
            title = entry.get('title') or os.path.splitext(os.path.basename(path))[0]
            avail = max(40, x + cw - text_x - int(round(26 * s)))
            lines = truncate_lines(title, f_title, avail, max_lines=2)
            for i, ln in enumerate(lines):
                dr.text((text_x, y + int(round((10 + i * 21) * s))), ln,
                        font=f_title, fill=(248, 250, 252, 255))
            prog = self.app.cfg.get('books', {}).get(path) or entry.get('last') or {}
            if not os.path.exists(path):
                sub, sc = tr('！文件缺失 · 点击重定位'), (255, 174, 118, 255)
            elif 'chap' in prog:
                sub = tr('第%d章 · 第%d页') % (int(prog['chap']) + 1,
                                             int(prog.get('page', 0)) + 1)
                if is_cur:
                    sub = tr('在读 · ') + sub
                sc = (158, 196, 246, 255) if is_cur else (178, 184, 198, 255)
            else:
                sub = (os.path.splitext(path)[1].upper().lstrip('.') or 'BOOK')
                sc = (178, 184, 198, 255)
            dr.text((text_x, y + chh - int(round(22 * s))), sub[:30],
                    font=f_sub, fill=sc)
            if entry.get('pin'):
                dr.text((x + cw - int(round(22 * s)), y + int(round(7 * s))),
                        '★', font=f_title, fill=(255, 214, 92, 255))
        # 滚动条 (无论单选/多选只要超出一页都显示)
        if total > self.VISIBLE:
            track_y = self._list_top()
            track_h = self._list_h()
            bar_h = max(int(round(28 * s)), int(track_h * self.VISIBLE / total))
            bar_y = track_y + int((track_h - bar_h) *
                                  self.scroll / max(1, total - self.VISIBLE))
            bw = max(3, int(round(4 * s)))
            bx1 = w - int(round(5 * s))
            dr.rounded_rectangle([bx1 - bw, bar_y, bx1, bar_y + bar_h], 2,
                                 fill=(124, 132, 148, 210))
        # 底部提示 (非多选时)
        fy = h - self.PAD - self.FOOTER + int(round(12 * s))
        if not self.multi:
            dr.text((self.PAD + 2, fy),
                    tr('单击打开 · 长按卡片多选 · 滚轮翻页'), font=f_sub,
                    fill=(146, 154, 168, 255))
        return img

    def _paint(self, hwnd):
        ps = PAINTSTRUCT()
        hdc = u32.BeginPaint(hwnd, ctypes.byref(ps))
        try:
            img = self._render()
            blit_rgba(hdc, 0, 0, img, bg_rgb=(28, 30, 36))
        except Exception as e:
            log('书库绘制异常: %r' % e)
        finally:
            u32.EndPaint(hwnd, ctypes.byref(ps))

    # ---- 交互 ----
    def _enter_multi(self, idx):
        self.multi = True
        if idx >= 0:
            self.sel.add(idx)
        self._show_buttons(True)
        self._redraw()

    def _toggle(self, idx):
        if idx < 0:
            return
        self._reset_del_confirm()
        if idx in self.sel:
            self.sel.discard(idx)
        else:
            self.sel.add(idx)
        self._redraw()

    def _open(self, idx):
        if not (0 <= idx < len(self.items)):
            return
        path = self.items[idx]
        self._close()
        try:
            self.app._open_lib(path)
        except Exception as e:
            log('书库打开异常: %r' % e)

    def _batch_pin(self):
        if not self.sel:
            return
        lib = self.app.cfg.setdefault('library', {})
        paths = [self.items[idx] for idx in self.sel
                 if 0 <= idx < len(self.items) and self.items[idx] in lib]
        if not paths:
            return
        # 全部已置顶则批量取消置顶, 否则批量置顶
        target_pin = not all(bool(lib[p].get('pin')) for p in paths)
        for p in paths:
            lib[p]['pin'] = target_pin
        self.app.save_cfg()
        self.sel.clear()
        self.multi = False
        self._show_buttons(False)
        self._reset_del_confirm()
        self._load()
        self._redraw()

    def _batch_delete(self):
        if not self.sel:
            return
        if not self.del_confirm:
            self.del_confirm = True
            hh = self.btns.get(22)
            if hh:
                u32.SetWindowTextW(hh, tr('确认删除?'))
            return
        paths = [self.items[idx] for idx in sorted(self.sel)
                 if 0 <= idx < len(self.items)]
        for p in paths:
            self.app.remove_book(p, notify=False)
        self.sel.clear()
        self.multi = False
        self._reset_del_confirm()
        self._show_buttons(False)
        self._load()
        self._redraw()
        if paths:
            self.app.notify('已移除 %d 本' % len(paths))

    def _cancel_multi(self):
        self.multi = False
        self.sel.clear()
        self._reset_del_confirm()
        self._show_buttons(False)
        self._redraw()

    def _proc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_PAINT:
                self._paint(hwnd)
                return 0
            if msg == 0x0014:      # WM_ERASEBKGND
                return 1
            if msg == WM_MOUSEMOVE:
                if not self._tracking_leave:
                    tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT),
                                          TME_LEAVE, hwnd, 0)
                    if u32.TrackMouseEvent(ctypes.byref(tme)):
                        self._tracking_leave = True
                x = ctypes.c_short(lp & 0xFFFF).value
                y = ctypes.c_short((lp >> 16) & 0xFFFF).value
                if self.press >= 0:
                    dx, dy = x - self.press_xy[0], y - self.press_xy[1]
                    if dx * dx + dy * dy > int(36 * self.scale * self.scale):
                        u32.KillTimer(hwnd, self.TIMER)
                        self.press = -1
                h = self._hit(x, y)
                if h != self.hover:
                    self.hover = h
                    self._redraw()
                return 0
            if msg == WM_MOUSELEAVE:
                self._tracking_leave = False
                if self.press >= 0:
                    u32.KillTimer(hwnd, self.TIMER)
                    self.press = -1
                if self.hover != -1:
                    self.hover = -1
                    self._redraw()
                return 0
            if msg == WM_CANCELMODE:
                u32.KillTimer(hwnd, self.TIMER)
                self.press = -1
                self.long_fired = False
                return 0
            if msg == WM_LBUTTONDOWN:
                x = ctypes.c_short(lp & 0xFFFF).value
                y = ctypes.c_short((lp >> 16) & 0xFFFF).value
                idx = self._hit(x, y)
                if idx >= 0:
                    self.press = idx
                    self.press_xy = (x, y)
                    self.long_fired = False
                    u32.SetTimer(hwnd, self.TIMER, self.LONG_MS, None)
                return 0
            if msg == WM_LBUTTONUP:
                u32.KillTimer(hwnd, self.TIMER)
                idx, self.press = self.press, -1
                if self.long_fired:
                    self.long_fired = False
                    return 0
                if idx >= 0:
                    if self.multi:
                        self._toggle(idx)
                    else:
                        self._open(idx)
                return 0
            if msg == WM_MOUSEWHEEL:
                delta = ctypes.c_short((wp >> 16) & 0xFFFF).value
                if delta != 0:
                    self._scroll_by(-1 if delta > 0 else 1)
                return 0
            if msg == WM_TIMER and wp == self.TIMER:
                u32.KillTimer(hwnd, self.TIMER)
                if self.press >= 0 and not self.multi:
                    self.long_fired = True
                    self._enter_multi(self.press)
                return 0
            if msg == WM_COMMAND:
                cid = wp & 0xFFFF
                if cid == 21:
                    self._batch_pin()
                elif cid == 22:
                    self._batch_delete()
                elif cid == 23:
                    self._cancel_multi()
                return 0
            if msg == 0x0006:      # WM_ACTIVATE
                if (wp & 0xFFFF) == 0:   # WA_INACTIVE
                    if self._was_active:
                        self._close()
                else:
                    self._was_active = True
                return 0
            if msg == WM_CLOSE:
                self._close()
                return 0
            if msg == WM_DESTROY:
                u32.KillTimer(hwnd, self.TIMER)
                return 0
            return u32.DefWindowProcW(hwnd, msg, wp, lp)
        except Exception as e:
            log('书库窗口异常: %r' % e)
            return u32.DefWindowProcW(hwnd, msg, wp, lp)


# ================= 章节窗口 (自绘: 10 行窗口, 滚轮/拖动上下滑, 单击跳转) =================
_CHP_INST = {}
_CHP_CLS_READY = False
_CHP_WNDPROC = None


def _chp_dispatch(hwnd, msg, wp, lp):
    try:
        w = _CHP_INST.get(hwnd)
        if w is None:
            return u32.DefWindowProcW(hwnd, msg, wp, lp)
        return w._proc(hwnd, msg, wp, lp)
    except Exception as e:
        log('章节窗口分发异常: %r' % e)
        return u32.DefWindowProcW(hwnd, msg, wp, lp)


class ChapterWindow:
    """像手机闹钟那样上下滑动选章: 固定 10 行窗口, 滚轮/拖动滚动, 单击跳转

    按 50 章一组折叠: 组标题行可点开/收起, 打开时默认只展开当前章所在组,
    这样几百上千章也不用一路滚。
    """

    VISIBLE = 10
    GROUP = 50

    def __init__(self, app):
        self.app = app
        self.scale = app.scale
        s = self.scale
        self.PAD = int(round(12 * s))
        self.HEADER = int(round(34 * s))
        self.ROW = int(round(26 * s))
        self.WIDTH = int(round(420 * s))
        self.FOOTER = int(round(30 * s))
        self.hwnd = None
        self.total = 0
        self.scroll = 0.0
        self.hover = -1
        self.press_y = None
        self.press_scroll = 0.0
        self.dragging = False
        self._was_active = False
        self._tracking_leave = False
        self.expanded = set()        # 已展开的组号
        self._rows_cache = None
        self._load()

    def _load(self):
        b = self.app.book
        self.total = len(b.chapters) if b else 0
        cur = self.app.chap if b else 0
        self.expanded = {cur // self.GROUP} if self.total else set()
        self._rows_cache = None
        self.hover = -1
        rows = self._rows()
        pos = 0
        for i, r in enumerate(rows):
            if r[0] == 'c' and r[1] == cur:
                pos = i
                break
        self.scroll = self._clamp(float(pos - self.VISIBLE // 2))

    # ---- 折叠列表模型 ----
    def _rows(self):
        """把章节拍平成"行": ('g', 组号, 起章, 止章) 组标题 / ('c', 章索引)"""
        if self._rows_cache is not None:
            return self._rows_cache
        rows = []
        for start in range(0, self.total, self.GROUP):
            g = start // self.GROUP
            end = min(start + self.GROUP, self.total)      # 不含
            rows.append(('g', g, start, end))
            if g in self.expanded:
                for i in range(start, end):
                    rows.append(('c', i))
        self._rows_cache = rows
        return rows

    def _toggle_group(self, g):
        """展开/折叠一组, 组标题行留在原来的视觉位置不动"""
        rows = self._rows()
        arc = 0
        for i, r in enumerate(rows):
            if r[0] == 'g' and r[1] == g:
                arc = i
                break
        vis = arc - self.scroll
        if g in self.expanded:
            self.expanded.discard(g)
        else:
            self.expanded.add(g)
        self._rows_cache = None
        self.hover = -1
        self.scroll = self._clamp(round(arc - vis))
        self._redraw()

    # ---- 布局 ----
    def _max_scroll(self):
        return float(max(0, len(self._rows()) - self.VISIBLE))

    def _clamp(self, v):
        return max(0.0, min(float(v), self._max_scroll()))

    def _size(self):
        h = (self.PAD + self.HEADER + self.VISIBLE * self.ROW
             + self.FOOTER + self.PAD)
        return self.WIDTH, h

    def _list_top(self):
        return self.PAD + self.HEADER

    def _list_h(self):
        return self.VISIBLE * self.ROW

    def _hit(self, x, y):
        """命中的是"行"下标 (可能是组标题行), 越界返回 -1"""
        top = self._list_top()
        if not (self.PAD - 4 <= x <= self.WIDTH - self.PAD + 4):
            return -1
        if y < top or y >= top + self._list_h():
            return -1
        idx = int(self.scroll + (y - top) / float(self.ROW))
        return idx if 0 <= idx < len(self._rows()) else -1

    # ---- 显示 ----
    def show(self):
        self._ensure_class()
        w, h = self._size()
        pt = POINT()
        u32.GetCursorPos(ctypes.byref(pt))
        vl, vt, vr, vb = virtual_screen_rect()
        x = max(vl, min(pt.x - w // 2, vr - w))
        y = max(vt, min(pt.y - h // 3, vb - h))
        self.hwnd = u32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW, 'PeekReadChapWnd', tr('章节目录'),
            WS_POPUP | WS_CLIPCHILDREN, x, y, w, h, self.app.hwnd, None,
            k32.GetModuleHandleW(None), None)
        if not self.hwnd:
            log('章节窗口创建失败')
            return
        _CHP_INST[self.hwnd] = self
        try:
            u32.ShowWindow(self.hwnd, 8)
            self._foreground()
            self._redraw()
            self._modal()
        finally:
            _CHP_INST.pop(self.hwnd, None)
            self.hwnd = None

    def _foreground(self):
        attached = False
        tid_fg = 0
        tid_me = k32.GetCurrentThreadId()
        try:
            fg = u32.GetForegroundWindow()
            tid_fg = u32.GetWindowThreadProcessId(fg, None) if fg else 0
            if tid_fg and tid_fg != tid_me:
                attached = bool(u32.AttachThreadInput(tid_me, tid_fg, True))
            u32.SetForegroundWindow(self.hwnd)
            u32.SetFocus(self.hwnd)
        except Exception as e:
            log('章节窗口前台失败: %r' % e)
        finally:
            if attached:
                u32.AttachThreadInput(tid_me, tid_fg, False)

    def _ensure_class(self):
        global _CHP_CLS_READY, _CHP_WNDPROC
        if _CHP_CLS_READY:
            return
        _CHP_WNDPROC = WNDPROC(_chp_dispatch)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = _CHP_WNDPROC
        wc.hInstance = k32.GetModuleHandleW(None)
        wc.lpszClassName = 'PeekReadChapWnd'
        wc.hCursor = u32.LoadCursorW(None, IDC_ARROW)
        wc.hbrBackground = g32.GetStockObject(0)
        u32.RegisterClassExW(ctypes.byref(wc))
        _CHP_CLS_READY = True

    def _modal(self):
        msg = MSG()
        while self.hwnd and u32.IsWindow(self.hwnd):
            r = u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if r is None or r < 0:
                break
            if r == 0:
                u32.PostQuitMessage(int(msg.wParam))
                break
            if msg.message == WM_KEYDOWN:
                vk = int(msg.wParam)
                if vk == 0x1B:                 # Esc
                    self._close()
                    continue
                if vk == 0x28:                 # ↓
                    self._scroll_by(1)
                    continue
                if vk == 0x26:                 # ↑
                    self._scroll_by(-1)
                    continue
                if vk == 0x22:                 # PageDown
                    self._scroll_by(self.VISIBLE - 1)
                    continue
                if vk == 0x21:                 # PageUp
                    self._scroll_by(-(self.VISIBLE - 1))
                    continue
                if vk == 0x0D:                 # Enter: 打开/跳转当前视口第一行
                    self._activate(int(round(self.scroll)))
                    continue
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))

    def _scroll_by(self, d):
        ns = self._clamp(self.scroll + d)
        if abs(ns - self.scroll) > 1e-6:
            self.scroll = ns
            self._redraw()

    def _redraw(self):
        if self.hwnd and u32.IsWindow(self.hwnd):
            u32.InvalidateRect(self.hwnd, None, False)

    def _close(self):
        if self.hwnd and u32.IsWindow(self.hwnd):
            u32.DestroyWindow(self.hwnd)

    def _jump(self, idx):
        if not (0 <= idx < self.total):
            return
        self._close()
        try:
            self.app.goto_chapter(idx)
        except Exception as e:
            log('章节跳转失败: %r' % e)

    def _activate(self, row):
        """点/回车一行: 组标题 -> 折叠切换, 章节 -> 跳转"""
        rows = self._rows()
        if not (0 <= row < len(rows)):
            return
        r = rows[row]
        if r[0] == 'g':
            self._toggle_group(r[1])
        else:
            self._jump(r[1])

    # ---- 绘制 ----
    def _render(self):
        w, h = self._size()
        s = self.scale
        img = Image.new('RGBA', (w, h), (28, 30, 36, 255))
        dr = ImageDraw.Draw(img)
        dr.rectangle([0, 0, w - 1, h - 1], outline=(64, 70, 82, 255), width=1)
        f_head = menu_font(14 * s)
        f_sub = menu_font(11.5 * s)
        f_row = menu_font(12.5 * s)
        cur = self.app.chap
        chap_title = tr('章节目录')
        dr.text((self.PAD, self.PAD), chap_title, font=f_head,
                fill=(240, 243, 248, 255))
        if self.total:
            rng = tr('第 %d 章 / 共 %d 章') % (min(cur + 1, self.total), self.total)
        else:
            rng = tr('0 章')
        tx = self.PAD + int(round(f_head.getlength(chap_title))) + int(round(10 * s))
        dr.text((tx, self.PAD + int(round(3 * s))),
                rng, font=f_sub, fill=(154, 162, 176, 255))
        sep_y = self._list_top() - int(round(6 * s))
        dr.line([self.PAD, sep_y, w - self.PAD, sep_y], fill=(50, 54, 64, 255))

        top = self._list_top()
        list_h = self._list_h()
        if self.total == 0:
            dr.text((self.PAD + 4, top + list_h // 2 - int(8 * s)),
                    tr('没有章节'), font=f_sub, fill=(140, 148, 162, 255))
        else:
            # 行内容画在独立画布上再贴回, 滚到边界时自动裁掉半行
            rows = self._rows()
            buf = Image.new('RGBA', (w, list_h), (0, 0, 0, 0))
            bd = ImageDraw.Draw(buf)
            base = int(self.scroll)
            off = int(round((self.scroll - base) * self.ROW))
            rad = max(4, int(round(6 * s)))
            for vis in range(self.VISIBLE + 1):
                ri = base + vis
                if ri < 0 or ri >= len(rows):
                    continue
                y = vis * self.ROW - off
                if y <= -self.ROW or y >= list_h:
                    continue
                hovered = (ri == self.hover)
                if rows[ri][0] == 'g':
                    # ---- 组标题行: 三角形 + 第 a-b 章 ----
                    g, a, b = rows[ri][1], rows[ri][2], rows[ri][3]
                    opened = g in self.expanded
                    bd.rounded_rectangle(
                        [self.PAD - 4, y + 1, w - self.PAD + 2, y + self.ROW - 2],
                        rad, fill=(52, 57, 68, 255) if hovered else (41, 45, 54, 255))
                    cx = self.PAD + int(round(10 * s))
                    cy = y + self.ROW // 2
                    t = max(3, int(round(4 * s)))
                    if opened:      # 展开: 朝下的三角
                        bd.polygon([(cx - t, cy - t // 2), (cx + t, cy - t // 2),
                                    (cx, cy + t)], fill=(174, 188, 210, 255))
                    else:           # 折叠: 朝右的三角
                        bd.polygon([(cx - t // 2, cy - t), (cx - t // 2, cy + t),
                                    (cx + t, cy)], fill=(174, 188, 210, 255))
                    bd.text((self.PAD + int(round(22 * s)), y + int(round(4 * s))),
                            tr('第 %d-%d 章') % (a + 1, b), font=f_row,
                            fill=(208, 216, 230, 255))
                    cnt = tr('%d 章') % (b - a)
                    bd.text((w - self.PAD - int(round(10 * s)) - f_sub.getlength(cnt),
                             y + int(round(5 * s))), cnt, font=f_sub,
                            fill=(146, 154, 168, 255))
                    continue
                # ---- 章节行 ----
                i = rows[ri][1]
                is_cur = (i == cur)
                if is_cur:
                    bd.rounded_rectangle(
                        [self.PAD - 4, y + 1, w - self.PAD + 2, y + self.ROW - 2],
                        rad, fill=(48, 74, 116, 255))
                    bd.rounded_rectangle(
                        [self.PAD - 2, y + int(round(6 * s)),
                         self.PAD + max(1, int(round(2 * s))),
                         y + self.ROW - int(round(7 * s))],
                        1, fill=(112, 176, 255, 255))
                elif hovered:
                    bd.rounded_rectangle(
                        [self.PAD - 4, y + 1, w - self.PAD + 2, y + self.ROW - 2],
                        rad, fill=(44, 48, 57, 255))
                title = self.app.book.chapters[i][0].replace('\n', ' ').strip()
                # 标题本身已带"第N章"就不再重复编号
                if re.match(r'^第\s*\d+', title):
                    label = title
                else:
                    label = '%d. %s' % (i + 1, title)
                avail = w - self.PAD * 2 - int(round(34 * s))
                label = truncate_lines(label, f_row, avail, max_lines=1)[0]
                color = (250, 252, 255, 255) if is_cur else (214, 220, 230, 255)
                bd.text((self.PAD + int(round(18 * s)), y + int(round(4 * s))),
                        label, font=f_row, fill=color)
            img.alpha_composite(buf, (0, top))
            # 滚动条
            if len(rows) > self.VISIBLE:
                track_h = list_h
                bar_h = max(int(round(30 * s)),
                            int(track_h * self.VISIBLE / float(len(rows))))
                bar_y = top + int(round((track_h - bar_h) *
                                        self.scroll / max(1.0, self._max_scroll())))
                bw = max(3, int(round(4 * s)))
                bx1 = w - int(round(5 * s))
                dr.rounded_rectangle([bx1 - bw, bar_y, bx1, bar_y + bar_h], 2,
                                     fill=(124, 132, 148, 210))
        fy = h - self.PAD - self.FOOTER + int(round(6 * s))
        dr.text((self.PAD, fy),
                tr('滚轮 / 拖动 滑动 · 点组名折叠 · 点章节跳转 · Esc 关闭'),
                font=f_sub, fill=(146, 154, 168, 255))
        return img

    def _paint(self, hwnd):
        ps = PAINTSTRUCT()
        hdc = u32.BeginPaint(hwnd, ctypes.byref(ps))
        try:
            blit_rgba(hdc, 0, 0, self._render(), bg_rgb=(28, 30, 36))
        except Exception as e:
            log('章节窗口绘制异常: %r' % e)
        finally:
            u32.EndPaint(hwnd, ctypes.byref(ps))

    def _proc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_PAINT:
                self._paint(hwnd)
                return 0
            if msg == 0x0014:      # WM_ERASEBKGND
                return 1
            if msg == WM_MOUSEMOVE:
                if not self._tracking_leave:
                    tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT),
                                          TME_LEAVE, hwnd, 0)
                    if u32.TrackMouseEvent(ctypes.byref(tme)):
                        self._tracking_leave = True
                x = ctypes.c_short(lp & 0xFFFF).value
                y = ctypes.c_short((lp >> 16) & 0xFFFF).value
                if self.press_y is not None:
                    dy = y - self.press_y
                    if abs(dy) > int(3 * self.scale):
                        self.dragging = True
                    if self.dragging:
                        self.scroll = self._clamp(
                            self.press_scroll - dy / float(self.ROW))
                        self._redraw()
                    return 0
                hh = self._hit(x, y)
                if hh != self.hover:
                    self.hover = hh
                    self._redraw()
                return 0
            if msg == WM_MOUSELEAVE:
                self._tracking_leave = False
                if self.hover != -1:
                    self.hover = -1
                    self._redraw()
                return 0
            if msg == WM_LBUTTONDOWN:
                x = ctypes.c_short(lp & 0xFFFF).value
                y = ctypes.c_short((lp >> 16) & 0xFFFF).value
                self.press_y = y
                self.press_scroll = self.scroll
                self.dragging = False
                u32.SetCapture(hwnd)
                return 0
            if msg == WM_LBUTTONUP:
                if u32.GetCapture() == hwnd:
                    u32.ReleaseCapture()
                py, self.press_y = self.press_y, None
                if self.dragging:
                    self.dragging = False
                    self.scroll = self._clamp(round(self.scroll))   # 松手吸附整行
                    self._redraw()
                    return 0
                x = ctypes.c_short(lp & 0xFFFF).value
                y = ctypes.c_short((lp >> 16) & 0xFFFF).value
                row = self._hit(x, y)
                if row >= 0:
                    self._activate(row)
                elif py is not None and y < self._list_top():
                    self._close()
                return 0
            if msg in (WM_CAPTURECHANGED, WM_CANCELMODE):
                self.press_y = None
                self.dragging = False
                return 0
            if msg == WM_MOUSEWHEEL:
                delta = ctypes.c_short((wp >> 16) & 0xFFFF).value
                if delta:
                    self._scroll_by(-2 if delta > 0 else 2)
                return 0
            if msg == 0x0006:      # WM_ACTIVATE
                if (wp & 0xFFFF) == 0:
                    if self._was_active:
                        self._close()
                else:
                    self._was_active = True
                return 0
            if msg == WM_CLOSE:
                self._close()
                return 0
            return u32.DefWindowProcW(hwnd, msg, wp, lp)
        except Exception as e:
            log('章节窗口异常: %r' % e)
            return u32.DefWindowProcW(hwnd, msg, wp, lp)


# ================= 章节选择 / 数值输入 / 确认 / 热键捕获 弹窗 =================
_DLG_INSTANCES = {}
_DLG_CLASS_READY = False
_DLG_PROC = None


def _dlg_dispatch(hwnd, msg, wp, lp):
    try:
        d = _DLG_INSTANCES.get(hwnd)
        if d is None:
            return u32.DefWindowProcW(hwnd, msg, wp, lp)
        return d._proc(hwnd, msg, wp, lp)
    except Exception as e:
        log('弹窗分发异常: %r' % e)
        return u32.DefWindowProcW(hwnd, msg, wp, lp)


class MiniDialog:
    """极简原生弹窗 (不用 tkinter, 保证在主线程消息泵里跑)"""

    def __init__(self, owner, title, scale=1.0):
        self.owner = owner
        self.title = title
        self.scale = scale or 1.0
        self.mode = 'chapters'
        self.items = []
        self.hint = ''
        self.init = ''
        self.cur = 0
        self.result = None
        self.filtered = []
        self.collapsed = set()
        self.group_size = 50
        self.confirm_buttons = []   # confirm 模式: [(cid, label), ...]
        self.allow_bare = False
        self.hwnd = None
        self.h_list = None
        self.h_edit = None

    # ---- 对外入口 ----
    @classmethod
    def chapters(cls, owner, titles, cur=0, hint='', scale=1.0):
        d = cls(owner, (tr('章节目录') + ' · ' + hint) if hint else tr('章节目录'),
                scale=scale)
        d.mode = 'chapters'
        d.items = list(titles)
        d.cur = cur
        d.collapsed = {i // d.group_size for i in range(len(titles))}
        d.collapsed.discard(cur // d.group_size)
        d.show()
        return d.result

    @classmethod
    def input(cls, owner, title, hint, init='', scale=1.0):
        d = cls(owner, title, scale=scale)
        d.mode = 'input'
        d.hint = hint
        d.init = init
        d.show()
        return d.result

    @classmethod
    def confirm(cls, owner, title, hint, buttons, scale=1.0):
        """自定义按钮对话框。buttons=[(cid,label),...]，返回点中的 cid 或 None"""
        d = cls(owner, title, scale=scale)
        d.mode = 'confirm'
        d.hint = hint
        d.confirm_buttons = list(buttons)
        d.show()
        return d.result

    @classmethod
    def capture_hotkey(cls, owner, title, hint, allow_bare=False, scale=1.0):
        """捕获用户按下的组合键, 返回 spec 字符串 (如 'ctrl+alt+k') 或 None"""
        d = cls(owner, title, scale=scale)
        d.mode = 'hotkey'
        d.hint = hint
        d.allow_bare = allow_bare
        d.show()
        return d.result

    # ---- 窗口 ----
    def _ensure_class(self):
        global _DLG_CLASS_READY, _DLG_PROC
        if _DLG_CLASS_READY:
            return
        _DLG_PROC = WNDPROC(_dlg_dispatch)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = _DLG_PROC
        wc.hInstance = k32.GetModuleHandleW(None)
        wc.lpszClassName = 'PeekReadDlg'
        wc.hCursor = u32.LoadCursorW(None, IDC_ARROW)
        wc.hbrBackground = g32.GetStockObject(0)  # WHITE_BRUSH
        u32.RegisterClassExW(ctypes.byref(wc))
        _DLG_CLASS_READY = True

    def _s(self, v):
        return int(round(v * self.scale))

    def _child(self, clsname, text, style, x, y, w, h, cid):
        hh = u32.CreateWindowExW(0, clsname, text, WS_CHILD | WS_VISIBLE | style,
                                 x, y, w, h, self.hwnd, cid,
                                 k32.GetModuleHandleW(None), None)
        u32.SendMessageW(hh, WM_SETFONT, get_ui_hfont(self.scale) or 0, ctypes.c_void_p(1))
        return hh

    def show(self):
        self._ensure_class()
        is_chap = self.mode == 'chapters'
        is_confirm = self.mode == 'confirm'
        is_hotkey = self.mode == 'hotkey'
        if is_chap:
            W, H = self._s(480), self._s(620)
        elif is_confirm:
            W = self._s(460)
            lines_n = max(1, len(self.hint.split('\n')))
            H = self._s(84 + lines_n * 24)
        elif is_hotkey:
            W, H = self._s(420), self._s(170)
        else:
            W, H = self._s(430), self._s(190)
        style = WS_CAPTION | WS_SYSMENU | WS_POPUP
        r = RECT(0, 0, W, H)
        u32.AdjustWindowRectEx(ctypes.byref(r), style, False, WS_EX_TOPMOST)
        outer_w, outer_h = r.right - r.left, r.bottom - r.top
        sw, sh = u32.GetSystemMetrics(SM_CXSCREEN) or 1920, u32.GetSystemMetrics(SM_CYSCREEN) or 1080
        x = max(0, (sw - outer_w) // 2)
        y = max(0, (sh - outer_h) // 3)
        self.hwnd = u32.CreateWindowExW(
            WS_EX_TOPMOST, 'PeekReadDlg', self.title,
            style | WS_VISIBLE, x, y, outer_w, outer_h,
            self.owner, None, k32.GetModuleHandleW(None), None)
        if not self.hwnd:
            log('弹窗创建失败')
            return
        _DLG_INSTANCES[self.hwnd] = self
        try:
            cr = RECT()
            u32.GetClientRect(self.hwnd, ctypes.byref(cr))
            cw, ch = cr.right - cr.left, cr.bottom - cr.top

            if is_chap:
                self._child('STATIC', tr('点分组展开/折叠 · 双击章节跳转'), 0,
                            self._s(14), self._s(10), cw - self._s(28), self._s(20), 10)
                self.h_list = self._child('LISTBOX', '',
                                          WS_BORDER | WS_VSCROLL | WS_TABSTOP | 0x1,
                                          self._s(14), self._s(34),
                                          cw - self._s(28), ch - self._s(92), 12)
                self._child('STATIC', tr('章号'), 0, self._s(14), ch - self._s(44),
                            self._s(40), self._s(22), 15)
                self.h_edit = self._child('EDIT', '', ES_AUTOHSCROLL | WS_BORDER | WS_TABSTOP,
                                          self._s(58), ch - self._s(46),
                                          self._s(80), self._s(26), 11)
                self._child('BUTTON', tr('跳转'), WS_TABSTOP | 0x1,
                            cw - self._s(200), ch - self._s(46), self._s(86), self._s(30), 13)
                self._child('BUTTON', tr('取消'), WS_TABSTOP,
                            cw - self._s(104), ch - self._s(46), self._s(86), self._s(30), 14)
                self._fill()
            elif is_confirm:
                y_line = self._s(14)
                for line in self.hint.split('\n'):
                    self._child('STATIC', line, 0, self._s(16), y_line,
                                cw - self._s(32), self._s(22), 10)
                    y_line += self._s(24)
                n = len(self.confirm_buttons)
                bw, gap = self._s(118), self._s(12)
                total = n * bw + max(0, n - 1) * gap
                bx = max(self._s(12), cw - total - self._s(16))
                for i, (cid, label) in enumerate(self.confirm_buttons):
                    self._child('BUTTON', label,
                                WS_TABSTOP | (0x1 if i == 0 else 0),
                                bx + i * (bw + gap), ch - self._s(46), bw, self._s(30), cid)
            elif is_hotkey:
                self._child('STATIC', self.hint, 0, self._s(16), self._s(20),
                            cw - self._s(32), self._s(24), 10)
                tip = tr('请按下新的组合键…（老板键可用单键 `，Esc 取消）') if self.allow_bare \
                    else tr('请按下新的组合键…（需含 Ctrl/Alt/Shift，Esc 取消）')
                self._child('STATIC', tip, 0, self._s(16), self._s(56),
                            cw - self._s(32), self._s(28), 16)
                self._child('BUTTON', tr('取消'), WS_TABSTOP,
                            cw - self._s(104), ch - self._s(46), self._s(86), self._s(30), 14)
            else:
                self._child('STATIC', self.hint, 0, self._s(16), self._s(16),
                            cw - self._s(32), self._s(22), 10)
                self.h_edit = self._child('EDIT', self.init,
                                          ES_AUTOHSCROLL | WS_BORDER | WS_TABSTOP,
                                          self._s(16), self._s(46),
                                          cw - self._s(32), self._s(28), 11)
                self._child('BUTTON', tr('确定'), WS_TABSTOP | 0x1,
                            cw - self._s(200), ch - self._s(46), self._s(86), self._s(30), 13)
                self._child('BUTTON', tr('取消'), WS_TABSTOP,
                            cw - self._s(104), ch - self._s(46), self._s(86), self._s(30), 14)

            u32.ShowWindow(self.hwnd, 8)
            self._force_foreground()
            if self.h_edit:
                u32.SetFocus(self.h_list if self.mode == 'chapters' else self.h_edit)
                if self.mode == 'input':
                    u32.SendMessageW(self.h_edit, 0x00B1, 0, ctypes.c_void_p(-1))
            self._modal()
        finally:
            _DLG_INSTANCES.pop(self.hwnd, None)
            self.hwnd = None

    def _force_foreground(self):
        """SetForegroundWindow 常被系统前台锁拦掉, 用 AttachThreadInput 绕过"""
        attached = False
        tid_fg = 0
        tid_me = k32.GetCurrentThreadId()
        try:
            fg = u32.GetForegroundWindow()
            tid_fg = u32.GetWindowThreadProcessId(fg, None) if fg else 0
            if tid_fg and tid_fg != tid_me:
                attached = bool(u32.AttachThreadInput(tid_me, tid_fg, True))
            u32.SetForegroundWindow(self.hwnd)
            u32.SetFocus(self.hwnd)
        except Exception as e:
            log('前台切换失败: %r' % e)
        finally:
            if attached:
                u32.AttachThreadInput(tid_me, tid_fg, False)

    def _modal(self):
        msg = MSG()
        while self.hwnd and u32.IsWindow(self.hwnd):
            r = u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if r is None or r < 0:
                break
            if r == 0:
                u32.PostQuitMessage(int(msg.wParam))
                break
            if msg.message in (WM_KEYDOWN, WM_SYSKEYDOWN):
                if self.mode == 'hotkey':
                    self._capture_key(int(msg.wParam))
                    continue
                if msg.message == WM_KEYDOWN:
                    if msg.wParam == 0x1B:      # Esc
                        self._close()
                        continue
                    if msg.wParam == 0x0D:      # Enter (不影响 IME 的 VK_PROCESSKEY=0xE5)
                        self._confirm()
                        continue
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))

    def _edit_text(self):
        n = u32.GetWindowTextLengthW(self.h_edit)
        buf = ctypes.create_unicode_buffer(n + 2)
        u32.GetWindowTextW(self.h_edit, ctypes.cast(buf, wintypes.LPWSTR), n + 2)
        return buf.value

    def _lb_add(self, s):
        p = ctypes.cast(ctypes.c_wchar_p(s), ctypes.c_void_p)
        u32.SendMessageW(self.h_list, LB_ADDSTRING, 0, p)

    def _fill(self):
        """按 50 章一组折叠; 表项负数表示组标题(不可跳转)"""
        if not self.h_list:
            return
        u32.SendMessageW(self.h_list, LB_RESETCONTENT, 0, None)
        self.filtered = []
        n = len(self.items)
        for start in range(0, n, self.group_size):
            end = min(start + self.group_size, n) - 1
            g = start // self.group_size
            mark = '▶' if g in self.collapsed else '▼'
            self._lb_add(tr('%s 第 %d-%d 章  (%d章)') %
                         (mark, start + 1, end + 1, end - start + 1))
            self.filtered.append(-(g + 1))
            if g not in self.collapsed:
                for i in range(start, end + 1):
                    self._lb_add('    ' + self.items[i])
                    self.filtered.append(i)
        try:
            pos = self.filtered.index(self.cur)
        except ValueError:
            pos = 0
        u32.SendMessageW(self.h_list, LB_SETCURSEL, pos, None)
        u32.SendMessageW(self.h_list, LB_SETTOPINDEX, max(0, pos - 8), None)

    def _toggle_group(self, sel):
        """仅点击组标题行时展开/折叠该组"""
        if not (0 <= sel < len(self.filtered)):
            return
        idx = self.filtered[sel]
        if idx >= 0:
            return
        g = -idx - 1
        if g in self.collapsed:
            self.collapsed.discard(g)
        else:
            self.collapsed.add(g)
        self._fill()
        u32.SendMessageW(self.h_list, LB_SETTOPINDEX, max(0, sel - 3), None)

    def _confirm(self):
        if self.mode == 'confirm':
            self.result = (self.confirm_buttons[0][0]
                           if self.confirm_buttons else None)
            self._close()
            return
        if self.mode == 'input':
            self.result = self._edit_text().strip()
            self._close()
            return
        num = self._edit_text().strip()
        if num.isdigit() and self.items:
            self.result = max(0, min(int(num) - 1, len(self.items) - 1))
            self._close()
            return
        sel = u32.SendMessageW(self.h_list, LB_GETCURSEL, 0, None)
        if sel is None or sel < 0:
            sel = 0 if self.filtered else -1
        if sel is not None and 0 <= sel < len(self.filtered):
            idx = self.filtered[sel]
            if idx >= 0:
                self.result = idx
            elif self.items:
                self.result = min((-idx - 1) * self.group_size, len(self.items) - 1)
        self._close()

    def _capture_key(self, vk):
        """从按下的虚拟键构造 spec; 支持 WM_SYSKEYDOWN (Alt 组合键)"""
        MODVK = {0x11: 'ctrl', 0x12: 'alt', 0x10: 'shift', 0x5B: 'win', 0x5C: 'win'}
        if vk == 0x1B:      # Esc 取消
            self.result = None
            self._close()
            return
        if vk in MODVK:     # 单独按修饰键, 继续等
            return
        mods = []
        if u32.GetAsyncKeyState(0x11) & 0x8000:
            mods.append('ctrl')
        if u32.GetAsyncKeyState(0x12) & 0x8000:
            mods.append('alt')
        if u32.GetAsyncKeyState(0x10) & 0x8000:
            mods.append('shift')
        if (u32.GetAsyncKeyState(0x5B) & 0x8000) or \
           (u32.GetAsyncKeyState(0x5C) & 0x8000):
            mods.append('win')
        key = VK_REV.get(vk)
        if not key:
            return
        # 老板键允许单键 ` (0xC0); 其他必须至少一个修饰键, 避免误触
        if not mods and not (self.allow_bare and vk == 0xC0):
            return
        self.result = '+'.join(mods + [key])
        self._close()

    def _close(self):
        if self.hwnd and u32.IsWindow(self.hwnd):
            u32.DestroyWindow(self.hwnd)

    def _proc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_COMMAND:
                cid = wp & 0xFFFF
                code = (wp >> 16) & 0xFFFF
                if self.mode == 'confirm':
                    if code == 0 and any(c == cid for c, _ in self.confirm_buttons):
                        self.result = cid
                        self._close()
                    return 0
                if cid == 13:
                    self._confirm()
                elif cid == 14:
                    self._close()
                elif cid == 12:
                    if code == 1:      # LBN_SELCHANGE: 点组标题展开/折叠
                        sel = u32.SendMessageW(self.h_list, LB_GETCURSEL, 0, None)
                        self._toggle_group(sel)
                    elif code == LB_NOTIFY_DBLCLK:
                        self._confirm()
                return 0
            if msg == WM_CLOSE:
                self._close()
                return 0
            if msg == WM_DESTROY:
                _DLG_INSTANCES.pop(hwnd, None)
                return 0
            return u32.DefWindowProcW(hwnd, msg, wp, lp)
        except Exception as e:
            log('弹窗异常: %r' % e)
            return u32.DefWindowProcW(hwnd, msg, wp, lp)


# ================= 图片预览悬浮窗 (只预览当前页那一张; 拖动 / 滚轮缩放 / Esc 关闭) =================
_PRV_INST = {}
_PRV_CLS_READY = False
_PRV_WNDPROC = None


def _prv_dispatch(hwnd, msg, wp, lp):
    try:
        w = _PRV_INST.get(hwnd)
        if w is None:
            return u32.DefWindowProcW(hwnd, msg, wp, lp)
        return w._proc(hwnd, msg, wp, lp)
    except Exception as e:
        log('预览窗分发异常: %r' % e)
        return u32.DefWindowProcW(hwnd, msg, wp, lp)


class ImagePreviewWindow:
    """把「当前页」里那张插图按原始分辨率弹成可拖动、可滚轮缩放的悬浮窗。

    交互:
      - 左键拖动        移动窗口
      - 滚轮            放大 / 缩小 (以窗口中心为锚点)
      - 再次按预览热键 / 右键 / 双击 / Esc   关闭
    说明: 只在打开时绑定"这一页的这一张图"; 翻页、换章、换书或按老板键都会
          自动关闭, 所以不会出现"看着 A 页却弹出 B 页旧图"的误触发。
    """

    MIN_ZOOM = 0.06
    MAX_ZOOM = 6.0
    MAX_SIDE = 4200        # 窗口单边像素上限, 防止极端放大撑爆 DIB

    def __init__(self, app, name):
        self.app = app
        self.scale = app.scale
        self.name = name
        self.hwnd = None
        self._drag = None
        self._dc = self._bmp = self._old = self._bits = None
        self._dib_size = (0, 0)
        self.W = self.H = 0
        self.x = self.y = 0
        src = app.book.image(name, 100000000, cache=False)   # 原始分辨率, 不占书籍缩略图 LRU 缓存
        if src is None:
            raise ValueError(tr('图片解码失败'))
        if src.mode != 'RGBA':
            src = src.convert('RGBA')
        # 超大图先降一档做"工作副本", 缩放才跟手 (显示上限 MAX_SIDE 足够)
        long_side = max(src.width, src.height)
        if long_side > 3200:
            f = 3200.0 / long_side
            src = src.resize((max(1, int(src.width * f)),
                              max(1, int(src.height * f))), Image.LANCZOS)
        self.src = src
        self.zoom = self._clamp_zoom(self._initial_zoom())

    # ---- 缩放范围 ----
    def _clamp_zoom(self, z):
        z = max(self.MIN_ZOOM, min(self.MAX_ZOOM, float(z)))
        maxz = self.MAX_SIDE / float(max(1, max(self.src.width, self.src.height)))
        if z > maxz:
            z = max(self.MIN_ZOOM, maxz)
        return z

    def _initial_zoom(self):
        # 用单屏分辨率算黄金比例, 避免多屏拼接时把虚拟桌面总宽高算成 2 倍大
        sw = u32.GetSystemMetrics(SM_CXSCREEN) or 1920
        sh = u32.GetSystemMetrics(SM_CYSCREEN) or 1080
        # 初始大小参考黄金分割 (φ≈1.618): 高度取 1/φ²≈0.382 (约屏幕三分之一),
        # 宽度取 1/φ≈0.618 为上限。不再撑满屏幕, 想看细节再滚轮放大。
        fit = min((sw * 0.618) / max(1, self.src.width),
                  (sh * 0.382) / max(1, self.src.height))
        return min(1.0, fit)     # 小图保持原始像素, 不强行放大

    # ---- 绘制 ----
    def _render(self):
        z = self.zoom
        iw = max(1, int(round(self.src.width * z)))
        ih = max(1, int(round(self.src.height * z)))
        if (iw, ih) == self.src.size:
            scaled = self.src
        else:
            rs = Image.LANCZOS if (iw < self.src.width or ih < self.src.height) \
                else Image.BICUBIC
            scaled = self.src.resize((iw, ih), rs)
        pad = max(2, int(round(4 * self.scale)))
        W, H = iw + pad * 2, ih + pad * 2
        canvas = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        dr = ImageDraw.Draw(canvas)
        radius = max(4, int(round(7 * self.scale)))
        dr.rounded_rectangle([0, 0, W - 1, H - 1], radius=radius,
                             fill=(26, 28, 34, 244),
                             outline=(128, 134, 146, 215), width=1)
        # 透明 PNG 先预混到深色底上再按圆角贴入, 避免透明区域把底框抠穿
        patch = Image.new('RGBA', (iw, ih), (26, 28, 34, 244))
        patch.alpha_composite(scaled)
        if iw >= 6 and ih >= 6:
            mask = Image.new('L', (iw, ih), 0)
            ImageDraw.Draw(mask).rounded_rectangle(
                [0, 0, iw - 1, ih - 1], radius=max(2, radius - 2), fill=255)
            canvas.paste(patch, (pad, pad), mask)
        else:
            canvas.paste(patch, (pad, pad))
        return canvas

    # ---- 分层窗口缓冲 ----
    def _ensure_dib(self, w, h):
        if self._dc and self._bmp and self._dib_size == (w, h):
            return True
        self._release_dib()
        hdcScreen = u32.GetDC(None)
        if not hdcScreen:
            return False
        try:
            hdcMem = g32.CreateCompatibleDC(hdcScreen)
        finally:
            u32.ReleaseDC(None, hdcScreen)
        if not hdcMem:
            return False
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0
        pv = ctypes.c_void_p()
        bmp = g32.CreateDIBSection(hdcMem, ctypes.byref(bmi), 0,
                                   ctypes.byref(pv), None, 0)
        if not bmp or not pv:
            g32.DeleteDC(hdcMem)
            return False
        old = g32.SelectObject(hdcMem, bmp)
        self._dc, self._bmp, self._old, self._bits = hdcMem, bmp, old, pv
        self._dib_size = (w, h)
        return True

    def _release_dib(self):
        try:
            if self._dc:
                if self._old:
                    g32.SelectObject(self._dc, self._old)
                if self._bmp:
                    g32.DeleteObject(self._bmp)
                g32.DeleteDC(self._dc)
        except Exception:
            pass
        self._dc = self._bmp = self._old = self._bits = None
        self._dib_size = (0, 0)

    def _upload(self, img):
        if not (self.hwnd and u32.IsWindow(self.hwnd)):
            return False
        if img.mode != 'RGBA':
            img = img.convert('RGBA')
        w, h = img.size
        if not self._ensure_dib(w, h):
            return False
        r, g, b, a = img.split()
        a3 = Image.merge('RGBA', (a, a, a, Image.new('L', (w, h), 255)))
        data = ImageChops.multiply(img, a3).tobytes('raw', 'BGRA')
        ctypes.memmove(self._bits, data, len(data))
        self.W, self.H = w, h
        return True

    def _blit(self):
        if not (self.hwnd and u32.IsWindow(self.hwnd)) or not self._dc:
            return
        hdcScreen = u32.GetDC(None)
        if not hdcScreen:
            return
        try:
            pptDst = POINT(int(self.x), int(self.y))
            psize = SIZE(self.W, self.H)
            pptSrc = POINT(0, 0)
            blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
            u32.UpdateLayeredWindow(self.hwnd, hdcScreen,
                                    ctypes.byref(pptDst), ctypes.byref(psize),
                                    self._dc, ctypes.byref(pptSrc), 0,
                                    ctypes.byref(blend), ULW_ALPHA)
        finally:
            u32.ReleaseDC(None, hdcScreen)

    # ---- 位置 / 缩放 ----
    def _initial_pos(self, W, H):
        s = self.scale
        mx = int(round(float(self.app.cfg['x']) * s)) + self.app.W // 2
        my = int(round(float(self.app.cfg['y']) * s)) + self.app.H // 2
        x, y = mx - W // 2, my - H // 2
        vl, vt, vr, vb = virtual_screen_rect()
        x = vl if W > (vr - vl) else max(vl, min(x, vr - W))
        y = vt if H > (vb - vt) else max(vt, min(y, vb - H))
        return x, y

    def _clamp_pos(self, x, y):
        """预览窗边界: 允许四边移出屏幕(大图才能看到被截断的上下左右),
        只要屏幕内还留 keep_px 像素抓手, 就不至于把窗口拖丢。"""
        vl, vt, vr, vb = virtual_screen_rect()
        keep = 24
        W, H = self.W, self.H
        min_x = vl - max(0, W - keep)
        max_x = vr - keep
        min_y = vt - max(0, H - keep)
        max_y = vb - keep
        return max(min_x, min(int(x), max_x)), max(min_y, min(int(y), max_y))

    def _move_to(self, x, y):
        x, y = self._clamp_pos(int(x), int(y))
        if x == self.x and y == self.y:
            return
        self.x, self.y = x, y
        u32.SetWindowPos(self.hwnd, None, int(x), int(y), 0, 0,
                         SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOZORDER)

    def _set_zoom(self, factor):
        nz = self._clamp_zoom(self.zoom * factor)
        if abs(nz - self.zoom) < 1e-4:
            return
        cx, cy = self.x + self.W // 2, self.y + self.H // 2
        old_zoom = self.zoom
        self.zoom = nz
        img = self._render()
        if not self._upload(img):
            self.zoom = old_zoom
            return
        self.x, self.y = self._clamp_pos(cx - self.W // 2, cy - self.H // 2)
        self._blit()

    # ---- 窗口 ----
    def _ensure_class(self):
        global _PRV_CLS_READY, _PRV_WNDPROC
        if _PRV_CLS_READY:
            return
        _PRV_WNDPROC = WNDPROC(_prv_dispatch)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.style = CS_DBLCLKS
        wc.lpfnWndProc = _PRV_WNDPROC
        wc.hInstance = k32.GetModuleHandleW(None)
        wc.lpszClassName = 'PeekReadImgPreview'
        wc.hCursor = u32.LoadCursorW(None, IDC_SIZEALL)
        u32.RegisterClassExW(ctypes.byref(wc))
        _PRV_CLS_READY = True

    def _foreground(self):
        attached = False
        tid_fg = 0
        tid_me = k32.GetCurrentThreadId()
        try:
            fg = u32.GetForegroundWindow()
            tid_fg = u32.GetWindowThreadProcessId(fg, None) if fg else 0
            if tid_fg and tid_fg != tid_me:
                attached = bool(u32.AttachThreadInput(tid_me, tid_fg, True))
            u32.SetForegroundWindow(self.hwnd)
            u32.SetFocus(self.hwnd)
        except Exception as e:
            log('预览前台失败: %r' % e)
        finally:
            if attached:
                u32.AttachThreadInput(tid_me, tid_fg, False)

    def show(self):
        self._ensure_class()
        self.hwnd = u32.CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_TOPMOST,
            'PeekReadImgPreview', tr('图片预览'), WS_POPUP,
            0, 0, 16, 16, None, None, k32.GetModuleHandleW(None), None)
        if not self.hwnd:
            raise OSError('预览窗口创建失败 err=%d' % ctypes.get_last_error())
        _PRV_INST[self.hwnd] = self
        if not self._upload(self._render()):
            self.close()
            raise OSError('预览缓冲初始化失败')
        self.x, self.y = self._initial_pos(self.W, self.H)
        self._blit()
        u32.ShowWindow(self.hwnd, 8)                # SW_SHOWNA
        # 抢焦点, 这样滚轮缩放和 Esc 关闭才收得到 (全局热键不受影响)
        self._foreground()

    def close(self):
        self._end_drag()
        h = self.hwnd
        self.hwnd = None
        _PRV_INST.pop(h, None)
        self._release_dib()
        if getattr(self.app, '_preview_win', None) is self:
            self.app._preview_win = None
        if h and u32.IsWindow(h):
            u32.DestroyWindow(h)

    def _end_drag(self, release=True):
        if self._drag is None:
            return
        self._drag = None
        if release and u32.GetCapture() == self.hwnd:
            u32.ReleaseCapture()

    # ---- 消息 ----
    def _proc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_LBUTTONDOWN:
                pt = POINT()
                u32.GetCursorPos(ctypes.byref(pt))
                self._drag = (pt.x, pt.y, self.x, self.y)
                u32.SetCapture(hwnd)
                return 0
            if msg == WM_MOUSEMOVE:
                if self._drag:
                    try:
                        d = self._drag
                        pt = POINT()
                        u32.GetCursorPos(ctypes.byref(pt))
                        self._move_to(d[2] + (pt.x - d[0]), d[3] + (pt.y - d[1]))
                    except Exception:
                        self._end_drag()
                        raise
                return 0
            if msg == WM_LBUTTONUP:
                self._end_drag()
                return 0
            if msg in (WM_CAPTURECHANGED, WM_CANCELMODE):
                self._end_drag(release=False)
                return 0
            if msg == WM_MOUSEWHEEL:
                delta = ctypes.c_short((int(wp) >> 16) & 0xFFFF).value
                if delta != 0:
                    self._set_zoom(1.12 if delta > 0 else 1.0 / 1.12)
                return 0
            if msg == WM_KEYDOWN:
                vk = int(wp)
                if vk == 0x1B:                 # Esc
                    self.close()
                    return 0
                if vk == 0x25:                 # ←
                    self._move_to(self.x - 12, self.y)
                    return 0
                if vk == 0x26:                 # ↑
                    self._move_to(self.x, self.y - 12)
                    return 0
                if vk == 0x27:                 # →
                    self._move_to(self.x + 12, self.y)
                    return 0
                if vk == 0x28:                 # ↓
                    self._move_to(self.x, self.y + 12)
                    return 0
            if msg == WM_RBUTTONUP or msg == WM_LBUTTONDBLCLK:
                self.close()
                return 0
            if msg == WM_SETCURSOR:
                u32.SetCursor(u32.LoadCursorW(None, IDC_SIZEALL))
                return 1
            if msg == WM_CLOSE:
                self.close()
                return 0
            if msg == WM_DESTROY:
                _PRV_INST.pop(hwnd, None)
                self._release_dib()
                if getattr(self.app, '_preview_win', None) is self:
                    self.app._preview_win = None
                self.hwnd = None
                return 0
            return u32.DefWindowProcW(hwnd, msg, wp, lp)
        except Exception as e:
            log('预览窗异常: %r' % e)
            return u32.DefWindowProcW(hwnd, msg, wp, lp)


# ================= 自检与入口 =================
def selftest(paths):
    """无窗口解析/排版自检 (抽查, 不全量排版)"""
    for p in paths:
        t0 = time.time()
        b = Book(p)
        try:
            print('书:', b.title, '| 章节:', len(b.chapters),
                  '| 元数据耗时', round(time.time() - t0, 2), 's')
            lay = Layout(b, 520, 380, 15, 18)
            sample = [0]
            img_ch = None
            for i in range(min(40, len(b.chapters))):
                ttl, blocks = b.chapter_blocks(i)
                if any(k == 'img' for k, _ in blocks):
                    img_ch = i
                    break
            if img_ch is not None and img_ch != 0:
                sample.append(img_ch)
                print('  首个插图章节:', img_ch, b.chapters[img_ch][0][:24])
            for i in sample:
                t1 = time.time()
                pages = lay.pages(i)
                nimg = sum(1 for pg in pages for it in pg if it[0] == 'img')
                print('  第%d章: %d页, 图片块%d, 排版耗时%.2fs' %
                      (i, len(pages), nimg, time.time() - t1))
            render_idx = img_ch if img_ch is not None else 0
            pages = lay.pages(render_idx)
            target = 0
            for pi, pg in enumerate(pages):
                if any(it[0] == 'img' for it in pg):
                    target = pi
                    break
            img = Image.new('RGBA', (520, 380), (245, 242, 232, 255))
            dr = ImageDraw.Draw(img)
            for it in pages[target][:20]:
                if it[0] == 'text':
                    dr.text((18, it[2]), it[1], font=it[3], fill=(60, 58, 54, 255))
                elif it[3]:
                    img.paste(it[3], ((520 - it[3].width) // 2, it[2]), it[3])
            pixels = img.get_flattened_data() if hasattr(img, 'get_flattened_data') else img.getdata()
            nonbg = sum(1 for px in pixels if px[:3] != (245, 242, 232))
            print('  渲染页%d OK, 非背景像素=%d (证明文字/图片已画出)' %
                  (target, nonbg))
        finally:
            b.close()


def main():
    if '--selftest' in sys.argv:
        paths = [a for a in sys.argv[1:] if a != '--selftest']
        selftest(paths)
        return
    _enable_dpi_awareness()
    # 单实例互斥锁: 防止双击多次启动导致热键冲突与配置互相覆盖
    mutex = k32.CreateMutexW(None, False, 'Local\\PeekRead_SingleInstance')
    if mutex and ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        k32.CloseHandle(mutex)
        existing = u32.FindWindowW('PeekReadWnd', None)
        if existing:
            u32.PostMessageW(existing, WM_WAKE, 0, 0)
        return
    app = App(mutex_handle=mutex)
    try:
        app.run()
    finally:
        app._teardown()


if __name__ == '__main__':
    main()