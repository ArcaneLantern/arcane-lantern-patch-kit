#!/usr/bin/env node
// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// alext: make, check, pack, sign and build Arcane Lantern Patch Kit extensions (format alext/1). Node 22 or newer; no
// dependencies, nothing fetched. docs/extensions/ says what each command is for.

import { existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import {
  BODY_SLOTS,
  buildSource,
  catalogueProblem,
  checkExtension,
  FORMAT,
  forkFiles,
  keygen,
  loadFolder,
  loadPackage,
  pack,
  PackageError,
  pretty,
  publicOf,
  RELEASE_KEYS,
  rehash,
  scaffoldFiles,
  signCatalogue,
  signFiles,
  TOOL_VERSION,
  verifyCatalogue,
  verifySignature,
} from "./lib.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, "..", "..");

const USAGE = `alext ${TOOL_VERSION} · extensions for the Arcane Lantern Patch Kit (format ${FORMAT})

  alext new <folder> --id <you.name> [--kind look|patch|code] [--target MODEL@FIRMWARE] --author "<name>" [--url <url>] [--licence <SPDX>]
  alext check <folder | file.alext> [--json]
  alext hash <folder>                      write each resource's SHA-256 into extension.json
  alext build <folder | file.alext> [...] --target MODEL@FIRMWARE [--target ...]
              [--set <extension id>:<option>=<value> ...] [--route card|ram] [--kit-uses code=N,data=N]
              [--slots code=N,data=N] [-o bundle-source.json] [--plan]
  alext slots                              the slot sizes of every body with a known loader
  alext pack <folder> [-o <file.alext>]
  alext keygen <file.key>                  a new Ed25519 signing key (keep the file private; back it up)
  alext sign <file.alext> --key <file.key>
  alext verify <file.alext> [--key <public key hex>]
  alext fork <folder | file.alext> <new folder> --id <you.name> --author "<name>" [--url <url>]
  alext catalogue-sign <catalogue.json> --key <file.key>   write <catalogue.json>.sig (the app's catalogue file, alcatalogue/1)
  alext catalogue-verify <catalogue.json> [--sig <file.sig>] [--key <public key hex>] [--release]   --release: only a release key's signature passes
  alext selftest [--quiet]

Exit code 0 = no errors, 1 = errors found, 2 = the command itself was wrong.`;

/* ------------------------------------------------------------------ small things */

function args(argv) {
  const pos = [];
  const opt = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith("--") || a === "-o") {
      const k = a === "-o" ? "out" : a.slice(2);
      const flag = ["json", "plan", "quiet", "help", "version", "release"].includes(k);
      const v = flag ? true : argv[++i];
      if (v === undefined) usage(`${a} needs a value`);
      if (k === "target" || k === "set") (opt[k] ??= []).push(v);
      else opt[k] = v;
    } else pos.push(a);
  }
  return { pos, opt };
}

function usage(text) {
  if (text) console.error(`alext: ${text}\n`);
  console.error(USAGE);
  process.exit(2);
}

function load(where) {
  if (!existsSync(where)) usage(`${where}: not found`);
  if (statSync(where).isDirectory()) return loadFolder(where);
  return loadPackage(readFileSync(where));
}

function show(report, json) {
  if (json) {
    console.log(JSON.stringify(report.items, null, 2));
    return;
  }
  for (const i of report.items) console.log(`  ${i.level === "error" ? "error  " : "warning"} ${i.code.padEnd(12)} ${i.where}: ${i.text}`);
  console.log(`  ${report.errors.length} error${report.errors.length === 1 ? "" : "s"}, ${report.warnings.length} warning${report.warnings.length === 1 ? "" : "s"}`);
}

function describe(ext) {
  const m = ext.manifest;
  const n = m.targets?.length ?? 0;
  return `${m.id} ${m.version} · ${m.name} · ${m.class} · ${n} target${n === 1 ? "" : "s"}${ext.signer ? ` · signed by ${ext.signer.slice(0, 16)}…` : ""}`;
}

const json = (v) => `${pretty(v)}\n`;

function writeTree(dir, files) {
  for (const [name, data] of files) {
    const p = join(dir, ...name.split("/"));
    mkdirSync(dirname(p), { recursive: true });
    writeFileSync(p, data);
  }
}

