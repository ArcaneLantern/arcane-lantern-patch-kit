// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The catalogue reader, on a small made-up catalogue (no camera's records), and on the generated file when it was made.

import { describe, expect, it } from "vitest";
import { catalogueRows, cellText, firmwareOf, loadCatalogue, loaderOffer, withoutRecords } from "./catalogue";

const feature = (status: "works" | "test" | "emulated", evidence: string | null) => ({
  design: "feat_v1",
  file: "0123456789abcdef",
  status,
  result: `${status} (feat_v1)`,
  evidence,
  runs: [],
  target: { modules: [{ name: "feat_v1", ops: [] }] },
});

const RAW = {
  format: "alcatalogue/1",
  made_by: "test",
  credit: {},
  families: [{ id: "fam", name: "Family", cpu: "made up" }],
  features: [{ id: "feat", name: "Feat", version: "1", category: "menu", summary: "", class: "data", when: "stills", routes: ["card"], recipe: { version: "1", build: "x" } }],
  cameras: [
    {
      model: "M-1",
      name: "One",
      family: "fam",
      kit: null,
      firmware: [
        { firmware: "1.00", version_txt: "v1", deviceinfo: null, loader: { installable: true, recipe: "r", builds: [{ version: "1.8", build_id: "b" }] }, features: { feat: feature("works", "A tester, M-1 1.00: it works.") } },
        { firmware: "2.00", version_txt: "v2", deviceinfo: null, loader: { installable: false, recipe: "r", builds: [{ version: "1.8", build_id: "b" }] }, features: { feat: feature("emulated", null) } },
      ],
    },
    { model: "M-2", name: "Two", family: "fam", kit: "m2-kit", firmware: [{ firmware: "1.00", version_txt: "v", deviceinfo: null, loader: null, features: {} }] },
  ],
  content: "0000000000000000",
};

describe("the catalogue reader", () => {
  const cat = withoutRecords(RAW)!;

  it("keeps everything but each feature's records", () => {
    const f = cat.cameras[0].firmware[0].features.feat;
    expect(f).not.toHaveProperty("target");
    expect(f.status).toBe("works");
    expect((RAW.cameras[0].firmware[0].features as Record<string, unknown>).feat).toHaveProperty("target");
    expect(cat.content).toBe("0000000000000000");
  });

  it("refuses what is not alcatalogue/1", () => {
    expect(withoutRecords(null)).toBeNull();
    expect(withoutRecords({ ...RAW, format: "alsites/1" })).toBeNull();
    expect(withoutRecords({ format: "alcatalogue/1" })).toBeNull();
  });

  it("says what the loader offers on each body and firmware", () => {
    expect(loaderOffer(cat, "M-1", "1.00")).toBe("install");
    expect(loaderOffer(cat, "M-1", "2.00")).toBe("ram-only");
    expect(loaderOffer(cat, "M-2", "1.00")).toBe("none");
    expect(loaderOffer(cat, "M-3", "1.00")).toBe("none");
    expect(loaderOffer(null, "M-1", "1.00")).toBe("none");
    expect(firmwareOf(cat, "M-1", "9.99")).toBeNull();
  });

  it("lists every body and firmware, and a cell's words carry the evidence", () => {
    expect(catalogueRows(cat).map((r) => `${r.camera.model} ${r.firmware.firmware}`)).toEqual(["M-1 1.00", "M-1 2.00", "M-2 1.00"]);
    expect(cellText(cat.cameras[0].firmware[0].features.feat)).toBe("works (feat_v1)\n\nA tester, M-1 1.00: it works.");
    expect(cellText(cat.cameras[0].firmware[1].features.feat)).toBe("emulated (feat_v1)");
  });

  it("loads the generated file once, when it was made", async () => {
    const first = await loadCatalogue();
    expect(await loadCatalogue()).toBe(first);
    if (!first) return; // `npm run catalogue` has not made it in this tree
    expect(first.format).toBe("alcatalogue/1");
    for (const r of catalogueRows(first)) for (const f of Object.values(r.firmware.features)) expect(f).not.toHaveProperty("target");
    expect(first.cameras.some((c) => c.firmware.some((f) => f.loader))).toBe(true);
  });
});
