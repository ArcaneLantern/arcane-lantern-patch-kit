// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// DEMO DATA. Presets: a named set of choices for the plan rules in patches.ts, so a first-time user picks a result
// instead of options. A preset carries no status of its own: "proven" or "still being tested" is worked out from the
// steps its choices give (src/lib/confirm.ts). Later presets come from the catalogue, per camera and firmware.

import { DEFAULT_SELECTION, planFor, type PatchSelection, type PlanResult } from "./patches";
import { reliability } from "@/lib/confirm";

export interface Preset {
  id: string;
  bodyId: string;
  firmware: string;
  name: string;
  /** One plain sentence: what you get. */
  what: string;
  /** What it needs or costs, if anything. */
  mind?: string;
  /** The choices it sets, over the defaults. The video system (NTSC or PAL) is the user's, never a preset's. */
  choices: Partial<Omit<PatchSelection, "video">>;
}

export const PRESETS: Preset[] = [
  {
    id: "og4k",
    bodyId: "a7iv",
    firmware: "6.02",
    name: "4K open gate",
    what: "Records the whole 3:2 sensor at 3840×2560, with a 3:2 view on the rear screen.",
    choices: { gate: "4k" },
  },
  {
    id: "og4k-dsq",
    bodyId: "a7iv",
    firmware: "6.02",
    name: "4K open gate with the De-Squeeze menu",
    what: "4K open gate, plus a De-Squeeze Display menu on the camera with nine lens ratios, for anamorphic lenses.",
    choices: { gate: "4k", dsq: true },
  },
  {
    id: "ogmenu",
    bodyId: "a7iv",
    firmware: "6.02",
    name: "Open Gate menu on the camera",
    what: "Adds Open Gate to the camera's Movie Settings menu: switch between 4K 3:2, 5.7K 3:2 and off on the camera itself.",
    mind: "Choose the size in stills mode. Set File Format first and don't change it afterwards; if you do, cold boot and apply again.",
    choices: { gate: "off", ogmenu: true },
  },
  {
    id: "og57",
    bodyId: "a7iv",
    firmware: "6.02",
    name: "5.7K open gate",
    what: "The whole 3:2 sensor at 5760×3840, for the most room to reframe.",
    mind: "Needs a fast card (CFexpress Type A, or SD V60/V90). Clips play on a computer, not in the camera.",
    choices: { gate: "57k" },
  },
  {
    id: "og4k-nr",
    bodyId: "a7iv",
    firmware: "6.02",
    name: "4K open gate, noise reduction off",
    what: "4K open gate, and the camera stops smoothing the picture: finer detail, more grain.",
    choices: { gate: "4k", nr: "off" },
  },
  {
    id: "nr-off",
    bodyId: "a7iv",
    firmware: "6.02",
    name: "Noise reduction off only",
    what: "Keeps the camera's own picture sizes and only stops it smoothing the picture.",
    choices: { gate: "off", nr: "off" },
  },
  {
    id: "og69",
    bodyId: "a7iv",
    firmware: "6.02",
    name: "6.9K wide, for 1.6× anamorphic",
    what: "6912×2880, squeezed for 1.6× anamorphic lenses.",
    mind: "Clips play on a computer, not in the camera.",
    choices: { gate: "69k" },
  },
];

/** The full selection a preset stands for, with the user's own video system. */
export function selectionFor(preset: Preset, video: PatchSelection["video"]): PatchSelection {
  return { ...DEFAULT_SELECTION, ...preset.choices, video };
}

export const presetsFor = (bodyId: string, firmware: string) => PRESETS.filter((p) => p.bodyId === bodyId && p.firmware === firmware);

export const presetById = (id: string | null | undefined) => PRESETS.find((p) => p.id === id);

export function presetPlan(preset: Preset, video: PatchSelection["video"]): PlanResult {
  return planFor(selectionFor(preset, video));
}

/** Proven presets first, in their listed order; then the ones still being tested. */
export function groupPresets(list: Preset[], video: PatchSelection["video"]) {
  const proven: Preset[] = [];
  const testing: Preset[] = [];
  for (const p of list) (reliability(presetPlan(p, video).steps) === "proven" ? proven : testing).push(p);
  return { proven, testing };
}

const KEYS = Object.keys(DEFAULT_SELECTION) as (keyof PatchSelection)[];

/** The preset whose choices are exactly these (the video system aside), if there is one. */
export function matchPreset(selection: PatchSelection, bodyId: string, firmware: string): Preset | undefined {
  const have = { ...DEFAULT_SELECTION, ...selection }; // older saved choices may lack newer keys
  return presetsFor(bodyId, firmware).find((p) => {
    const want = selectionFor(p, selection.video);
    return KEYS.every((k) => want[k] === have[k]);
  });
}

/** Works on the camera, but not yet in a public kit, so the app shows it and cannot apply it. */
export interface Coming {
  id: string;
  bodyId: string;
  firmware: string;
  name: string;
  what: string;
  why: string;
}

export const COMING: Coming[] = [];

export const comingFor = (bodyId: string, firmware: string) => COMING.filter((c) => c.bodyId === bodyId && c.firmware === firmware);
