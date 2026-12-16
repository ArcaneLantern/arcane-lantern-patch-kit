// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// DEMO DATA for the Extensions screen and the card builder's extension list. The extension format itself (alext/1) is real:
// docs/extensions/FORMAT.md, checked and built by tools/alext. These demo extensions, their authors and keys are made up;
// the app doesn't read .alext files yet.

import { BODIES } from "@/lib/bodies";
import type { ModuleClass, ModuleWhen } from "./bundle";
import type { Status } from "./types";

export type ExtCategory = "look" | "display" | "menu" | "recording" | "sensor" | "other";
export type Trust = "release" | "trusted" | "unknown-key" | "unsigned";
/** Where an extension may go (alext routes): built into the card, or applied once in RAM over USB to try it first. */
export type Route = "card" | "ram";
/** Bytes of the loader's two slots. */
export interface SlotUse {
  code: number;
  data: number;
}

/** The slots a loader of one core interface lends (from coreApi on, until the next entry's). */
export interface CoreSlots extends SlotUse {
  coreApi: number;
}

/** What `npm run catalogue` makes (catalogue/tools/catalogue.py slots): the loader cores' slot sizes and the bodies with a loader. */
interface SlotsData {
  format: "alslots/1";
  cores: { core_api: number; code: number; data: number }[];
  bodies: { model: string; firmware: string; version_txt: string }[];
}
const foundSlots = import.meta.glob<SlotsData>("../generated/slots.json", { eager: true, import: "default" });
const SLOTS_DATA: SlotsData | null = Object.values(foundSlots)[0] ?? null;
const CORES: CoreSlots[] = (SLOTS_DATA?.cores ?? []).map((c) => ({ coreApi: c.core_api, code: c.code, data: c.data }));

/**
 * REAL, not demo: the slot sizes of each body and firmware that has a loader, per loader core interface. They come from the
 * catalogue (platform/core_api.json and each body's platform.json; tools/alext reads the same files), through
 * src/generated/slots.json, and are empty until `npm run catalogue` has made that file. Every module on one card shares the
 * slots, the kit's own first. A newer core may lend less (from core API 4 the loader keeps the last 4 KiB of each slot), so a
 * card asks for the oldest core whose slots, and every newer core's, hold its blocks. Other bodies have no loader yet.
 */
export const SLOT_SIZES: Record<string, { firmware: string; cores: CoreSlots[] }> = Object.fromEntries(
  (SLOTS_DATA?.bodies ?? []).flatMap((b) => {
    const body = BODIES.find((x) => x.model === b.model);
    return body ? [[body.id, { firmware: b.firmware, cores: CORES }]] : [];
  }),
);
/** The loader core interface that knows the try-out flag (RAM tries) and lends the large data slot. */
export const TRY_CORE_API = 3;

const coresFor = (bodyId: string, firmware: string) => {
  const s = SLOT_SIZES[bodyId];
  return s && s.firmware === firmware ? s.cores : null;
};

/** The slots of a body's loader of core `coreApi` (default: the newest known), or null when no loader is known. */
export const slotsFor = (bodyId: string, firmware: string, coreApi = Infinity): SlotUse | null => {
  const c = coresFor(bodyId, firmware)?.filter((x) => x.coreApi <= coreApi).pop();
  return c ? { code: c.code, data: c.data } : null;
};

/** The least a loader of core `coreApi` or any newer one lends: what a card that asks for that core can count on. */
export const slotsFrom = (bodyId: string, firmware: string, coreApi = 1): SlotUse | null => {
  const cores = coresFor(bodyId, firmware)?.filter((_, i, all) => (all[i + 1]?.coreApi ?? Infinity) > coreApi);
  return cores?.length ? { code: Math.min(...cores.map((x) => x.code)), data: Math.min(...cores.map((x) => x.data)) } : null;
};

/**
 * The oldest core, at least `from`, whose slots hold `use` and whose every newer core's do too (a camera may carry any of
 * them); null when the newest doesn't hold it or no loader is known.
 */
export const coreForUse = (bodyId: string, firmware: string, use: SlotUse, from = 1): number | null => {
  const cores = coresFor(bodyId, firmware) ?? [];
  let best: number | null = null;
  for (let i = cores.length - 1; i >= 0 && (cores[i + 1]?.coreApi ?? Infinity) > from; i--) {
    if (use.code > cores[i].code || use.data > cores[i].data) break;
    best = Math.max(cores[i].coreApi, from);
  }
  return best;
};

