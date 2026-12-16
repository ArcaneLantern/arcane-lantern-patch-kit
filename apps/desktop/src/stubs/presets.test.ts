// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// A preset is what a first-time user clicks, so every one must plan cleanly and be labelled by what its steps are.

import { describe, expect, it } from "vitest";
import { confirmLevel, isProven } from "@/lib/confirm";
import { BODIES } from "@/lib/bodies";
import { DEFAULT_SELECTION } from "./patches";
import { PRESETS, groupPresets, matchPreset, presetById, presetPlan, presetsFor, selectionFor } from "./presets";

const JARGON = /LIM28|CamNrs|3DNR|core API|\bslot\b|\bMSC\b/i;

describe("presets", () => {
  it("has unique ids and names a body and firmware the app knows", () => {
    expect(new Set(PRESETS.map((p) => p.id)).size).toBe(PRESETS.length);
    for (const p of PRESETS) {
      const body = BODIES.find((b) => b.id === p.bodyId);
      expect(body, p.id).toBeDefined();
      expect(body?.firmware, p.id).toContain(p.firmware);
    }
  });

  it.each(PRESETS.map((p) => [p.id, p] as const))("%s plans with no refusal on NTSC, on PAL and unanswered", (_, p) => {
    for (const video of ["ntsc", "pal", "ask"] as const) {
      const plan = presetPlan(p, video);
      expect(plan.problems, `${p.id} on ${video}`).toEqual([]);
      expect(plan.steps.length, `${p.id} on ${video}`).toBeGreaterThan(0);
    }
  });

  it("never sets the video system: that is the user's", () => {
    for (const p of PRESETS) {
      expect(Object.keys(p.choices)).not.toContain("video");
      expect(selectionFor(p, "pal").video).toBe("pal");
    }
  });

  it("uses plain words", () => {
    for (const p of PRESETS) expect(`${p.name} ${p.what} ${p.mind ?? ""}`, p.id).not.toMatch(JARGON);
  });
});

describe("groupPresets", () => {
  const { proven, testing } = groupPresets(presetsFor("a7iv", "6.02"), "ntsc");

  it("puts a preset under proven only when every one of its steps has run on the camera", () => {
    expect(proven.length).toBeGreaterThan(0);
    for (const p of proven) expect(isProven(presetPlan(p, "ntsc").steps), p.id).toBe(true);
    for (const p of testing) expect(isProven(presetPlan(p, "ntsc").steps), p.id).toBe(false);
  });

  it("lets a proven preset apply with one click, and asks for typing otherwise", () => {
    for (const p of proven) expect(confirmLevel({ steps: presetPlan(p, "ntsc").steps }), p.id).toBe("check");
    for (const p of testing) expect(confirmLevel({ steps: presetPlan(p, "ntsc").steps }), p.id).toBe("typed");
  });

  it("offers what works as proven, the two camera menus near the top, and 6.9K as still being tested", () => {
    expect(proven.map((p) => p.id)).toEqual(["og4k", "og4k-dsq", "ogmenu", "og57", "og4k-nr", "nr-off"]);
    expect(testing.map((p) => p.id)).toEqual(["og69"]);
  });

  it("gives nothing for a body the app has no rules for", () => {
    expect(presetsFor("fx3", "7.02")).toEqual([]);
  });
});

describe("matchPreset", () => {
  it("finds the preset a set of choices is, whatever the video system", () => {
    const p = presetById("og4k-nr");
    expect(p).toBeDefined();
    if (!p) return;
    expect(matchPreset(selectionFor(p, "pal"), "a7iv", "6.02")?.id).toBe("og4k-nr");
    expect(matchPreset(selectionFor(p, "ask"), "a7iv", "6.02")?.id).toBe("og4k-nr");
  });

  it("finds none once an option differs", () => {
    expect(matchPreset({ ...DEFAULT_SELECTION, gate: "4k", big6: true }, "a7iv", "6.02")).toBeUndefined();
    expect(matchPreset({ ...DEFAULT_SELECTION, gate: "4k" }, "fx3", "7.02")).toBeUndefined();
  });
});
