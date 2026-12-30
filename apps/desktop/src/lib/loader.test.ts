// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// Copyright (C) 2026 Maximapple (contributor; see NOTICE)

// The loader's jobs as the screens run them: their steps, the status report's facts, and the runner, on a made-up core.

import { describe, expect, it } from "vitest";
import type { RunEvent } from "@/stubs/types";
import { demoRestart } from "@/stubs/keptlog";
import { isAppPid, isCardKey, LOADER_LEFT, LOADER_STEPS, loaderJobWrites, loaderRunner, loaderState, type LoaderEvent, type LoaderOutcome, outcomeReport, REMOVES_ITSELF, statusFacts } from "./loader";

const STATUS = [
  "readcheck 1 level 1",
  "euid 0",
  "  programs that map the hook now: 3",
  "  gates running now: 1",
  'load line /etc/ld.so.preload: "/etc/alboot/alhook.so" = this loader\'s',
  "folder /etc/alboot: there",
  "RAM disk: claim there, lock there, RAM-only try's lock absent",
  "DONE: status read; nothing is written",
  "== done, bytes written before this line: 99",
  "",
].join("\n");

/** An A7 IV after the loader had removed itself (issue 54 on GitHub, 2026-12-22), as its status library wrote it. */
const REMOVED = [
  "readcheck 1 level 1",
  "euid 0",
  "al_install 1.9 build c1f47589f24da1952bff608077f8a2f6: STATUS of the loader (reads only)",
  "load line /etc/ld.so.preload: absent",
  "folder /etc/alboot: there",
  "  /etc/alboot/algate: absent or unreadable",
  "  /etc/alboot/owner.pub: absent or unreadable",
  "  /etc/alboot/alhook.so: 6552 bytes, SHA-256 edbfb7a833ec64edad9abbbd229e784198b4b67a937275bee7076656f5c5d53d = this build's",
  "---- /etc/alboot/facts: absent",
  "counters in /etc/alboot/ctr: (no folder)",
  "/etc: free clusters 240 of 16384 bytes, read-only 0",
  "RAM disk: claim absent, lock absent, RAM-only try's lock absent",
  "  programs that map the hook now: 0",
  "  gates running now: 0",
  "DONE: status read; nothing is written",
  "== done, bytes written before this line: 830",
  "",
].join("\n");

describe("the loader's jobs", () => {
  it("send the core's steps, in its order", () => {
    expect(LOADER_STEPS.try.map((s) => s.id)).toEqual(["part 1", "part 2", "start"]);
    expect(LOADER_STEPS.install.map((s) => s.id)).toEqual(["part 1", "part 2", "install"]);
    expect(Object.values(LOADER_STEPS).every((s) => s.length > 0)).toBe(true);
    expect((["status", "probe", "fetch", "restart"] as const).some(loaderJobWrites)).toBe(false);
    expect((["try", "install", "remove"] as const).every(loaderJobWrites)).toBe(true);
  });

  it("take a card key of 64 hex digits, not all zero", () => {
    expect(isCardKey("ab".repeat(32))).toBe(true);
    expect(isCardKey(` ${"AB".repeat(32)} `)).toBe(true);
    expect(isCardKey("0".repeat(64))).toBe(false);
    expect(isCardKey("ab".repeat(31))).toBe(false);
    expect(isCardKey("zz".repeat(32))).toBe(false);
  });

  it("take a process id from 2 to 32767, as the install library does", () => {
    for (const ok of ["514", " 731 ", "2", "32767"]) expect(isAppPid(ok)).toBe(true);
    for (const bad of ["", "0", "1", "0514", "32768", "123456", "51x", "-5"]) expect(isAppPid(bad)).toBe(false);
  });
});

