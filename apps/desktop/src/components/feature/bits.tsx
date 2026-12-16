// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import * as React from "react";
import { Copy } from "lucide-react";
import { toast } from "sonner";
import { Checkbox, Label, Switch } from "@/components/ui/controls";
import { Tooltip } from "@/components/ui/overlays";
import { StatusBadge } from "@/components/shell/bits";
import { onWindowFileDrop } from "@/lib/api";
import { cn, groupHex } from "@/lib/utils";
import { keyGlyph } from "@/stubs/library";
import type { Status } from "@/stubs/types";

/** A key id or other hex id: grouped, copyable, with a colour glyph for quick comparison. */
export function HexId({ value, glyph = true, className }: { value: string; glyph?: boolean; className?: string }) {
  const hex = /^[0-9a-f]+$/i.test(value);
  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      {glyph && hex && (
        <span className="inline-flex overflow-hidden rounded-[3px] ring-1 ring-border">
          {keyGlyph(value).map((c, i) => (
            <span key={i} className="h-3 w-1.5" style={{ background: c }} />
          ))}
        </span>
      )}
      <span className="selectable font-mono text-[12px] tracking-tight text-foreground/90">{hex ? groupHex(value) : value}</span>
      {hex && (
        <Tooltip content="Copy">
          <button type="button"
            aria-label="Copy"
            onClick={() => (navigator.clipboard?.writeText(value), toast("Copied", { description: groupHex(value) }))}
            className="rounded p-0.5 text-muted-foreground opacity-60 outline-none hover:bg-accent hover:opacity-100"
          >
            <Copy className="size-3.5" />
          </button>
        </Tooltip>
      )}
    </span>
  );
}

/** A labelled switch row with a description and optional status. */
export function ToggleRow({
  id,
  label,
  description,
  checked,
  onCheckedChange,
  status,
  disabled,
  kind = "switch",
}: {
  id: string;
  label: React.ReactNode;
  description?: React.ReactNode;
  checked: boolean;
  onCheckedChange: (v: boolean) => void;
  status?: Status;
  disabled?: boolean;
  kind?: "switch" | "checkbox";
}) {
  return (
    <div className={cn("flex items-start justify-between gap-4 py-2.5", disabled && "opacity-55")}>
      <div className="flex min-w-0 items-start gap-3">
        {kind === "checkbox" && <Checkbox id={id} checked={checked} onCheckedChange={(v) => onCheckedChange(v === true)} disabled={disabled} className="mt-0.5" />}
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Label htmlFor={id}>{label}</Label>
            {status && <StatusBadge status={status} />}
          </div>
          {description && <p className="mt-1 text-[12.5px] leading-relaxed text-muted-foreground">{description}</p>}
        </div>
      </div>
      {kind === "switch" && <Switch id={id} checked={checked} onCheckedChange={onCheckedChange} disabled={disabled} className="mt-0.5" />}
    </div>
  );
}

/**
 * Big drop zone used for bundles, keys, UF2 files and catalogue files. A click opens the file picker (onPick with no
 * argument); a dropped file is used as it is (onPick with its path, or its name in a browser preview).
 */
export function DropZone({
  icon: Icon,
  title,
  hint,
  onPick,
  children,
}: {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  hint: string;
  onPick: (dropped?: string) => void;
  children?: React.ReactNode;
}) {
  const [over, setOver] = React.useState(false);
  const ref = React.useRef<HTMLButtonElement>(null);
  const pick = React.useRef(onPick);
  pick.current = onPick;

  // In the desktop app the window receives dropped files, not the page: use the one dropped over this zone.
  React.useEffect(() => {
    let stop = () => {};
    let gone = false;
    void onWindowFileDrop((paths, x, y) => {
      const r = ref.current?.getBoundingClientRect();
      if (r && paths[0] && x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) pick.current(paths[0]);
    }).then((off) => {
      if (gone) off();
      else stop = off;
    });
    return () => {
      gone = true;
      stop();
    };
  }, []);

  return (
    <button type="button"
      ref={ref}
      onClick={() => onPick()}
      onDragOver={(e) => (e.preventDefault(), setOver(true))}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const file = e.dataTransfer.files[0];
        if (file) onPick(file.name);
      }}
      className={cn(
        "group flex w-full flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed px-6 py-8 text-center outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring/50",
        over ? "border-primary bg-primary/[0.07]" : "border-border hover:border-primary/50 hover:bg-accent/40",
      )}
    >
      <span className="flex size-11 items-center justify-center rounded-xl border bg-card text-primary transition-transform group-hover:-translate-y-0.5">
        <Icon className="size-5" />
      </span>
      <span className="text-[14px] font-medium">{title}</span>
      <span className="text-[12.5px] text-muted-foreground">{hint}</span>
      {children}
    </button>
  );
}

/** A numbered checklist the user ticks before a live run. */
export function Checklist({
  items,
  value,
  onChange,
}: {
  items: { id: string; label: string; detail?: string }[];
  value: Record<string, boolean>;
  onChange: (v: Record<string, boolean>) => void;
}) {
  return (
    <div className="divide-y rounded-lg border bg-background/40">
      {items.map((it, i) => (
        <label key={it.id} className="flex cursor-default items-start gap-3 px-3.5 py-2.5">
          <Checkbox checked={!!value[it.id]} onCheckedChange={(v) => onChange({ ...value, [it.id]: v === true })} className="mt-0.5" />
          <div className="min-w-0">
            <div className={cn("text-[13px] font-medium", value[it.id] && "text-muted-foreground line-through decoration-muted-foreground/40")}>
              <span className="mr-1.5 text-muted-foreground tabular">{i + 1}.</span>
              {it.label}
            </div>
            {it.detail && <div className="mt-0.5 text-[12.5px] text-muted-foreground">{it.detail}</div>}
          </div>
        </label>
      ))}
    </div>
  );
}
