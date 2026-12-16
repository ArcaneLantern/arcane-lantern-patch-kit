// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The run store: one run at a time, started once, ending with a result the screens can trust.

import { beforeEach, describe, expect, it } from "vitest";
import { refusedStep } from "@/stubs/runs";
import type { RunStep } from "@/stubs/types";
import { useRun, type RunRequest, type RunResult, type Runner } from "./run";

const STEPS: RunStep[] = ["a", "b", "c", "d"].map((id) => ({ id, label: `step ${id}` }));
const req = (p: Partial<RunRequest> = {}): RunRequest => ({ title: "t", mode: "apply", steps: STEPS, pace: 0, ...p });

/** Starts a run and waits for it to end. */
const finish = (r: RunRequest, runner?: Runner) =>
  new Promise<RunResult>((resolve, reject) => {
    const started = useRun.getState().start({ ...r, onDone: resolve }, runner);
    if (!started) reject(new Error("not started"));
  });

beforeEach(() => {
  useRun.getState().close();
  useRun.setState({ run: null });
});

describe("a run that finishes", () => {
  it("marks every step done and reports OK", async () => {
    const result = await finish(req());
    expect(result).toMatchObject({ ok: true, code: "OK", done: 4 });
    const run = useRun.getState().run;
    expect(run?.states).toEqual(["done", "done", "done", "done"]);
    expect(run?.result?.ok).toBe(true);
    expect(run?.log.length).toBeGreaterThan(0);
  });

  it("waits for the device first when asked, then goes on", async () => {
    const result = await finish(req({ waitFor: "Waiting…" }));
    expect(result.ok).toBe(true);
    expect(useRun.getState().run?.waiting).toBeNull();
  });

  it("runs a dry run without a device and sends nothing", async () => {
    const result = await finish(req({ mode: "dry-run", outcome: "no-camera", waitFor: "Waiting…" }));
    expect(result).toMatchObject({ ok: true, code: "OK", done: 4 });
  });
});

describe("a run that ends badly", () => {
  it("stops at the refused step, keeps the steps before it done, and leaves the rest untouched", async () => {
    const at = refusedStep(STEPS.length);
    const result = await finish(req({ outcome: "refuse" }));
    expect(result).toMatchObject({ ok: false, code: "STEP_REFUSED", failedAt: at, done: at });
    expect(useRun.getState().run?.states).toEqual(["done", "done", "failed", "pending"]);
  });

  it("reports no camera and touches no step", async () => {
    const result = await finish(req({ outcome: "no-camera", waitFor: "Waiting…" }));
    expect(result).toMatchObject({ ok: false, code: "NO_CAMERA", done: 0 });
    expect(useRun.getState().run?.states).toEqual(["pending", "pending", "pending", "pending"]);
  });

  it("ends as stopped when the user stops it", async () => {
    const done = finish(req({ pace: 0.01, waitFor: "Waiting…" }));
    useRun.getState().stop();
    const result = await done;
    expect(result).toMatchObject({ ok: false, code: "STOPPED" });
  });
});

describe("one run at a time", () => {
  it("refuses a second start while the first has not ended, and starts nothing", async () => {
    let calls = 0;
    let end: () => void = () => {};
    const slow: Runner = ({ onEvent }) => {
      calls++;
      return new Promise<void>((resolve) => {
        end = () => {
          onEvent({ kind: "done", ok: true, code: "OK", message: "done", done: 0 });
          resolve();
        };
      });
    };
    expect(useRun.getState().start(req(), slow)).toBe(true);
    expect(useRun.getState().start(req({ title: "second" }), slow)).toBe(false);
    expect(calls).toBe(1);
    expect(useRun.getState().run?.title).toBe("t");
    end();
    expect(useRun.getState().run?.result?.ok).toBe(true);
  });

  it("keeps a running run open: close does nothing until it has ended", async () => {
    let end: () => void = () => {};
    const slow: Runner = ({ onEvent }) =>
      new Promise<void>((resolve) => {
        end = () => {
          onEvent({ kind: "done", ok: true, code: "OK", message: "done", done: 0 });
          resolve();
        };
      });
    useRun.getState().start(req(), slow);
    useRun.getState().close();
    expect(useRun.getState().run).not.toBeNull();
    end();
    useRun.getState().close();
    expect(useRun.getState().run).toBeNull();
  });

  it("calls onDone exactly once", async () => {
    let n = 0;
    await new Promise<void>((resolve) => {
      useRun.getState().start(
        req({
          onDone: () => {
            n++;
            resolve();
          },
        }),
      );
    });
    await new Promise((r) => setTimeout(r, 5));
    expect(n).toBe(1);
  });

  it("allows a new run once the last one has ended", async () => {
    await finish(req());
    const again = await finish(req({ title: "again" }));
    expect(again.ok).toBe(true);
    expect(useRun.getState().run?.title).toBe("again");
  });
});