describe("the status report", () => {
  it("says installed when the load line and the folder are this loader's", () => {
    expect(statusFacts(STATUS)).toEqual({ loader: "installed", removedItself: false, ramTryRan: false, gatesRunning: 1 });
    expect(loaderState(statusFacts(STATUS)!)).toBe("installed");
  });

  it("says absent, other, and a RAM try in this battery session", () => {
    const absent = STATUS.replace(/load line .*/, "load line /etc/ld.so.preload: absent").replace("folder /etc/alboot: there", "folder /etc/alboot: absent");
    expect(statusFacts(absent)?.loader).toBe("absent");
    expect(loaderState(statusFacts(absent)!)).toBe("absent");
    const other = STATUS.replace("= this loader's", "NOT this loader's");
    expect(statusFacts(other)?.loader).toBe("other");
    expect(statusFacts(STATUS.replace("folder /etc/alboot: there", "folder /etc/alboot: absent"))?.loader).toBe("other");
    expect(statusFacts(STATUS.replace("RAM-only try's lock absent", "RAM-only try's lock there"))?.ramTryRan).toBe(true);
  });

  it("reads an installed loader as the camera reports it: the load line's file with its own newline", () => {
    // As an A7 IV's status library wrote it on 2026-12-14 with 1.8 installed (loader/DESIGN.md 26.6).
    const real = STATUS.replace(/load line .*/, 'load line /etc/ld.so.preload: "/etc/alboot/alhook.so\n" = this loader\'s');
    expect(statusFacts(real)?.loader).toBe("installed");
    expect(statusFacts(real.replace("= this loader's", "NOT this loader's"))?.loader).toBe("other");
    expect(statusFacts(real.replace("folder /etc/alboot: there", "folder /etc/alboot: absent"))?.loader).toBe("other");
  });

  it("says that the loader removed itself, from what it leaves behind", () => {
    expect(statusFacts(REMOVED)).toEqual({ loader: "left", removedItself: true, ramTryRan: false, gatesRunning: 0 });
    expect(loaderState(statusFacts(REMOVED)!)).toBe("removed");
    // Another build's hook, left by an older loader, is the same thing.
    expect(loaderState(statusFacts(REMOVED.replace("= this build's", "NOT this build's"))!)).toBe("removed");
  });

  it("says files are left when a removal or an install was cut off, and never calls that a loader's own removal", () => {
    for (const cut of [
      REMOVED.replace("algate: absent or unreadable", `algate: 92744 bytes, SHA-256 ${"ab".repeat(32)} = this build's`),
      REMOVED.replace("owner.pub: absent or unreadable", `owner.pub: 32 bytes, SHA-256 ${"ab".repeat(32)} (not compared: this library's key field is empty)`),
      REMOVED.replace("---- /etc/alboot/facts: absent", "---- /etc/alboot/facts: 40 bytes ----\napp 514"),
      REMOVED.replace("counters in /etc/alboot/ctr: (no folder)", "counters in /etc/alboot/ctr: nocard"),
      REMOVED.replace(/ {2}\/etc\/alboot\/alhook\.so: .*/, "  /etc/alboot/alhook.so: absent or unreadable"),
    ]) {
      expect(cut).not.toBe(REMOVED);
      expect(statusFacts(cut)).toMatchObject({ loader: "left", removedItself: false });
      expect(loaderState(statusFacts(cut)!)).toBe("left");
    }
  });

  it("still says something else for a load line that is not this loader's, whatever is left", () => {
    const line = (what: string) => REMOVED.replace("load line /etc/ld.so.preload: absent", `load line /etc/ld.so.preload: ${what}`);
    expect(loaderState(statusFacts(line("\"/etc/other/start.so\" NOT this loader's"))!)).toBe("differs");
    expect(loaderState(statusFacts(line("\"/etc/alboot/alhook.so\" = this loader's").replace("folder /etc/alboot: there", "folder /etc/alboot: absent"))!)).toBe("differs");
    // The load line is ours and the folder is there: installed, as before, even where a file of it is missing.
    expect(loaderState(statusFacts(line("\"/etc/alboot/alhook.so\" = this loader's"))!)).toBe("installed");
  });

  it("names both rules, that the camera is stock, and what to press", () => {
    expect(REMOVES_ITSELF).toMatch(/two cold starts in a row with no card/);
    expect(REMOVES_ITSELF).toMatch(/two starts in a row that ended within a minute \(a crash, or the battery taken out\)/);
    for (const w of Object.values(LOADER_LEFT)) expect(w.text).toMatch(/starts as Sony made it.*press Remove.*install again/i);
  });

  it("is not read without its done line", () => {
    expect(statusFacts(STATUS.replace("DONE: status read; nothing is written\n", ""))).toBeNull();
    expect(statusFacts("anything")).toBeNull();
  });
});

const OUTCOME: LoaderOutcome = {
  ok: true,
  code: "OK",
  message: "The loader's status was read. Nothing was written.",
  done: 1,
  failedAt: null,
  steps: [{ name: "status", library: "x", sha256: "x", ok: true, text: "DONE: status read; nothing is written", report: STATUS }],
  log: [],
  deviceinfoSha256: null,
  report: null,
  finalReport: false,
};

