"""Small Win32 helpers shared by the Windows-only backends.

ctypes only: no new dependency, and nothing here is imported on other platforms
except for the shared tag constant (which is plain data).
"""

from __future__ import annotations

import ctypes
import sys

# Marks our own injected events in dwExtraInfo so the input hook can tell
# agent input from real user input, like Quartz's kCGEventSourceUserData tag.
OUR_TAG = 0x05C7D1FE

_DPI_AWARE = False


def ensure_dpi_aware() -> None:
    """Put the process in per-monitor DPI-aware mode (once).

    Display rects, cursor positions and mouse injection then all share the
    same physical virtual-screen pixel space instead of being virtualized by
    Windows at non-100% scaling.
    """
    global _DPI_AWARE
    if _DPI_AWARE or sys.platform != "win32":
        return
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    # Windows 10 1703+ supports per-monitor awareness v2.
    set_context = getattr(user32, "SetProcessDpiAwarenessContext", None)
    if set_context and set_context(ctypes.c_void_p(-4)):
        _DPI_AWARE = True
        return

    # Earlier builds support v1. If the host already set a DPI mode, Windows
    # rejects changes. Verify that the current mode still gives physical pixels.
    shcore = ctypes.WinDLL("shcore", use_last_error=True)
    per_monitor = 2
    if shcore.SetProcessDpiAwareness(per_monitor) != 0:
        current = ctypes.c_int()
        if shcore.GetProcessDpiAwareness(None, ctypes.byref(current)) != 0 or current.value != per_monitor:
            raise RuntimeError("Per-monitor DPI awareness unavailable. Run Free Dive in a fresh Python process.")
    _DPI_AWARE = True


# ---------------------------------------------------------------- file trust
# The Windows half of providers/chatgpt.py's `_safe_owner`: a file or folder
# is trusted when it is owned by this user, Administrators, SYSTEM or
# TrustedInstaller, and no one else may change it (no allow ACE with a write,
# delete, permission or owner right for any other SID). A missing or null DACL
# (everyone may do anything) is not trusted.

_TRUSTED_SID_STRINGS = (
    "S-1-5-18",  # SYSTEM
    "S-1-5-32-544",  # BUILTIN\Administrators
    "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464",  # TrustedInstaller
    "S-1-3-0",  # CREATOR OWNER (only on inherit-only ACEs; harmless on the object)
)
_WRITE_RIGHTS = (
    0x0002  # FILE_WRITE_DATA / FILE_ADD_FILE
    | 0x0004  # FILE_APPEND_DATA / FILE_ADD_SUBDIRECTORY
    | 0x0040  # FILE_DELETE_CHILD
    | 0x00010000  # DELETE
    | 0x00040000  # WRITE_DAC
    | 0x00080000  # WRITE_OWNER
    | 0x10000000  # GENERIC_ALL
    | 0x40000000  # GENERIC_WRITE
)
_ALLOWED_ACE_TYPES = {0x0, 0x5, 0x9, 0xB}  # allowed, allowed-object, allowed-callback(-object)
_INHERIT_ONLY = 0x08


def _sid_from_string(text: str):
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.ConvertStringSidToSidW.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p)]
    sid = ctypes.c_void_p()
    if not advapi32.ConvertStringSidToSidW(ctypes.c_wchar_p(text), ctypes.byref(sid)):
        raise OSError(ctypes.get_last_error(), "ConvertStringSidToSidW")
    return sid  # LocalFree'd never: a handful, once per process


_TRUSTED_SIDS: list = []


def _current_user_sid():
    """The SID of this process's user, as a buffer that stays alive."""
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)
    ]
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
        raise OSError(ctypes.get_last_error(), "OpenProcessToken")
    try:
        size = wintypes.DWORD()
        advapi32.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))  # TokenUser
        buf = ctypes.create_string_buffer(size.value)
        if not advapi32.GetTokenInformation(token, 1, buf, size, ctypes.byref(size)):
            raise OSError(ctypes.get_last_error(), "GetTokenInformation")
    finally:
        kernel32.CloseHandle(token)
    sid = ctypes.c_void_p.from_buffer(buf).value  # TOKEN_USER.User.Sid
    _TRUSTED_SIDS.append(buf)  # keep the buffer the SID points into
    return ctypes.c_void_p(sid)


def _trusted_sids() -> list:
    if not _TRUSTED_SIDS:
        sids = [_current_user_sid()] + [_sid_from_string(s) for s in _TRUSTED_SID_STRINGS]
        _TRUSTED_SIDS.extend(sids)
    return [s for s in _TRUSTED_SIDS if isinstance(s, ctypes.c_void_p)]


def path_trusted(path: str) -> bool:
    """True when only this user, Administrators, SYSTEM or TrustedInstaller own
    and may change `path`. False on any doubt (an error, a null DACL)."""
    if sys.platform != "win32":
        return False
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32.GetNamedSecurityInfoW.argtypes = [
        wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
    ]
    advapi32.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi32.EqualSid.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    advapi32.IsValidSid.argtypes = [ctypes.c_void_p]
    advapi32.GetAce.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    try:
        trusted = _trusted_sids()
    except OSError:
        return False
    owner, dacl, sd = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    # SE_FILE_OBJECT = 1; OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION
    err = advapi32.GetNamedSecurityInfoW(str(path), 1, 0x1 | 0x4, ctypes.byref(owner), None, ctypes.byref(dacl), None,
                                         ctypes.byref(sd))
    if err != 0:
        return False
    try:
        if not owner.value or not any(advapi32.EqualSid(owner, s) for s in trusted):
            return False
        if not dacl.value:
            return False  # null DACL: full access for everyone
        count = ctypes.c_ushort.from_address(dacl.value + 4).value  # ACL.AceCount
        for i in range(count):
            ace = ctypes.c_void_p()
            if not advapi32.GetAce(dacl, i, ctypes.byref(ace)):
                return False
            ace_type = ctypes.c_ubyte.from_address(ace.value).value
            flags = ctypes.c_ubyte.from_address(ace.value + 1).value
            if ace_type not in _ALLOWED_ACE_TYPES or flags & _INHERIT_ONLY:
                continue  # deny ACEs and ACEs for children only do not grant anything here
            mask = ctypes.c_uint32.from_address(ace.value + 4).value
            if not mask & _WRITE_RIGHTS:
                continue
            if ace_type != 0x0:
                return False  # an object or callback ACE that grants writing: not understood, not trusted
            sid = ctypes.c_void_p(ace.value + 8)  # ACCESS_ALLOWED_ACE.SidStart
            if not advapi32.IsValidSid(sid) or not any(advapi32.EqualSid(sid, s) for s in trusted):
                return False
        return True
    finally:
        kernel32.LocalFree(sd)
