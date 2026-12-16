// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The installers a build made, and their SHA-256, so anyone can check a download: the installers are not code-signed
// yet. Run by .github/workflows/desktop-build.yml. Node.js 22 or newer; no packages.
//
//   node scripts/checksums.mjs gather <folder> '<JSON list of paths>' ['<JSON list>' ...]
//       Copies each installer file in the lists (tauri-action's artifactPaths) into the folder, under the name GitHub
//       gives it on a release (spaces become dots), so the list's names are the names people download. Run it right
//       after each edition's build: the next build empties Tauri's dmg and AppImage folders. Folders in the lists (a
//       macOS .app) are left out, their archives are listed. A listed file that is not there stops it.
//
//   node scripts/checksums.mjs sums <folder> <list name> [--editions "<name>|<name>"]
//       Writes <folder>/<list name>: "<sha256>  <file name>" for every installer in the folder, sorted by name, as
//       sha256sum writes them. With --editions, each edition (by the start of its file names) must have the same kinds
//       of installer as the others, or it stops: a missing installer is never left out quietly.

import { createHash } from "node:crypto";
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { basename, join } from "node:path";

function fail(text, code = 1) {
  console.error(`checksums: ${text}`);
  process.exit(code);
}

const [command, folder, ...rest] = process.argv.slice(2);
if (!folder || !["gather", "sums"].includes(command)) {
  fail("usage: checksums.mjs gather <folder> '<JSON list>' ... | sums <folder> <list name> [--editions \"<a>|<b>\"]", 2);
}

if (command === "gather") {
  if (!rest.length) fail("gather needs at least one JSON list of paths", 2);
  mkdirSync(folder, { recursive: true });
  let copied = 0;
  for (const list of rest) {
    for (const path of JSON.parse(list || "[]")) {
      const st = statSync(path, { throwIfNoEntry: false });
      if (!st) fail(`${path} is listed but not there`);
      if (!st.isFile()) continue;
      const name = basename(path).replaceAll(" ", ".");
      copyFileSync(path, join(folder, name));
      console.log(`gathered ${name}`);
      copied++;
    }
  }
  if (!copied) fail("no installer file in the lists");
} else {
  const listName = rest[0];
  if (!listName) fail("sums needs the list's file name", 2);
  const at = rest.indexOf("--editions");
  const editions = at >= 0 ? (rest[at + 1] ?? "").split("|").filter(Boolean) : [];
  if (!existsSync(folder)) fail(`${folder} is not there`);
  const names = readdirSync(folder)
    .filter((n) => !n.startsWith("SHA256SUMS") && statSync(join(folder, n)).isFile())
    .sort();
  if (!names.length) fail(`no installer in ${folder}`);
  if (editions.length) {
    const kinds = editions.map((e) =>
      names
        .filter((n) => n.startsWith(e))
        .map((n) => n.slice(e.length))
        .join("\n"),
    );
    const other = names.filter((n) => !editions.some((e) => n.startsWith(e)));
    if (other.length) fail(`not of any edition: ${other.join(", ")}`);
    kinds.forEach((k, i) => {
      if (!k) fail(`no installer of ${editions[i]}`);
      if (k !== kinds[0]) fail(`${editions[i]} has other installers than ${editions[0]}:\n${k}\n---\n${kinds[0]}`);
    });
  }
  const lines = names.map((n) => `${createHash("sha256").update(readFileSync(join(folder, n))).digest("hex")}  ${n}`);
  writeFileSync(join(folder, listName), `${lines.join("\n")}\n`);
  console.log(`checksums: ${join(folder, listName)}\n${lines.join("\n")}`);
}
