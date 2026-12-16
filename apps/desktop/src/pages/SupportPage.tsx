// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { useEffect, useMemo, useState } from "react";
import { BookCheck, LayoutGrid, MapPin, MessageSquareText, Search, Table2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/controls";
import { Segmented, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/navigation";
import { DemoBanner, Note, PageHeader, StatusBadge, StatusDot } from "@/components/shell/bits";
import { SiteMap } from "@/components/feature/SiteMap";
import { useRoute } from "@/lib/router";
import { SITES, rowsFor, sameShape } from "@/lib/sites";
import { catalogueRows, cellText, type Catalogue, useCatalogue } from "@/lib/catalogue";
import { Tooltip } from "@/components/ui/overlays";
import { cn } from "@/lib/utils";
import { useApp } from "@/store/app";
import { openFeedback } from "@/store/report";
import { BODIES, PLAN_COLUMNS, planOf } from "@/lib/bodies";
import type { Status } from "@/stubs/types";

/** Where each catalogue change goes, camera by camera: real addresses read from each firmware by the feature's recipe. */
function SitesTab({ refModel }: { refModel?: string }) {
  const features = useMemo(() => {
    const data = SITES;
    return data ? data.features.filter((f) => rowsFor(data, f.id).length) : [];
  }, []);
  const [feature, setFeature] = useState(features[0]?.id ?? "");
  const rows = useMemo(() => (SITES && feature ? rowsFor(SITES, feature) : []), [feature]);
  const shape = useMemo(() => sameShape(rows), [rows]);
  if (!SITES)
    return (
      <Note tone="info" title="The site map is not made yet">
        It is made from the catalogue. In apps/desktop run <span className="font-mono">npm run catalogue</span> (it needs Python 3.11 or later), then reload.
      </Note>
    );
  const f = SITES.features.find((x) => x.id === feature);
  // A change that writes only memory filled at each start (the coprocessor's, the av-cam image) has no place in a file to draw.
  const inFiles = rows.some((r) => r.feature.modules.length);
  return (
    <div className="flex flex-col gap-4">
      <p className="text-[13px] leading-relaxed text-muted-foreground">
        Real addresses, read from each camera's own firmware by the catalogue. Every write is guarded: the bytes around it are checked first, and nothing is
        written if they differ. Only changes in the catalogue are shown; more appear as they move in.
      </p>
      {features.length > 1 && (
        <Segmented value={feature} onValueChange={setFeature} options={features.map((x) => ({ value: x.id, label: x.name }))} />
      )}
      {f && (
        <div>
          <div className="text-[15px] font-semibold">{f.name}</div>
          <p className="text-[13px] text-muted-foreground">
            {f.summary}{" "}
            {inFiles && rows.length > 1 && (shape ? `On all ${rows.length} cameras the writes sit the same way, so the drawing lines up.` : "The writes sit differently from camera to camera.")}
          </p>
        </div>
      )}
      {inFiles ? (
        <SiteMap rows={rows} shape={rows.length > 1 ? shape : null} refModel={refModel} />
      ) : (
        <>
          <Note tone="info" title="Nothing to draw">
            This change writes only memory the camera fills again at each start (the coprocessor's or the av-cam processor's), not the camera application's files, so it has no place in
            a file to show. Its records are in the catalogue, camera by camera.
          </Note>
          <Card className="divide-y">
            {rows.map((r) => (
              <div key={`${r.camera.model}@${r.camera.firmware}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-5 py-3">
                <span className="font-medium">{r.camera.name}</span>
                <StatusBadge status={r.feature.badge} />
                <span className="font-mono text-[11px] text-muted-foreground">
                  {r.camera.model} · {r.camera.firmware} · {r.feature.design}
                </span>
                <span className="basis-full text-[11.5px] text-muted-foreground">{r.feature.result}</span>
              </div>
            ))}
          </Card>
        </>
      )}
    </div>
  );
}

/** The catalogue the app ships, as it is: every body and firmware it has, each feature's status from its run records. */
function CatalogueTab({ cat, bodyModel }: { cat: Catalogue | null | undefined; bodyModel?: string }) {
  if (cat === undefined) return null;
  if (!cat)
    return (
      <Note tone="info" title="The catalogue file is not made yet">
        In apps/desktop run <span className="font-mono">npm run catalogue</span> (it needs Python 3.11 or later), then reload.
      </Note>
    );
  const rows = catalogueRows(cat);
  const features = cat.features.filter((f) => rows.some((r) => r.firmware.features[f.id]));
  return (
    <div className="flex flex-col gap-3">
      <p className="text-[13px] leading-relaxed text-muted-foreground">
        The catalogue this app ships ({cat.cameras.length} cameras, {cat.features.length} features, content <span className="font-mono">{cat.content}</span>). A status comes only
        from run records: <b className="font-medium text-foreground/90">works</b> is a camera run that worked, <b className="font-medium text-foreground/90">emulated</b> passed
        the emulator and has not run on a camera, <b className="font-medium text-foreground/90">test</b> has not worked on a camera yet. Point at a cell for its runs. More bodies and
        features appear as they move in.
      </p>
      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[980px] text-[13px]">
            <thead>
              <tr className="border-b bg-muted/40">
                <th className="sticky left-0 z-10 bg-muted/40 px-4 py-3 text-left text-[11.5px] font-medium uppercase tracking-wider text-muted-foreground backdrop-blur">Camera</th>
                {features.map((f) => (
                  <th key={f.id} className="px-3 py-3 text-left text-[11.5px] font-medium text-muted-foreground">
                    {f.name}
                  </th>
                ))}
                <th className="px-3 py-3 text-left text-[11.5px] font-medium text-muted-foreground">Start-up loader</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {rows.map(({ camera, firmware }) => (
                <tr key={`${camera.model}@${firmware.firmware}`} className={cn(camera.model === bodyModel && "bg-primary/[0.06]")}>
                  <td className="sticky left-0 z-10 bg-card px-4 py-2.5">
                    <div className="font-medium">{camera.name}</div>
                    <div className="font-mono text-[11px] text-muted-foreground">
                      {camera.model} · {firmware.firmware}
                    </div>
                  </td>
                  {features.map((f) => {
                    const cell = firmware.features[f.id];
                    return (
                      <td key={f.id} className="px-3 py-2.5">
                        {cell ? (
                          <Tooltip content={<span className="whitespace-pre-line">{cellText(cell)}</span>}>
                            <span className="inline-flex cursor-help">
                              <StatusDot status={cell.status} />
                            </span>
                          </Tooltip>
                        ) : (
                          <StatusDot status="none" />
                        )}
                      </td>
                    );
                  })}
                  <td className="px-3 py-2.5 text-[12.5px] text-muted-foreground">
                    {firmware.loader ? (firmware.loader.installable ? "RAM try and install" : "RAM try") : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

export function SupportPage() {
  const { params } = useRoute();
  const wanted = params.get("tab");
  const [tab, setTab] = useState(wanted ?? "catalogue");
  const cat = useCatalogue();
  // A jump from the command palette lands on its tab even when this screen is already open.
  useEffect(() => {
    if (wanted) setTab(wanted);
  }, [wanted]);
  const { bodyId, setBody } = useApp();
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("all");

  const rows = useMemo(
    () =>
      BODIES.filter((b) => `${b.name} ${b.model} ${b.firmware.join(" ")}`.toLowerCase().includes(q.toLowerCase())).filter((b) => {
        const cells = Object.values(b.plans);
        if (filter === "works") return cells.includes("works");
        if (filter === "progress") return !cells.includes("works");
        return true;
      }),
    [q, filter],
  );

  const lines = ["Alpha", "Cinema Line", "ZV"] as const;

  return (
    <>
      <PageHeader
        icon={LayoutGrid}
        title="Support matrix"
        description="Which feature works on which camera and firmware. The Catalogue tab is the catalogue this app ships, so it matches what the app offers; the Plans tab shows where each body's public kit stands."
        actions={
          <Button variant="outline" onClick={() => openFeedback("test")}>
            <MessageSquareText /> Report a test result or idea
          </Button>
        }
      />
      <DemoBanner page="support" />

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList className="mb-5">
          <TabsTrigger value="catalogue">
            <BookCheck /> Catalogue
          </TabsTrigger>
          <TabsTrigger value="cameras">
            <Table2 /> Plans
          </TabsTrigger>
          <TabsTrigger value="sites">
            <MapPin /> Where it changes
          </TabsTrigger>
        </TabsList>
        <TabsContent value="catalogue">
          <CatalogueTab cat={cat} bodyModel={BODIES.find((b) => b.id === bodyId)?.model} />
        </TabsContent>
        <TabsContent value="sites">
          <SitesTab refModel={BODIES.find((b) => b.id === bodyId)?.model} />
        </TabsContent>
        <TabsContent value="cameras">
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative w-64">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input placeholder="Filter bodies" value={q} onChange={(e) => setQ(e.target.value)} className="pl-9" />
        </div>
        <Segmented
          value={filter}
          onValueChange={setFilter}
          options={[
            { value: "all", label: "All bodies" },
            { value: "works", label: "Something works" },
            { value: "progress", label: "In progress" },
          ]}
        />
        <div className="ml-auto flex flex-wrap items-center gap-4">
          {(["works", "test", "emulated", "planned"] as Status[]).map((s) => (
            <StatusDot key={s} status={s} />
          ))}
        </div>
      </div>

      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[980px] text-[13px]">
            <thead>
              <tr className="border-b bg-muted/40">
                <th className="sticky left-0 z-10 bg-muted/40 px-4 py-3 text-left text-[11.5px] font-medium uppercase tracking-wider text-muted-foreground backdrop-blur">Camera</th>
                {PLAN_COLUMNS.map((f) => (
                  <th key={f.id} className="px-3 py-3 text-left text-[11.5px] font-medium text-muted-foreground">
                    {f.label}
                  </th>
                ))}
              </tr>
            </thead>
            {lines.map((line) => {
              const group = rows.filter((b) => b.line === line);
              if (!group.length) return null;
              return (
                <tbody key={line} className="divide-y border-b last:border-b-0">
                  <tr>
                    <td colSpan={PLAN_COLUMNS.length + 1} className="bg-background/40 px-4 py-1.5 text-[10.5px] font-semibold uppercase tracking-[0.14em] text-muted-foreground/80">
                      {line}
                    </td>
                  </tr>
                  {group.map((b) => (
                    <tr
                      key={b.id}
                      onClick={() => setBody(b.id, b.firmware[0])}
                      className={cn("cursor-default transition-colors hover:bg-accent/40", b.id === bodyId && "bg-primary/[0.06]")}
                    >
                      <td className={cn("sticky left-0 z-10 bg-card px-4 py-2.5", b.id === bodyId && "bg-[color-mix(in_srgb,var(--primary)_6%,var(--card))]")}>
                        <div className="flex items-center gap-2 font-medium">
                          {b.id === bodyId && <span className="size-1.5 rounded-full bg-primary shadow-[0_0_8px_var(--primary)]" />}
                          {b.name}
                        </div>
                        <div className="font-mono text-[11px] text-muted-foreground">
                          {b.model} · {b.firmware.join(" / ")}
                        </div>
                      </td>
                      {PLAN_COLUMNS.map((f) => (
                        <td key={f.id} className="px-3 py-2.5">
                          <StatusDot status={planOf(b, f.id)} />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              );
            })}
          </table>
        </div>
      </Card>
      <p className="mt-3 text-[12px] text-muted-foreground">Click a camera to select it. “—” means not available for that body yet.</p>
        </TabsContent>
      </Tabs>
    </>
  );
}
