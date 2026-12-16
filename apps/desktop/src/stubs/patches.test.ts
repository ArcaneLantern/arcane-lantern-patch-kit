// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The plan rules decide what would be sent to a camera, so each refusal and each step list is pinned here.

import { describe, expect, it } from "vitest";
import { bodyById, menusOf } from "@/lib/bodies";
import { BEFORE_A_RUN, DEFAULT_SELECTION, NR_CHOICES, SINGLE_STEPS, beforeARun, planFor, type PatchSelection } from "./patches";

const sel = (p: Partial<PatchSelection> = {}): PatchSelection => ({ ...DEFAULT_SELECTION, ...p });
const labels = (p: Partial<PatchSelection>) => planFor(sel(p)).steps.map((s) => s.label);

describe("planFor: steps", () => {
  it("gives the six steps of 4K open gate, in the kit's order, all Works", () => {
    const plan = planFor(sel({ gate: "4k", video: "ntsc" }));
    expect(plan.steps.map((s) => s.label)).toEqual(["Sensor read-out 3:2", "Frame size 3840×2560", "Encoder at 3840×2560", "File headers 3840×2560", "Rear screen 3:2", "C3 preview cycle"]);
    expect(plan.steps.every((s) => s.status === "works")).toBe(true);
    expect(plan.problems).toEqual([]);
    expect(plan.pal).toBe(false);
    expect(plan.formats).toBe("XAVC HS 4K or XAVC S 4K · 24p");
  });

  it("uses the PAL sensor mode and format on PAL", () => {
    const plan = planFor(sel({ gate: "4k", video: "pal" }));
    expect(plan.steps[0].detail).toBe("PAL sensor mode");
    expect(plan.formats).toBe("XAVC S 4K · 25p");
  });

  it("cannot tell NTSC from PAL while the video system is unanswered", () => {
    expect(planFor(sel({ gate: "4k", video: "ask" })).pal).toBeNull();
  });

  it("puts noise reduction after the open-gate steps, then menus", () => {
    expect(labels({ gate: "4k", nr: "off", dsq: true, big6: true }).slice(6)).toEqual([
      "Temporal noise reduction off",
      "Spatial noise reduction off",
      "De-Squeeze Display menu",
      "Big 6 Home Screen",
    ]);
  });

  it("gives each noise reduction choice its own steps", () => {
    expect(labels({ gate: "off", nr: "temporal" })).toEqual(["Temporal noise reduction off"]);
    expect(labels({ gate: "off", nr: "spatial" })).toEqual(["Spatial noise reduction off"]);
    expect(labels({ gate: "off", nr: "lim" })).toEqual(["High-ISO limit off"]);
    expect(labels({ gate: "off", nr: "offlim" })).toEqual(["Temporal noise reduction off", "Spatial noise reduction off", "High-ISO limit off"]);
  });

  it("marks the high-ISO limit step Emulated and keeps its technical name out of the label", () => {
    const step = planFor(sel({ gate: "off", nr: "lim" })).steps[0];
    expect(step.status).toBe("emulated");
    expect(step.label + (step.detail ?? "")).not.toMatch(/LIM28/);
    expect(step.tech).toMatch(/LIM28/);
  });

  it("leaves out the rear-screen steps when Advanced says so", () => {
    expect(labels({ gate: "4k", noCycle: true, noLcd32: true })).toEqual(["Sensor read-out 3:2", "Frame size 3840×2560", "Encoder at 3840×2560", "File headers 3840×2560"]);
  });

  it("adds the recording-format step and carries the gate's status", () => {
    const plan = planFor(sel({ gate: "57k", codec: "si", video: "ntsc" }));
    expect(plan.steps.map((s) => s.label)).toContain("XAVC S-I 4K");
    expect(plan.formats).toBe("XAVC S-I 4K · 24p (240M)");
    const tested = planFor(sel({ gate: "69k" }));
    expect(tested.steps[0].status).toBe("test");
  });

  it("implies PAL for the sizes beyond 5.7K", () => {
    const plan = planFor(sel({ gate: "beyond", video: "ask" }));
    expect(plan.pal).toBe(true);
    expect(plan.notes).toContain("PAL is implied by this choice.");
  });
});

describe("planFor: refusals", () => {
  const refused = (p: Partial<PatchSelection>) => planFor(sel(p)).problems;

  it("refuses when nothing is chosen", () => {
    expect(refused({ gate: "off" })).toHaveLength(1);
    expect(refused({ gate: "off" })[0]).toMatch(/Nothing is chosen/);
  });

  it("refuses beyond 5.7K on NTSC", () => {
    expect(refused({ gate: "beyond", video: "ntsc" })).toContain("Beyond 5.7K is for a camera set to PAL.");
  });

  it("refuses a recording format without an open-gate size", () => {
    expect(refused({ gate: "off", nr: "off", codec: "si" })).toContain("A recording-format option needs an open-gate size.");
  });

  it("refuses XAVC S-I beyond the 4K and 5.7K sizes", () => {
    expect(refused({ gate: "69k", codec: "si" })).toContain("XAVC S-I works with the 4K and 5.7K open gate only.");
    expect(refused({ gate: "57k", codec: "si" })).toEqual([]);
  });

  it("refuses PAL HEVC on NTSC, and with the 8-bit sizes", () => {
    expect(refused({ gate: "4k", codec: "hevc25", video: "ntsc" })[0]).toMatch(/PAL only/);
    expect(refused({ gate: "beyond", beyondSize: "6528x4224", codec: "hevc25" })[0]).toMatch(/4:2:0 8-bit only/);
  });

  it("refuses the menu bit rate where only 300 Mbps records", () => {
    expect(refused({ gate: "69k", rate100: true })[0]).toMatch(/300 Mbps only/);
    expect(refused({ gate: "57k", codec: "sihevc", rate100: true })[0]).toMatch(/full bit rate/);
  });

  it("refuses the De-Squeeze menu without open gate or without its rear-screen steps", () => {
    expect(refused({ gate: "off", nr: "off", dsq: true })[0]).toMatch(/comes with an open-gate size/);
    expect(refused({ gate: "4k", dsq: true, noCycle: true })[0]).toMatch(/needs the rear-screen 3:2 and the C3 cycle/);
  });

  it("refuses the short file headers where the full size is needed", () => {
    expect(refused({ gate: "57k", codec: "sihevc", noMeta: true })[0]).toMatch(/full-size file headers/);
  });
});

