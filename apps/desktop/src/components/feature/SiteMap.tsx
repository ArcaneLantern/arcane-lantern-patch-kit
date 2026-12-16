// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Where each change goes: one row per camera and firmware, the file drawn to scale, a zoomed strip aligned on the first
// write, and a table of the places every camera shares. Plain SVG, no library. The table is also the drawing's text form.

import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Card } from "@/components/ui/card";
import { StatusBadge } from "@/components/shell/bits";
import { cn } from "@/lib/utils";
import {
  type SiteBadge,
  type SiteOp,
  type SiteRow,
  allOps,
  describe,
  fileFraction,
  fmtBytes,
  fmtOff,
  hex,
  opByLabel,
  opLength,
  otherOps,
  sharedLabels,
  type Window,
  zoomWindow,
} from "@/lib/sites";

const FILL: Record<SiteBadge, string> = { works: "var(--works)", test: "var(--test)", emulated: "var(--emulated)" };

function copy(o: SiteOp) {
  void navigator.clipboard?.writeText(o.addr);
  toast("Address copied", { description: describe(o) });
}

/** A mark that can be focused, hovered and clicked: it shows what the place is and copies its address. */
function Mark({ o, x, w, y, h, fill, onShow }: { o: SiteOp; x: number; w: number; y: number; h: number; fill: string; onShow: (o: SiteOp | null) => void }) {
  return (
    // biome-ignore lint/a11y/useSemanticElements: an SVG mark cannot be a <button>; it takes the button role and keys instead.
    <g
      role="button"
      tabIndex={0}
      aria-label={describe(o)}
      className="cursor-pointer outline-none [&:focus-visible>rect]:stroke-[var(--ring)] [&:focus-visible>rect]:stroke-[3px]"
      onMouseEnter={() => onShow(o)}
      onMouseLeave={() => onShow(null)}
      onFocus={() => onShow(o)}
      onBlur={() => onShow(null)}
      onClick={() => copy(o)}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          copy(o);
        }
      }}
    >
      <title>{describe(o)}</title>
      <rect x={x} y={y} width={w} height={h} rx={1} fill={fill} vectorEffect="non-scaling-stroke" />
    </g>
  );
}

const W = 1000;

function WholeFile({ row, onShow }: { row: SiteRow; onShow: (o: SiteOp | null) => void }) {
  const ops = allOps(row.feature);
  const file = ops.find((o) => o.op === "write")?.file ?? ops[0]?.file ?? "";
  const size = row.camera.files[file] ?? 0;
  return (
    <div>
      <svg viewBox={`0 0 ${W} 12`} preserveAspectRatio="none" className="block h-3 w-full" role="img" aria-label={`${file}, ${fmtBytes(size)}, with the places this change touches`}>
        <rect x={0} y={3} width={W} height={6} rx={3} className="fill-muted" />
        {ops
          .filter((o) => o.file === file)
          .map((o, i) => (
            // One feature's modules may check the same place (an NTSC and a PAL module): the place's number keeps keys apart.
            <Mark key={`${i}${o.op}${o.addr}`} o={o} x={fileFraction(o, row.camera.files) * W - 1.5} w={3} y={0} h={12} fill={o.op === "write" ? FILL[row.feature.badge] : "var(--muted-foreground)"} onShow={onShow} />
          ))}
      </svg>
      <div className="mt-0.5 flex justify-between font-mono text-[10.5px] text-muted-foreground">
        <span>{file} · 0</span>
        <span>{fmtBytes(size)}</span>
      </div>
    </div>
  );
}

function Zoom({ row, win, onShow }: { row: SiteRow; win: Window; onShow: (o: SiteOp | null) => void }) {
  const span = win.to - win.from + 1;
  const x = (off: number) => ((off - win.from) / span) * W;
  const ops = allOps(row.feature);
  const near = ops.filter((o) => o.off >= win.from && o.off <= win.to);
  const before = ops.filter((o) => o.off < win.from);
  const after = ops.filter((o) => o.off > win.to);
  // The places outside the strip, named: "file header" at the start of the file, others with their distance.
  const far = (list: SiteOp[]) =>
    list
      .slice()
      .sort((p, q) => Math.abs(p.off) - Math.abs(q.off))
      .map((o) => (o.label === "file header" ? "file header" : `${o.label} ${fmtOff(o.off)}`))
      .join(", ");
  return (
    <div>
      <svg viewBox={`0 0 ${W} 28`} preserveAspectRatio="none" className="block h-7 w-full" role="img" aria-label="The places near the first write, drawn to scale">
        <rect x={0} y={12} width={W} height={4} className="fill-muted" />
        <line x1={x(0)} x2={x(0)} y1={0} y2={28} stroke="var(--muted-foreground)" strokeDasharray="2 2" vectorEffect="non-scaling-stroke" />
        {near.map((o, i) => {
          const w = Math.max(4, (opLength(o) / span) * W);
          return o.op === "write" ? (
            <Mark key={`${i}${o.op}${o.addr}`} o={o} x={x(o.off)} w={w} y={2} h={24} fill={FILL[row.feature.badge]} onShow={onShow} />
          ) : (
            <Mark key={`${i}${o.op}${o.addr}`} o={o} x={x(o.off)} w={w} y={8} h={12} fill="var(--muted-foreground)" onShow={onShow} />
          );
        })}
      </svg>
      <div className="mt-0.5 flex justify-between gap-2 font-mono text-[10.5px] text-muted-foreground">
        <span>{before.length ? `← ${far(before)}` : fmtOff(win.from)}</span>
        <span>first write {row.feature.modules[0]?.anchor}</span>
        <span>{after.length ? `${far(after)} →` : fmtOff(win.to)}</span>
      </div>
    </div>
  );
}

