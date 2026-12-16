// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Makes resources/slide.cube, the example look: an S-curve for contrast, more saturation, slightly cooler shadows and warmer
// highlights. Display-referred in and out (0..1). The app never runs this file; it is kept so anyone can remake the .cube.
//   node tools/make_cube.mjs > resources/slide.cube

const N = 17;
const s = (x) => (x < 0.5 ? 0.5 * (2 * x) ** 1.35 : 1 - 0.5 * (2 - 2 * x) ** 1.35);
const clamp = (x) => Math.min(1, Math.max(0, x));

const lines = [
  "# Slide film look (example) for the Arcane Lantern Patch Kit extension format.",
  "# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>, GPL-3.0-only. Made by tools/make_cube.mjs.",
  'TITLE "Slide film look (example)"',
  `LUT_3D_SIZE ${N}`,
  "DOMAIN_MIN 0.0 0.0 0.0",
  "DOMAIN_MAX 1.0 1.0 1.0",
];
for (let b = 0; b < N; b++)
  for (let g = 0; g < N; g++)
    for (let r = 0; r < N; r++) {
      let [R, G, B] = [r, g, b].map((v) => s(v / (N - 1)));
      const l = 0.2126 * R + 0.7152 * G + 0.0722 * B;
      [R, G, B] = [R, G, B].map((v) => l + (v - l) * 1.25);
      R += 0.03 * (l - 0.5);
      B -= 0.03 * (l - 0.5);
      lines.push([R, G, B].map((v) => clamp(v).toFixed(6)).join(" "));
    }
process.stdout.write(`${lines.join("\n")}\n`);
