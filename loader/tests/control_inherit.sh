#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Control: does the check see the fault? Each gate is started holding two descriptors of the starting shell (7 and 8) besides
# 0, 1, 2. It cannot make its lock here (no /tmp_wbshd), so it ends after its ten seconds; at second 3 its descriptors are listed.
OLD="$1"
NEW="$2"
W=$(mktemp -d)
cp "$OLD" "$W/old_gate"
cp "$NEW" "$W/new_gate"
chmod +x "$W/old_gate" "$W/new_gate"
for g in old_gate new_gate; do
    ( exec 7</etc/hostname 8</etc/passwd; exec qemu-aarch64 "$W/$g" ) &
    pid=$!
    sleep 3
    echo "== $g (pid $pid, $(stat -c %s "$W/$g") bytes): descriptors held at second 3, session $(ps -o sid= -p $pid | tr -d ' ')"
    ls -l /proc/$pid/fd 2>/dev/null | awk 'NR>1 {print "   " $9, $10, $11}'
    echo "   count: $(ls /proc/$pid/fd 2>/dev/null | wc -l)"
    wait $pid
done
rm -rf "$W"
