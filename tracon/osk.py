"""Windows touch keyboard (the on-screen keyboard tablets use).

The game draws its own command box, so Windows doesn't know it's a text field and won't open the
touch keyboard by itself. This asks Windows to show it, through the same COM interfaces other apps use:
  UIHostNoLaunch 4ce576fa-83dc-4f88-951c-9d0782b4e376 / ITipInvocation 37c994e7-432b-4834-a2f7-dce1f13b834b
    Toggle(hwnd) shows or hides the keyboard.
  FrameworkInputPane d5120aa3-46ba-44c5-822d-ca8092c1fc72 / IFrameworkInputPane
    5752238b-24f0-495a-82f1-2fd593056796, Location() -> the keyboard's rectangle (empty when closed),
    so show() never hides a keyboard that's already up.
Everything is best-effort: on other systems, or if Windows refuses, nothing happens.
"""
import os
import threading
import time

_lock = threading.Lock()


def supported():
    return os.name == "nt"


def _guid(s):
    import ctypes
    import uuid

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                    ("Data4", ctypes.c_ubyte * 8)]
    u = uuid.UUID(s)
    g = GUID()
    g.Data1, g.Data2, g.Data3 = u.fields[0], u.fields[1], u.fields[2]
    for i, b in enumerate(u.bytes[8:]):
        g.Data4[i] = b
    return g


def _create(clsid, iid):
    import ctypes
    ole32 = ctypes.windll.ole32
    ole32.CoInitialize(None)
    p = ctypes.c_void_p()
    c, i = _guid(clsid), _guid(iid)
    CLSCTX_ALL = 0x1 | 0x2 | 0x4 | 0x10
    hr = ole32.CoCreateInstance(ctypes.byref(c), None, CLSCTX_ALL, ctypes.byref(i), ctypes.byref(p))
    if hr != 0 or not p.value:
        raise OSError(f"CoCreateInstance {clsid}: 0x{hr & 0xffffffff:08x}")
    return p


def _method(p, index, *argtypes):
    import ctypes
    vtbl = ctypes.cast(p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
    return proto(vtbl[index])


def _release(p):
    try:
        _method(p, 2)(p)
    except Exception:  # noqa: BLE001
        pass


def is_open():
    """True/False if Windows says whether the touch keyboard is showing, None if it can't tell."""
    if not supported():
        return None
    import ctypes
    from ctypes import wintypes
    try:
        p = _create("d5120aa3-46ba-44c5-822d-ca8092c1fc72", "5752238b-24f0-495a-82f1-2fd593056796")
    except Exception:  # noqa: BLE001
        return None
    try:
        rect = wintypes.RECT()
        # IUnknown (0-2), Advise (3), AdviseWithHWND (4), Unadvise (5), Location (6)
        hr = _method(p, 6, ctypes.POINTER(wintypes.RECT))(p, ctypes.byref(rect))
        if hr != 0:
            return None
        return (rect.right - rect.left) > 0 and (rect.bottom - rect.top) > 0
    finally:
        _release(p)


def _start_tabtip():
    common = os.environ.get("CommonProgramW6432") or os.environ.get("CommonProgramFiles") or \
        r"C:\Program Files\Common Files"
    exe = os.path.join(common, "microsoft shared", "ink", "TabTip.exe")
    if os.path.exists(exe):
        try:
            os.startfile(exe)  # noqa: S606 - Windows' own touch keyboard host
            return True
        except OSError:
            pass
    return False


def _toggle():
    import ctypes
    from ctypes import wintypes
    try:
        p = _create("4ce576fa-83dc-4f88-951c-9d0782b4e376", "37c994e7-432b-4834-a2f7-dce1f13b834b")
    except OSError:
        if not _start_tabtip():                # the keyboard host isn't running yet: start it, try again
            raise
        time.sleep(0.6)
        p = _create("4ce576fa-83dc-4f88-951c-9d0782b4e376", "37c994e7-432b-4834-a2f7-dce1f13b834b")
    try:
        hwnd = ctypes.windll.user32.GetDesktopWindow()
        hr = _method(p, 3, wintypes.HWND)(p, hwnd)          # ITipInvocation::Toggle
        if hr != 0:
            raise OSError(f"Toggle: 0x{hr & 0xffffffff:08x}")
    finally:
        _release(p)


def _run(want_open, done):
    ok, err = False, ""
    try:
        with _lock:
            now = is_open()
            if now is None or now != want_open:
                _toggle()
            ok = True
    except Exception as e:  # noqa: BLE001
        err = str(e)[:100]
    if done:
        done(ok, err)


def show(done=None):
    """Bring up the touch keyboard (in the background; done(ok, error) is called afterwards)."""
    if supported():
        threading.Thread(target=_run, args=(True, done), daemon=True).start()


def hide(done=None):
    if supported():
        threading.Thread(target=_run, args=(False, done), daemon=True).start()


def toggle(done=None):
    if supported():
        def job():
            ok, err = False, ""
            try:
                with _lock:
                    _toggle()
                ok = True
            except Exception as e:  # noqa: BLE001
                err = str(e)[:100]
            if done:
                done(ok, err)
        threading.Thread(target=job, daemon=True).start()


__all__ = ["supported", "show", "hide", "toggle", "is_open"]
