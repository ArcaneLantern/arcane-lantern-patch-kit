// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// DEMO DATA: keys, SD loader, Pico, updates and sessions.

import type { Status } from "./types";

/* Keys */

export interface SigningKey {
  id: string;
  name: string;
  keyId: string;
  created: string;
  store: "keychain" | "file";
  usedBy: string[];
}

export interface TrustedKey {
  id: string;
  label: string;
  keyId: string;
  added: string;
  note: string;
  pinned?: boolean;
  issued?: boolean;
}

export const DEMO_KEYS: SigningKey[] = [
  { id: "k1", name: "Studio A7 IV", keyId: "a1f3c9e04b7d2268", created: "2026-12-01", store: "keychain", usedBy: ["A7 IV · loader owner key"] },
  { id: "k2", name: "Field kit (backup)", keyId: "5c0e7b91d3a4f612", created: "2026-12-03", store: "file", usedBy: [] },
];

export const DEMO_TRUSTED: TrustedKey[] = [
  {
    id: "release",
    label: "Arcane Lantern release key",
    keyId: "not issued yet",
    added: "built in",
    note: "Verifies catalogue updates and loader releases. Not issued yet: until it is, nothing downloaded is release-signed.",
    pinned: true,
    issued: false,
  },
  { id: "t1", label: "Bench tester (FX2)", keyId: "3e91c07a5d24b8f1", added: "2026-12-04", note: "Imported from ALANTERN.pub" },
];

/** Six-colour glyph from a key id, so two ids can be told apart at a glance. */
export function keyGlyph(keyId: string): string[] {
  const hex = keyId.replace(/[^0-9a-f]/gi, "").padEnd(12, "0");
  return Array.from({ length: 6 }, (_, i) => {
    const n = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
    return `hsl(${Math.round((n / 255) * 360)} 70% 58%)`;
  });
}

/* SD loader */

export type LoaderState = "absent" | "installed" | "differs";

export const LOADER_FILES = [
  { name: "Start-up hook", what: "One small claim at start-up, nothing else" },
  { name: "Card reader", what: "Checks the card file's signature and applies it" },
  { name: "Owner key", what: "Your public key (32 bytes)" },
  { name: "Safety counters", what: "Three empty counter files (safety rules)" },
  { name: "Start entry", what: "Starts the hook; written last, removed first" },
];

export const LOADER_RULES = [
  { title: "Two cold boots with no card: it removes itself", text: "Battery out, card out, power on; twice. A card without the file does not count." },
  { title: "Two crashes in a row: it removes itself", text: "Each start notes an attempt; the note clears after the camera stays up for a minute." },
  { title: "Any doubt ends in removal", text: "A counter it can't read or write counts as two. A wrong count costs a reinstall, never a camera." },
  { title: "One helper per start", text: "Decided by creating a file that must not exist yet, never by clocks or counts." },
  { title: "The card is data, never a command", text: "Anything wrong in ALANTERN.BIN means “no file”: nothing applied, nothing removed." },
];

/* Pico */

export interface PicoFirmware {
  id: string;
  label: string;
  boards: ("rp2040" | "rp2350")[];
  status: Status;
  detail: string;
}

export const PICO_FIRMWARE: PicoFirmware[] = [
  {
    id: "a7iv-standalone",
    label: "A7 IV standalone patcher",
    boards: ["rp2350"],
    status: "test",
    detail: "For RP2350 boards (Pico 2, or USB-C boards with the same chip). The board acts as the USB host and applies the chosen RAM patches when the camera is plugged in. Built, not run on a camera.",
  },
];

export const PICO_LEDS = [
  { pattern: "Double blink", meaning: "Connected to a computer" },
  { pattern: "Slow heartbeat", meaning: "Waiting for the camera" },
  { pattern: "Fast blink", meaning: "Writing to the camera" },
  { pattern: "Solid on", meaning: "Done" },
  { pattern: "Triple blink", meaning: "Error: read the log" },
  { pattern: "Rapid flicker", meaning: "Bad payload: flash again" },
];

