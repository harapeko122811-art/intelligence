"""Helpers for handling secrets.

LIMITATION (documented in SPEC.md): CPython cannot guarantee that secret
bytes are erased from memory. ``bytes``/``str`` objects are immutable and may
be copied by the interpreter, the allocator or the OS (swap, core dumps).
``wipe`` overwrites the mutable buffers we control; it is best effort only.
"""

from __future__ import annotations

import getpass
import os
import sys


def wipe(buf: bytearray | None) -> None:
    if buf is None:
        return
    for i in range(len(buf)):
        buf[i] = 0


def read_secret(prompt: str, *, env_var: str | None = None, confirm: bool = False) -> str:
    """Read a passphrase from the terminal (no echo).

    ``env_var`` (explicit opt-in via a CLI flag) allows non-interactive use for
    scripts and tests. The value is never logged or printed.
    """
    if env_var:
        value = os.environ.get(env_var)
        if value is None:
            raise SystemExit(f"環境変数 {env_var} が設定されていません")
        return value
    if not sys.stdin.isatty():
        raise SystemExit("端末が無いためパスフレーズを入力できません。"
                         "非対話で使う場合は --pass-env 等で環境変数名を指定してください")
    value = getpass.getpass(prompt)
    if confirm:
        again = getpass.getpass("確認のためもう一度入力してください: ")
        if again != value:
            raise SystemExit("入力が一致しません")
    return value
