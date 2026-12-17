// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The owner's install rule on the interface's side (lib/setup.ts). The core keeps the same rule (src-tauri/src/trial.rs):
// the report links here are the core test's own.

import { existsSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { type CatalogueFirmware, firmwareOf, withoutRecords } from "./catalogue";
import {
  cardRefusal,
  currentStep,
  defaultFeatures,
  demoVerdict,
  EMPTY_RECORD,
  installGate,
  tryCounts,
  isReportLink,
  ISSUES,
  type SetupRecord,
  tryItems,
  tryLoader,
  type TryVerdict,
  type WrittenCard,
} from "./setup";

const LINK = "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/12";

const CARD: WrittenCard = {
  features: ["big6", "open-gate-menu"],
  modules: [
    { name: "big6", feature: "big6" },
    { name: "ogmenu-v7", feature: "open-gate-menu" },
    { name: "ogmenu-pal-v7", feature: "open-gate-menu" },
  ],
  tryOut: true,
  sequence: 3,
  path: "E:\\ALANTERN.BIN",
  date: "2026-12-16",
};

const verdict = (worked: boolean): TryVerdict => ({
  ...demoVerdict(CARD),
  worked,
  modules: [
    { name: "big6", outcome: "applied", text: "applied (2 sites)" },
    { name: "ogmenu-v7", outcome: "applied", text: "applied (menu)" },
    { name: "ogmenu-pal-v7", outcome: worked ? "skipped" : "refused", text: worked ? "skipped: NTSC" : "not applied: a site differs" },
  ],
});

const FW = {
  firmware: "6.02",
  version_txt: "x",
  deviceinfo: null,
  loader: { builds: [{ version: "1.8", build_id: "ab734c95" }] },
  features: {
    big6: { design: "big6_v1", file: "0123456789abcdef", status: "works", result: "", evidence: null, runs: [], target: null },
    "open-gate-menu": { design: "ogmenu_v7", file: "fedcba9876543210", status: "test", result: "", evidence: null, runs: [], target: null },
    "log-gamut-rows": { design: "ppitems_v4", file: "00112233445566ff", status: "emulated", result: "", evidence: null, runs: [], target: null },
  },
} as unknown as CatalogueFirmware;

const rec = (p: Partial<SetupRecord>): SetupRecord => ({ ...EMPTY_RECORD, ...p });
const ALL: SetupRecord = rec({ verdict: verdict(true), marked: true, reportLink: LINK, tryCard: CARD });

describe("the report link", () => {
  it("is an issue of the app's own repository, as the core says", () => {
    expect(ISSUES).toBe("https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/");
    expect(isReportLink(LINK)).toBe(true);
    expect(isReportLink(" https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/7#issuecomment-1 ")).toBe(true);
    for (const bad of [
      "",
      "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/",
      "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/new",
      "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/012",
      "https://github.com/someone/arcane-lantern-patch-kit/issues/12",
      "http://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/12",
      "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/pull/12",
      "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/1234567890",
    ]) {
      expect(isReportLink(bad), bad).toBe(false);
    }
  });

  it("is the core's ISSUES", () => {
    const rs = readFileSync(new URL("../../src-tauri/src/trial.rs", import.meta.url), "utf8");
    expect(rs).toContain(`pub const ISSUES: &str = "${ISSUES}";`);
  });
});

describe("the install rule", () => {
  it("opens only with every condition", () => {
    expect(installGate("install", ALL).open).toBe(true);
    expect(installGate("install", ALL).items.every((i) => i.done)).toBe(true);
    for (const missing of [
      rec({ ...ALL, verdict: null }),
      rec({ ...ALL, verdict: verdict(false) }),
      rec({ ...ALL, marked: false }),
      rec({ ...ALL, reportLink: "" }),
      rec({ ...ALL, reportLink: "https://example.com/issues/12" }),
      undefined,
    ]) {
      expect(installGate("install", missing).open).toBe(false);
    }
  });

  it("stays shut on a try read back by app 0.2.0, which names no process id", () => {
    // The record such an app kept: a verdict with no appPid field at all.
    const { appPid: _none, ...old } = verdict(true);
    for (const v of [old as TryVerdict, { ...verdict(true), appPid: null }, { ...verdict(true), appPid: 1 }]) {
      const g = installGate("install", rec({ ...ALL, verdict: v }));
      expect(g.open).toBe(false);
      expect(g.items.find((i) => i.id === "tried")?.done).toBe(false);
      expect(g.items.find((i) => i.id === "tried")?.text).toMatch(/try it in RAM once more/);
      expect(currentStep(true, rec({ ...ALL, verdict: v }), false)).toBe(2);
    }
    expect(tryCounts(verdict(true))).toBe(true);
    expect(tryCounts(verdict(false))).toBe(false);
  });

  it("stays shut on a body whose installed build is not published, whatever the try", () => {
    const g = installGate("ram-only", ALL);
    expect(g.open).toBe(false);
    expect(g.items.find((i) => i.id === "build")?.done).toBe(false);
    expect(g.items.find((i) => i.id === "build")?.text).toMatch(/RAM-only try only/);
    expect(installGate("none", ALL).open).toBe(false);
  });

  it("names the step the person is on", () => {
    expect(currentStep(false, ALL, false)).toBe(1);
    expect(currentStep(true, undefined, false)).toBe(2);
    expect(currentStep(true, rec({ ...ALL, marked: false }), false)).toBe(2);
    expect(currentStep(true, ALL, false)).toBe(3);
    expect(currentStep(true, ALL, true)).toBe(4);
  });
});

describe("what a card can carry", () => {
  const gen = (f: string) => new URL(`../generated/${f}`, import.meta.url);
  const made = existsSync(gen("catalogue.json")) && existsSync(gen("card_vectors.json"));

  it.skipIf(!made)("refuses on screen exactly what the card builder refuses (catalogue.py card-vectors)", () => {
    const cat = withoutRecords(JSON.parse(readFileSync(gen("catalogue.json"), "utf8")));
    const vectors = JSON.parse(readFileSync(gen("card_vectors.json"), "utf8")) as { cases: { model: string; firmware: string; features: string[]; refused?: string }[] };
    let refused = 0;
    for (const c of vectors.cases) {
      const fw = firmwareOf(cat, c.model, c.firmware);
      const screen = c.features.some((f) => cardRefusal(fw, f));
      expect(screen, `${c.model} ${c.firmware} ${c.features.join(" ")}: ${c.refused ?? "made"}`).toBe(!!c.refused);
      if (c.refused) refused += 1;
    }
    expect(refused).toBeGreaterThan(0);
  });

  it("never ticks by default what the card can't carry", () => {
    const fw = { ...FW, loader: { builds: [], coprocessor: null }, features: { ...FW.features, big6: { ...FW.features.big6, spaces: ["app", "avcam"] } } } as unknown as CatalogueFirmware;
    expect(cardRefusal(fw, "big6")).toMatch(/second processor/);
    expect(defaultFeatures(fw)).toEqual([]);
    const withCp = { ...fw, loader: { builds: [], coprocessor: { windows: [{ lo: "0x0", hi: "0x10" }] } } } as unknown as CatalogueFirmware;
    expect(cardRefusal(withCp, "big6")).toBeNull();
  });
});

describe("the card and its report", () => {
  it("ticks what works first", () => {
    expect(defaultFeatures(FW)).toEqual(["big6"]);
    expect(defaultFeatures(null)).toEqual([]);
  });

  it("names each module with its feature's design and camera file, and what the camera did", () => {
    const items = tryItems(FW, CARD, verdict(false));
    expect(items).toEqual([
      { feature: "big6", design: "big6_v1", file: "0123456789abcdef", module: "big6", outcome: "applied" },
      { feature: "open-gate-menu", design: "ogmenu_v7", file: "fedcba9876543210", module: "ogmenu-v7", outcome: "applied" },
      { feature: "open-gate-menu", design: "ogmenu_v7", file: "fedcba9876543210", module: "ogmenu-pal-v7", outcome: "refused", reason: "not applied: a site differs" },
    ]);
    // Before the report is read back, no module has had the camera's say.
    expect(tryItems(FW, CARD, null).every((i) => i.outcome === "not-run")).toBe(true);
  });

  it("names the loader that ran the try", () => {
    expect(tryLoader(FW)).toEqual({ version: "1.8", build: "ab734c95", state: "ram" });
    expect(tryLoader(null)).toBeUndefined();
  });
});