function codeData(text, flag) {
  const m = /^(?:code=(\d+),data=(\d+)|data=(\d+),code=(\d+))$/.exec(text ?? "");
  if (!m) usage(`${flag} code=N,data=N (bytes)`);
  return m[1] !== undefined ? { code: Number(m[1]), data: Number(m[2]) } : { code: Number(m[4]), data: Number(m[3]) };
}

function target(text) {
  const m = /^([A-Za-z0-9._-]{1,15})@(\S{1,16})$/.exec(text ?? "");
  if (!m) usage(`--target ${text}: MODEL@FIRMWARE, e.g. ILCE-7M4@6.02`);
  return { model: m[1], firmware: m[2] };
}

/* ------------------------------------------------------------------ new */

function scaffold(dir, opt) {
  if (!opt.id || !opt.author) usage("new needs --id and --author");
  if (existsSync(dir)) usage(`${dir} already exists`);
  const kind = opt.kind ?? "patch";
  if (!["look", "patch", "code"].includes(kind)) usage("--kind is look, patch or code");
  const t = target(opt.target ?? "EXAMPLE-0@1.00");
  const licence = opt.licence ?? "GPL-3.0-only";
  const tfile = `targets/${t.model}_${t.firmware}.json`;
  const schemaDir = join(REPO, "schemas");
  const rel = (f, schemaFile) => relative(resolve(dir, dirname(f)), join(schemaDir, schemaFile)).split("\\").join("/");
  const inRepo = !relative(REPO, resolve(dir)).startsWith("..");
  const gpl = join(REPO, "LICENSE");
  const files = scaffoldFiles({
    kind,
    id: opt.id,
    author: opt.author,
    url: opt.url,
    licence,
    licenceText: licence === "GPL-3.0-only" && existsSync(gpl) ? readFileSync(gpl) : undefined,
    model: t.model,
    firmware: t.firmware,
    schema: inRepo ? { manifest: rel("extension.json", "alext-manifest.schema.json"), target: rel(tfile, "alext-target.schema.json") } : null,
  });
  writeTree(dir, files);
  const next = { look: "put your .cube at resources/look.cube, run alext hash, ", patch: "", code: "write your code in src/block.S, build resources/block.bin (README.md says how), run alext hash, " }[kind];
  console.log(`Made ${dir} (${kind}). Fill in every TODO, ${next}then run: alext check ${dir}`);
}

/* ------------------------------------------------------------------ commands */

