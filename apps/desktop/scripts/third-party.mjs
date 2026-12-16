// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Writes src-tauri/THIRD_PARTY_LICENSES.txt: the projects the program builds on that are not packages (Sony-PMCA-RE first,
// whose licence and login constants the installers pack), every Rust crate and npm package the built program contains, its
// version and licence, and the licence texts (each text once). The installers pack the file (tauri.conf.json,
// bundle.resources) and NOTICE points to it.
//
//   node scripts/third-party.mjs           write the file          (npm run licences)
//   node scripts/third-party.mjs --check   say whether it is current, write nothing (CI)
//
// Rust: `cargo metadata` of src-tauri (Cargo.lock as it is), every crate the app reaches by normal and build dependencies,
// for every system (so the file is the same whichever system makes it); the repository's own crates are left out.
// npm: package-lock.json's packages that are not dev-only (the interface's), read from node_modules (run npm ci first),
// and the two dev packages whose CSS is in the built stylesheet. A package's licence files are those in its top folder
// named LICENSE, LICENCE, COPYING, NOTICE, UNLICENSE or COPYRIGHT (any case, any ending) and the file its manifest names.
// A package that ships none gets its licence's text with its own authors as the copyright line (MIT where it offers MIT;
// BSD-3-Clause), or a pointer to the same licence's text carried by another package. Node.js 22 or newer; no packages.

import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const APP = join(dirname(fileURLToPath(import.meta.url)), "..");
const OUT = join(APP, "src-tauri", "THIRD_PARTY_LICENSES.txt");
const CSS_FROM_DEV = ["tailwindcss", "tw-animate-css"];
const LICENCE_FILE = /^(licen[cs]e|copying|notice|unlicense|copyright)/i;

const MIT_BODY = `Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.`;

const BSD3_BODY = `All rights reserved.

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the
following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this list of conditions and the following
   disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following
   disclaimer in the documentation and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors may be used to endorse or promote products
   derived from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES,
INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY,
WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.`;

// Sony-PMCA-RE's licence, as the release build packs it beside that project's pmca/usb/constants.py
// (src-tauri/third_party/sony-pmca-re): checked against the SHA-256 in pin.json each time this runs.
const PMCA_LICENCE = `The MIT License (MIT)

Copyright (c) 2015 ma1co

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
`;

/** The work of others the program builds on that is not a Rust crate or an npm package (NOTICE says the same). */
function upstream() {
  const pin = JSON.parse(readFileSync(join(APP, "src-tauri", "third_party", "sony-pmca-re", "pin.json"), "utf8"));
  if (createHash("sha256").update(PMCA_LICENCE).digest("hex") !== pin.files["LICENSE.txt"].sha256) {
    throw new Error("third-party: the Sony-PMCA-RE licence here is not the one pin.json names");
  }
  return [
    {
      name: "Sony-PMCA-RE",
      version: `commit ${pin.commit.slice(0, 12)}`,
      licence: "MIT",
      text: PMCA_LICENCE,
      about: [
        `by ma1co, ${pin.source}.`,
        "The engine (crates/engine) speaks the camera's USB service protocol and computes its login as Sony-PMCA-RE",
        "does, and the installers pack that project's pmca/usb/constants.py and LICENSE.txt unchanged, from the pinned",
        "commit (src-tauri/third_party/sony-pmca-re).",
      ],
    },
    {
      name: "shadcn/ui",
      version: "component patterns",
      licence: "MIT",
      text: `shadcn/ui: Copyright (c) 2023 shadcn\n\n${MIT_BODY}`,
      about: ["https://ui.shadcn.com. Some interface components (apps/desktop/src/components/ui) follow its patterns."],
    },
    {
      name: "libwdi",
      version: "",
      licence: "LGPL-3.0",
      about: [
        "by Pete Batard, https://github.com/pbatard/libwdi, the library inside Zadig. The Windows driver install",
        "(crates/engine/src/usb/winsetup.rs) follows its catalog attributes and signing steps.",
        "Text: https://www.gnu.org/licenses/lgpl-3.0.html",
      ],
    },
    {
      name: "TweetNaCl",
      version: "",
      licence: "public domain",
      about: [
        "by D. J. Bernstein, B. van Gastel, W. Janssen, T. Lange, P. Schwabe and S. Smetsers. The start-up loader's",
        "signature check, in the loader files the installers pack, uses curve arithmetic that follows it.",
      ],
    },
  ];
}

