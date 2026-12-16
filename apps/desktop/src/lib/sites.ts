// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The site map's data: every guard and write of every catalogue feature, per camera and firmware. It is made from the
// catalogue by `npm run catalogue` (catalogue/tools/catalogue.py sites) into src/generated/sites.json, which is not
// committed. Without that file the map is empty and says how to make it; the app still builds.

export type SiteBadge = "works" | "test" | "emulated";

export interface SiteOp {
  op: "guard" | "write";
  file: string;
  addr: string;
  /** Bytes from the module's first write (its anchor). */
  off: number;
  /** The recipe input whose address this is, "file header", or "guard n" / "write n" (n = its place in the op list). */
  label: string;
  bytes?: string;
  old?: string;
  new?: string;
}

export interface SiteModule {
  name: string;
  anchor: string;
  ops: SiteOp[];
}

export interface SiteRun {
  date: string;
  on: "camera" | "emulator";
  route: string | null;
  result: string;
  seen: string;
}

export interface SiteFeature {
  design: string;
  /** The camera's feature file, named by the first 16 hex digits of its SHA-256: a report carries it. */
  file?: string;
  badge: SiteBadge;
  extension_status: string;
  /** The support matrix's own words for this camera, route by route. */
  result: string;
  runs: SiteRun[];
  modules: SiteModule[];
}

export interface SiteCamera {
  model: string;
  name: string;
  family: string;
  firmware: string;
  files: Record<string, number>;
  features: Record<string, SiteFeature>;
}

export interface SitesData {
  format: "alsites/1";
  made_by: string;
  features: { id: string; name: string; summary: string; routes: string[] }[];
  cameras: SiteCamera[];
  /** The map's content, named by the first 16 hex digits of the SHA-256 of its JSON: a report carries it. */
  content?: string;
}

const found = import.meta.glob<SitesData>("../generated/sites.json", { eager: true, import: "default" });

/** The generated site map, or null when `npm run catalogue` has not made it. */
export const SITES: SitesData | null = Object.values(found)[0] ?? null;

export interface SiteRow {
  camera: SiteCamera;
  feature: SiteFeature;
}

/** One item of a report before a camera has had its say (lib/report.ts ReportItem, without the outcome). */
export interface SiteItem {
  feature: string;
  design: string | null;
  file: string | null;
}

/**
 * What a report says about each feature a choice uses on this camera and firmware: its design and the camera file the
 * app holds, from the catalogue. A feature the catalogue does not have there is named without them.
 */
export function itemsFor(data: SitesData | null, model: string, firmware: string, features: string[]): SiteItem[] {
  const cam = data?.cameras.find((c) => c.model === model && c.firmware === firmware);
  return features.map((feature) => {
    const f = cam?.features[feature];
    return { feature, design: f?.design ?? null, file: f?.file ?? null };
  });
}

/** The cameras that have this feature, in the catalogue's order. */
export function rowsFor(data: SitesData, featureId: string): SiteRow[] {
  return data.cameras.filter((c) => c.features[featureId]).map((c) => ({ camera: c, feature: c.features[featureId] }));
}

export const allOps = (f: SiteFeature) => f.modules.flatMap((m) => m.ops);

/** Within this many bytes of the first write a place is drawn in the zoomed strip; further ones are pointed at. */
export const NEAR = 0x400;

export interface Window {
  from: number;
  to: number;
}

/** One window for every row, around the first write, so the same change lines up from camera to camera. */
export function zoomWindow(rows: SiteRow[], near = NEAR): Window {
  let from = 0;
  let to = 0;
  for (const r of rows)
    for (const o of allOps(r.feature)) {
      if (Math.abs(o.off) > near) continue;
      from = Math.min(from, o.off);
      to = Math.max(to, o.off + opLength(o) - 1);
    }
  const pad = Math.max(4, Math.round((to - from) * 0.04));
  return { from: from - pad, to: to + pad };
}

/** How many bytes a place covers. */
export const opLength = (o: SiteOp) => Math.max(1, ((o.bytes ?? o.new ?? "").length || 2) / 2);

export const writeOffsets = (f: SiteFeature) => allOps(f).filter((o) => o.op === "write").map((o) => o.off);

/** The writes' offsets from the first write when they are the same on every camera, else null. */
export function sameShape(rows: SiteRow[]): number[] | null {
  if (!rows.length) return null;
  const first = writeOffsets(rows[0].feature).join(",");
  return rows.every((r) => writeOffsets(r.feature).join(",") === first) ? writeOffsets(rows[0].feature) : null;
}

/** Labels every camera has (named inputs, the file header, the writes), in the first camera's order, each once. */
export function sharedLabels(rows: SiteRow[]): string[] {
  if (!rows.length) return [];
  const sets = rows.map((r) => new Set(allOps(r.feature).map((o) => o.label)));
  const labels = allOps(rows[0].feature)
    .map((o) => o.label)
    .filter((l) => !/(^| )guard \d+$/.test(l) && sets.every((s) => s.has(l)));
  return [...new Set(labels)];
}

export const opByLabel = (f: SiteFeature, label: string) => allOps(f).find((o) => o.label === label);

/** The places a camera has that are not shared, for the "other guards" line. */
export function otherOps(rows: SiteRow[], f: SiteFeature): SiteOp[] {
  const shared = new Set(sharedLabels(rows));
  return allOps(f).filter((o) => !shared.has(o.label));
}

export const hex = (n: number) => `0x${n.toString(16)}`;

/** +0x114 / −0x1c (a true minus sign), 0 for the anchor. */
export function fmtOff(n: number): string {
  if (n === 0) return "0";
  return `${n < 0 ? "−" : "+"}0x${Math.abs(n).toString(16)}`;
}

export function fmtBytes(n: number): string {
  if (n >= 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  if (n >= 1024) return `${(n / 1024).toFixed(n >= 10 * 1024 ? 0 : 1)} KB`;
  return `${n} B`;
}

/** Where a place sits in its file, from 0 to 1. */
export const fileFraction = (o: SiteOp, files: Record<string, number>) => {
  const size = files[o.file];
  return size ? Math.min(1, Math.max(0, Number.parseInt(o.addr, 16) / size)) : 0;
};

/** One sentence on what a place is and does. */
export function describe(o: SiteOp): string {
  const what = o.op === "write" ? `${o.old} → ${o.new}` : `checks ${o.bytes}`;
  return `${o.label}: ${o.file} ${o.addr} (${fmtOff(o.off)} from the first write), ${what}`;
}
