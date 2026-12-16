# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The coprocessor writer for test_cpw.py: assembled and checked by loader/build.py, with the body's facts."""
import sys

import support

sys.path.insert(0, str(support.LOADER))
import build as B  # noqa: E402

MAGIC = 0x32575043
SAVED = [(what, int(s, 16), int(n, 16)) for what, s, n in support.body()["coprocessor"]["saved_areas"]]


def policy_windows():
    return B.body_windows(support.body())


def assemble():
    out = support.LOADER / "out" / "tests"
    gen = support.body_header()
    info = B.build_writer(out, gen, support.body())
    text = (out / "cpw.bin").read_bytes()
    info.update(lit_job=len(text) - 16, lit_fp=len(text) - 8)
    return text, info
