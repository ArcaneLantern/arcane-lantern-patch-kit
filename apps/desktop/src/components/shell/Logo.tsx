// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
// The Arcane Lantern name and lantern mark are not licensed as trade marks (see NOTICE).

import { useId } from "react";
import { cn } from "@/lib/utils";

export function LanternMark({ className, lit = true }: { className?: string; lit?: boolean }) {
  const id = useId();
  return (
    <svg viewBox="280 180 464 680" className={cn("shrink-0", className)} aria-hidden="true">
      <defs>
        <linearGradient id={`${id}f`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#FFE9AE" />
          <stop offset="0.5" stopColor="#F5A524" />
          <stop offset="1" stopColor="#E06A1B" />
        </linearGradient>
        <radialGradient id={`${id}g`} cx="512" cy="560" r="300" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#F5A524" stopOpacity="0.5" />
          <stop offset="1" stopColor="#F5A524" stopOpacity="0" />
        </radialGradient>
      </defs>
      {lit && <circle cx="512" cy="560" r="300" fill={`url(#${id}g)`} />}
      <g fill="none" stroke="var(--primary)" strokeLinejoin="round" strokeLinecap="round">
        <circle cx="512" cy="232" r="44" strokeWidth="34" />
        <path d="M362 368 H662 L712 452 V672 L662 756 H362 L312 672 V452 Z" strokeWidth="42" />
      </g>
      <path d="M392 342 L632 342 L592 282 L432 282 Z" fill="var(--primary)" />
      <path d="M512 438 C568 504 594 556 558 620 C541 652 483 652 466 620 C430 556 456 504 512 438 Z" fill={`url(#${id}f)`} />
      <rect x="392" y="786" width="240" height="48" rx="16" fill="var(--primary)" />
    </svg>
  );
}

export function Wordmark({ collapsed, sub = "Patch Kit" }: { collapsed?: boolean; sub?: string }) {
  return (
    <div className="flex items-center gap-2.5">
      <LanternMark className="h-7 w-[19px]" />
      {!collapsed && (
        <div className="flex flex-col leading-none">
          <span className="text-[13.5px] font-semibold tracking-[-0.01em] text-foreground">Arcane Lantern</span>
          <span className="mt-0.5 text-[10.5px] font-medium uppercase tracking-[0.14em] text-muted-foreground">{sub}</span>
        </div>
      )}
    </div>
  );
}