async function main(argv) {
  const { pos, opt } = args(argv);
  const cmd = pos.shift();
  if (opt.version) return console.log(`alext ${TOOL_VERSION} (format ${FORMAT})`), 0;
  if (!cmd || opt.help || cmd === "help") usage();
  if (!opt.json) console.log(`alext ${TOOL_VERSION} · format ${FORMAT}`);

  switch (cmd) {
    case "new":
      if (pos.length !== 1) usage("new takes one folder");
      scaffold(pos[0], opt);
      return 0;

    case "check": {
      if (pos.length !== 1) usage("check takes one folder or .alext file");
      const { report, ext } = checkExtension(load(pos[0]));
      if (!opt.json && ext) console.log(describe(ext));
      show(report, opt.json);
      return report.ok ? 0 : 1;
    }

    case "hash": {
      if (pos.length !== 1 || !statSync(pos[0]).isDirectory()) usage("hash takes one folder");
      const text = rehash(loadFolder(pos[0]).files);
      if (text) writeFileSync(join(pos[0], "extension.json"), text);
      console.log(text ? "Resource hashes written into extension.json." : "Resource hashes already right.");
      return 0;
    }

    case "build": {
      if (!pos.length) usage("build takes one or more extensions");
      if (!opt.target?.length) usage("build needs --target MODEL@FIRMWARE");
      const exts = [];
      let bad = false;
      for (const p of pos) {
        const { report, ext } = checkExtension(load(p));
        if (!report.ok || !ext) {
          console.log(`${p}: has errors; run alext check ${p}`);
          bad = true;
        } else exts.push(ext);
      }
      if (bad) return 1;
      const options = {};
      for (const s of opt.set ?? []) {
        const m = /^([a-z0-9.-]+):([a-z][a-z0-9-]*)=(\S+)$/.exec(s);
        if (!m) usage(`--set ${s}: <extension id>:<option>=<value>`);
        if (!exts.some((e) => e.manifest.id === m[1])) usage(`--set ${s}: no extension ${m[1]} in this build`);
        (options[m[1]] ??= {})[m[2]] = m[3];
      }
      const route = opt.route ?? "card";
      if (!["card", "ram"].includes(route)) usage("--route is card or ram");
      const { source, plan, estimate, report } = buildSource(exts, {
        targets: opt.target.map(target),
        options,
        route,
        slots: opt.slots ? codeData(opt.slots, "--slots") : undefined,
        kitUses: opt["kit-uses"] ? codeData(opt["kit-uses"], "--kit-uses") : undefined,
      });
      for (const t of plan) {
        console.log(`${t.model} ${t.firmware} (${t.version_txt}) · core API ${t.core_api_min} or newer${t.core_api_why.length ? ` (${t.core_api_why.join("; ")})` : ""}`);
        for (const m of t.modules)
          console.log(`  ${m.module.padEnd(24)} ${m.extension} ${m.version} · ${m.class} · ${Object.entries(m.records).map(([k, v]) => `${k.toUpperCase()} ${v}`).join(" · ")}`);
        for (const s of ["code", "data"]) {
          const p = t.slots[s];
          if (p.size !== null && (p.kit || p.extensions)) console.log(`  ${s} slot: ${p.kit} kit + ${p.extensions} extensions of ${p.size} bytes, ${p.free >= 0 ? `${p.free} free` : `${-p.free} too many`}`);
        }
      }
      show(report, false);
      if (!report.ok) return 1;
      console.log(`About ${(estimate / 1024).toFixed(0)} KiB as ALANTERN.BIN${route === "ram" ? " (a try-out)" : ""}.`);
      const out = opt.out ?? "bundle-source.json";
      writeFileSync(out, json(source));
      if (opt.plan) writeFileSync(out.replace(/\.json$/, "") + ".plan.json", json(plan));
      console.log(
        route === "ram"
          ? `Wrote ${out}: a TRY-OUT (core API 3). The app signs it with your card key, writes it to the card as ALANTERN.BIN (keeping the card's own one to put back) and starts the RAM-only loader over USB (RAM patches > Try extensions); it is applied once, nothing is installed, a battery pull undoes it, and the installed loader never applies it.`
          : `Wrote ${out}: sign it and write it to the card with the app (Card bundle > Build).`,
      );
      return 0;
    }

    case "slots": {
      for (const b of BODY_SLOTS)
        for (const [i, c] of b.cores.entries()) {
          const next = b.cores[i + 1]?.core_api;
          const apis = next === undefined ? `core API ${c.core_api}+` : next - 1 === c.core_api ? `core API ${c.core_api}` : `core API ${c.core_api}-${next - 1}`;
          console.log(`  ${b.model.padEnd(10)} ${b.firmware.padEnd(6)} ${b.version_txt.padEnd(22)} ${apis.padEnd(14)} code ${c.code} bytes (read, execute) · data ${c.data} bytes (read, write)`);
        }
      console.log("  Shared by every module on one card: the kit's own first, then the extensions. A card asks for the oldest core whose slots, and every newer core's, hold its blocks: a newer core may lend less (from core API 4 the loader keeps the last 4 KiB of each slot). Other bodies have no loader yet.");
      return 0;
    }

    case "pack": {
      if (pos.length !== 1) usage("pack takes one folder");
      const loaded = loadFolder(pos[0]);
      const { report, ext } = checkExtension(loaded);
      show(report, false);
      if (!report.ok) return 1;
      const out = opt.out ?? `${ext.manifest.id}-${ext.manifest.version}.alext`;
      writeFileSync(out, pack(loaded.files));
      console.log(`Packed ${out} (${loaded.files.size} files, not signed: alext sign ${out} --key <file.key>)`);
      return 0;
    }

    case "keygen": {
      if (pos.length !== 1) usage("keygen takes the file to write");
      if (existsSync(pos[0])) usage(`${pos[0]} already exists`);
      const k = keygen();
      writeFileSync(pos[0], k.pem, { mode: 0o600 });
      console.log(`Wrote ${pos[0]}. Keep it private and back it up. Public key:\n${k.pub}`);
      return 0;
    }

    case "sign": {
      if (pos.length !== 1 || !opt.key) usage("sign takes one .alext file and --key");
      const loaded = loadPackage(readFileSync(pos[0]));
      const { report } = checkExtension({ ...loaded, signature: null, from: "folder" });
      if (!report.ok) {
        show(report, false);
        return 1;
      }
      const pem = readFileSync(opt.key, "utf8");
      writeFileSync(pos[0], pack(loaded.files, signFiles(loaded.files, pem)));
      console.log(`Signed ${pos[0]} with ${publicOf(pem)}`);
      return 0;
    }

    case "verify": {
      if (pos.length !== 1) usage("verify takes one .alext file");
      const loaded = loadPackage(readFileSync(pos[0]));
      if (!loaded.signature) {
        console.log("Not signed.");
        return 1;
      }
      const v = verifySignature(loaded.files, loaded.signature);
      if (!v.ok) console.log(`Signature refused: ${v.problem}`);
      else if (opt.key && opt.key.toLowerCase() !== v.key) console.log(`Sound signature, but by ${v.key}, not the key you gave.`);
      else console.log(`Sound signature by ${v.key}.`);
      return v.ok && (!opt.key || opt.key.toLowerCase() === v.key) ? 0 : 1;
    }

    case "fork": {
      if (pos.length !== 2 || !opt.id || !opt.author) usage("fork takes a source, a new folder, --id and --author");
      if (existsSync(pos[1])) usage(`${pos[1]} already exists`);
      const { report, ext } = checkExtension(load(pos[0]));
      if (!ext) {
        show(report, false);
        return 1;
      }
      writeTree(pos[1], forkFiles(ext, { id: opt.id, author: opt.author, url: opt.url }));
      console.log(`Made ${pos[1]} from ${ext.manifest.id}. The original stays credited in based_on: say what you change in based_on[].changes.`);
      return 0;
    }

    case "catalogue-sign": {
      if (pos.length !== 1 || !opt.key) usage("catalogue-sign takes one catalogue file and --key");
      const bytes = readFileSync(pos[0]);
      const problem = catalogueProblem(bytes);
      if (problem) {
        console.log(`${pos[0]}: ${problem}; only a file made by catalogue.py compile is signed`);
        return 1;
      }
      const pem = readFileSync(opt.key, "utf8");
      const out = opt.out ?? `${pos[0]}.sig`;
      writeFileSync(out, signCatalogue(bytes, pem));
      console.log(`Wrote ${out}: ${pos[0]} signed with ${publicOf(pem)}${RELEASE_KEYS.includes(publicOf(pem)) ? " (a release key)" : " (not a release key: the app counts it as unsigned)"}`);
      return 0;
    }

    case "catalogue-verify": {
      if (pos.length !== 1) usage("catalogue-verify takes one catalogue file");
      const sigPath = opt.sig ?? `${pos[0]}.sig`;
      if (!existsSync(sigPath)) {
        console.log(`Not signed (no ${sigPath}).`);
        return 1;
      }
      const v = verifyCatalogue(readFileSync(pos[0]), readFileSync(sigPath));
      if (!v.ok) console.log(`Signature refused: ${v.problem}`);
      else if (opt.key && opt.key.toLowerCase() !== v.key) console.log(`Sound signature, but by ${v.key}, not the key you gave.`);
      else console.log(`Sound signature by ${v.key}${v.release ? " (a release key)" : " (not a release key: the app counts it as unsigned)"}.`);
      return v.ok && (!opt.key || opt.key.toLowerCase() === v.key) && (!opt.release || v.release) ? 0 : 1;
    }

    case "selftest": {
      const { selftest } = await import("./selftest.mjs");
      return selftest({ quiet: !!opt.quiet });
    }

    default:
      usage(`unknown command ${cmd}`);
  }
}

main(process.argv.slice(2)).then(
  (code) => process.exit(code ?? 0),
  (e) => {
    console.error(e instanceof PackageError ? `Not a sound extension file: ${e.message}` : e.stack ?? String(e));
    process.exit(1);
  },
);
