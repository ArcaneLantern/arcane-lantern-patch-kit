// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// DEMO DATA. The A7 IV 6.02 RAM patches of the public kit 2.2, as menu choices with plain labels instead of command-line
// flags. The rules and their texts follow the kit's own refusals. Later all of this comes from the catalogue; the rule
// checks then run in the core, not here.

import { bodyById, menusOf } from "@/lib/bodies";
import type { BodyMenus, Status } from "./types";

export type Gate = "off" | "4k" | "57k" | "69k" | "beyond";
export type BeyondSize = "5760x4224" | "6144x3968" | "6144x4096" | "6528x4224" | "6528x4288";
export type Video = "ask" | "ntsc" | "pal";
export type Codec = "file" | "si" | "sihevc" | "hevc25";
export type Nr = "keep" | "off" | "offlim" | "temporal" | "spatial" | "lim";

export interface PatchSelection {
  gate: Gate;
  beyondSize: BeyondSize;
  video: Video;
  codec: Codec;
  nr: Nr;
  dsq: boolean;
  /** The Open Gate menu: the size is chosen on the camera, so no fixed open-gate size goes with it. */
  ogmenu: boolean;
  big6: boolean;
  ddx: boolean;
  noCycle: boolean;
  noLcd32: boolean;
  oldLcd: boolean;
  noMeta: boolean;
  rate100: boolean;
  replug: boolean;
}

export const DEFAULT_SELECTION: PatchSelection = {
  gate: "4k",
  beyondSize: "6144x4096",
  video: "ask",
  codec: "file",
  nr: "keep",
  dsq: false,
  ogmenu: false,
  big6: false,
  ddx: false,
  noCycle: false,
  noLcd32: false,
  oldLcd: false,
  noMeta: false,
  rate100: false,
  replug: false,
};

export const GATES: { value: Gate; label: string; size?: string; note: string; status: Status; detail: string }[] = [
  { value: "off", label: "Off", note: "stock size", status: "none", detail: "The camera's own picture size and formats." },
  { value: "4k", label: "4K 3:2", size: "3840×2560", note: "3840×2560", status: "works", detail: "XAVC HS 4K or XAVC S 4K at 24p (PAL: XAVC S 4K at 25p)." },
  { value: "57k", label: "5.7K 3:2", size: "5760×3840", note: "5760×3840", status: "works", detail: "300 Mbps on the 100M settings: needs CFexpress Type A or an SD V60/V90 card. No in-camera playback." },
  { value: "69k", label: "6.9K 2.4:1", size: "6912×2880", note: "6912×2880", status: "test", detail: "Squeezed vertically, made for 1.6× anamorphic lenses. No in-camera playback." },
  { value: "beyond", label: "Beyond 5.7K", note: "PAL only", status: "test", detail: "PAL, XAVC S 4K 25p, 300 Mbps. Ran on a PAL FX2; not yet on an A7 IV." },
];

export const BEYOND_SIZES: { value: BeyondSize; label: string; note: string }[] = [
  { value: "5760x4224", label: "5760×4224", note: "4:2:2 10-bit" },
  { value: "6144x3968", label: "6144×3968", note: "4:2:2 10-bit" },
  { value: "6144x4096", label: "6144×4096", note: "4:2:2 10-bit" },
  { value: "6528x4224", label: "6528×4224", note: "4:2:0 8-bit only" },
  { value: "6528x4288", label: "6528×4288", note: "4:2:0 8-bit only" },
];

export const VIDEO: { value: Video; label: string; note: string }[] = [
  { value: "ask", label: "Ask when applying", note: "from the camera's selector" },
  { value: "ntsc", label: "NTSC", note: "24p" },
  { value: "pal", label: "PAL", note: "25p · XAVC S 4K" },
];

export const CODECS: { value: Codec; label: string; note: string; status: Status }[] = [
  { value: "file", label: "As File Format sets it", note: "XAVC HS 4K / XAVC S 4K", status: "none" },
  { value: "si", label: "XAVC S-I 4K", note: "All-Intra AVC · 5.7K 24p works", status: "works" },
  { value: "sihevc", label: "S-I as HEVC", note: "I pictures only · ~325 Mb/s", status: "works" },
  { value: "hevc25", label: "PAL 25p as HEVC", note: "XAVC S 4K 140M 4:2:2", status: "test" },
];

