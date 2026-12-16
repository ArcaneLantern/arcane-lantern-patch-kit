// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// One progress window for every long action: apply, dry run, self-test, loader install/verify/remove, Pico flash.
// It only watches the run store: a run is started by the user's click (startRun in lib/api.ts), never by this window
// opening. Shown once, by the app shell.

import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, CircleCheck, CircleX, Info, LoaderCircle, Usb } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/controls";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/overlays";
import { runOutcomeText } from "@/lib/runText";
import { cn } from "@/lib/utils";
import { useApp } from "@/store/app";
import { reportFromRun, useReport } from "@/store/report";
import { useRun } from "@/store/run";

const TONE = {
  ok: { box: "border-works/35 bg-works/[0.08]", icon: CircleCheck, ic: "text-works" },
  neutral: { box: "border-border bg-muted/50", icon: Info, ic: "text-muted-foreground" },
  problem: { box: "border-unknown/40 bg-unknown/[0.08]", icon: CircleX, ic: "text-unknown" },
} as const;

export function RunHost() {
  const run = useRun((s) => s.run);
  const stop = useRun((s) => s.stop);
  const close = useRun((s) => s.close);
  const developerMode = useApp((s) => s.developerMode);
  const [showLog, setShowLog] = useState(false);
  const logEnd = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);

  const id = run?.id;
  const result = run?.result ?? null;
  const logLines = run?.log.length ?? 0;

  // A new run starts with its log folded.
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs when the run changes, which it does not read
  useEffect(() => setShowLog(false), [id]);

  const title = run?.title;
  const real = run?.real ?? false;
  useEffect(() => {
    if (result?.ok && title) toast.success(title, { description: real ? "Finished on the camera." : "Demo run finished. Nothing was sent." });
  }, [result, title, real]);

  // When a run ends, the keyboard is on Close: Enter then closes the window instead of opening the log.
  useEffect(() => {
    if (result) closeButton.current?.focus();
  }, [result]);

  // Keep the newest log line in view.
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs when a line arrives or the log opens, neither of which it reads
  useEffect(() => {
    logEnd.current?.scrollIntoView({ block: "end" });
  }, [logLines, showLog]);

  if (!run) return null;

  const { steps, states, waiting } = run;
  // The run window closes and the report window takes over, with this run's facts and log.
  const report = (kind: "test" | "problem", res?: "works") => {
    const source = reportFromRun(run, kind, res);
    close();
    useReport.getState().open(source);
  };
  const done = states.filter((s) => s === "done").length;
  const running = !result;
  const current = states.indexOf("running");
  const outcome = result ? runOutcomeText({ code: result.code, mode: run.mode, message: result.message, done: result.done, failedAt: result.failedAt, total: steps.length }) : null;
  const tone = outcome ? TONE[outcome.tone] : null;

  return (
    <Dialog open onOpenChange={(v) => !v && !running && close()}>
      <DialogContent hideClose className="w-[min(640px,calc(100vw-48px))] gap-5" onEscapeKeyDown={(e) => running && e.preventDefault()} onPointerDownOutside={(e) => e.preventDefault()}>
        <DialogHeader>
          <DialogTitle>{run.title}</DialogTitle>
          <DialogDescription>{run.description ?? (run.real ? "On the connected camera, over USB." : "Demo run: nothing is sent to any device.")}</DialogDescription>
        </DialogHeader>

        <div className="space-y-2">
          <div className="flex items-baseline justify-between text-[12.5px]">
            <span className="font-medium" aria-live="polite">
              {outcome ? outcome.title : waiting ? "Waiting for the device" : current >= 0 ? `Step ${current + 1} of ${steps.length}` : "Starting"}
            </span>
            <span className="text-muted-foreground tabular">
              {done} / {steps.length}
            </span>
          </div>
          <Progress value={(done / Math.max(1, steps.length)) * 100} />
        </div>

        {waiting && (
          <div className="flex items-center gap-3 rounded-lg border border-dashed border-primary/40 bg-primary/[0.06] px-4 py-3 text-[13px]">
            <span className="relative flex size-8 items-center justify-center rounded-full bg-primary/15">
              <span className="absolute inset-0 animate-ping rounded-full bg-primary/20" />
              <Usb className="size-4 text-primary" />
            </span>
            {waiting}
          </div>
        )}

        <ol className="max-h-[38vh] space-y-0.5 overflow-y-auto pr-1">
          {steps.map((s, i) => {
            const st = states[i] ?? "pending";
            return (
              <li key={s.id} className={cn("flex items-center gap-3 rounded-md px-2 py-1.5 text-[13px] transition-colors", st === "running" && "bg-accent", st === "failed" && "bg-unknown/[0.07]")}>
                <span
                  className={cn(
                    "flex size-5 shrink-0 items-center justify-center rounded-full border text-[10.5px] font-semibold tabular",
                    st === "done" && "border-works/50 bg-works/15 text-works",
                    st === "running" && "border-primary/60 text-primary",
                    st === "failed" && "border-unknown/60 text-unknown",
                    st === "pending" && "text-muted-foreground",
                  )}
                >
                  {st === "done" ? <Check className="size-3" strokeWidth={3} /> : st === "running" ? <LoaderCircle className="size-3 animate-spin" /> : st === "failed" ? <CircleX className="size-3" /> : i + 1}
                </span>
                <span className={cn("flex-1", st === "pending" && "text-muted-foreground")}>{s.label}</span>
                {st === "failed" ? <span className="text-[11.5px] font-medium text-unknown">refused</span> : s.detail && <span className="text-[11.5px] text-muted-foreground">{s.detail}</span>}
              </li>
            );
          })}
        </ol>

        {outcome && tone && (
          <div role="status" className={cn("flex gap-2.5 rounded-lg border px-3.5 py-2.5 text-[13px] leading-relaxed", tone.box)}>
            <tone.icon className={cn("mt-0.5 size-4 shrink-0", tone.ic)} />
            <div className="min-w-0">
              <div className="text-foreground/90">{outcome.what}</div>
              {outcome.next && (
                <div className="mt-1.5">
                  <span className="font-semibold text-foreground">What to do now: </span>
                  <span className="text-foreground/85">{outcome.next}</span>
                </div>
              )}
            </div>
          </div>
        )}

        {/* After a run on a camera, one quiet question: how an apply went, or what happened when any other run on a camera
            did not end well. A demo run never asks, except in developer mode, so it can be seen. */}
        {result && result.code !== "STOPPED" && (run.mode === "apply" || !result.ok) && (run.real || developerMode) && (
          <div className="flex flex-wrap items-center gap-2 text-[13px]">
            <span className="mr-1 text-muted-foreground">
              {result.ok ? "How did it go on the camera?" : "Want to tell us what happened?"}
              {!run.real && " (demo run)"}
            </span>
            {result.ok ? (
              <>
                <Button size="sm" variant="outline" onClick={() => report("test", "works")}>
                  Works on my camera
                </Button>
                <Button size="sm" variant="outline" onClick={() => report("problem")}>
                  Something's wrong
                </Button>
              </>
            ) : (
              <Button size="sm" variant="outline" onClick={() => report("problem")}>
                Report this
              </Button>
            )}
          </div>
        )}

        <div className="min-w-0 rounded-lg border bg-background/60">
          <button
            type="button"
            onClick={() => setShowLog((v) => !v)}
            aria-expanded={showLog}
            aria-controls="run-log"
            className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-[12px] font-medium text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50"
          >
            Technical log ({run.log.length} lines)
            <ChevronDown className={cn("size-4 transition-transform", showLog && "rotate-180")} />
          </button>
          {showLog && (
            <pre id="run-log" className="selectable max-h-48 overflow-auto border-t px-3 py-2 font-mono text-[11.5px] leading-[1.55] text-foreground/80">
              {run.log.join("\n")}
              <div ref={logEnd} />
            </pre>
          )}
        </div>

        <DialogFooter>
          {running ? (
            <Button variant="outline" onClick={stop}>
              {waiting ? "Stop waiting" : "Stop after this step"}
            </Button>
          ) : (
            <Button ref={closeButton} onClick={close}>
              Close
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