export interface ExtOption {
  id: string;
  label: string;
  help?: string;
  type: "choice" | "switch";
  default: string | boolean;
  choices?: { id: string; label: string; help?: string }[];
}

export interface ExtTarget {
  bodyId: string;
  model: string;
  firmware: string;
  status: Extract<Status, "test" | "emulated" | "works">;
  evidence?: string;
}

export interface ExtCredit {
  what: string;
  by: string;
  url?: string;
  licence: string;
  changes: string;
}

export interface Extension {
  id: string;
  name: string;
  version: string;
  category: ExtCategory;
  summary: string;
  authors: { name: string; url?: string }[];
  licence: string;
  basedOn: ExtCredit[];
  cls: ModuleClass;
  when: ModuleWhen;
  trust: Trust;
  signer?: { keyId: string; label: string };
  options: ExtOption[];
  targets: ExtTarget[];
  /** What its modules change, per module, as the builder lists it. */
  modules: { name: string; records: string; changes: string }[];
  /** The checker's answers (alext codes). */
  answers: { code: string; text: string }[];
  /** Places it shares with another extension: the builder refuses both on one card. */
  touches?: string;
  /** The routes its author made it for. */
  routes: Route[];
  /** Why a route is missing, from its README. */
  routeNote?: string;
  /** What it takes of the loader's slots, as the builder places it (the same on every demo target). */
  uses: SlotUse;
  size: string;
  added: string;
}

export const CATEGORY_LABEL: Record<ExtCategory, string> = {
  look: "Look",
  display: "Display",
  menu: "Menu",
  recording: "Recording",
  sensor: "Sensor",
  other: "Other",
};

export const TRUST_LABEL: Record<Trust, { label: string; tone: "works" | "test" | "unknown" | "primary"; tip: string }> = {
  release: { label: "Arcane Lantern", tone: "primary", tip: "Signed with the Arcane Lantern release key." },
  trusted: { label: "Trusted key", tone: "works", tip: "Signed by a key in your trusted keys." },
  "unknown-key": { label: "Unknown key", tone: "test", tip: "The signature is sound, but the key isn't one you trust yet." },
  unsigned: { label: "Unsigned", tone: "unknown", tip: "Not signed. Installed in Developer mode only." },
};

const strength: ExtOption = {
  id: "strength",
  label: "Strength",
  help: "Soft blends the look half-way with the camera's own picture.",
  type: "choice",
  default: "full",
  choices: [
    { id: "soft", label: "Soft" },
    { id: "full", label: "Full" },
  ],
};

