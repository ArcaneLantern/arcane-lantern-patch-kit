// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The run journal, from the interface's side. While a run is going, its events are handed to the core, which appends
// them to a file on this computer (src-tauri/src/journal.rs). A run that ends badly is the one worth hearing about and
// the one most easily lost: the camera froze, the cable came out, the app closed. At the next start the app finds any
// journal that never got its last line and offers to make a report of it.
//
// Nothing here is sent anywhere. Outside the desktop app (a browser preview) there is no journal: every call does nothing.

import { invoke, isTauri } from "@tauri-apps/api/core";
import type { Ended, ReportSource } from "@/lib/report";
import type { RunAbout } from "@/store/run";
import type { RunMode } from "@/stubs/runs";
import type { RunEvent } from "@/stubs/types";

/** The id of the journal's make-up: a head carries it, and only a head that does is read back as a run. */
export const JOURNAL_FORMAT = "788278e4720fdabe7800d1eca6cfdb3c";

/** The first line of a journal: what the run was, so a report can be made of it without the app that started it. */
export interface JournalHead {
  v: 1;
  format: typeof JOURNAL_FORMAT;
  session: string;
  date: string;
  title: string;
  mode: RunMode;
  steps: string[];
  /** False for a demo run (kept only in developer mode, so the path can be seen): nothing was sent to any device. */
  real: boolean;
  about: RunAbout;
}

/** One event, one line. The core reads only `k`; "done" and "dismissed" end a journal. */
export type JournalLine =
  | { k: "log"; l: string }
  | { k: "step"; i: number; s: "running" | "done" | "failed" }
  | { k: "wait"; m: string }
  | { k: "done"; ok: boolean; code: string; m: string; done: number; failedAt?: number }
  | { k: "dismissed" };

/** A journal line holds at most this many bytes (the core's MAX_LINE); a longer log line is cut to fit, with a mark. */
export const MAX_LINE = 16 * 1024;
/** Events wait at most this long before they are handed to the core, so a busy log is a few calls, not thousands. */
export const FLUSH_MS = 250;

export function lineOf(e: RunEvent): JournalLine {
  if (e.kind === "log") return { k: "log", l: e.line };
  if (e.kind === "step") return { k: "step", i: e.index, s: e.state };
  if (e.kind === "wait") return { k: "wait", m: e.message };
  return { k: "done", ok: e.ok, code: e.code, m: e.message, done: e.done ?? 0, ...(e.failedAt === undefined ? {} : { failedAt: e.failedAt }) };
}

const bytes = (s: string) => new TextEncoder().encode(s).length;

/** One line of JSON that fits a journal line. A log line too long for it is cut at the end and says so. */
export function encode(line: JournalLine): string {
  let text = JSON.stringify(line);
  if (line.k === "log" && bytes(text) > MAX_LINE) {
    let keep = line.l.length;
    while (keep > 0 && bytes(text) > MAX_LINE) {
      keep = Math.floor(keep / 2);
      text = JSON.stringify({ k: "log", l: `${line.l.slice(0, keep)} … [cut]` });
    }
  }
  return text;
}

export interface JournalWriter {
  write: (e: RunEvent) => void;
  /** Resolves when everything written so far is with the core. */
  flush: () => Promise<void>;
}

type Send = (cmd: string, args: Record<string, unknown>) => Promise<unknown>;

/**
 * A run's journal. `write` never throws and never waits: lines are queued and handed over in order, a batch at a time.
 * A journal that cannot be written (a full disk, a folder that is not there) is given up quietly: the run matters more.
 */