describe("the Open Gate menu", () => {
  it("is one Works step on its own, and the camera chooses the size", () => {
    const plan = planFor(sel({ gate: "off", ogmenu: true, video: "ntsc" }));
    expect(plan.problems).toEqual([]);
    expect(plan.steps.map((s) => [s.label, s.status])).toEqual([["Open Gate menu", "works"]]);
    expect(plan.formats).toBe("XAVC HS 4K or XAVC S 4K · 24p");
    expect(plan.notes.join(" ")).toMatch(/stills mode/);
  });

  it("says there is no 6.9K on PAL", () => {
    expect(planFor(sel({ gate: "off", ogmenu: true, video: "pal" })).steps[0].detail).toMatch(/no 6\.9K on PAL/);
  });

  it("is refused beside a fixed open-gate size", () => {
    expect(planFor(sel({ gate: "4k", ogmenu: true })).problems[0]).toMatch(/chooses the size on the camera/);
  });

  it("goes with the De-Squeeze menu and Big 6", () => {
    const plan = planFor(sel({ gate: "off", ogmenu: true, dsq: true, big6: true, video: "ntsc" }));
    expect(plan.problems).toEqual([]);
    expect(plan.steps.map((s) => s.label)).toEqual(["Open Gate menu", "De-Squeeze Display menu", "Big 6 Home Screen"]);
  });

  it("treats a saved choice without the key as off", () => {
    const old = { ...DEFAULT_SELECTION } as Partial<PatchSelection>;
    delete old.ogmenu;
    expect(planFor(old as PatchSelection).steps.map((s) => s.label)).not.toContain("Open Gate menu");
  });
});

describe("the simple surface", () => {
  it("offers keep and off first, and marks the rest as finer choices", () => {
    expect(NR_CHOICES.filter((n) => !n.fine).map((n) => n.value)).toEqual(["keep", "off"]);
    expect(NR_CHOICES.filter((n) => n.fine).map((n) => n.value)).toEqual(["offlim", "temporal", "spatial", "lim"]);
  });

  it("keeps technical names out of labels and notes", () => {
    const shown = [...NR_CHOICES.map((n) => `${n.label} ${n.note}`), ...SINGLE_STEPS.map((s) => `${s.label} ${s.detail}`)].join(" ");
    expect(shown).not.toMatch(/LIM28|CamNrs|3DNR/);
  });
});

describe("beforeARun", () => {
  it("writes the recording format into the checklist once it is known", () => {
    const items = beforeARun("XAVC S 4K · 25p");
    expect(items).toHaveLength(BEFORE_A_RUN.length);
    expect(items.find((c) => c.id === "format")?.detail).toBe("Set them to: XAVC S 4K · 25p.");
  });

  it("adds the firmware as a line to tick when asked", () => {
    const items = beforeARun("XAVC S 4K · 25p", "6.02");
    expect(items).toHaveLength(BEFORE_A_RUN.length + 1);
    expect(items.at(-1)).toMatchObject({ id: "fw", label: "The camera shows firmware 6.02" });
  });

  it("uses the body's own menu paths", () => {
    const fx6 = beforeARun(null, "6.02", menusOf(bodyById("fx6")));
    expect(fx6.find((c) => c.id === "fw")?.detail).toBe("MENU › Maintenance › Version. Another version is refused, and nothing is written.");
    expect(fx6.find((c) => c.id === "usb")?.detail).toBe("And Proxy Recording off.");
    const a7iii = beforeARun(null, "4.04", menusOf(bodyById("a7iii")));
    expect(a7iii.find((c) => c.id === "fw")?.detail).toContain("MENU › Setup › Version.");
    expect(a7iii.find((c) => c.id === "usb")?.detail).toBe("MENU › Setup › USB Connection. And Proxy Recording off.");
    const a7iv = beforeARun(null, "6.02", menusOf(bodyById("a7iv")));
    expect(a7iv.find((c) => c.id === "fw")?.detail).toContain("MENU › Setup › Setup Option › Version.");
    expect(beforeARun(null, "6.02")).toEqual(a7iv);
  });

  it("keeps the general format line when no format is given yet", () => {
    expect(beforeARun(undefined).find((c) => c.id === "format")?.detail).toBe("As the plan says below the steps.");
  });

  it("leaves the recording format out when the choice has none", () => {
    const items = beforeARun(null, "6.02");
    expect(items.map((c) => c.id)).toEqual(["cold", "usb", "power", "fw"]);
    expect(beforeARun(planFor(sel({ gate: "off", nr: "off" })).formats).map((c) => c.id)).toEqual(["cold", "usb", "power"]);
  });
});