/**
 * Noise reduction choices in plain words. `tech` holds the technical or Sony name, shown as a tip, never as the label.
 * `fine` marks the finer variants, which sit under Advanced; the simple surface offers keep and off.
 */
export const NR_CHOICES: { value: Nr; label: string; note: string; status: Status; tech?: string; fine?: boolean }[] = [
  { value: "keep", label: "Keep the camera's", note: "stock", status: "none" },
  { value: "off", label: "Off", note: "finer detail, more grain", status: "works", tech: "Both kinds off: across frames (temporal) and within each frame (spatial)." },
  { value: "offlim", label: "Off, and the high-ISO limit", note: "nothing smoothed at any ISO", status: "emulated", fine: true, tech: "Temporal and spatial noise reduction and the LIM28 limiter." },
  { value: "temporal", label: "Across frames only", note: "stops smoothing over time", status: "works", fine: true, tech: "Temporal noise reduction (3DNR)." },
  { value: "spatial", label: "Within each frame only", note: "stops smoothing inside a frame", status: "works", fine: true, tech: "Spatial noise reduction (CamNrs)." },
  { value: "lim", label: "High-ISO limit only", note: "lifts the limit at high ISO", status: "emulated", fine: true, tech: "The LIM28 limiter." },
];

export const DSQ_CHOICES = ["3:2", "2:1", "2.25:1", "2.39:1", "2.55:1", "1.33V", "1.5V", "1.6V", "1.7V"];

/** Single steps that run on their own (no open gate), each with a "put back". */
export const SINGLE_STEPS: { id: string; label: string; detail: string; status: Status; tech?: string }[] = [
  { id: "nr-off", label: "Noise reduction off", detail: "Both kinds, on its own.", status: "works", tech: "Temporal and spatial." },
  { id: "nr-lim", label: "Noise reduction and the high-ISO limit off", detail: "Also lifts the limit at high ISO.", status: "emulated", tech: "Adds the LIM28 limiter." },
  { id: "big6", label: "Big 6 Home Screen", detail: "Sony's HOME on a movie custom key. The key you set stays set after a cold boot.", status: "works" },
  { id: "ddx", label: "Dead/hot-pixel fix", detail: "For open-gate rows. Offline-emulated only.", status: "emulated" },
];

export interface PlanStep {
  label: string;
  detail?: string;
  status: Status;
  /** The technical name, shown as a tip only. */
  tech?: string;
}

export interface PlanResult {
  steps: PlanStep[];
  problems: string[];
  notes: string[];
  pal: boolean | null;
  formats: string | null;
}

const gateSize = (s: PatchSelection) =>
  s.gate === "beyond" ? s.beyondSize.replace("x", "×") : (GATES.find((g) => g.value === s.gate)?.size ?? "");

