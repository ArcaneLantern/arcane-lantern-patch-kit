// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Build-time transforms of the extension format alext/1. A transform turns a resource file into the bytes a record writes.
// It runs on the computer that builds the card, never on the camera, and is a pure function of the file and its settings:
// the same input always gives the same bytes. docs/extensions/FORMAT.md describes each one.

export class TransformError extends Error {}

const fail = (text) => {
  throw new TransformError(text);
};

/* ------------------------------------------------------------------ .cube (3D LUT) */

/** Reads a 3D .cube file: LUT_3D_SIZE, DOMAIN_MIN / DOMAIN_MAX (or LUT_3D_INPUT_RANGE), then N³ lines of R G B, R fastest. */
export function parseCube(text) {
  let size = 0;
  let dmin = [0, 0, 0];
  let dmax = [1, 1, 1];
  const vals = [];
  const lines = text.split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].replace(/#.*/, "").trim();
    if (!line) continue;
    const parts = line.split(/\s+/);
    if (Number.isNaN(Number(parts[0]))) {
      const kw = parts[0].toUpperCase();
      if (kw === "LUT_1D_SIZE") fail("this is a 1D .cube; the cube transform takes 3D LUTs (LUT_3D_SIZE)");
      if (kw === "LUT_3D_SIZE") {
        size = Number(parts[1]);
        if (!Number.isInteger(size) || size < 2 || size > 256) fail(`line ${i + 1}: LUT_3D_SIZE must be 2 to 256`);
      } else if (kw === "DOMAIN_MIN" || kw === "DOMAIN_MAX") {
        const v = parts.slice(1).map(Number);
        if (v.length !== 3 || v.some((x) => !Number.isFinite(x))) fail(`line ${i + 1}: ${kw} needs three numbers`);
        if (kw === "DOMAIN_MIN") dmin = v;
        else dmax = v;
      } else if (kw === "LUT_3D_INPUT_RANGE") {
        const v = parts.slice(1).map(Number);
        if (v.length !== 2 || v.some((x) => !Number.isFinite(x))) fail(`line ${i + 1}: LUT_3D_INPUT_RANGE needs two numbers`);
        dmin = [v[0], v[0], v[0]];
        dmax = [v[1], v[1], v[1]];
      }
      continue; // TITLE and other keywords carry nothing a table needs
    }
    const v = parts.map(Number);
    if (v.length !== 3 || v.some((x) => !Number.isFinite(x))) fail(`line ${i + 1}: expected three numbers`);
    vals.push(v);
  }
  if (!size) fail("no LUT_3D_SIZE line");
  if (vals.length !== size ** 3) fail(`${vals.length} entries; LUT_3D_SIZE ${size} needs ${size ** 3}`);
  for (let c = 0; c < 3; c++) if (!(dmax[c] > dmin[c])) fail("DOMAIN_MAX must be above DOMAIN_MIN");
  return { size, dmin, dmax, vals };
}

/** The LUT's output at input (x, y, z) in 0..1, by trilinear interpolation. */
function sample(lut, x, y, z) {
  const n = lut.size;
  const at = (v, c) => Math.min(n - 1, Math.max(0, ((v - lut.dmin[c]) / (lut.dmax[c] - lut.dmin[c])) * (n - 1)));
  const fr = at(x, 0);
  const fg = at(y, 1);
  const fb = at(z, 2);
  const r0 = Math.floor(fr);
  const g0 = Math.floor(fg);
  const b0 = Math.floor(fb);
  const r1 = Math.min(n - 1, r0 + 1);
  const g1 = Math.min(n - 1, g0 + 1);
  const b1 = Math.min(n - 1, b0 + 1);
  const tr = fr - r0;
  const tg = fg - g0;
  const tb = fb - b0;
  const v = (r, g, b) => lut.vals[r + n * g + n * n * b];
  const out = [0, 0, 0];
  for (let c = 0; c < 3; c++) {
    const c00 = v(r0, g0, b0)[c] * (1 - tr) + v(r1, g0, b0)[c] * tr;
    const c10 = v(r0, g1, b0)[c] * (1 - tr) + v(r1, g1, b0)[c] * tr;
    const c01 = v(r0, g0, b1)[c] * (1 - tr) + v(r1, g0, b1)[c] * tr;
    const c11 = v(r0, g1, b1)[c] * (1 - tr) + v(r1, g1, b1)[c] * tr;
    const c0 = c00 * (1 - tg) + c10 * tg;
    const c1 = c01 * (1 - tg) + c11 * tg;
    out[c] = c0 * (1 - tb) + c1 * tb;
  }
  return out;
}

