// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The one run in progress. A run is started by the user's click (start), never by a window opening, so it can't start
// twice; the progress window only watches this store. Today the runner is the demo; the core's runner takes its place
// with the same events. A run on a camera is also written to the run journal as it goes (lib/journal.ts), so one that
// never ends can still be reported at the next start.

import { create } from "zustand";
import { JOURNAL_FORMAT, journalWriter } from "@/lib/journal";
import type { ReportCamera, ReportItem, ReportLoader, ReportProbe, Route, StartMode } from "@/lib/report";
import { simulateRun, type DemoOutcome, type RunMode, type RunOptions } from "@/stubs/runs";
import type { RunCode, RunEvent, RunStep } from "@/stubs/types";

export type StepState = "pending" | "running" | "done" | "failed";

export interface RunResult {
  ok: boolean;
  code: RunCode;
  message: string;
  /** Steps finished before it ended. */
  done: number;
  failedAt?: number;
}

/** What a run was for, kept with it so a report can say so. */
export interface RunAbout {
  camera?: ReportCamera;
  /** The option or preset, in words. */
  choice?: string;
  /** What the choice uses, each with the design and camera file the app holds, and what the camera did with it. */
  items?: ReportItem[];
  route?: Route;
  /** Where the mode dial stood, when the run knows. */
  start?: StartMode;
  loader?: ReportLoader;
  probe?: ReportProbe;
}

export interface RunRequest {
  title: string;
  description?: string;
  mode: RunMode;
  steps: RunStep[];
  waitFor?: string;
  outcome?: DemoOutcome;
  pace?: number;
  /** Called once, when the run has ended (well or not). */
  onDone?: (result: RunResult) => void;
  about?: RunAbout;
  /** Keep this run in the run journal. Left out: a run on a camera is kept, a demo run is not. */
  journal?: boolean;
}

/** A step in one line, as a report and the journal name it. */
export const stepText = (s: RunStep) => (s.detail ? `${s.label} (${s.detail})` : s.label);

export interface ActiveRun {
  id: number;
  title: string;
  description?: string;
  mode: RunMode;
  steps: RunStep[];
  states: StepState[];
  log: string[];
  waiting: string | null;
  result: RunResult | null;
  about: RunAbout;
  /** False for the demo runner: nothing was sent to any device. */
  real: boolean;
  /** The run's own random id: nothing of the camera or the computer is in it. */
  session: string;
  /** The day it started, YYYY-MM-DD, by the computer's clock. */
  date: string;
}

/** Eight random hex digits for a run. */
export function newSession(): string {
  const b = new Uint8Array(4);
  crypto.getRandomValues(b);
  return Array.from(b, (v) => v.toString(16).padStart(2, "0")).join("");
}

/** Today by the computer's own clock, YYYY-MM-DD. */
export function today(now = new Date()): string {
  const two = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
}

export type Runner = (o: RunOptions) => Promise<void>;

interface RunStore {
  run: ActiveRun | null;
  /** Starts a run. Returns false, and starts nothing, while another run has not ended. */
  start: (req: RunRequest, runner?: Runner) => boolean;
  /** Asks the run to stop: it ends after the step in hand. */
  stop: () => void;
  /** Clears a run that has ended. Does nothing while it is still going. */
  close: () => void;
}

const LOG_LINES = 6000;
let nextId = 1;
let abort: AbortController | null = null;

export const useRun = create<RunStore>()((set, get) => ({
  run: null,
  start: (req, runner = simulateRun) => {
    const now = get().run;
    if (now && !now.result) return false;
    const id = nextId++;
    const ac = new AbortController();
    abort = ac;
    const real = runner !== simulateRun;
    const session = newSession();
    const date = today();
    const journal =
      (req.journal ?? real)
        ? journalWriter({ v: 1, format: JOURNAL_FORMAT, session, date, title: req.title, mode: req.mode, steps: req.steps.map(stepText), real, about: req.about ?? {} })
        : null;
    set({
      run: {
        id,
        title: req.title,
        description: req.description,
        mode: req.mode,
        steps: req.steps,
        states: req.steps.map(() => "pending"),
        log: [],
        waiting: null,
        result: null,
        about: req.about ?? {},
        real,
        session,
        date,
      },
    });
    const patch = (f: (r: ActiveRun) => Partial<ActiveRun>) =>
      set((s) => (s.run && s.run.id === id ? { run: { ...s.run, ...f(s.run) } } : s));
    const onEvent = (e: RunEvent) => {
      journal?.write(e);
      if (e.kind === "log") patch((r) => ({ log: [...r.log.slice(-(LOG_LINES - 1)), e.line] }));
      else if (e.kind === "wait") patch(() => ({ waiting: e.message }));
      else if (e.kind === "step") patch((r) => ({ waiting: null, states: r.states.map((v, i) => (i === e.index ? e.state : v)) }));
      else {
        const result: RunResult = { ok: e.ok, code: e.code, message: e.message, done: e.done ?? 0, failedAt: e.failedAt };
        patch(() => ({ waiting: null, result }));
        req.onDone?.(result);
      }
    };
    void runner({ steps: req.steps, mode: req.mode, waitFor: req.waitFor, signal: ac.signal, onEvent, outcome: req.outcome, pace: req.pace });
    return true;
  },
  stop: () => abort?.abort(),
  close: () => {
    const r = get().run;
    if (r?.result) set({ run: null });
  },
}));