/** Works out the step list and every problem, as the kit's apply script does before it sends anything. */
export function planFor(s: PatchSelection): PlanResult {
  const problems: string[] = [];
  const notes: string[] = [];
  const steps: PlanStep[] = [];
  const hasGate = s.gate !== "off";
  const ogmenu = !!s.ogmenu; // older saved choices have no such key
  const impliedPal = s.gate === "beyond" || s.codec === "hevc25";
  const pal = impliedPal ? true : s.video === "ask" ? null : s.video === "pal";

  // Refusals (nothing is sent while any of these stand).
  if (!hasGate && !ogmenu && s.nr === "keep" && !s.dsq && !s.big6 && !s.ddx)
    problems.push("Nothing is chosen: pick an open-gate size or the Open Gate menu, or noise reduction, Big 6 or the pixel fix.");
  if (ogmenu && hasGate) problems.push("The Open Gate menu chooses the size on the camera: set Open gate to Off here.");
  if (s.gate === "beyond" && s.video === "ntsc") problems.push("Beyond 5.7K is for a camera set to PAL.");
  if (s.codec === "hevc25" && s.video === "ntsc") problems.push("On NTSC, XAVC HS 4K records HEVC already: PAL 25p as HEVC is for PAL only.");
  if (s.codec !== "file" && !hasGate) problems.push("A recording-format option needs an open-gate size.");
  if ((s.codec === "si" || s.codec === "sihevc") && hasGate && s.gate !== "4k" && s.gate !== "57k")
    problems.push("XAVC S-I works with the 4K and 5.7K open gate only.");
  if (s.codec === "hevc25" && s.gate === "beyond" && s.beyondSize.startsWith("6528"))
    problems.push("The 6528 sizes record 4:2:0 8-bit only; PAL 25p as HEVC records 4:2:2 10-bit.");
  if (s.rate100 && (s.gate === "beyond" || s.gate === "69k")) problems.push("This size records at 300 Mbps only: untick “5.7K at the menu's bit rate”.");
  if (s.rate100 && (s.codec === "sihevc" || s.codec === "hevc25")) problems.push("HEVC options need the full bit rate: untick “5.7K at the menu's bit rate”.");
  if (s.noMeta && (s.gate === "beyond" || s.codec === "sihevc")) problems.push("This choice needs the full-size file headers: untick “File headers say 3840×2160”.");
  if (s.dsq && !hasGate && !ogmenu) problems.push("The De-Squeeze Display menu comes with an open-gate size: its rear-screen steps are part of it.");
  if (s.dsq && (s.noCycle || s.noLcd32 || s.oldLcd))
    problems.push("The De-Squeeze Display menu needs the rear-screen 3:2 and the C3 cycle: leave those Advanced boxes off.");

  // Notes.
  if (impliedPal) notes.push("PAL is implied by this choice.");
  if (s.gate === "57k" && !s.rate100) notes.push("5.7K records at 300 Mbps: use CFexpress Type A or an SD V60/V90 card.");
  if (s.rate100 && s.gate !== "57k") notes.push("“5.7K at the menu's bit rate” only changes the 5.7K state.");
  if (s.gate === "69k" || s.gate === "57k") notes.push("No in-camera playback at this size; files play on a computer.");
  if (ogmenu) {
    notes.push("Choose the size on the camera, in stills mode: MENU › Movie Settings › Open Gate. Set File Format before you apply and don't change it afterwards: if you do, cold boot and apply again.");
    notes.push("After Off, the movie picture can look banded until you switch to stills and back.");
  }

  // Steps, in the kit's order.
  if (hasGate) {
    const size = gateSize(s);
    const gateStatus = GATES.find((g) => g.value === s.gate)!.status;
    steps.push({ label: "Sensor read-out 3:2", detail: pal ? "PAL sensor mode" : "NTSC sensor mode", status: gateStatus });
    steps.push({ label: `Frame size ${size}`, status: gateStatus });
    steps.push({ label: `Encoder at ${size}`, detail: s.gate === "4k" ? undefined : s.rate100 ? "menu bit rate" : "300 Mbps", status: gateStatus });
    if (s.codec !== "file") {
      const c = CODECS.find((x) => x.value === s.codec)!;
      steps.push({ label: c.label, detail: c.note, status: c.status });
    }
    steps.push({ label: s.noMeta ? "File headers say 3840×2160" : `File headers ${size}`, status: gateStatus });
    if (!s.noLcd32) steps.push({ label: s.oldLcd ? "Rear screen 3:2 (older steps)" : "Rear screen 3:2", detail: "de-squeezed live view", status: "works" });
    if (!s.noCycle) steps.push({ label: "C3 preview cycle", detail: "3:2 → 2:1 → 2.25:1 → 2.4:1", status: "works" });
    if (s.ddx) steps.push({ label: "Dead/hot-pixel fix", detail: "open-gate rows", status: "emulated" });
  }
  if (s.nr === "off" || s.nr === "offlim" || s.nr === "temporal") steps.push({ label: "Temporal noise reduction off", status: "works" });
  if (s.nr === "off" || s.nr === "offlim" || s.nr === "spatial") steps.push({ label: "Spatial noise reduction off", status: "works" });
  if (s.nr === "offlim" || s.nr === "lim") steps.push({ label: "High-ISO limit off", status: "emulated", tech: "The LIM28 limiter." });
  if (!hasGate && s.ddx) steps.push({ label: "Dead/hot-pixel fix", status: "emulated" });
  if (ogmenu)
    steps.push({ label: "Open Gate menu", detail: pal === true ? "Off, 4K 3:2, 5.7K 3:2 (no 6.9K on PAL)" : "Off, 4K 3:2, 5.7K 3:2, 6.9K 1.6×", status: "works" });
  if (s.dsq) steps.push({ label: "De-Squeeze Display menu", detail: "9 choices, movie and stills", status: "works" });
  if (s.big6) steps.push({ label: "Big 6 Home Screen", detail: "HOME on a movie custom key", status: "works" });

  let formats: string | null = null;
  if (ogmenu && !hasGate) formats = pal === true ? "XAVC S 4K · 25p" : pal === false ? "XAVC HS 4K or XAVC S 4K · 24p" : "XAVC HS 4K or XAVC S 4K · 24p (PAL: XAVC S 4K · 25p)";
  if (hasGate) {
    if (s.gate === "beyond") formats = s.beyondSize.startsWith("6528") ? "XAVC S 4K · 25p · 100M 4:2:0 8-bit" : "XAVC S 4K · 25p · 140M 4:2:2 10-bit (100M 4:2:0 8-bit also works)";
    else if (s.codec === "si" || s.codec === "sihevc") formats = pal ? "XAVC S-I 4K · 25p (250M)" : "XAVC S-I 4K · 24p (240M)";
    else if (s.codec === "hevc25") formats = "XAVC S 4K · 25p · 140M 4:2:2 10-bit";
    else formats = pal === true ? "XAVC S 4K · 25p" : pal === false ? "XAVC HS 4K or XAVC S 4K · 24p" : "XAVC HS 4K or XAVC S 4K · 24p (PAL: XAVC S 4K · 25p)";
  }

  return { steps, problems, notes, pal, formats };
}

