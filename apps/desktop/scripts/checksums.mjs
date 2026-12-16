// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Writes the SHA-256 of each installer a build made, one line per file ("<sha256>  <file name>", sorted by name, as
// sha256sum writes them), so anyone can check a download: the installers are not code-signed yet. Run by
// .github/workflows/desktop-build.yml with tauri-action's artifactPaths (JSON lists of paths); folders in the lists (a
// macOS .app) are left out, their archives are listed. With --into, the installers and the list are also copied into that
// folder (a build run by hand keeps them as the run's artifact, for testers). Node.js 22 or newer; no packages.
//
//   node scripts/checksums.mjs [--into <folder>] <out file> '<JSON list of paths>' ['<JSON list>' ...]

import { createHash } from "node:crypto";
import { copyFileSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { basename, join } from "node:path";

const args = process.argv.slice(2);
const intoAt = args.indexOf("--into");
const into = intoAt >= 0 ? args.splice(intoAt, 2)[1] : null;
const [out, ...lists] = args;
if (!out || !lists.length || (intoAt >= 0 && !into)) {
  console.error("usage: node scripts/checksums.mjs [--into <folder>] <out file> '<JSON list of paths>' ...");
  process.exit(2);
}
const files = new Map();
for (const list of lists) {
  for (const path of JSON.parse(list || "[]")) {
    if (statSync(path, { throwIfNoEntry: false })?.isFile()) files.set(basename(path), path);
  }
}
if (!files.size) {
  console.error("checksums: no installer file in the lists");
  process.exit(1);
}
const lines = [...files.keys()].sort().map((name) => `${createHash("sha256").update(readFileSync(files.get(name))).digest("hex")}  ${name}`);
writeFileSync(out, `${lines.join("\n")}\n`);
if (into) {
  mkdirSync(into, { recursive: true });
  for (const [name, path] of files) copyFileSync(path, join(into, name));
  copyFileSync(out, join(into, basename(out)));
}
console.log(`checksums: ${out}\n${lines.join("\n")}`);
