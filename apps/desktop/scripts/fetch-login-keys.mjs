// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Fetches the one file the app needs from Sony-PMCA-RE (ma1co, MIT licence) and that project's licence, at the commit
// pinned in src-tauri/third_party/sony-pmca-re/pin.json, checks each file's SHA-256 and size, and writes them next to
// pin.json for the installer to pack. Run by .github/workflows/desktop-build.yml; nothing it fetches is committed.
// Any difference stops it and writes nothing. Node.js 22 or newer (its own fetch); no packages.

import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const folder = join(dirname(fileURLToPath(import.meta.url)), "..", "src-tauri", "third_party", "sony-pmca-re");
const pin = JSON.parse(readFileSync(join(folder, "pin.json"), "utf8"));
const repo = pin.source.replace(/^https:\/\/github\.com\//, "");
if (!/^[0-9a-f]{40}$/.test(pin.commit) || !/^[\w.-]+\/[\w.-]+$/.test(repo)) {
  console.error("fetch-login-keys: pin.json names no full commit or no GitHub project");
  process.exit(1);
}

const got = [];
for (const [path, want] of Object.entries(pin.files)) {
  const url = `https://raw.githubusercontent.com/${repo}/${pin.commit}/${path}`;
  const res = await fetch(url, { redirect: "follow" });
  if (!res.ok) {
    console.error(`fetch-login-keys: ${path}: HTTP ${res.status}; nothing was written`);
    process.exit(1);
  }
  const data = Buffer.from(await res.arrayBuffer());
  const sha = createHash("sha256").update(data).digest("hex");
  if (sha !== want.sha256 || (want.bytes !== undefined && data.length !== want.bytes)) {
    console.error(`fetch-login-keys: ${path} is not the pinned file (${data.length} bytes, SHA-256 ${sha}); nothing was written`);
    process.exit(1);
  }
  got.push([path, data]);
}
// Only once every file is right: each written beside its final name, then moved into place.
for (const [path, data] of got) {
  const out = join(folder, path);
  mkdirSync(dirname(out), { recursive: true });
  writeFileSync(`${out}.new`, data);
  renameSync(`${out}.new`, out);
  console.log(`fetch-login-keys: ${path}: ${data.length} bytes, as pinned (commit ${pin.commit.slice(0, 12)})`);
}
