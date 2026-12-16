// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import type * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium leading-4 whitespace-nowrap [&_svg]:size-3",
  {
    variants: {
      tone: {
        neutral: "border-border bg-muted/60 text-muted-foreground",
        primary: "border-primary/40 bg-primary/12 text-primary",
        works: "border-works/35 bg-works/12 text-works",
        test: "border-test/40 bg-test/12 text-test",
        emulated: "border-emulated/35 bg-emulated/12 text-emulated",
        putback: "border-putback/35 bg-putback/10 text-putback",
        unknown: "border-unknown/40 bg-unknown/12 text-unknown",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

export function Badge({ className, tone, ...props }: React.ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
