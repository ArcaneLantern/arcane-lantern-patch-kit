// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// DEMO DATA for the card bundle (ALANTERN.BIN) screens: what opening a bundle shows, the camera's own "no file" reasons,
// and the modules a bundle can carry. The ALB1 format itself is not read or written by this version.

import type { Status } from "./types";

export type ModuleClass = "data" | "code";
export type ModuleWhen = "session" | "session+wake";

export interface CardModule {
  id: string;
  name: string;
  label: string;
  version: number;
  cls: ModuleClass;
  kind: "patchset" | "data" | "app-code" | "vcd-code";
  when: ModuleWhen;
  status: Status;
  bodies: string[];
  /** Bytes of the loader's slots it takes, per body: the De-Squeeze menu's numbers on the A7 IV are its real ones. */
  uses?: Partial<Record<string, { code: number; data: number }>>;
}

/** Modules the demo catalogue offers for a card bundle (public features only). */
export const CARD_MODULES: CardModule[] = [
  { id: "og4k", name: "open_gate_4k", label: "Open gate 4K 3:2", version: 3, cls: "data", kind: "patchset", when: "session", status: "works", bodies: ["a7iv", "a7cii", "fx2"] },
  { id: "og57", name: "open_gate_57k", label: "Open gate 5.7K 3:2", version: 2, cls: "data", kind: "patchset", when: "session", status: "works", bodies: ["a7iv", "a7cii"] },
  { id: "lcd32", name: "rear_screen_32", label: "Rear screen 3:2 + C3 cycle", version: 7, cls: "data", kind: "patchset", when: "session+wake", status: "works", bodies: ["a7iv", "a7cii", "fx2"] },
  { id: "dsq", name: "desqueeze_menu", label: "De-Squeeze Display menu", version: 7, cls: "code", kind: "app-code", when: "session+wake", status: "test", bodies: ["a7iv", "a7cii"], uses: { a7iv: { code: 8192, data: 4096 } } },
  { id: "nr", name: "nr_off", label: "Noise reduction off", version: 1, cls: "data", kind: "patchset", when: "session", status: "works", bodies: ["a7iv"] },
  { id: "big6", name: "big6_home", label: "Big 6 Home Screen", version: 1, cls: "data", kind: "patchset", when: "session+wake", status: "test", bodies: ["a7iv"] },
];

export interface BundleTarget {
  model: string;
  firmware: string;
  build: string;
  known: boolean;
}

export interface BundleModuleView {
  name: string;
  version: number;
  cls: ModuleClass;
  kind: string;
  when: ModuleWhen;
  ops: string;
  known: boolean;
}

export interface OpenedBundle {
  file: string;
  size: string;
  bundleId: string;
  sequence: number;
  made: string;
  keyId: string;
  keySource: string;
  keyTrusted: boolean;
  signature: "valid" | "invalid" | "no-key";
  disabled: boolean;
  targets: BundleTarget[];
  modules: BundleModuleView[];
  writeSetRows: number;
  warnings: { level: "warn" | "danger" | "info"; text: string }[];
}

/** What "Open a bundle" shows for the demo file. */
export const DEMO_BUNDLE: OpenedBundle = {
  file: "ALANTERN.BIN",
  size: "1.4 MB · 352 blocks",
  bundleId: "af7cadf31b261b4cd798de49167d46f2",
  sequence: 7,
  made: "2026-12-04 21:14 UTC",
  keyId: "3e91c07a5d24b8f1",
  keySource: "ALANTERN.pub, opened with the bundle",
  keyTrusted: false,
  signature: "valid",
  disabled: false,
  targets: [
    { model: "ILCE-7M4", firmware: "6.02", build: "30181_18.2026041801", known: true },
    { model: "ILCE-7CM2", firmware: "2.01", build: "30191_07.2025112001", known: true },
    { model: "ILCE-7M4", firmware: "7.00", build: "30181_19.2027021001", known: false },
  ],
  modules: [
    { name: "open_gate_4k", version: 3, cls: "data", kind: "patchset", when: "session", ops: "GUARD 6 · RESOLVE 2 · WRITE 14", known: true },
    { name: "rear_screen_32", version: 7, cls: "data", kind: "patchset", when: "session+wake", ops: "GUARD 3 · WRITE 9 · WAIT 1", known: true },
    { name: "desqueeze_menu", version: 7, cls: "code", kind: "app-code", when: "session+wake", ops: "GUARD 4 · WRITE 6 · PTR 5", known: true },
    { name: "lut_preview", version: 1, cls: "code", kind: "app-code", when: "session", ops: "GUARD 2 · LOAD 1 · EXEC 1", known: false },
  ],
  writeSetRows: 31,
  warnings: [
    { level: "warn", text: "Signed by a key that is not in your trusted keys. The signature is valid for the public key that came with the file." },
    { level: "danger", text: "“lut_preview” is a code module: it is trusted, not confined, and can do anything the camera application can." },
    { level: "danger", text: "“lut_preview” uses EXEC, an operation this catalogue does not have yet. A camera would refuse the whole file (OP)." },
    { level: "warn", text: "Target ILCE-7M4 firmware 7.00 is not in this catalogue. Its modules cannot be checked here." },
    { level: "info", text: "“Remake as my own” keeps the known modules and options, drops what this catalogue lacks, and signs with your key." },
  ],
};

/** The camera's reasons for treating a card file as absent ("no file"). Nothing is applied and nothing is removed. */
export const NO_FILE_REASONS: { code: string; text: string }[] = [
  { code: "SHORT", text: "The file is too short" },
  { code: "MAGIC", text: "Not an Arcane Lantern bundle" },
  { code: "VERSION", text: "Made for another format version" },
  { code: "HEADER", text: "The header is damaged" },
  { code: "SIZE", text: "The size doesn't match the header" },
  { code: "PADDING", text: "Damaged padding between parts" },
  { code: "KEY", text: "Signed with a key this camera doesn't trust" },
  { code: "SIGNATURE", text: "The signature doesn't match" },
  { code: "INDEX_HASH", text: "The index changed after signing" },
  { code: "INDEX_LAYOUT", text: "The index is damaged" },
  { code: "LIMIT", text: "Over a format limit" },
  { code: "TEXT", text: "A name holds characters that aren't allowed" },
  { code: "TARGET", text: "A camera entry is damaged" },
  { code: "MODULE", text: "A module entry is damaged" },
  { code: "WRITESET", text: "A write-set entry is damaged" },
  { code: "SECTION_PLACE", text: "Module data is in the wrong place" },
  { code: "NO_TARGET", text: "Nothing in it for this camera" },
  { code: "CORE_API", text: "Needs a newer loader core" },
  { code: "DISABLED", text: "The bundle is switched off" },
  { code: "SECTION_HASH", text: "Module data changed after signing" },
  { code: "SECTION", text: "Module data is damaged" },
  { code: "OP", text: "An operation this core doesn't know" },
  { code: "OP_SPACE", text: "A memory space this core doesn't know" },
  { code: "OP_OUTSIDE", text: "A write outside the module's allowed areas" },
  { code: "POLICY", text: "Not allowed on this camera" },
];

export const FORMAT_LIMITS = [
  ["File", "16 MiB"],
  ["Bodies", "16"],
  ["Modules", "64"],
  ["Write-set rows", "1,024"],
  ["Records per module", "65,536"],
  ["Wait", "≤ 1,000 ms"],
] as const;