export const DEMO_EXTENSIONS: Extension[] = [
  {
    id: "mira.warm-slide",
    name: "Warm slide",
    version: "1.2.0",
    category: "look",
    summary: "Slide-film style contrast and colour with warm highlights, as a 16-point LUT.",
    authors: [{ name: "Mira", url: "https://example.org/mira" }],
    licence: "CC-BY-4.0",
    basedOn: [],
    cls: "data",
    when: "session+wake",
    trust: "trusted",
    signer: { keyId: "d85c7ba08065ca57", label: "Mira (community looks)" },
    options: [strength],
    targets: [
      { bodyId: "a7iv", model: "ILCE-7M4", firmware: "6.02", status: "test" },
      { bodyId: "a7cii", model: "ILCE-7CM2", firmware: "2.01", status: "test" },
    ],
    modules: [{ name: "mira_warm_slide", records: "GUARD 2 · WRITE 3 · PTR 1", changes: "a 12 KiB table in the data slot; one pointer in appFw.so" }],
    answers: [{ code: "W_STATUS", text: "2 of 2 targets not run on a camera" }],
    touches: "the look table pointer in appFw.so",
    routes: ["card", "ram"],
    uses: { code: 0, data: 12288 },
    size: "96 KB",
    added: "2026-12-05",
  },
  {
    id: "kenji.rec-frame",
    name: "Recording frame colour",
    version: "0.3.1",
    category: "display",
    summary: "Amber or green instead of the red frame shown while recording.",
    authors: [{ name: "Kenji" }],
    licence: "GPL-3.0-only",
    basedOn: [
      {
        what: "Recording frame colour (example) 0.2.0 (example.rec-frame-colour)",
        by: "Arcane Lantern",
        url: "https://github.com/ArcaneLantern",
        licence: "GPL-3.0-only",
        changes: "Real places for the A7 IV 6.02 and FX3 7.02, found in appFw.so",
      },
    ],
    cls: "data",
    when: "session+wake",
    trust: "unknown-key",
    signer: { keyId: "41f0a9c3e2d75b16", label: "Key from the .alext file" },
    options: [
      {
        id: "colour",
        label: "Frame colour",
        type: "choice",
        default: "amber",
        choices: [
          { id: "red", label: "Red (the camera's own)" },
          { id: "amber", label: "Amber" },
          { id: "green", label: "Green" },
        ],
      },
    ],
    targets: [
      { bodyId: "a7iv", model: "ILCE-7M4", firmware: "6.02", status: "works", evidence: "Kenji, own A7 IV 6.02, 2026-12-04: amber frame in movie, red again after a cold boot." },
      { bodyId: "fx3", model: "ILME-FX3", firmware: "7.02", status: "test" },
    ],
    modules: [{ name: "kenji_rec_frame", records: "GUARD 1 · WRITE 1", changes: "4 bytes in appFw.so" }],
    answers: [{ code: "W_STATUS", text: "1 of 2 targets not run on a camera" }],
    routes: ["card", "ram"],
    uses: { code: 0, data: 0 },
    size: "38 KB",
    added: "2026-12-06",
  },
  {
    id: "sol.teal-shadows",
    name: "Teal shadows",
    version: "0.9.0",
    category: "look",
    summary: "Cool teal shadows, neutral mid-tones, as a 17-point LUT.",
    authors: [{ name: "Sol" }],
    licence: "MIT",
    basedOn: [],
    cls: "data",
    when: "session+wake",
    trust: "trusted",
    signer: { keyId: "9a3d5e17c08b4f26", label: "Sol" },
    options: [strength],
    targets: [{ bodyId: "a7iv", model: "ILCE-7M4", firmware: "6.02", status: "test" }],
    modules: [{ name: "sol_teal", records: "GUARD 1 · WRITE 4 · PTR 1", changes: "a 14.4 KiB table in the data slot; one pointer in appFw.so" }],
    answers: [{ code: "W_STATUS", text: "1 of 1 target not run on a camera" }],
    touches: "the look table pointer in appFw.so",
    routes: ["card", "ram"],
    uses: { code: 0, data: 14739 },
    size: "131 KB",
    added: "2026-12-07",
  },
  {
    id: "dev.histogram",
    name: "Live histogram (code)",
    version: "0.1.0",
    category: "recording",
    summary: "Draws a histogram from the camera's own exposure figures over the movie screen. Places new code in the camera application.",
    authors: [{ name: "A developer" }],
    licence: "GPL-3.0-only",
    basedOn: [],
    cls: "code",
    when: "session",
    trust: "unsigned",
    options: [{ id: "corner", label: "Corner", type: "choice", default: "br", choices: [{ id: "bl", label: "Bottom left" }, { id: "br", label: "Bottom right" }] }],
    targets: [{ bodyId: "a7iv", model: "ILCE-7M4", firmware: "6.02", status: "test" }],
    modules: [{ name: "dev_histogram", records: "GUARD 3 · WRITE 5 · PTR 4", changes: "16 KiB of code in the code slot, a 4 KiB data page; one hook in appFw.so" }],
    answers: [
      { code: "W_CODE", text: "Code extension: trusted, not confined; Developer mode only" },
      { code: "W_UNSIGNED", text: "Not signed: the app installs it in Developer mode only" },
      { code: "W_STATUS", text: "1 of 1 target not run on a camera" },
    ],
    routes: ["card"],
    routeNote: "Its hook runs while the camera starts, before a USB session can connect, so a try in RAM would never reach it.",
    uses: { code: 16384, data: 4096 },
    size: "64 KB",
    added: "2026-12-07",
  },
  {
    id: "ana.full-size-looks",
    name: "Full-size looks (code)",
    version: "0.2.0",
    category: "look",
    summary: "33-point looks on a camera whose data slot is too small for them: builds the full table on the camera from a 17-point one, then points the camera at it.",
    authors: [{ name: "Ana", url: "https://example.org/ana" }],
    licence: "GPL-3.0-only",
    basedOn: [],
    cls: "code",
    when: "session",
    trust: "unknown-key",
    signer: { keyId: "0b0c32ffc7908813", label: "Key from the .alext file" },
    options: [
      {
        id: "look",
        label: "Look",
        type: "choice",
        default: "warm",
        choices: [
          { id: "warm", label: "Warm" },
          { id: "cool", label: "Cool" },
        ],
      },
      strength,
    ],
    targets: [{ bodyId: "a7iv", model: "ILCE-7M4", firmware: "6.02", status: "test" }],
    modules: [
      {
        name: "ana_full_looks",
        records: "GUARD 2 · WRITE 8 · PTR 6",
        changes: "32 KiB in the code slot (the code and two 17-point tables), a 4 KiB data page; one hook and the look table pointer in appFw.so",
      },
    ],
    answers: [
      { code: "W_CODE", text: "Code extension: trusted, not confined; Developer mode only" },
      { code: "W_STATUS", text: "1 of 1 target not run on a camera" },
    ],
    touches: "the look table pointer in appFw.so",
    routes: ["card", "ram"],
    uses: { code: 32768, data: 4096 },
    size: "88 KB",
    added: "2026-12-08",
  },
];