export function journalWriter(head: JournalHead, send: Send | null = isTauri() ? invoke : null, wait = FLUSH_MS): JournalWriter {
  if (!send) return { write: () => {}, flush: async () => {} };
  let dead = false;
  let queue: string[] = [];
  let timer: ReturnType<typeof setTimeout> | null = null;
  const fail = () => {
    dead = true;
    queue = [];
  };
  let chain: Promise<unknown> = send("journal_start", { session: head.session, head: JSON.stringify(head) }).catch(fail);
  const push = () => {
    if (timer) clearTimeout(timer);
    timer = null;
    if (dead || !queue.length) return;
    const lines = queue;
    queue = [];
    chain = chain.then(() => (dead ? undefined : send("journal_append", { session: head.session, lines }))).catch(fail);
  };
  return {
    write: (e) => {
      if (dead) return;
      queue.push(encode(lineOf(e)));
      // The end of a run goes at once: it is the line that says the run is not one to ask about.
      if (e.kind === "done") push();
      else if (!timer) timer = setTimeout(push, wait);
    },
    flush: async () => {
      push();
      await chain;
    },
  };
}

/** A run the app never saw the end of, read back from its journal. */
export interface UnfinishedRun {
  session: string;
  head: JournalHead;
  log: string[];
  /** Steps that had finished, and the one that was running (its place in the list), when the journal stops. */
  done: number;
  at: number | null;
}

/** Reads a journal's head and lines. Null when the head is not one this app wrote. */
export function readJournal(session: string, head: string, lines: string[]): UnfinishedRun | null {
  let h: JournalHead;
  try {
    h = JSON.parse(head) as JournalHead;
  } catch {
    return null;
  }
  if (h?.v !== 1 || h.format !== JOURNAL_FORMAT || typeof h.title !== "string" || !Array.isArray(h.steps)) return null;
  const log: string[] = [];
  const state = new Map<number, string>();
  for (const text of lines) {
    let l: JournalLine;
    try {
      l = JSON.parse(text) as JournalLine;
    } catch {
      continue;
    }
    if (l?.k === "log" && typeof l.l === "string") log.push(l.l);
    else if (l?.k === "step" && typeof l.i === "number") state.set(l.i, l.s);
    else if (l?.k === "wait" && typeof l.m === "string") log.push(l.m);
  }
  const running = [...state].filter(([, s]) => s === "running").map(([i]) => i);
  return { session, head: h, log, done: [...state.values()].filter((s) => s === "done").length, at: running.length ? Math.max(...running) : null };
}

/** The runs whose journal has no last line, newest first. Empty outside the desktop app. */
export async function unfinishedRuns(send: Send | null = isTauri() ? invoke : null): Promise<UnfinishedRun[]> {
  if (!send) return [];
  try {
    const found = (await send("journal_unfinished", {})) as { session: string; head: string; lines: string[] }[];
    return found.map((f) => readJournal(f.session, f.head, f.lines)).filter((r): r is UnfinishedRun => r !== null);
  } catch {
    return [];
  }
}

/** The person was asked about an unfinished run and said no, or made their report: it is not offered again. */
export async function dismissRun(session: string, send: Send | null = isTauri() ? invoke : null): Promise<void> {
  if (!send) return;
  await send("journal_dismiss", { session }).catch(() => {});
}

/** A problem report about a run the app never saw the end of: what it was, how far it got, and its log. */
export function reportFromJournal(u: UnfinishedRun, made: Pick<ReportSource, "engine" | "catalogue"> = {}): ReportSource {
  const h = u.head;
  const ended: Ended = "unfinished";
  const where = u.at !== null && h.steps[u.at] ? `, during step ${u.at + 1} (${h.steps[u.at]})` : "";
  return {
    kind: "problem",
    note: "",
    camera: h.about.camera,
    choice: h.about.choice ?? h.title,
    items: h.about.items,
    route: h.about.route,
    start: h.about.start,
    loader: h.about.loader,
    probe: h.about.probe,
    session: h.session,
    ended,
    date: h.date,
    run: { title: h.title, mode: h.mode, steps: h.steps, outcome: `The app did not see this run end${where}`, code: "", done: u.done },
    log: u.log,
    demo: !h.real,
    ...made,
  };
}
