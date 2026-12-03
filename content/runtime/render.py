"""Run the upstream renderer with local IPC only, including its subprocesses."""

import ctypes
import errno
import os
import socket


class ArgComparison(ctypes.Structure):
    _fields_ = [
        ("argument", ctypes.c_uint),
        ("operation", ctypes.c_int),
        ("value", ctypes.c_uint64),
        ("mask", ctypes.c_uint64),
    ]


def restrict_network():
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_rule_add_array.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int,
        ctypes.c_uint, ctypes.POINTER(ArgComparison),
    ]
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    allow = 0x7FFF0000  # SCMP_ACT_ALLOW
    deny = 0x00050000 | errno.EPERM  # SCMP_ACT_ERRNO
    context = lib.seccomp_init(allow)
    if not context:
        raise RuntimeError("Cannot allocate the renderer seccomp filter")

    def deny_syscall(name, comparison=None):
        syscall = lib.seccomp_syscall_resolve_name(name.encode())
        if syscall < 0:
            raise RuntimeError(f"Cannot resolve {name} for renderer sandbox")
        result = lib.seccomp_rule_add_array(
            context, deny, syscall, int(comparison is not None),
            ctypes.byref(comparison) if comparison is not None else None,
        )
        if result < 0:
            raise OSError(-result, os.strerror(-result))

    try:
        # LibreOffice uses AF_UNIX for IPC. All network socket families are
        # denied, including raw sockets and IPv6. io_uring cannot create sockets
        # on behalf of this process after the filter is installed.
        non_unix = ArgComparison(0, 1, socket.AF_UNIX, 0)  # SCMP_CMP_NE
        deny_syscall("socket", non_unix)
        deny_syscall("socketpair", non_unix)
        deny_syscall("io_uring_setup")
        result = lib.seccomp_load(context)
        if result < 0:
            raise OSError(-result, os.strerror(-result))
    finally:
        lib.seccomp_release(context)


if __name__ == "__main__":
    restrict_network()
    os.execv("/usr/local/bin/python", ["python", "/worker.py"])