function madeUpCore(outcome: LoaderOutcome | Error, events: LoaderEvent[]) {
  const calls: { cmd: string; args: Record<string, unknown> }[] = [];
  const ch = { onmessage: (_: LoaderEvent) => {} };
  return {
    calls,
    core: {
      channel: () => ch,
      invoke: async <T,>(cmd: string, args: Record<string, unknown>): Promise<T> => {
        calls.push({ cmd, args });
        for (const e of events) ch.onmessage(e);
        if (outcome instanceof Error) throw outcome;
        return outcome as T;
      },
    },
  };
}

async function runOnce(req: Parameters<typeof loaderRunner>[0], outcome: LoaderOutcome | Error, events: LoaderEvent[] = []) {
  const { calls, core } = madeUpCore(outcome, events);
  const seen: RunEvent[] = [];
  let got: LoaderOutcome | null = null;
  await loaderRunner(req, (o) => (got = o), core)({ onEvent: (e) => seen.push(e), signal: new AbortController().signal });
  return { calls, seen, got: got as LoaderOutcome | null };
}

describe("the loader runner", () => {
  it("calls loader_run with the job and turns the core's events into the run screen's", async () => {
    const { calls, seen, got } = await runOnce({ job: "status", model: "ILCE-7M4", firmware: "6.02" }, OUTCOME, [
      { kind: "log", line: "Logged in to service mode" },
      { kind: "step", index: 0, state: "running", text: "status" },
      { kind: "step", index: 0, state: "done", text: "DONE" },
    ]);
    expect(calls).toHaveLength(1);
    expect(calls[0].cmd).toBe("loader_run");
    expect(calls[0].args.request).toEqual({ job: "status", model: "ILCE-7M4", firmware: "6.02", cardKey: null });
    expect(seen.filter((e) => e.kind === "step")).toEqual([
      { kind: "step", index: 0, state: "running" },
      { kind: "step", index: 0, state: "done" },
    ]);
    expect(seen.some((e) => e.kind === "log" && e.line.endsWith("Logged in to service mode"))).toBe(true);
    expect(seen.at(-1)).toEqual({ kind: "done", ok: true, code: "OK", message: OUTCOME.message, failedAt: undefined, done: 1 });
    expect(got && outcomeReport(got)).toBe(STATUS);
  });

  it("puts the camera's report into the run's log, line by line, before the last line", async () => {
    const { seen } = await runOnce({ job: "status", model: "ILCE-7M4", firmware: "6.02" }, OUTCOME);
    const lines = seen.flatMap((e) => (e.kind === "log" ? [e.line.slice(10)] : []));
    const from = lines.indexOf("The camera's report of step 1 (status):");
    expect(from).toBeGreaterThanOrEqual(0);
    const body = STATUS.replace(/\n$/, "").split("\n");
    expect(lines.slice(from + 1, from + 1 + body.length)).toEqual(body.map((l) => `  | ${l}`));
    expect(lines.at(-1)).toBe(OUTCOME.message);
  });

  it("reads a try's report back with loader_fetch, with the key it was started with", async () => {
    const key = "07".repeat(32);
    const fetched = { ...OUTCOME, steps: [], report: "algate 1.8 …", finalReport: true };
    const { calls, got } = await runOnce({ job: "fetch", model: "ILCE-7M4", firmware: "6.02", cardKey: key }, fetched);
    expect(calls[0].cmd).toBe("loader_fetch");
    expect(calls[0].args.request).toEqual({ model: "ILCE-7M4", firmware: "6.02", cardKey: key });
    expect(got && outcomeReport(got)).toBe("algate 1.8 …");
  });

  it("sends the report's link with an install only, and logs the try's verdict", async () => {
    const link = "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/12";
    const { calls } = await runOnce({ job: "install", model: "ILCE-7M4", firmware: "6.02", reportLink: ` ${link} ` }, OUTCOME);
    expect(calls[0].args.request).toEqual({ job: "install", model: "ILCE-7M4", firmware: "6.02", cardKey: null, reportLink: link, appPid: null });
    // Developer mode: a typed key and the process id the try's report names go with the install.
    const typed = await runOnce({ job: "install", model: "ILCE-7M4", firmware: "6.02", cardKey: "ab".repeat(32), appPid: 731 }, OUTCOME);
    expect(typed.calls[0].args.request).toEqual({ job: "install", model: "ILCE-7M4", firmware: "6.02", cardKey: "ab".repeat(32), reportLink: null, appPid: 731 });
    const tried = await runOnce({ job: "try", model: "ILCE-7M4", firmware: "6.02", reportLink: link }, OUTCOME);
    expect(tried.calls[0].args.request).toEqual({ job: "try", model: "ILCE-7M4", firmware: "6.02", cardKey: null });
    const verdict = { worked: true, keyId: "0011223344556677", ours: true, applied: 2, already: 0, skipped: 0, noSlot: 0, of: 2, appPid: 514, modules: [], end: null, why: "applied 2 of 2" };
    const { seen } = await runOnce({ job: "fetch", model: "ILCE-7M4", firmware: "6.02" }, { ...OUTCOME, steps: [], report: "algate 1.8 …\n", finalReport: true, verdict });
    expect(seen.flatMap((e) => (e.kind === "log" ? [e.line.slice(10)] : []))).toContain("The try worked: applied 2 of 2");
  });

  it("logs a try's report read back, saying whether it is the final one", async () => {
    const fetched = { ...OUTCOME, steps: [], report: "algate 1.8 …\n", finalReport: false };
    const { seen } = await runOnce({ job: "fetch", model: "ILCE-7M4", firmware: "6.02", cardKey: "07".repeat(32) }, fetched);
    const lines = seen.flatMap((e) => (e.kind === "log" ? [e.line.slice(10)] : []));
    expect(lines).toContain("The camera's report of the try (so far):");
    expect(lines).toContain("  | algate 1.8 …");
  });

  it("reads why the camera restarted with keptlog_read, ends with the answer, and logs the facts but never the log", async () => {
    const read = { ...demoRestart("ILCE-7M4", "6.02"), message: "The image processor's log was read. Nothing was changed on the camera." };
    expect(read.restart?.text).toBeTruthy();
    const { calls, seen, got } = await runOnce({ job: "restart", model: "ILCE-7M4", firmware: "6.02", cardKey: "07".repeat(32) }, read);
    expect(calls).toHaveLength(1);
    expect(calls[0].cmd).toBe("keptlog_read");
    // It takes no key: it is no part of the loader.
    expect(calls[0].args.request).toEqual({ model: "ILCE-7M4", firmware: "6.02" });
    expect(seen.at(-1)).toMatchObject({ kind: "done", ok: true, code: "OK", message: "The camera restarted by itself." });
    const lines = seen.flatMap((e) => (e.kind === "log" ? [e.line.slice(10)] : []));
    expect(lines.some((l) => /1 restart since the log was last cleared.*task CAM_VD_SEQUENCE/.test(l))).toBe(true);
    expect(JSON.stringify(seen)).not.toContain(read.restart?.text.trim());
    expect(got?.restart).toBe(read.restart);
    // One that failed ends with the core's reason.
    const failed = { ...OUTCOME, ok: false, code: "STEP_REFUSED" as const, message: "The log could not be read: the camera gave no buffer.", steps: [], done: 0, failedAt: 0, restart: null };
    expect((await runOnce({ job: "restart", model: "ILCE-7M4", firmware: "6.02" }, failed)).seen.at(-1)).toMatchObject({ kind: "done", ok: false, message: failed.message });
  });

  it("ends a refused job with its code and the step it stopped at", async () => {
    const refused = { ...OUTCOME, ok: false, code: "STEP_REFUSED" as const, message: "start REFUSED_TRIED", done: 2, failedAt: 2 };
    const { seen } = await runOnce({ job: "try", model: "ILCE-7M4", firmware: "6.02", cardKey: "07".repeat(32) }, refused);
    expect(seen.at(-1)).toEqual({ kind: "done", ok: false, code: "STEP_REFUSED", message: "start REFUSED_TRIED", failedAt: 2, done: 2 });
  });

  it("ends as stopped when the core could not run the job", async () => {
    const { seen, got } = await runOnce({ job: "status", model: "ILCE-7M4", firmware: "6.02" }, new Error("The loader step stopped"));
    expect(got).toBeNull();
    expect(seen.at(-1)).toMatchObject({ kind: "done", ok: false, code: "STOPPED" });
  });

  it("invokes loader_cancel on abort for multi-step jobs, not fetch", async () => {
    for (const job of ["try", "fetch", "restart"] as const) {
      const calls: string[] = [];
      const ac = new AbortController();
      const core: NonNullable<Parameters<typeof loaderRunner>[2]> = {
        invoke: async <T,>(cmd: string): Promise<T> => {
          calls.push(cmd);
          if (cmd !== "loader_cancel") ac.abort();
          return OUTCOME as T;
        },
        channel: () => ({ onmessage: () => {} }),
      };
      await loaderRunner({ job, model: "ILCE-7M4", firmware: "6.02" }, undefined, core)({ onEvent: () => {}, signal: ac.signal });
      expect(calls).toEqual(job === "fetch" ? ["loader_fetch"] : [job === "restart" ? "keptlog_read" : "loader_run", "loader_cancel"]);
    }
  });
});
