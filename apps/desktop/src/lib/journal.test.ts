// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The run journal from the interface's side: every event reaches the core in order, a journal that cannot be written
// never hurts the run, and a run the app never saw the end of becomes a report that says so.

import { describe, expect, it } from "vitest";
import { buildReport } from "@/lib/report";
import type { RunEvent } from "@/stubs/types";
import { dismissRun, encode, JOURNAL_FORMAT, type JournalHead, journalWriter, lineOf, MAX_LINE, readJournal, reportFromJournal, unfinishedRuns } from "./journal";

const head = (o: Partial<JournalHead> = {}): JournalHead => ({
  v: 1,
  format: JOURNAL_FORMAT,
  session: "1a2b3c4d",
  date: "2026-12-13",
  title: "Trying in RAM",
  mode: "apply",
  steps: ["Start the loader", "Read its report"],
  real: true,
  about: {
    camera: { model: "ILCE-7M4", name: "Alpha 7 IV", firmware: "6.02", video: "ntsc", identity: "read" },
    choice: "A RAM-only try",
    items: [{ feature: "big6", design: "big6_v1", file: "0123456789abcdef", outcome: "not-run" }],
    route: "ram",
  },
  ...o,
});

/** A stand-in for the core: keeps every call, and can be told to fail one. */
function core(failOn?: string) {
  const calls: { cmd: string; args: Record<string, unknown> }[] = [];
  const send = async (cmd: string, args: Record<string, unknown>) => {
    calls.push({ cmd, args });
    if (cmd === failOn) throw new Error("disk full");
    return undefined;
  };
  return { calls, send };
}

const log = (line: string): RunEvent => ({ kind: "log", line });
const DONE: RunEvent = { kind: "done", ok: false, code: "STEP_REFUSED", message: "Refused", done: 1, failedAt: 1 };

describe("lines", () => {
  it("each kind of event has its line", () => {
    expect(lineOf(log("x"))).toEqual({ k: "log", l: "x" });
    expect(lineOf({ kind: "step", index: 2, state: "running" })).toEqual({ k: "step", i: 2, s: "running" });
    expect(lineOf({ kind: "wait", message: "Plug it in" })).toEqual({ k: "wait", m: "Plug it in" });
    expect(lineOf(DONE)).toEqual({ k: "done", ok: false, code: "STEP_REFUSED", m: "Refused", done: 1, failedAt: 1 });
    expect(lineOf({ kind: "done", ok: true, code: "OK", message: "Finished" })).toEqual({ k: "done", ok: true, code: "OK", m: "Finished", done: 0 });
  });

  it("a line is one line of JSON, whatever the log holds", () => {
    const text = encode({ k: "log", l: 'two\nlines "quoted" \\ back' });
    expect(text).not.toMatch(/[\r\n]/);
    expect(JSON.parse(text)).toEqual({ k: "log", l: 'two\nlines "quoted" \\ back' });
  });

  it("a log line too long for the journal is cut and says so", () => {
    const text = encode({ k: "log", l: "é".repeat(MAX_LINE) });
    expect(new TextEncoder().encode(text).length).toBeLessThanOrEqual(MAX_LINE);
    expect((JSON.parse(text) as { l: string }).l.endsWith(" … [cut]")).toBe(true);
  });
});

describe("the writer", () => {
  it("starts the journal with the head, then hands the events over in order", async () => {
    const { calls, send } = core();
    const w = journalWriter(head(), send, 5);
    w.write(log("one"));
    w.write({ kind: "step", index: 0, state: "running" });
    await w.flush();
    w.write(log("two"));
    w.write(DONE);
    await w.flush();
    expect(calls[0].cmd).toBe("journal_start");
    expect(calls[0].args.session).toBe("1a2b3c4d");
    expect(JSON.parse(calls[0].args.head as string)).toEqual(head());
    const lines = calls.slice(1).flatMap((c) => {
      expect(c.cmd).toBe("journal_append");
      return (c.args.lines as string[]).map((l) => JSON.parse(l) as { k: string });
    });
    expect(lines.map((l) => l.k)).toEqual(["log", "step", "log", "done"]);
  });

  it("gathers a busy log into few calls", async () => {
    const { calls, send } = core();
    const w = journalWriter(head(), send, 5);
    for (let n = 0; n < 500; n++) w.write(log(`line ${n}`));
    await w.flush();
    expect(calls.length).toBeLessThanOrEqual(3);
    expect(calls.slice(1).flatMap((c) => c.args.lines as string[]).length).toBe(500);
  });

  it("the end of a run goes at once, not after the wait", async () => {
    const { calls, send } = core();
    const w = journalWriter(head(), send, 60_000);
    w.write(log("one"));
    w.write(DONE);
    await new Promise((r) => setTimeout(r, 5));
    expect(calls.map((c) => c.cmd)).toEqual(["journal_start", "journal_append"]);
    expect((calls[1].args.lines as string[]).length).toBe(2);
    await w.flush();
  });

  it.each(["journal_start", "journal_append"])("a journal that cannot be written (%s fails) is given up quietly", async (failing) => {
    const { calls, send } = core(failing);
    const w = journalWriter(head(), send, 1);
    w.write(log("one"));
    await w.flush();
    w.write(log("two"));
    w.write(DONE);
    await w.flush();
    // Nothing threw, and after the failure nothing more was tried.
    expect(calls.filter((c) => c.cmd === failing).length).toBe(1);
    expect(calls.length).toBeLessThanOrEqual(2);
  });

  it("does nothing outside the desktop app", async () => {
    const w = journalWriter(head(), null);
    w.write(log("one"));
    await w.flush();
    expect(await unfinishedRuns(null)).toEqual([]);
    await dismissRun("1a2b3c4d", null);
  });
});

