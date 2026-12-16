// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The troubleshooting cases: the run window's own next steps, and each body's own menu path.

import { describe, expect, it } from "vitest";
import { runOutcomeText } from "@/lib/runText";
import { bodyById } from "@/lib/bodies";
import { troubleCases } from "./troubleshoot";

describe("troubleCases", () => {
  it("says what the run window says for a camera not found and a refused step", () => {
    const cases = troubleCases(bodyById("a7iv"), "6.02");
    const next = (code: "NO_CAMERA" | "CAMERA_BETWEEN" | "STEP_REFUSED") => runOutcomeText({ code, mode: "apply", message: "", total: 1 }).next ?? "";
    expect(cases.find((c) => c.id === "not-found")?.text.startsWith(next("NO_CAMERA"))).toBe(true);
    expect(cases.find((c) => c.id === "between")?.text.endsWith(next("CAMERA_BETWEEN"))).toBe(true);
    expect(cases.find((c) => c.id === "refused")?.text.startsWith(next("STEP_REFUSED"))).toBe(true);
  });

  it("names the body's own version path and firmware", () => {
    expect(troubleCases(bodyById("fx6"), "6.02").find((c) => c.id === "refused")?.text).toContain("The FX6 must show firmware 6.02 at MENU › Maintenance › Version.");
  });

  it("every case has a title and a text, and the ids are unique", () => {
    const cases = troubleCases(bodyById("a7iv"), "6.02");
    expect(new Set(cases.map((c) => c.id)).size).toBe(cases.length);
    for (const c of cases) expect(c.title && c.text).toBeTruthy();
  });
});
