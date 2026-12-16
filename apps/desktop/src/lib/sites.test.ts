// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The site map's helpers, on a small made-up map (no camera's addresses).

import { describe, expect, it } from "vitest";
import {
  describe as describeOp,
  fileFraction,
  fmtBytes,
  fmtOff,
  otherOps,
  rowsFor,
  sameShape,
  sharedLabels,
  type SiteOp,
  type SitesData,
  zoomWindow,
} from "./sites";

const op = (o: Partial<SiteOp> & Pick<SiteOp, "op" | "addr" | "off" | "label">): SiteOp => ({ file: "app.so", ...o });

function camera(model: string, base: number, writes: number[], extraGuard: number | null) {
  const ops: SiteOp[] = [
    op({ op: "guard", addr: "0x0", off: -base, label: "file header", bytes: "7f454c46" }),
    op({ op: "guard", addr: `0x${(base - 0x100).toString(16)}`, off: -0x100, label: "item", bytes: "8a05" }),
    ...(extraGuard === null ? [] : [op({ op: "guard", addr: `0x${(base + extraGuard).toString(16)}`, off: extraGuard, label: "guard 3", bytes: "0600" })]),
    ...writes.map((w, i) => op({ op: "write", addr: `0x${(base + w).toString(16)}`, off: w, label: `write ${i + 1}`, old: "00", new: "01" })),
  ];
  return {
    model,
    name: model,
    family: "made-up",
    firmware: "1.00",
    files: { "app.so": 0x100000 },
    features: { feat: { design: "feat_v1", badge: "works" as const, extension_status: "test", result: "works over the USB kit", runs: [], modules: [{ name: "feat_v1", anchor: "0x0", ops }] } },
  };
}

const DATA: SitesData = {
  format: "alsites/1",
  made_by: "test",
  features: [{ id: "feat", name: "Feat", summary: "", routes: ["card"] }],
  cameras: [camera("A", 0x8000, [0, 1, 5], -0x2000), camera("B", 0x9000, [0, 1, 5], 0x80), { ...camera("C", 0xa000, [0], null), features: {} }],
};

describe("the site map's rows", () => {
  const rows = rowsFor(DATA, "feat");

  it("keeps only the cameras that have the feature", () => {
    expect(rows.map((r) => r.camera.model)).toEqual(["A", "B"]);
  });

  it("puts every row in one window around the first write, leaving far places out", () => {
    const w = zoomWindow(rows);
    expect(w.from).toBeLessThan(-0x100);
    expect(w.to).toBeGreaterThan(0x80);
    expect(w.from).toBeGreaterThan(-0x2000); // the guard 8 KB away is pointed at, not drawn
  });

  it("sees the same shape when every camera's writes sit the same way", () => {
    expect(sameShape(rows)).toEqual([0, 1, 5]);
    const other = rowsFor({ ...DATA, cameras: [camera("A", 0x8000, [0, 1, 5], null), camera("B", 0x9000, [0, 2], null)] }, "feat");
    expect(sameShape(other)).toBeNull();
  });

  it("compares the places every camera has, and lists the rest per camera", () => {
    expect(sharedLabels(rows)).toEqual(["file header", "item", "write 1", "write 2", "write 3"]);
    expect(otherOps(rows, rows[0].feature).map((o) => o.label)).toEqual(["guard 3"]);
  });
});

describe("the words and numbers", () => {
  it("writes offsets with a true minus sign", () => {
    expect([fmtOff(0), fmtOff(0x114), fmtOff(-0x1c)]).toEqual(["0", "+0x114", "−0x1c"]);
  });

  it("writes sizes for people", () => {
    expect([fmtBytes(512), fmtBytes(9119), fmtBytes(98212632)]).toEqual(["512 B", "8.9 KB", "93.7 MB"]);
  });

  it("places an address within its file", () => {
    expect(fileFraction(op({ op: "write", addr: "0x80000", off: 0, label: "w" }), { "app.so": 0x100000 })).toBe(0.5);
    expect(fileFraction(op({ op: "write", addr: "0x80000", off: 0, label: "w" }), {})).toBe(0);
  });

  it("describes a write and a guard", () => {
    expect(describeOp(op({ op: "write", addr: "0x10", off: 5, label: "write 3", old: "00", new: "01" }))).toBe(
      "write 3: app.so 0x10 (+0x5 from the first write), 00 → 01",
    );
    expect(describeOp(op({ op: "guard", addr: "0x0", off: -16, label: "file header", bytes: "7f45" }))).toMatch(/checks 7f45$/);
  });
});