describe("a run the app never saw the end of", () => {
  const lines = [
    encode({ k: "wait", m: "Waiting for the camera…" }),
    encode({ k: "log", l: "Found the camera" }),
    encode({ k: "step", i: 0, s: "running" }),
    encode({ k: "step", i: 0, s: "done" }),
    encode({ k: "step", i: 1, s: "running" }),
    encode({ k: "log", l: "serial: 3812345 sent the starter" }),
    "not json",
  ];

  it("is read back: its log, how far it got, and the step it was in", () => {
    const u = readJournal("1a2b3c4d", JSON.stringify(head()), lines);
    expect(u).toMatchObject({ session: "1a2b3c4d", done: 1, at: 1 });
    expect(u?.log).toEqual(["Waiting for the camera…", "Found the camera", "serial: 3812345 sent the starter"]);
    expect(u?.head).toEqual(head());
  });

  it("a head this app did not write is not a run", () => {
    expect(readJournal("1a2b3c4d", "not json", lines)).toBeNull();
    expect(readJournal("1a2b3c4d", JSON.stringify({ ...head(), v: 2 }), lines)).toBeNull();
    expect(readJournal("1a2b3c4d", JSON.stringify({ ...head(), format: "0".repeat(32) }), lines)).toBeNull();
    expect(readJournal("1a2b3c4d", JSON.stringify({ ...head(), format: undefined }), lines)).toBeNull();
    expect(readJournal("1a2b3c4d", "null", lines)).toBeNull();
  });

  it("comes from the core newest first, and a broken one is left out", async () => {
    const send = async (cmd: string) =>
      cmd === "journal_unfinished"
        ? [
            { session: "1a2b3c4d", head: JSON.stringify(head()), lines },
            { session: "00000000", head: "broken", lines: [] },
            { session: "5e6f7a8b", head: JSON.stringify(head({ session: "5e6f7a8b", title: "Older" })), lines: [] },
          ]
        : undefined;
    const runs = await unfinishedRuns(send);
    expect(runs.map((r) => r.head.title)).toEqual(["Trying in RAM", "Older"]);
    expect(await unfinishedRuns(async () => Promise.reject(new Error("no folder")))).toEqual([]);
  });

  it("becomes a problem report that says the app did not see it end, cleaned like any other", () => {
    const u = readJournal("1a2b3c4d", JSON.stringify(head()), lines);
    if (!u) throw new Error("no run");
    const source = reportFromJournal(u, { engine: "0.5.0", catalogue: "fedcba9876543210" });
    expect(source).toMatchObject({ kind: "problem", demo: false, ended: "unfinished", session: "1a2b3c4d", date: "2026-12-13", route: "ram" });
    const r = buildReport({ ...source, note: "The camera froze" });
    expect(r.machine).toMatchObject({
      kind: "problem",
      ended: "unfinished",
      session: "1a2b3c4d",
      model: "ILCE-7M4",
      identity: "read",
      steps: "1/2",
      engine: "0.5.0",
      items: [{ feature: "big6", design: "big6_v1", file: "0123456789abcdef", outcome: "not-run" }],
    });
    expect(r.full).toContain('ended "The app did not see this run end, during step 2 (Read its report)" after 1 of 2 steps');
    expect(r.full).toContain("Found the camera");
    expect(r.full).not.toContain("3812345");
  });

  it("a demo run kept in developer mode stays a demo in its report", () => {
    const u = readJournal("1a2b3c4d", JSON.stringify(head({ real: false })), []);
    if (!u) throw new Error("no run");
    expect(reportFromJournal(u).demo).toBe(true);
    expect(reportFromJournal(u).run?.outcome).toBe("The app did not see this run end");
  });

  it("dismissing tells the core which run, and a core that fails is not the person's problem", async () => {
    const { calls, send } = core("journal_dismiss");
    await dismissRun("1a2b3c4d", send);
    expect(calls).toEqual([{ cmd: "journal_dismiss", args: { session: "1a2b3c4d" } }]);
  });
});
