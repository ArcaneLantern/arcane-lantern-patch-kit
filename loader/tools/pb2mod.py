# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""pb2mod.py: turn one of the kit's menu designs into a module for a bundle (ArcaneLantern Boot, session AL2, 2026-12-06).

The kit applies a menu design with a step library built from tables (camera_tests/CT6_memory_read_check/helper/expected_pb_<design>.h:
byte sites and guards in appFw.so, pointers, values in two of the application's maps, and a code block that the library places in
two new pages inside the camera application). This turns the same tables into the records of the bundle format, to be applied by the
loader's interpreter from outside the application, in the kit library's own order:
    guards; the byte sites of the first segment; the map values; the block; the pointers; the byte sites of the data segment.
The block goes into the ".code" slot at `code_off` (a multiple of 4096) and gets the page of the ".data" slot at `data_off`; its two
header words (where appFw.so is, where its data page is) are pointer records, so the bundle holds no run-time address.

`H` is what helper/emu_pb.header(design) returns (that parser is the one the kit's own emulation uses).
"""

FILE = "appFw.so"
CHUNK = 4096


def module(H, name, cls, code_off=0, data_off=0, version=1, needs=None, when=("session",)):
    """needs: (pointer address in appFw.so, offset in ".code") that an earlier module must have set (a design without a block
    whose code goes through another design's block)."""
    assert H["lib"] == FILE and code_off % 4096 == 0 and data_off % 4096 == 0
    ops = []
    site = lambda e: {"space": "app", "file": FILE, "addr": hex(e["off"])}
    for e in H["s0"] + H["ds"]:
        if e["kind"] in (0, 2):                            # a guard; a label slot (the block writes it later: until then it is as in the file)
            ops.append({"op": "guard", **site(e), "bytes": e["stock"].hex()})
    if needs:
        ops.append({"op": "ptr", "space": "app", "file": FILE, "addr": hex(needs[0]), "check": True,
                    "old": {"file": ".code", "off": needs[1]}, "new": {"file": ".code", "off": needs[1]}})
    for e in H["s0"]:
        if e["kind"] == 1:
            ops.append({"op": "write", **site(e), "old": e["stock"].hex(), "new": e["changed"].hex()})
    for t in H["trees"]:
        ops.append({"op": "tree", "space": "app", "file": FILE, "addr": hex(t["va"]), "key": t["key"], "old": t["old"], "new": t["new"]})
    blk = H["block"]
    if blk:
        assert len(blk) >= 32 and not any(blk[8:24]), "the block's two header words are the loader's to write"
        for lo, hi in [(0, 8)] + [(o, min(o + CHUNK, len(blk))) for o in range(24, len(blk), CHUNK)]:
            ops.append({"op": "write", "space": "app", "file": ".code", "addr": hex(code_off + lo), "old": bytes(hi - lo).hex(), "new": blk[lo:hi].hex()})
        ops.append({"op": "ptr", "space": "app", "file": ".code", "addr": hex(code_off + 8), "old": {"off": 0}, "new": {"file": FILE, "off": 0}})
        ops.append({"op": "ptr", "space": "app", "file": ".code", "addr": hex(code_off + 16), "old": {"off": 0}, "new": {"file": ".data", "off": data_off}})
    for p in H["ptr"]:
        assert blk, "a pointer needs a block"
        ops.append({"op": "ptr", "space": "app", "file": FILE, "addr": hex(p["va"]),
                    "old": {"file": FILE, "off": p["old"]}, "new": {"file": ".code", "off": code_off + p["new"]}})
    for e in H["ds"]:
        if e["kind"] == 1:
            ops.append({"op": "write", **site(e), "old": e["stock"].hex(), "new": e["changed"].hex()})
    return {"name": name, "version": version, "class": cls, "kind": "app-code" if cls == "code" else "patchset", "when": list(when), "ops": ops}


def code_pages(H):
    """How much of the ".code" slot the design's block takes (whole pages)."""
    return (len(H["block"]) + 4095) // 4096 * 4096
