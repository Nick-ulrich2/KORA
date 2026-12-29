"""Utilitaires de libération mémoire pour instances à RAM limitée (ex. Render Free 512 Mo)."""

from __future__ import annotations

import ctypes
import gc
import sys

_LIBC: ctypes.CDLL | None = None
_LIBC_CHECKED = False


def reclaim_memory() -> None:
    """Force le ramasse-miettes Python et libère le tas glibc inutilisé sous Linux."""
    gc.collect()
    if not sys.platform.startswith("linux"):
        return
    global _LIBC, _LIBC_CHECKED
    if not _LIBC_CHECKED:
        _LIBC_CHECKED = True
        try:
            _LIBC = ctypes.CDLL("libc.so.6")
        except OSError:
            _LIBC = None
    if _LIBC is not None:
        try:
            _LIBC.malloc_trim(0)
        except Exception:
            pass