export const POWER_SOURCES: {
  source: string;
  volts: string;
  vsys: "yes" | "caution" | "no" | "na";
  vsysNote: string;
  link: string;
}[] = [
  { source: "USB power bank", volts: "5", vsys: "na", vsysNote: "Use A instead", link: "Yes, simplest: through a Y-cable or USB-C splitter (A), no wiring. Pick one that doesn't switch off at low current." },
  { source: "1× 18650 / 21700 / LiPo (1S Li-ion)", volts: "3.0–4.2", vsys: "yes", vsysNote: "Yes", link: "With a 5 V boost board" },
  { source: "1× LiFePO4", volts: "2.5–3.65", vsys: "yes", vsysNote: "Yes", link: "With a 5 V boost board" },
  { source: "2× AA / AAA alkaline", volts: "2.0–3.2", vsys: "yes", vsysNote: "Yes", link: "With a 5 V boost board" },
  { source: "2–3× NiMH AA / AAA", volts: "2.0–4.2", vsys: "yes", vsysNote: "Yes", link: "With a 5 V boost board" },
  { source: "3× AA / AAA alkaline", volts: "3.0–4.8", vsys: "yes", vsysNote: "Yes", link: "With a 5 V buck-boost board" },
  { source: "CR123A", volts: "2.0–3.0", vsys: "yes", vsysNote: "Yes, short life", link: "With a 5 V boost board" },
  { source: "4× NiMH", volts: "up to 5.6 fresh", vsys: "caution", vsysNote: "Not advised: over 5.5 V off the charger", link: "With a 5 V buck-boost board" },
  { source: "4× AA alkaline · 2S Li-ion · 9 V", volts: "6–9", vsys: "no", vsysNote: "No: over 5.5 V", link: "Only through a 5 V regulator" },
];

/* Updates */

export const CATALOGUE = {
  version: "2026.12.06-1",
  channel: "stable" as "stable" | "testing",
  source: "github.com/ArcaneLantern/arcane-lantern-patch-kit",
  checked: "today, 09:12",
  signed: false,
  bodies: 17,
  features: 9,
};

export const UPDATE_CHANGES = [
  { tag: "New", text: "FX2: 5.7K open gate (Test)" },
  { tag: "New", text: "ZV-E10 II: De-Squeeze Display menu (Test)" },
  { tag: "Changed", text: "A7 IV: De-Squeeze menu now nine choices, movie and stills" },
  { tag: "Fixed", text: "A7S III: 4224×2816 no longer stops the movie screen" },
];

/* Sessions */

export interface SessionRow {
  id: string;
  when: string;
  body: string;
  bodyId: string;
  firmware: string;
  what: string;
  steps: string;
  result: "ok" | "stopped" | "refused" | "dry-run";
}

export const DEMO_SESSIONS: SessionRow[] = [
  { id: "s5", when: "Today 10:41", body: "A7 IV 6.02", bodyId: "a7iv", firmware: "6.02", what: "4K open gate + De-Squeeze menu", steps: "8 / 8", result: "ok" },
  { id: "s4", when: "Today 10:38", body: "A7 IV 6.02", bodyId: "a7iv", firmware: "6.02", what: "4K open gate + De-Squeeze menu", steps: "8 / 8", result: "dry-run" },
  { id: "s3", when: "Yesterday 21:02", body: "A7 IV 6.02", bodyId: "a7iv", firmware: "6.02", what: "5.7K open gate", steps: "3 / 7", result: "stopped" },
  { id: "s2", when: "Yesterday 20:55", body: "A7 IV 6.02", bodyId: "a7iv", firmware: "6.02", what: "Beyond 5.7K 6144×4096", steps: "0 / 7", result: "refused" },
  { id: "s1", when: "3 Dec 18:20", body: "A7C II 2.01", bodyId: "a7cii", firmware: "2.01", what: "4K open gate", steps: "6 / 6", result: "ok" },
];