/** `refModel`: the camera the table compares against (the one selected in the app), else the first row. */
export function SiteMap({ rows, shape, refModel }: { rows: SiteRow[]; shape: number[] | null; refModel?: string }) {
  const win = useMemo(() => zoomWindow(rows), [rows]);
  const shared = useMemo(() => sharedLabels(rows), [rows]);
  const [shown, setShown] = useState<{ key: string; o: SiteOp } | null>(null);
  const ref = rows.find((r) => r.camera.model === refModel) ?? rows[0];

  return (
    <div className="flex flex-col gap-4">
      <Card className="divide-y">
        {rows.map((r) => {
          const key = `${r.camera.model}@${r.camera.firmware}`;
          const show = (o: SiteOp | null) => setShown(o ? { key, o } : (s) => (s?.key === key ? null : s));
          return (
            <div key={key} className="grid grid-cols-1 gap-x-5 gap-y-2 px-5 py-4 md:grid-cols-[200px_minmax(0,1fr)]">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{r.camera.name}</span>
                  <StatusBadge status={r.feature.badge} />
                </div>
                <div className="font-mono text-[11px] text-muted-foreground">
                  {r.camera.model} · {r.camera.firmware} · {r.feature.design}
                </div>
                <p className="mt-1 text-[11.5px] leading-snug text-muted-foreground">{r.feature.result}</p>
              </div>
              <div className="flex min-w-0 flex-col gap-2.5">
                <WholeFile row={r} onShow={show} />
                <Zoom row={r} win={win} onShow={show} />
                <p aria-live="polite" className={cn("min-h-[1.25rem] font-mono text-[11.5px]", shown?.key === key ? "text-foreground" : "text-muted-foreground/60")}>
                  {shown?.key === key ? describe(shown.o) : "Point at a mark, or tab to it, to see the place. Click copies its address."}
                </p>
              </div>
            </div>
          );
        })}
      </Card>

      <div className="flex flex-wrap items-center gap-4 text-[11.5px] text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-3 w-1.5 rounded-sm bg-works" /> a write (coloured by how far it has got)
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2 w-1.5 rounded-sm bg-muted-foreground" /> a guard: bytes checked before anything is written
        </span>
        <span>Dashed line: the first write, where every row is lined up.</span>
        {shape && <span>Writes at {shape.map(fmtOff).join(", ")} on every camera.</span>}
      </div>

      {ref && (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-[12.5px]">
              <caption className="sr-only">Each shared place, per camera: its address and its offset from the first write.</caption>
              <thead>
                <tr className="border-b bg-muted/40 text-left text-[11.5px] text-muted-foreground">
                  <th className="px-4 py-2.5 font-medium">Place</th>
                  {rows.map((r) => (
                    <th key={r.camera.model + r.camera.firmware} className="px-3 py-2.5 font-medium">
                      {r.camera.name} <span className="font-mono font-normal">{r.camera.firmware}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y">
                {shared.map((label) => {
                  const refOp = opByLabel(ref.feature, label);
                  return (
                    <tr key={label}>
                      <td className="px-4 py-2 font-medium">{label}</td>
                      {rows.map((r) => {
                        const o = opByLabel(r.feature, label);
                        if (!o) return <td key={r.camera.model} className="px-3 py-2 text-muted-foreground/50">—</td>;
                        const same = refOp && o.off === refOp.off && label !== "file header";
                        const delta = refOp && r !== ref ? Number.parseInt(o.addr, 16) - Number.parseInt(refOp.addr, 16) : null;
                        return (
                          <td key={r.camera.model + r.camera.firmware} className="px-3 py-2 font-mono">
                            <button type="button" className="hover:underline" onClick={() => copy(o)} aria-label={`Copy ${describe(o)}`}>
                              {o.addr}
                            </button>
                            <div className="text-[10.5px] text-muted-foreground">
                              {label === "file header" ? "start of file" : fmtOff(o.off)}
                              {same && r !== ref && <span className="ml-1.5 text-works">same</span>}
                              {delta !== null && delta !== 0 && <span className="ml-1.5">({delta > 0 ? "+" : "−"}{hex(Math.abs(delta))} vs {ref.camera.name})</span>}
                            </div>
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
                <tr>
                  <td className="px-4 py-2 align-top font-medium">other guards</td>
                  {rows.map((r) => (
                    <td key={r.camera.model + r.camera.firmware} className="px-3 py-2 align-top font-mono text-[11.5px]">
                      {otherOps(rows, r.feature).length
                        ? otherOps(rows, r.feature).map((o, i) => (
                            <div key={`${i}${o.addr}`}>
                              <button type="button" className="hover:underline" onClick={() => copy(o)} aria-label={`Copy ${describe(o)}`}>
                                {o.addr}
                              </button>{" "}
                              <span className="text-[10.5px] text-muted-foreground">{/^guard \d+$/.test(o.label) ? fmtOff(o.off) : `${o.label} ${fmtOff(o.off)}`}</span>
                            </div>
                          ))
                        : <span className="text-muted-foreground/50">—</span>}
                    </td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
