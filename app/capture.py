"""Audio of the Spotify desktop app on Windows, and of nothing else.

Uses WASAPI process loopback (Windows 10 2004 or later) through ctypes. Samples are
handed over in memory and never written anywhere.
"""
import ctypes as C
import sys
import threading
import time
import uuid

import numpy as np

PROCESS_CHECK_SECONDS = 2


class CaptureError(Exception):
    """str() is one of: unsupported, not_running, failed."""


def capture_spotify(stop, rate):
    """Yield blocks of mono samples in [-1, 1] until `stop` is set."""
    if sys.platform != "win32":
        raise CaptureError("unsupported")
    pid = _spotify_pid()
    if pid is None:
        raise CaptureError("not_running")
    ole32 = C.OleDLL("ole32")
    ole32.CoInitializeEx(None, 0)
    client = reader = None
    try:
        client = _activate(pid)
        _call(client, 3, (C.c_int, C.c_uint32, C.c_int64, C.c_int64, C.c_void_p, C.c_void_p),
              0, 0x80000000 | 0x00020000, 2_000_000, 0, C.byref(_Format(1, 1, rate, rate * 2, 2, 16, 0)), None)
        reader = C.c_void_p()
        _call(client, 14, (C.c_void_p, C.c_void_p), C.byref(_guid("C8ADBD64-E71E-48a0-A4DE-185C395CD317")), C.byref(reader))
        _call(client, 10, ())
        checked = time.monotonic()
        while not stop.wait(0.02):
            block = _read(reader)
            if len(block):
                yield block
            if time.monotonic() - checked > PROCESS_CHECK_SECONDS:
                checked = time.monotonic()
                if _spotify_pid() != pid:
                    raise CaptureError("not_running")
        _call(client, 11, ())
    except OSError as e:
        raise CaptureError("failed") from e
    finally:
        for pointer in (reader, client):
            if pointer:
                _release(pointer)
        ole32.CoUninitialize()


def _read(reader):
    blocks = []
    while True:
        frames = C.c_uint32()
        _call(reader, 5, (C.c_void_p,), C.byref(frames))
        if not frames.value:
            return np.concatenate(blocks) / 32768 if blocks else np.zeros(0)
        data, flags = C.c_void_p(), C.c_uint32()
        _call(reader, 3, (C.c_void_p,) * 5, C.byref(data), C.byref(frames), C.byref(flags), None, None)
        silent = flags.value & 2
        blocks.append(np.zeros(frames.value) if silent
                      else np.frombuffer(C.string_at(data, frames.value * 2), "<i2").astype(float))
        _call(reader, 4, (C.c_uint32,), frames.value)


class _Process(C.Structure):
    _fields_ = [("size", C.c_uint32), ("usage", C.c_uint32), ("pid", C.c_uint32), ("heap", C.c_void_p),
                ("module", C.c_uint32), ("threads", C.c_uint32), ("parent", C.c_uint32),
                ("priority", C.c_int32), ("flags", C.c_uint32), ("exe", C.c_wchar * 260)]


def _spotify_pid():
    """The process at the top of Spotify's tree; its children play the audio."""
    kernel = C.WinDLL("kernel32")
    kernel.CreateToolhelp32Snapshot.restype = C.c_void_p
    kernel.CloseHandle.argtypes = [C.c_void_p]
    for f in (kernel.Process32FirstW, kernel.Process32NextW):
        f.argtypes = [C.c_void_p, C.c_void_p]
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    entry, parents = _Process(), {}
    entry.size = C.sizeof(entry)
    more = kernel.Process32FirstW(snapshot, C.byref(entry))
    while more:
        if entry.exe.lower() == "spotify.exe":
            parents[entry.pid] = entry.parent
        more = kernel.Process32NextW(snapshot, C.byref(entry))
    kernel.CloseHandle(snapshot)
    return next((pid for pid, parent in parents.items() if parent not in parents), None)


# COM plumbing

class _Format(C.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("tag", C.c_uint16), ("channels", C.c_uint16), ("rate", C.c_uint32), ("bytes", C.c_uint32),
                ("align", C.c_uint16), ("bits", C.c_uint16), ("extra", C.c_uint16)]


class _Activation(C.Structure):
    _fields_ = [("type", C.c_int), ("pid", C.c_uint32), ("mode", C.c_int)]


class _Blob(C.Structure):
    _fields_ = [("vt", C.c_uint16), ("reserved", C.c_uint16 * 3), ("size", C.c_uint32), ("data", C.c_void_p)]


_Guid = C.c_ubyte * 16
if sys.platform == "win32":
    _Query = C.WINFUNCTYPE(C.c_long, C.c_void_p, C.POINTER(_Guid), C.POINTER(C.c_void_p))
    _Count = C.WINFUNCTYPE(C.c_ulong, C.c_void_p)
    _Done = C.WINFUNCTYPE(C.c_long, C.c_void_p, C.c_void_p)


def _guid(text):
    return _Guid(*uuid.UUID(text).bytes_le)


def _call(pointer, index, types, *args):
    table = C.cast(C.cast(pointer, C.POINTER(C.c_void_p))[0], C.POINTER(C.c_void_p))
    return C.WINFUNCTYPE(C.HRESULT, C.c_void_p, *types)(table[index])(pointer, *args)


def _release(pointer):
    table = C.cast(C.cast(pointer, C.POINTER(C.c_void_p))[0], C.POINTER(C.c_void_p))
    _Count(table[2])(pointer)


def _activate(pid):
    done = threading.Event()
    known = {bytes(_guid(g)) for g in (
        "00000000-0000-0000-C000-000000000046",   # IUnknown
        "94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90",   # IAgileObject
        "41D949AB-9862-444A-80F6-C261334DA5EB")}  # completion handler

    def query(this, iid, out):
        found = bytes(iid[0]) in known
        out[0] = this if found else None
        return 0 if found else -2147467262

    def completed(this, operation):
        done.set()
        return 0

    callbacks = (_Query(query), _Count(lambda this: 1), _Count(lambda this: 1), _Done(completed))
    table = (C.c_void_p * 4)(*(C.cast(f, C.c_void_p).value for f in callbacks))
    handler = C.c_void_p(C.addressof(table))
    activation = _Activation(1, pid, 0)  # process loopback, including the process tree
    blob = _Blob(65, (C.c_uint16 * 3)(), C.sizeof(activation), C.addressof(activation))
    operation, client, result = C.c_void_p(), C.c_void_p(), C.c_long()
    C.OleDLL("mmdevapi").ActivateAudioInterfaceAsync(
        C.c_wchar_p("VAD\\Process_Loopback"), C.byref(_guid("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2")),
        C.byref(blob), C.byref(handler), C.byref(operation))
    try:
        if not done.wait(5):
            raise CaptureError("failed")
        _call(operation, 3, (C.c_void_p, C.c_void_p), C.byref(result), C.byref(client))
        if result.value < 0:
            raise CaptureError("failed")
        return client
    finally:
        _release(operation)
