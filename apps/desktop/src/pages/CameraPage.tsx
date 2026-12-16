// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { useState } from "react";
import { Camera, ChevronRight, HardDrive, LoaderCircle, Plug, RefreshCw, Usb, Zap } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/controls";
import { Select, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/navigation";
import { DemoBanner, Kv, PageHeader, SectionTitle } from "@/components/shell/bits";
import { Checklist } from "@/components/feature/bits";
import { navigate } from "@/lib/router";
import { cn, sleep } from "@/lib/utils";
import { DriverSetup } from "@/components/feature/DriverSetup";
import { ReadCamera } from "@/components/feature/ReadCamera";
import { Troubleshoot } from "@/components/feature/Troubleshoot";
import { driverStatus } from "@/lib/api";
import { lookForCamera, type DriverStatus, usbId } from "@/lib/usb";
import { useApp } from "@/store/app";
import { BODIES, bodyById, menusOf } from "@/lib/bodies";
import { beforeARun } from "@/stubs/patches";

const STATE = {
  none: { title: "No camera connected", text: "Plug the camera in with its dial on stills and USB Connection Mode set to Mass Storage.", ring: "ring-border", dot: "bg-muted-foreground/40" },
  msc: { title: "Found in Mass Storage", text: "Ready: the app switches it to service mode when you apply.", ring: "ring-warn/40", dot: "bg-warn" },
  service: { title: "In service mode", text: "A session is open. Unplugging the cable ends it; the camera keeps what was applied until a cold boot.", ring: "ring-works/40", dot: "bg-works" },
} as const;

/** A camera found in PC Remote mode: it can be asked about itself, not applied to. */
const PTP_STATE = {
  title: "Found in PC Remote",
  text: "The app can read its model and firmware in this mode. To apply, set USB Connection Mode to Mass Storage.",
  ring: "ring-warn/40",
  dot: "bg-warn",
} as const;

/** A camera between its USB modes after a run; the find's own line below says what to do (src/lib/usb.ts). */
const BETWEEN_STATE = {
  title: "Between USB modes",
  text: "After a run the camera shows on USB as another device for a while. Nothing can be sent to it until it is back in Mass Storage.",
  ring: "ring-warn/40",
  dot: "bg-warn",
} as const;

export function CameraPage() {
  const { bodyId, firmware, connection, setBody, setConnection, appInfo, lastFind } = useApp();
  const body = bodyById(bodyId);
  const [detecting, setDetecting] = useState(false);
  const [check, setCheck] = useState<Record<string, boolean>>({});
  const s = lastFind?.camera?.mode === "ptp" ? PTP_STATE : lastFind?.camera?.mode === "between" ? BETWEEN_STATE : STATE[connection];

  const [driver, setDriver] = useState<DriverStatus | { error: string } | null>(null);

  // In the desktop app: the USB device list and the driver list, both read-only. In a browser: the demo cycle.
  const detect = async () => {
    setDetecting(true);
    const out = await lookForCamera();
    if (out) {
      setDriver(await driverStatus());
      setDetecting(false);
      toast(out.problem ? "No camera to use yet" : out.body ? `${out.body.name} found` : "Camera found", { description: out.text });
      return;
    }
    await sleep(900);
    setDetecting(false);
    const next = connection === "none" ? "msc" : connection === "msc" ? "service" : "none";
    setConnection(next);
    toast(next === "none" ? "Camera unplugged (demo)" : `${body.name} found (demo)`, { description: STATE[next].title });
  };

  const os = appInfo?.os === "macos" ? "macos" : appInfo?.os === "linux" ? "linux" : "windows";

  return (
    <>
      <PageHeader
        icon={Camera}
        title="Camera"
        description="Connect your camera over USB. The app recognises the body and firmware, and shows only what the catalogue has for them."
        actions={
          <Button onClick={detect} disabled={detecting}>
            {detecting ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}
            {detecting ? "Looking…" : "Detect camera"}
          </Button>
        }
      />
      <DemoBanner page="camera" />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1.35fr_1fr]">
        <Card className="overflow-hidden">
          <div className="relative flex items-center gap-5 border-b bg-gradient-to-br from-primary/[0.08] to-transparent px-6 py-6">
            <div className={cn("relative flex size-16 items-center justify-center rounded-2xl border bg-card ring-4", s.ring)}>
              <Camera className="size-7 text-foreground/80" />
              <span className={cn("absolute -right-1 -bottom-1 size-4 rounded-full ring-4 ring-card", s.dot)} />
            </div>
            <div className="min-w-0">
              <div className="text-[12px] font-medium uppercase tracking-[0.12em] text-muted-foreground">{s.title}</div>
              <div className="mt-0.5 text-[22px] font-semibold tracking-[-0.02em]">{body.name}</div>
              <div className="mt-0.5 font-mono text-[12.5px] text-muted-foreground">
                {body.model} · firmware {firmware}
              </div>
            </div>
          </div>
          <CardContent className="pt-4">
            <p className="mb-3 text-[13px] text-muted-foreground">{s.text}</p>
            <ReadCamera className="mb-3" />
            {lastFind ? (
              <>
                <Kv
                  k="USB"
                  v={lastFind.camera ? `${{ msc: "Mass Storage", service: "Service device", ptp: "PC Remote", between: "Between modes" }[lastFind.camera.mode]} (${usbId(lastFind.camera)})` : "—"}
                  mono={!!lastFind.camera}
                />
                <p className={cn("mt-1 mb-2 text-[12.5px]", lastFind.problem ? "text-warn" : "text-muted-foreground")}>{lastFind.text}</p>
                {driver && (
                  <>
                    <Separator />
                    <Kv
                      k="Camera driver"
                      v={
                        "error" in driver
                          ? `Couldn't read the driver list: ${driver.error}`
                          : !driver.needed
                            ? "None needed on this system"
                            : driver.installed.length
                              ? `The app's driver is installed (${driver.installed.join(", ")})`
                              : lastFind.camera?.access === "zadig"
                                ? "Zadig's driver, used as it is"
                                : "Not installed"
                      }
                    />
                  </>
                )}
                <DriverSetup
                  className="mt-2"
                  installed={!!driver && !("error" in driver) && driver.installed.length > 0}
                  onChanged={async () => setDriver(await driverStatus())}
                />
              </>
            ) : (
              <Kv k="USB" v={connection === "none" ? "—" : connection === "msc" ? "Mass Storage (054C:0DA5)" : "Service device (054C:0336)"} mono={connection !== "none"} />
            )}
            <Separator />
            <Kv k="Where the work stands" v={body.stage} />
            <Separator />
            <Kv k="Start-up loader" v="Not installed" />
            <Separator />
            <Kv k="Public kit" v={body.repo ? (body.kit ? `${body.repo} · kit ${body.kit}` : body.repo) : "—"} />
            <div className="mt-4 flex flex-wrap gap-2">
              <Button variant="secondary" onClick={() => navigate("patches")}>
                <Zap /> RAM patches
              </Button>
              <Button variant="secondary" onClick={() => navigate("loader")}>
                <HardDrive /> SD loader
              </Button>
              <Button variant="ghost" onClick={() => navigate("support")}>
                What works on this body <ChevronRight />
              </Button>
            </div>
          </CardContent>
        </Card>

        <div className="flex flex-col gap-5">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Choose by hand</CardTitle>
                <CardDescription>Plan patches or build a card bundle without the camera attached.</CardDescription>
              </div>
            </CardHeader>
            <CardContent className="grid grid-cols-[1fr_120px] gap-2.5">
              <Select
                ariaLabel="Camera"
                value={bodyId}
                onValueChange={(v) => setBody(v, bodyById(v).firmware[0])}
                options={BODIES.map((b) => ({ value: b.id, label: `${b.name}  ·  ${b.model}`, hint: b.stage }))}
              />
              <Select ariaLabel="Firmware" value={firmware} onValueChange={(v) => setBody(bodyId, v)} options={body.firmware.map((f) => ({ value: f, label: f }))} />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div>
                <CardTitle>Connecting for the first time</CardTitle>
                <CardDescription>The app takes the camera over from the system's own USB driver.</CardDescription>
              </div>
            </CardHeader>
            <CardContent>
              <Tabs defaultValue={os}>
                <TabsList className="mb-3">
                  <TabsTrigger value="windows">Windows</TabsTrigger>
                  <TabsTrigger value="macos">macOS</TabsTrigger>
                  <TabsTrigger value="linux">Linux</TabsTrigger>
                </TabsList>
                <TabsContent value="windows" className="text-[13px] leading-relaxed text-muted-foreground">
                  A one-time USB driver for <b className="text-foreground/90">Image Transfer (MSC)</b> and the camera's service device. The app sets it up when you
                  ask, and Windows asks your permission once. While it is set up, the camera's card doesn't show as a drive in Mass Storage; “Put Windows' drivers
                  back” undoes it. If you already used Zadig for a kit, that driver works as it is.
                </TabsContent>
                <TabsContent value="macos" className="text-[13px] leading-relaxed text-muted-foreground">
                  Applying asks for your Mac password: only the step that talks to the camera gets admin rights. If macOS blocks the app, use “Open Anyway” in Privacy &amp; Security.
                </TabsContent>
                <TabsContent value="linux" className="text-[13px] leading-relaxed text-muted-foreground">
                  Applying asks for your password (sudo), or install the app's udev rule once so it never has to.
                </TabsContent>
              </Tabs>
            </CardContent>
          </Card>
        </div>
      </div>

      <div className="mt-7 grid grid-cols-1 gap-5 lg:grid-cols-[1fr_1fr]">
        <div>
          <SectionTitle>Before a live run</SectionTitle>
          <Checklist items={beforeARun(undefined, firmware, menusOf(body))} value={check} onChange={setCheck} />
        </div>
        <div>
          <SectionTitle aside={<span className="text-[12px] text-muted-foreground">{BODIES.length} bodies</span>}>In this catalogue</SectionTitle>
          <div className="grid max-h-[262px] grid-cols-2 gap-1.5 overflow-y-auto pr-1">
            {BODIES.map((b) => (
              <button type="button"
                key={b.id}
                onClick={() => setBody(b.id, b.firmware[0])}
                className={cn(
                  "flex items-center gap-2.5 rounded-lg border bg-card/60 px-3 py-2 text-left outline-none transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring/50",
                  b.id === bodyId && "lantern-glow bg-card",
                )}
              >
                {b.id === bodyId ? <Plug className="size-4 text-primary" /> : <Usb className="size-4 text-muted-foreground" />}
                <div className="min-w-0">
                  <div className="truncate text-[13px] font-medium">{b.name}</div>
                  <div className="truncate text-[11.5px] text-muted-foreground">{b.firmware.join(" / ")} · {b.stage}</div>
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>

      <Troubleshoot className="mt-7" />
    </>
  );
}