/**
 * The checklist for one run: the recording format written in when the choice has one (and the line left out when it
 * has none, as for noise reduction alone), and the firmware as a line to tick when asked.
 */
/**
 * The checklist before a run, in this body's own menu paths. `formats`: the recording format to set, null when the choice
 * has none (the line is left out), undefined to keep the general line. `firmware`: add it as a line to tick.
 */
export function beforeARun(formats: string | null | undefined, firmware?: string, menus: BodyMenus = menusOf(bodyById("a7iv"))) {
  const items = BEFORE_A_RUN.filter((c) => c.id !== "format" || formats !== null).map((c) =>
    c.id === "format" && formats
      ? { ...c, detail: `Set them to: ${formats}.` }
      : c.id === "usb" && menus.usb
        ? { ...c, detail: `${menus.usb}. And Proxy Recording off.` }
        : c,
  );
  return firmware ? [...items, { id: "fw", label: `The camera shows firmware ${firmware}`, detail: `${menus.version}. Another version is refused, and nothing is written.` }] : items;
}

export const BEFORE_A_RUN = [
  { id: "cold", label: "Cold boot the camera", detail: "Battery out for 10 seconds, then on with the dial on stills." },
  { id: "format", label: "Set File Format and frame rate", detail: "As the plan says below the steps." },
  { id: "usb", label: "USB Connection Mode: Mass Storage", detail: "And Proxy Recording off." },
  { id: "power", label: "Keep the camera on during the apply", detail: "Afterwards unplug the cable, then turn the dial to movie." },
];

/**
 * The catalogue feature ids a RAM-patch choice uses. DEMO: typed in, like the rest of this file. Ids the catalogue does not
 * have yet are kept (a report names them without a design, and import-report skips them). The real list comes from what
 * a run puts on the camera.
 */
export function featuresOf(s: PatchSelection): string[] {
  const out: string[] = [];
  if (s.gate !== "off") out.push("open-gate");
  if (s.ogmenu) out.push("ogmenu");
  if (s.dsq) out.push("desqueeze");
  if (s.big6) out.push("big6");
  if (s.nr !== "keep") out.push("nr");
  if (s.codec !== "file") out.push("codec");
  return out;
}
