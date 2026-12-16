// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The interface (src/build.ts) and the core (src-tauri/src/build_id.rs) must carry the same build id, and the version must
// agree in every file that states it. Exit 1 on any difference.

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => readFileSync(join(root, p), "utf8");
const pick = (text, re, what) => {
  const m = text.match(re);
  if (!m) {
    console.error(`check-build-id: no ${what} found`);
    process.exit(1);
  }
  return m[1];
};

const uiId = pick(read("src/build.ts"), /BUILD_ID\s*=\s*"([0-9a-f]{32})"/, "BUILD_ID in src/build.ts");
const coreId = pick(read("src-tauri/src/build_id.rs"), /BUILD_ID:\s*&str\s*=\s*"([0-9a-f]{32})"/, "BUILD_ID in build_id.rs");

const versions = {
  "src/build.ts": pick(read("src/build.ts"), /VERSION\s*=\s*"([^"]+)"/, "VERSION in src/build.ts"),
  "package.json": JSON.parse(read("package.json")).version,
  "src-tauri/Cargo.toml": pick(read("src-tauri/Cargo.toml"), /^version\s*=\s*"([^"]+)"/m, "version in Cargo.toml"),
  "src-tauri/tauri.conf.json": JSON.parse(read("src-tauri/tauri.conf.json")).version,
};
const title = JSON.parse(read("src-tauri/tauri.conf.json")).app.windows[0].title;
// The Setup edition's window (a merge patch on tauri.conf.json): it may not state a version of its own.
const setupConf = JSON.parse(read("src-tauri/tauri.setup.conf.json"));
const setupTitle = setupConf.app.windows[0].title;
// The page's own title (a browser preview shows it, and the window does until the core sets its own).
const pageTitle = pick(read("index.html"), /<title>([^<]+)<\/title>/, "<title> in index.html");

let bad = false;
if (uiId !== coreId) {
  console.error(`check-build-id: interface build ${uiId} differs from core build ${coreId}`);
  bad = true;
}
const v = versions["src/build.ts"];
for (const [file, ver] of Object.entries(versions)) {
  if (ver !== v) {
    console.error(`check-build-id: ${file} says version ${ver}, src/build.ts says ${v}`);
    bad = true;
  }
}
if (!title.endsWith(` ${v}`)) {
  console.error(`check-build-id: window title "${title}" does not end with the version ${v}`);
  bad = true;
}
if (!setupTitle.endsWith(` ${v}`)) {
  console.error(`check-build-id: the Setup edition's window title "${setupTitle}" does not end with the version ${v}`);
  bad = true;
}
if ("version" in setupConf) {
  console.error("check-build-id: tauri.setup.conf.json states a version: the Setup edition takes tauri.conf.json's");
  bad = true;
}
if (!pageTitle.endsWith(` ${v}`)) {
  console.error(`check-build-id: index.html's title "${pageTitle}" does not end with the version ${v}`);
  bad = true;
}
if (bad) process.exit(1);
console.log(`check-build-id: build ${uiId}, version ${v}: interface, core and title agree`);
