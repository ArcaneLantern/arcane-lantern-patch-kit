// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Pieces shared by the Extensions screen and the card builder's extension list.

import { Aperture, Clapperboard, MonitorSmartphone, Palette, Puzzle, ShieldCheck, SlidersHorizontal, type LucideIcon } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/controls";
import { Segmented, Select } from "@/components/ui/navigation";
import { Tooltip } from "@/components/ui/overlays";
import { cn } from "@/lib/utils";
import { TRUST_LABEL, type ExtCategory, type ExtOption, type Extension, type SlotUse } from "@/stubs/extensions";

export const CATEGORY_ICON: Record<ExtCategory, LucideIcon> = {
  look: Palette,
  display: MonitorSmartphone,
  menu: SlidersHorizontal,
  recording: Clapperboard,
  sensor: Aperture,
  other: Puzzle,
};

export function TrustBadge({ ext }: { ext: Extension }) {
  const t = TRUST_LABEL[ext.trust];
  return (
    <Tooltip content={t.tip}>
      <Badge tone={t.tone}>
        <ShieldCheck /> {t.label}
      </Badge>
    </Tooltip>
  );
}

/** An extension's options, drawn from its manifest: the same menus on every screen that uses it. */
export function ExtOptions({
  options,
  values,
  onChange,
  compact,
}: {
  options: ExtOption[];
  values: Record<string, string | boolean>;
  onChange: (id: string, v: string | boolean) => void;
  compact?: boolean;
}) {
  if (!options.length) return <p className="text-[12.5px] text-muted-foreground">No options.</p>;
  return (
    <div className={cn("grid gap-3", compact ? "grid-cols-1 sm:grid-cols-2" : "grid-cols-1")}>
      {options.map((o) => {
        const v = values[o.id] ?? o.default;
        return (
          <div key={o.id} className="space-y-1.5">
            <div className="text-[12px] font-medium text-foreground/85">{o.label}</div>
            {o.type === "switch" ? (
              <div className="flex h-9 items-center gap-2.5">
                <Switch checked={v === true} onCheckedChange={(x) => onChange(o.id, x)} />
                <span className="text-[12.5px] text-muted-foreground">{v ? "On" : "Off"}</span>
              </div>
            ) : (o.choices?.length ?? 0) <= 3 && !compact ? (
              <Segmented value={String(v)} onValueChange={(x) => onChange(o.id, x)} options={(o.choices ?? []).map((c) => ({ value: c.id, label: c.label }))} />
            ) : (
              <Select value={String(v)} onValueChange={(x) => onChange(o.id, x)} options={(o.choices ?? []).map((c) => ({ value: c.id, label: c.label, hint: c.help }))} />
            )}
            {o.help && !compact && <p className="text-[11.5px] text-muted-foreground">{o.help}</p>}
          </div>
        );
      })}
    </div>
  );
}

/** 12288 -> "12 KiB", 14739 -> "14.4 KiB". */
export const kib = (n: number) => {
  const k = n / 1024;
  return `${Number.isInteger(k) ? k : k.toFixed(1)} KiB`;
};

export const sumUses = (list: SlotUse[]): SlotUse => list.reduce((a, u) => ({ code: a.code + u.code, data: a.data + u.data }), { code: 0, data: 0 });

/** { code: 32768, data: 4096 } -> "code 32 KiB + data 4 KiB"; nothing -> "no slot room". */
export const usesText = (u: SlotUse) =>
  [u.code > 0 && `code ${kib(u.code)}`, u.data > 0 && `data ${kib(u.data)}`].filter(Boolean).join(" + ") || "no slot room";

/** Where an extension may go, in words. */
export const routesText = (e: Extension) =>
  e.routes.includes("card") && e.routes.includes("ram") ? "On the card, or tried in RAM first" : e.routes.includes("card") ? "On the card only" : "Tried in RAM only";

/** One of the loader's slots: what the kit's own modules take, what the extensions take, and what is left. */
export function SlotBar({ label, size, kit, ext }: { label: string; size: number; kit: number; ext: number }) {
  const used = kit + ext;
  const over = used > size;
  const w = (n: number) => `${(Math.max(0, n) / Math.max(size, used)) * 100}%`;
  return (
    <div className="min-w-0">
      <div className="mb-1.5 flex items-baseline justify-between gap-2 text-[12px]">
        <span className="whitespace-nowrap font-medium text-foreground/85">{label}</span>
        <span className={cn("text-right tabular", over ? "font-medium text-unknown" : "text-muted-foreground")}>
          {over ? `${kib(used - size)} too much` : `${kib(size - used)} free`} of {kib(size)}
        </span>
      </div>
      {/* biome-ignore lint/a11y/useSemanticElements: a two-part bar (kit, then extensions), which a <meter> cannot draw */}
      <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={size} aria-valuenow={used} className="flex h-2 overflow-hidden rounded-full bg-muted">
        <div className="bg-muted-foreground/45" style={{ width: w(kit) }} />
        <div className={over ? "bg-unknown" : "bg-primary"} style={{ width: w(ext) }} />
      </div>
      <div className="mt-1 text-[11px] text-muted-foreground tabular">
        {kit > 0 && `kit ${kib(kit)} · `}extensions {kib(ext)}
      </div>
    </div>
  );
}

/** Both slots of one camera side by side. */
export function SlotUsePanel({ sizes, kit, ext }: { sizes: SlotUse; kit: SlotUse; ext: SlotUse }) {
  return (
    <div className="@container">
      <div className="grid grid-cols-1 gap-4 @md:grid-cols-2">
        <SlotBar label="Code slot" size={sizes.code} kit={kit.code} ext={ext.code} />
        <SlotBar label="Data slot" size={sizes.data} kit={kit.data} ext={ext.data} />
      </div>
    </div>
  );
}
