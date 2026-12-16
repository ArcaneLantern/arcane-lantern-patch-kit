#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
#
# Builds devhelper.c into libJit.so for an AArch64 camera, freestanding, with the flags the Arcane Lantern kits use for
# their helpers. Needs Zig (https://ziglang.org), which carries its own cross compiler: `zig` on the PATH, or set ZIG,
# for example ZIG="python -m ziglang" after `pip install ziglang`.
#
#   sh build.sh [source.c] [out.so]
# then
#   alpk-dev check out.so --sha256 <the SHA-256 this prints>
set -eu
cd "$(dirname "$0")"
SRC="${1:-devhelper.c}"
OUT="${2:-libJit.so}"
ZIG="${ZIG:-zig}"
$ZIG cc -target aarch64-linux-gnu -std=gnu11 -O1 -Wall -Wextra -Werror -fPIC -shared -nostdlib -ffreestanding \
  -fno-stack-protector -fno-builtin -fno-asynchronous-unwind-tables -Wl,-soname,libJit.so -Wl,--no-undefined -Wl,-z,now \
  -g0 -s -Wl,-z,max-page-size=4096 "$SRC" -o "$OUT"
echo "built $OUT ($(wc -c < "$OUT") bytes)"
if command -v sha256sum >/dev/null 2>&1; then sha256sum "$OUT"; else shasum -a 256 "$OUT"; fi