const PACK = { u8: 1, u16le: 2, u16be: 2, u32le: 4 };
export const CUBE_DEFAULTS = Object.freeze({ grid: 33, bits: 16, pack: "u16le", order: "rgb", fastest: "r", mix: 1 });

function cubeParams(params) {
  const p = { ...CUBE_DEFAULTS, ...params };
  for (const k of Object.keys(params)) if (!(k in CUBE_DEFAULTS)) fail(`unknown setting "${k}" (grid, bits, pack, order, fastest, mix)`);
  if (!Number.isInteger(p.grid) || p.grid < 2 || p.grid > 65) fail("grid must be a whole number from 2 to 65");
  if (![8, 10, 12, 14, 16].includes(p.bits)) fail("bits must be 8, 10, 12, 14 or 16");
  if (!(p.pack in PACK)) fail("pack must be u8, u16le, u16be or u32le");
  if (p.bits > PACK[p.pack] * 8) fail(`${p.bits} bits don't fit ${p.pack}`);
  if (p.order !== "rgb" && p.order !== "bgr") fail("order must be rgb or bgr");
  if (p.fastest !== "r" && p.fastest !== "b") fail("fastest must be r or b");
  if (typeof p.mix !== "number" || !(p.mix >= 0 && p.mix <= 1)) fail("mix must be a number from 0 to 1");
  return p;
}

/** A .cube resampled to grid³ entries of three channels, scaled to `bits`, packed as `pack`; `mix` blends with no change. */
function cubeTable(data, params) {
  const p = cubeParams(params);
  const lut = parseCube(data.toString("utf8"));
  const g = p.grid;
  const max = 2 ** p.bits - 1;
  const width = PACK[p.pack];
  const out = Buffer.alloc(g ** 3 * 3 * width);
  let o = 0;
  const put = (q) => {
    const n = Math.round(Math.min(1, Math.max(0, q)) * max);
    if (p.pack === "u8") out.writeUInt8(n, o);
    else if (p.pack === "u16le") out.writeUInt16LE(n, o);
    else if (p.pack === "u16be") out.writeUInt16BE(n, o);
    else out.writeUInt32LE(n, o);
    o += width;
  };
  for (let a = 0; a < g; a++)
    for (let b = 0; b < g; b++)
      for (let c = 0; c < g; c++) {
        const [ri, gi, bi] = p.fastest === "r" ? [c, b, a] : [a, b, c];
        const x = ri / (g - 1);
        const y = gi / (g - 1);
        const z = bi / (g - 1);
        const s = p.mix === 0 ? [x, y, z] : sample(lut, x, y, z);
        const v = p.mix === 1 || p.mix === 0 ? s : [x + (s[0] - x) * p.mix, y + (s[1] - y) * p.mix, z + (s[2] - z) * p.mix];
        for (const q of p.order === "rgb" ? v : [v[2], v[1], v[0]]) put(q);
      }
  return out;
}

/* ------------------------------------------------------------------ the list */

export const TRANSFORMS = {
  /** The file as it is. */
  bytes: {
    types: ["bin", "text", "cube"],
    run(data, params) {
      if (Object.keys(params).length) fail("bytes takes no settings");
      return data;
    },
  },
  /** A 3D LUT as a table. */
  cube: { types: ["cube"], run: cubeTable },
};

/** Names reserved for later versions of the format: refused, with a reason, rather than reported as unknown. */
export const RESERVED_TRANSFORMS = { wasm: "a sandboxed WebAssembly transform is planned, not in alext/1" };

export function runTransform(name, type, data, params) {
  if (name in RESERVED_TRANSFORMS) fail(`"${name}": ${RESERVED_TRANSFORMS[name]}`);
  const t = TRANSFORMS[name];
  if (!t) fail(`unknown transform "${name}" (this version has: ${Object.keys(TRANSFORMS).join(", ")})`);
  if (!t.types.includes(type)) fail(`"${name}" doesn't take a resource of type ${type}`);
  return t.run(data, params ?? {});
}
