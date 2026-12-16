// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// How much the app asks before it acts, by risk. No camera action goes without a confirmation.
//   check: the checklist and one click. For RAM changes that have all run on this camera (or put stock back).
//   typed: the firmware and YES typed. For any step that has not run on this camera.
//   word:  a typed word (INSTALL, REMOVE). For anything that stays on the camera after power-off.

import type { Status } from "@/stubs/types";

export type ConfirmLevel = "check" | "typed" | "word";

type HasStatus = { status: Status };

/** Statuses that have run on this camera, or only put stock back. */
const PROVEN: Status[] = ["works", "putback"];
/** Worst first. */
const ORDER: Status[] = ["unknown", "emulated", "test", "planned", "putback", "works", "none"];

/** The least proven status among the steps; "none" for no steps. */
export function worstStatus(steps: HasStatus[]): Status {
  let worst = ORDER.length - 1;
  for (const s of steps) worst = Math.min(worst, ORDER.indexOf(s.status));
  return ORDER[worst];
}

/** True when every step has run on this camera (or puts stock back) and there is at least one step. */
export function isProven(steps: HasStatus[]): boolean {
  return steps.length > 0 && steps.every((s) => PROVEN.includes(s.status));
}

export function confirmLevel({ steps, persistent = false }: { steps: HasStatus[]; persistent?: boolean }): ConfirmLevel {
  if (persistent) return "word";
  return isProven(steps) ? "check" : "typed";
}

/** The plain label used on the simple path for a set of steps. */
export function reliability(steps: HasStatus[]): "proven" | "testing" {
  return isProven(steps) ? "proven" : "testing";
}