/** What "Add" shows for the demo file before anything is installed. */
export const DEMO_INCOMING: Extension = {
  id: "rio.night-sky",
  name: "Night sky look",
  version: "1.0.0",
  category: "look",
  summary: "Deep blue-black skies, clean stars: a 16-point LUT for night work.",
  authors: [{ name: "Rio", url: "https://example.org/rio" }],
  licence: "GPL-3.0-only",
  basedOn: [{ what: "Warm slide 1.2.0 (mira.warm-slide)", by: "Mira", url: "https://example.org/mira", licence: "CC-BY-4.0", changes: "New LUT; same places and table layout" }],
  cls: "data",
  when: "session+wake",
  trust: "unknown-key",
  signer: { keyId: "c6e2087fb1a45d93", label: "Key inside the .alext file" },
  options: [strength],
  targets: [
    { bodyId: "a7iv", model: "ILCE-7M4", firmware: "6.02", status: "test" },
    { bodyId: "a7iv", model: "ILCE-7M4", firmware: "7.00", status: "test" },
  ],
  modules: [{ name: "rio_night_sky", records: "GUARD 2 · WRITE 3 · PTR 1", changes: "a 12 KiB table in the data slot; one pointer in appFw.so" }],
  answers: [
    { code: "W_STATUS", text: "2 of 2 targets not run on a camera" },
    { code: "W_TARGET", text: "ILCE-7M4 7.00 is not in this catalogue: that target can't be checked against it" },
  ],
  touches: "the look table pointer in appFw.so",
  routes: ["card", "ram"],
  uses: { code: 0, data: 12288 },
  size: "94 KB",
  added: "",
};

/** The checks the app makes before it adds an extension. */
export const ADD_CHECKS = [
  "The package: only the files an extension holds, nothing outside its folder, every size and CRC",
  "The signature, and whose key made it",
  "Every resource against its SHA-256",
  "Every record against the card format, for every option value",
  "Each target's camera and firmware against this catalogue, and the room it needs in the loader's slots",
  "The routes it is made for: on the card, a try in RAM, or both",
  "The credit: authors, licence, and every work it is based on",
  "Data or code: code extensions are for Developer mode only",
];

/** The prompt shown on Create > Ask an AI (the same text as docs/extensions/PORTING.md). */
export const AI_PROMPT = `In this repository (Arcane Lantern Patch Kit), read extensions/AGENTS.md, then docs/extensions/FORMAT.md,
AUTHORING.md and PORTING.md, and the two examples in extensions/examples/.

Make an alext/1 extension: <what it should do>.
Camera: <model> firmware <version>, /version.txt "<exact text>".
Places and stock bytes (read from that firmware): <list, or the files and notes to work from>.
<For a look:> the LUT is <file>; the camera's table is <size> points, <bits>-bit, <packing>, <order>.
<For a feature in code:> the hook is the pointer at <place> in <file>, stock value <hex>; the code should <what it does>.
<For a port:> it is based on <work, author, link, licence>; credit it in based_on.

Use tools/alext/alext.mjs: new, then check until there are no errors, then build for my camera (alext slots
lists the slot sizes; tell me if it doesn't fit). I will try it in RAM before the card.
Never invent a place or a byte: where something is missing, stop and ask me.
Keep every target at status "test". Tell me what you made, what the checker says, and what you could not verify.`;

export const DOCS_BASE = "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/blob/main/docs/extensions/";
