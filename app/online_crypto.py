"""AES-256-GCM via Windows CNG (bcrypt.dll), no extra Python packages.

No homemade cryptography. Online mode is Windows-only; LAN remains available.
"""
import base64
import ctypes as C
from ctypes import wintypes as W
import os
import secrets

MAX = 2 * 1024 * 1024 + 65536
PBYTE = C.POINTER(C.c_ubyte)


class AuthInfo(C.Structure):
    _fields_ = [
        ("cbSize", W.ULONG), ("dwInfoVersion", W.ULONG),
        ("pbNonce", PBYTE), ("cbNonce", W.ULONG),
        ("pbAuthData", PBYTE), ("cbAuthData", W.ULONG),
        ("pbTag", PBYTE), ("cbTag", W.ULONG),
        ("pbMacContext", PBYTE), ("cbMacContext", W.ULONG),
        ("cbAAD", W.ULONG), ("cbData", C.c_ulonglong), ("dwFlags", W.ULONG),
    ]


def _dll():
    if os.name != "nt":
        raise RuntimeError("Online-Modus benötigt Windows-Kryptografie (CNG).")
    dll = C.WinDLL("bcrypt.dll")
    H = C.c_void_p
    U = W.ULONG
    P = C.POINTER(U)
    functions = {
        "BCryptOpenAlgorithmProvider": [C.POINTER(H), W.LPCWSTR, W.LPCWSTR, U],
        "BCryptSetProperty": [H, W.LPCWSTR, PBYTE, U, U],
        "BCryptGetProperty": [H, W.LPCWSTR, PBYTE, U, P, U],
        "BCryptGenerateSymmetricKey": [H, C.POINTER(H), PBYTE, U, PBYTE, U, U],
        "BCryptEncrypt": [H, PBYTE, U, C.c_void_p, PBYTE, U, PBYTE, U, P, U],
        "BCryptDecrypt": [H, PBYTE, U, C.c_void_p, PBYTE, U, PBYTE, U, P, U],
        "BCryptDestroyKey": [H],
        "BCryptCloseAlgorithmProvider": [H, U],
    }
    for name, args in functions.items():
        fn = getattr(dll, name)
        fn.argtypes = args
        fn.restype = C.c_long
    return dll


def _check(status):
    if status != 0:
        raise ValueError("Online-Nachricht konnte nicht sicher verarbeitet werden.")


def _buf(data):
    return (C.c_ubyte * max(1, len(data))).from_buffer_copy(data or b"\0")


def _crypt(key, data, nonce, aad, tag=None):
    if len(key) != 32 or len(nonce) != 12 or len(data) > MAX or len(aad) > 1024:
        raise ValueError("Ungültige kryptografische Nachricht.")
    dll = _dll()
    alg, handle = C.c_void_p(), C.c_void_p()
    _check(dll.BCryptOpenAlgorithmProvider(C.byref(alg), "AES", None, 0))
    key_buffer = _buf(key)
    obj = None
    try:
        mode = C.create_unicode_buffer("ChainingModeGCM")
        _check(dll.BCryptSetProperty(alg, "ChainingMode", C.cast(mode, PBYTE), C.sizeof(mode), 0))
        length, got = W.ULONG(), W.ULONG()
        _check(dll.BCryptGetProperty(alg, "ObjectLength", C.cast(C.byref(length), PBYTE), C.sizeof(length), C.byref(got), 0))
        obj = (C.c_ubyte * length.value)()
        _check(dll.BCryptGenerateSymmetricKey(alg, C.byref(handle), obj, length.value, key_buffer, len(key), 0))
        nonce_buf, aad_buf = _buf(nonce), _buf(aad)
        tag_buf = _buf(tag if tag is not None else bytes(16))
        inp, out = _buf(data), (C.c_ubyte * max(1, len(data)))()
        info = AuthInfo()
        info.cbSize, info.dwInfoVersion = C.sizeof(info), 1
        info.pbNonce, info.cbNonce = nonce_buf, len(nonce)
        info.pbAuthData, info.cbAuthData = aad_buf, len(aad)
        info.pbTag, info.cbTag = tag_buf, 16
        actual = W.ULONG()
        fn = dll.BCryptEncrypt if tag is None else dll.BCryptDecrypt
        _check(fn(handle, inp, len(data), C.byref(info), None, 0, out, len(data), C.byref(actual), 0))
        if actual.value != len(data):
            raise ValueError("Kryptografische Länge stimmt nicht.")
        return bytes(out[:actual.value]), bytes(tag_buf)
    finally:
        if handle.value:
            dll.BCryptDestroyKey(handle)
        C.memset(key_buffer, 0, len(key_buffer))
        if obj is not None:
            C.memset(obj, 0, len(obj))
        dll.BCryptCloseAlgorithmProvider(alg, 0)


def seal(key, data, aad):
    nonce = secrets.token_bytes(12)
    encrypted, tag = _crypt(key, data, nonce, aad)
    return base64.urlsafe_b64encode(nonce + tag + encrypted).decode("ascii")


def unseal(key, value, aad):
    if not isinstance(value, str) or len(value) > (MAX + 28) * 4 // 3 + 4:
        raise ValueError("Verschlüsselte Nachricht zu groß.")
    raw = base64.b64decode(value.encode("ascii"), altchars=b"-_", validate=True)
    if len(raw) < 28:
        raise ValueError("Verschlüsselte Nachricht zu kurz.")
    return _crypt(key, raw[28:], raw[:12], aad, raw[12:28])[0]


def check_available():
    key = bytes(32)
    if unseal(key, seal(key, b"SLM", b"test"), b"test") != b"SLM":
        raise RuntimeError("Windows-Kryptografie nicht verfügbar.")
