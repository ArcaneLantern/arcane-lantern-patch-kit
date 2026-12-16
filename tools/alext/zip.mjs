// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The .alext package: a plain ZIP file, written and read by these two functions only. The writer leaves out everything that
// would make two packs of the same folder differ (times, owners, comments, extra fields). The reader refuses anything a
// package never holds, so a hostile file can't place a file outside its folder, hide a second copy of a file, or expand
// past the limits.

import { deflateRawSync, inflateRawSync } from "node:zlib";

export class PackageError extends Error {}

const fail = (text) => {
  throw new PackageError(text);
};

const TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

export function crc32(buf) {
  let c = 0xffffffff;
  for (const b of buf) c = TABLE[(c ^ b) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

export const byUtf8 = (a, b) => Buffer.compare(Buffer.from(a, "utf8"), Buffer.from(b, "utf8"));

const DOS_TIME = 0;
const DOS_DATE = 0x21; // 1980-01-01: a package carries no time
const UTF8_NAMES = 0x0800;

/** Map of path -> bytes to ZIP bytes; entries sorted by name, deflated when that is smaller. */
export function writeZip(files) {
  const names = [...files.keys()].sort(byUtf8);
  const parts = [];
  const central = [];
  let off = 0;
  for (const name of names) {
    const data = files.get(name);
    const nameBuf = Buffer.from(name, "utf8");
    const packed = deflateRawSync(data, { level: 9 });
    const deflate = packed.length < data.length;
    const body = deflate ? packed : data;
    const crc = crc32(data);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(UTF8_NAMES, 6);
    local.writeUInt16LE(deflate ? 8 : 0, 8);
    local.writeUInt16LE(DOS_TIME, 10);
    local.writeUInt16LE(DOS_DATE, 12);
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(body.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(nameBuf.length, 26);
    const head = Buffer.alloc(46);
    head.writeUInt32LE(0x02014b50, 0);
    head.writeUInt16LE(20, 4);
    head.writeUInt16LE(20, 6);
    head.writeUInt16LE(UTF8_NAMES, 8);
    head.writeUInt16LE(deflate ? 8 : 0, 10);
    head.writeUInt16LE(DOS_TIME, 12);
    head.writeUInt16LE(DOS_DATE, 14);
    head.writeUInt32LE(crc, 16);
    head.writeUInt32LE(body.length, 20);
    head.writeUInt32LE(data.length, 24);
    head.writeUInt16LE(nameBuf.length, 28);
    head.writeUInt32LE(off, 42);
    parts.push(local, nameBuf, body);
    central.push(head, nameBuf);
    off += 30 + nameBuf.length + body.length;
  }
  const dir = Buffer.concat(central);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(names.length, 8);
  end.writeUInt16LE(names.length, 10);
  end.writeUInt32LE(dir.length, 12);
  end.writeUInt32LE(off, 16);
  return Buffer.concat([...parts, dir, end]);
}

/**
 * ZIP bytes to a Map of path -> bytes. `checkName(name)` returns a problem or null. Refused: a comment, several disks,
 * ZIP64, encryption, methods other than store and deflate, links, a name twice, entries that overlap, sizes or CRCs that
 * don't match, more than `limits.files` files, a file over `limits.fileBytes`, more than `limits.totalBytes` in all.
 */
export function readZip(buf, checkName, limits) {
  if (buf.length < 22) fail("too short to be a package");
  const e = buf.length - 22;
  if (buf.readUInt32LE(e) !== 0x06054b50) fail("no ZIP end record in the last 22 bytes (a package has no comment)");
  if (buf.readUInt16LE(e + 4) !== 0 || buf.readUInt16LE(e + 6) !== 0) fail("split over several files");
  const n = buf.readUInt16LE(e + 10);
  if (n !== buf.readUInt16LE(e + 8)) fail("damaged end record");
  if (n > limits.files) fail(`more than ${limits.files} files`);
  const dirBytes = buf.readUInt32LE(e + 12);
  const dirOff = buf.readUInt32LE(e + 16);
  if (dirOff + dirBytes !== e) fail("the central directory is not where the end record says");
  const files = new Map();
  const spans = [];
  let p = dirOff;
  let total = 0;
  for (let i = 0; i < n; i++) {
    if (p + 46 > e || buf.readUInt32LE(p) !== 0x02014b50) fail("damaged central directory");
    const madeBy = buf.readUInt16LE(p + 4);
    const flags = buf.readUInt16LE(p + 8);
    const method = buf.readUInt16LE(p + 10);
    const crc = buf.readUInt32LE(p + 16);
    const csize = buf.readUInt32LE(p + 20);
    const usize = buf.readUInt32LE(p + 24);
    const nlen = buf.readUInt16LE(p + 28);
    const xlen = buf.readUInt16LE(p + 30);
    const clen = buf.readUInt16LE(p + 32);
    const attrs = buf.readUInt32LE(p + 38);
    const loff = buf.readUInt32LE(p + 42);
    const nameBytes = buf.subarray(p + 46, p + 46 + nlen);
    const name = nameBytes.toString("utf8");
    p += 46 + nlen + xlen + clen;
    if (p > e) fail("damaged central directory");
    if (!Buffer.from(name, "utf8").equals(nameBytes)) fail("a file name is not UTF-8");
    if (flags & 0x41) fail(`${name}: encrypted`);
    if (method !== 0 && method !== 8) fail(`${name}: compression method ${method} (a package uses store or deflate)`);
    if (csize === 0xffffffff || usize === 0xffffffff || loff === 0xffffffff) fail(`${name}: ZIP64 (a package never needs it)`);
    if (madeBy >> 8 === 3 && ((attrs >>> 16) & 0o170000) === 0o120000) fail(`${name}: a link`);
    if (name.endsWith("/")) {
      if (usize !== 0) fail(`${name}: a folder entry with data`);
      continue;
    }
    const bad = checkName(name);
    if (bad) fail(`${name}: ${bad}`);
    if (files.has(name)) fail(`${name} is in the package twice`);
    if (usize > limits.fileBytes) fail(`${name}: over ${limits.fileBytes} bytes`);
    total += usize;
    if (total > limits.totalBytes) fail(`more than ${limits.totalBytes} bytes in all`);
    if (loff + 30 > dirOff || buf.readUInt32LE(loff) !== 0x04034b50) fail(`${name}: damaged local header`);
    const lnlen = buf.readUInt16LE(loff + 26);
    const lxlen = buf.readUInt16LE(loff + 28);
    if (buf.readUInt16LE(loff + 8) !== method || !buf.subarray(loff + 30, loff + 30 + lnlen).equals(nameBytes)) fail(`${name}: local header differs from the directory`);
    const start = loff + 30 + lnlen + lxlen;
    const end = start + csize;
    if (end > dirOff) fail(`${name}: data runs into the directory`);
    spans.push([loff, end]);
    const raw = buf.subarray(start, end);
    let data;
    try {
      data = method === 8 ? inflateRawSync(raw, { maxOutputLength: Math.max(1, limits.fileBytes) }) : Buffer.from(raw);
    } catch {
      fail(`${name}: damaged data`);
    }
    if (data.length !== usize || crc32(data) !== crc) fail(`${name}: size or CRC doesn't match`);
    files.set(name, data);
  }
  if (p !== e) fail("bytes left over in the central directory");
  spans.sort((a, b) => a[0] - b[0]);
  for (let i = 1; i < spans.length; i++) if (spans[i][0] < spans[i - 1][1]) fail("two entries share bytes");
  return files;
}
