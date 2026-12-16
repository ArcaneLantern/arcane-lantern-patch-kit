// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The cameras as data: the list comes from the catalogue (src/generated/bodies.json, made by `npm run catalogue`), nothing
// about a body is typed into the app.

import { describe, expect, it } from "vitest";
import { BODIES, BODIES_CATALOGUE, bodiesFrom, bodyById, PLAN_COLUMNS, planOf } from "./bodies";
import { matchBody } from "./usb";

describe("the list of cameras", () => {
  it("is the catalogue's: every body named, with its firmware, menus and line, each id once", () => {
    expect(BODIES.length).toBeGreaterThan(0);
    expect(BODIES_CATALOGUE).toMatch(/^[0-9a-f]{16}$/);
    expect(new Set(BODIES.map((b) => b.id)).size).toBe(BODIES.length);
    for (const b of BODIES) {
      expect(b.name && b.short && b.model && b.stage, b.id).toBeTruthy();
      expect(b.firmware.length, b.id).toBeGreaterThan(0);
      expect(b.read.every((f) => b.firmware.includes(f)), b.id).toBe(true);
      expect(b.menus.version, b.id).toMatch(/^MENU › /);
      expect(["Alpha", "Cinema Line", "ZV"]).toContain(b.line);
      for (const col of Object.keys(b.plans)) expect(PLAN_COLUMNS.map((c) => c.id), b.id).toContain(col);
    }
  });

  it("keeps the A7 IV's facts read, and offers a body whose facts are not read by name only", () => {
    expect(bodyById("a7iv")).toMatchObject({ model: "ILCE-7M4", firmware: ["6.02"], read: ["6.02"], short: "A7 IV", name: "Alpha 7 IV" });
    expect(bodyById("a7c").read).toEqual([]);
  });

  it("tells the FX3 and the FX3A apart by the name each gives over USB", () => {
    expect(matchBody("ILME-FX3")?.id).toBe("fx3");
    expect(matchBody("ILME-FX3A")?.id).toBe("fx3a");
  });

  it("gives the Plans tab's cells, none where the kit says nothing", () => {
    expect(planOf(bodyById("a7iv"), "og4k")).toBe("works");
    expect(planOf(bodyById("a7c"), "og4k")).toBe("none");
  });

  it("is empty without the file, and falls back to the first body for an id the catalogue no longer has", () => {
    expect(bodiesFrom(null)).toEqual([]);
    expect(bodyById("gone")).toBe(BODIES[0]);
  });
});