/** A licence file's text as the output holds it: LF, no trailing spaces, no blank lines at either end. */
function clean(buf) {
  return buf
    .toString("utf8")
    .replace(/^\uFEFF/, "")
    .replace(/\r\n?/g, "\n")
    .split("\n")
    .map((l) => l.replace(/[ \t]+$/, ""))
    .join("\n")
    .replace(/^\n+|\n+$/g, "");
}

/** The SPDX ids an expression names ("MIT/Apache-2.0" is an old way of writing OR). */
function ids(expr) {
  return (expr ?? "")
    .replace(/\//g, " OR ")
    .split(/\s+|\(|\)/)
    .filter((w) => w && !["OR", "AND", "WITH"].includes(w));
}

/** Authors as a copyright line: names only, the order kept. */
function holders(authors, name) {
  const names = (authors ?? []).map((a) => a.replace(/\s*<[^>]*>\s*/g, " ").trim()).filter(Boolean);
  return names.length ? names.join(", ") : `the authors of ${name}`;
}

function filesIn(dir, named) {
  const found = readdirSync(dir)
    .filter((f) => LICENCE_FILE.test(f) && statSync(join(dir, f)).isFile())
    .sort();
  if (named && !found.includes(named) && existsSync(join(dir, named))) found.push(named);
  return found.map((f) => ({ file: f, text: clean(readFileSync(join(dir, f))) })).filter((f) => f.text);
}

function rustCrates() {
  const meta = JSON.parse(
    execFileSync("cargo", ["metadata", "--format-version", "1", "--locked", "--manifest-path", join(APP, "src-tauri", "Cargo.toml")], {
      encoding: "utf8",
      maxBuffer: 1 << 28,
      stdio: ["ignore", "pipe", "inherit"],
    }),
  );
  const packages = new Map(meta.packages.map((p) => [p.id, p]));
  const nodes = new Map(meta.resolve.nodes.map((n) => [n.id, n]));
  const seen = new Set();
  const todo = [meta.resolve.root];
  while (todo.length) {
    const id = todo.pop();
    if (seen.has(id)) continue;
    seen.add(id);
    for (const dep of nodes.get(id).deps) if (dep.dep_kinds.some((k) => k.kind !== "dev")) todo.push(dep.pkg);
  }
  return [...seen]
    .map((id) => packages.get(id))
    .filter((p) => p.source) // the repository's own crates have none
    .map((p) => ({
      name: p.name,
      version: p.version,
      licence: p.license ?? (p.license_file ? "see its licence file" : "not stated"),
      holders: holders(p.authors, p.name),
      source: p.repository ?? `https://crates.io/crates/${p.name}/${p.version}`,
      files: filesIn(dirname(p.manifest_path), p.license_file),
    }));
}

function npmPackages() {
  const lock = JSON.parse(readFileSync(join(APP, "package-lock.json"), "utf8"));
  const out = [];
  for (const [path, entry] of Object.entries(lock.packages)) {
    const name = path.replace(/^.*node_modules\//, "");
    if (!path || (entry.dev && !CSS_FROM_DEV.includes(name))) continue;
    const dir = join(APP, path);
    if (!existsSync(dir)) throw new Error(`${path} is not installed: run npm ci first`);
    const manifest = JSON.parse(readFileSync(join(dir, "package.json"), "utf8"));
    const author = typeof manifest.author === "string" ? manifest.author : manifest.author?.name;
    const repo = typeof manifest.repository === "string" ? manifest.repository : manifest.repository?.url;
    out.push({
      name,
      version: entry.version,
      licence: entry.license ?? manifest.license ?? "not stated",
      holders: holders(author ? [author] : [], name),
      source: repo ?? `https://www.npmjs.com/package/${name}/v/${entry.version}`,
      files: filesIn(dir),
      css: Boolean(entry.dev),
    });
  }
  return out;
}

function render(rust, npm, others) {
  const order = (a, b) => (a.name === b.name ? a.version.localeCompare(b.version, "en", { numeric: true }) : a.name < b.name ? -1 : 1);
  rust.sort(order);
  npm.sort(order);
  const texts = new Map(); // sha256 -> { n, text }
  const number = (text) => {
    const key = createHash("sha256").update(text).digest("hex");
    if (!texts.has(key)) texts.set(key, { n: texts.size + 1, text });
    return texts.get(key).n;
  };
  // The upstream projects first: their texts are [1] and on.
  const upstreamLines = [];
  for (const o of others) {
    const refs = o.text ? `text ${number(clean(Buffer.from(o.text)))}` : "";
    upstreamLines.push(`  ${`${o.name} ${o.version}`.trim().padEnd(46)} ${o.licence.padEnd(52)} ${refs}`.trimEnd());
    for (const l of o.about) upstreamLines.push(`      ${l}`);
  }
  // Texts from the packages' own files first, so a package without one can point to the same licence's text.
  const all = [...rust, ...npm];
  for (const p of all) p.texts = p.files.map((f) => number(f.text));
  const single = new Map(); // SPDX id -> a text number, from a package under that one licence with one file
  for (const p of all) if (ids(p.licence).length === 1 && p.texts.length === 1 && !single.has(p.licence)) single.set(p.licence, p.texts[0]);
  for (const p of all) {
    if (p.texts.length) continue;
    const named = ids(p.licence);
    if (named.includes("MIT")) p.texts = [number(`${p.name}: Copyright (c) ${p.holders}\n\n${MIT_BODY}`)], (p.note = "MIT, ships no licence file");
    else if (named.includes("BSD-3-Clause")) p.texts = [number(`${p.name}: Copyright (c) ${p.holders}\n${BSD3_BODY}`)], (p.note = "BSD-3-Clause, ships no licence file");
    else if (named.length === 1 && single.has(named[0])) p.texts = [single.get(named[0])], (p.note = `ships no licence file; source: ${p.source}`);
    else p.note = `ships no licence file; text: https://spdx.org/licenses/${named[0] ?? "NOASSERTION"}.html; source: ${p.source}`;
  }
  const line = (p) => {
    const head = `${p.name} ${p.version}`.padEnd(46);
    const lic = p.licence.padEnd(52);
    const refs = p.texts.length ? `text ${p.texts.join(", ")}` : "";
    return `  ${head} ${lic} ${refs}${p.note ? `  (${p.note})` : ""}${p.css ? "  (its CSS, in the stylesheet)" : ""}`.trimEnd();
  };
  const parts = [
    "Third-party licences",
    "====================",
    "",
    "Arcane Lantern Patch Kit, and its Setup edition, contain the software below, by others, each under its own licence and",
    "keeping its own copyright. The licences are listed by each package; their texts follow, each text once. Generated by",
    "apps/desktop/scripts/third-party.mjs (npm run licences) from src-tauri/Cargo.lock, package-lock.json and the packages'",
    "own licence files; CI makes it again and fails when it differs, so do not edit it by hand.",
    "",
    "Projects the program builds on",
    "-".repeat(70),
    ...upstreamLines,
    "",
    `Rust crates (${rust.length}), and the Rust standard library (MIT OR Apache-2.0)`,
    "-".repeat(70),
    ...rust.map(line),
    "",
    `npm packages in the interface (${npm.length})`,
    "-".repeat(70),
    ...npm.map(line),
    "",
    "Licence texts",
    "=============",
  ];
  for (const { n, text } of texts.values()) parts.push("", `--- text ${n} ---`, "", text);
  return `${parts.join("\n")}\n`;
}

const text = render(rustCrates(), npmPackages(), upstream());
if (process.argv.includes("--check")) {
  const now = existsSync(OUT) ? readFileSync(OUT, "utf8") : "";
  if (now !== text) {
    console.error("third-party: src-tauri/THIRD_PARTY_LICENSES.txt is not current: run npm run licences and commit it");
    process.exit(1);
  }
  console.log("third-party: THIRD_PARTY_LICENSES.txt is current");
} else {
  writeFileSync(OUT, text);
  console.log(`third-party: wrote THIRD_PARTY_LICENSES.txt (${text.length} bytes)`);
}
