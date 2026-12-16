// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// One numbered step of a step-by-step screen (Start, the loader's setup): its number or a tick, a line down to the next.

import type { ReactNode } from "react";
import { Check } from "lucide-react";
import { cn } from "@/lib/utils";

export function Step({ n, title, done, last, children }: { n: number; title: ReactNode; done?: boolean; last?: boolean; children: ReactNode }) {
  return (
    <section aria-labelledby={`step-${n}`} className="relative pb-9 pl-[54px] last:pb-0">
      {!last && <span aria-hidden className="absolute top-10 bottom-1 left-[17px] w-px bg-border" />}
      <span
        aria-hidden
        className={cn(
          "absolute top-0 left-0 flex size-9 items-center justify-center rounded-full border text-[14px] font-semibold tabular",
          done ? "border-works/50 bg-works/15 text-works" : "border-primary/45 bg-card text-primary",
        )}
      >
        {done ? <Check className="size-4" strokeWidth={3} /> : n}
      </span>
      <h2 id={`step-${n}`} className="mb-3 flex min-h-9 items-center text-[17px] font-semibold tracking-[-0.01em]">
        {title}
      </h2>
      {children}
    </section>
  );
}
