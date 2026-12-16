// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { useEffect, useState, type ReactNode } from "react";
import { Battery, BatteryCharging, Cable, Cpu, FileUp, LoaderCircle, Microchip, RefreshCw, SquareTerminal, Zap } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Segmented, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/navigation";
import { DemoBanner, Note, PageHeader, SectionTitle, StatusBadge } from "@/components/shell/bits";
import { DropZone, ToggleRow } from "@/components/feature/bits";
import { ConfirmDialog } from "@/components/feature/ConfirmDialog";
import { cameraRoute, PicoDiagram, type BoardUsb, type CameraCable, type Layout } from "@/pico/PicoDiagram";
import { baseName, pickFile, startRun } from "@/lib/api";
import { useRoute } from "@/lib/router";
import { cn, sleep } from "@/lib/utils";
import { useApp } from "@/store/app";
import { PICO_FIRMWARE, PICO_LEDS, POWER_SOURCES } from "@/stubs/library";
import type { RunStep } from "@/stubs/types";

const FLASH_STEPS: RunStep[] = [
  { id: "1", label: "Write your options into the firmware", detail: "config block" },
  { id: "2", label: "Join firmware and payload", detail: "one UF2" },
  { id: "3", label: "Copy to the board's BOOTSEL drive" },
  { id: "4", label: "Wait for it to restart" },
  { id: "5", label: "Check over USB serial", detail: "verify" },
];

function FlashTab() {
  const dev = useApp((s) => s.developerMode);
  const [board, setBoard] = useState<null | "rp2350" | "rp2040">(null);
  const [scanning, setScanning] = useState(false);
  const [fw, setFw] = useState(PICO_FIRMWARE[0].id);
  const [o, setO] = useState({ gate: "4k", video: "ntsc", lcd32: true, cycle: true, nr: false, dsq: false });
  const [flash, setFlash] = useState(false);
  const [console_, setConsole] = useState<string[]>(["(not connected)"]);

  const scan = async () => {
    setScanning(true);
    await sleep(800);
    setScanning(false);
    setBoard(board === "rp2350" ? "rp2040" : "rp2350");
  };
  const firmware = PICO_FIRMWARE.find((f) => f.id === fw)!;
  const fits = board ? firmware.boards.includes(board) : false;

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1.25fr_1fr]">
      <div className="flex flex-col gap-5">
        <Card>
          <CardHeader>
            <div className="flex-1">
              <CardTitle>Board</CardTitle>
              <CardDescription>Hold BOOTSEL while you plug the board into this computer; it shows up as a small drive.</CardDescription>
            </div>
            <Button variant="secondary" size="sm" onClick={scan} disabled={scanning}>
              {scanning ? <LoaderCircle className="animate-spin" /> : <RefreshCw />} Scan
            </Button>
          </CardHeader>
          <CardContent>
            <div className={cn("flex items-center gap-4 rounded-xl border px-4 py-3.5", board ? "bg-works/[0.06] border-works/30" : "border-dashed bg-background/40")}>
              <Microchip className={cn("size-8", board ? "text-works" : "text-muted-foreground/60")} />
              {board ? (
                <div>
                  <div className="text-[14px] font-semibold">{board === "rp2350" ? "RP2350 board (Pico 2)" : "RP2040 board (Pico)"}</div>
                  <div className="text-[12.5px] text-muted-foreground">BOOTSEL drive {board === "rp2350" ? "RP2350" : "RPI-RP2"} on E:\ (demo)</div>
                </div>
              ) : (
                <div className="text-[13px] text-muted-foreground">No board in BOOTSEL mode found.</div>
              )}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>Firmware</CardTitle>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            {PICO_FIRMWARE.map((f) => (
              <button type="button"
                key={f.id}
                onClick={() => setFw(f.id)}
                className={cn("flex w-full items-start gap-3 rounded-xl border px-4 py-3 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring/50", fw === f.id ? "lantern-glow bg-card" : "hover:bg-accent/50")}
              >
                <Cpu className="mt-0.5 size-5 text-primary" />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2 text-[13.5px] font-medium">
                    {f.label} <StatusBadge status={f.status} />
                    <Badge>{f.boards.includes("rp2040") ? "RP2040 or RP2350" : "RP2350 only"}</Badge>
                  </div>
                  <p className="mt-1 text-[12.5px] text-muted-foreground">{f.detail}</p>
                </div>
              </button>
            ))}
            {dev && (
              <DropZone icon={FileUp} title="Custom UF2" hint="Developer mode: flash any .uf2 file" onPick={async (dropped) => {
                  const f = dropped ?? (await pickFile("Custom UF2", ["uf2"], "custom.uf2"));
                  if (f) toast(`Selected ${baseName(f)} (demo)`);
                }}
              />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>What it applies</CardTitle>
              <CardDescription>Built into the firmware. The board applies these each time you plug the camera in; change them by flashing again.</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <Segmented
              size="lg"
              value={o.gate}
              onValueChange={(v) => setO({ ...o, gate: v })}
              options={[
                { value: "off", label: "Off", note: "stock size" },
                { value: "4k", label: "4K 3:2", note: "3840×2560" },
                { value: "57k", label: "5.7K 3:2", note: "5760×3840" },
              ]}
            />
            <Segmented value={o.video} onValueChange={(v) => setO({ ...o, video: v })} options={[{ value: "ntsc", label: "NTSC 24p" }, { value: "pal", label: "PAL 25p" }]} />
            <div className="divide-y">
              <ToggleRow id="p-lcd" kind="checkbox" label="Rear screen 3:2" checked={o.lcd32} onCheckedChange={(v) => setO({ ...o, lcd32: v })} />
              <ToggleRow id="p-cyc" kind="checkbox" label="C3 preview cycle" checked={o.cycle} onCheckedChange={(v) => setO({ ...o, cycle: v })} />
              <ToggleRow id="p-nr" kind="checkbox" label="Noise reduction off" checked={o.nr} onCheckedChange={(v) => setO({ ...o, nr: v })} />
              <ToggleRow id="p-dsq" kind="checkbox" label="De-Squeeze Display menu" checked={o.dsq} onCheckedChange={(v) => setO({ ...o, dsq: v })} />
            </div>
            <p className="text-[12.5px] text-muted-foreground">For the Alpha 7 IV on firmware 6.02. The board refuses any other camera or firmware.</p>
          </CardContent>
        </Card>

        <Button size="lg" disabled={!fits} onClick={() => setFlash(true)}>
          <Zap /> {board && !fits ? "This firmware needs an RP2350 board" : "Flash the board"}
        </Button>
      </div>

      <div className="flex flex-col gap-5">
        <Card>
          <CardHeader>
            <div className="flex-1">
              <CardTitle>Serial console</CardTitle>
              <CardDescription>The patcher's log over USB, after flashing.</CardDescription>
            </div>
          </CardHeader>
          <CardContent>
            <div className="mb-2 flex gap-1.5">
              {["info", "verify", "log"].map((c) => (
                <Button
                  key={c}
                  size="sm"
                  variant="secondary"
                  onClick={() =>
                    setConsole((l) => [
                      ...l.filter((x) => x !== "(not connected)"),
                      `> ${c}`,
                      c === "info" ? "a7iv_rp2350 fw 0.1 · payload 42 libs · options 4K NTSC lcd32 cycle (demo)" : c === "verify" ? "payload SHA-256 ok · config ok (demo)" : "no runs yet (demo)",
                    ])
                  }
                >
                  <SquareTerminal /> {c}
                </Button>
              ))}
            </div>
            <pre className="selectable h-36 overflow-auto rounded-lg border bg-background/70 px-3 py-2 font-mono text-[11.5px] leading-relaxed text-foreground/80">{console_.join("\n")}</pre>
          </CardContent>
        </Card>

        <div>
          <SectionTitle>What the LED means</SectionTitle>
          <Card>
            <div className="divide-y">
              {PICO_LEDS.map((l, i) => (
                <div key={l.pattern} className="flex items-center gap-3 px-4 py-2.5">
                  <span className="relative flex size-3">
                    <span
                      className={cn("absolute inset-0 rounded-full bg-works", i !== 3 && "animate-pulse")}
                      style={{ animationDuration: ["1.2s", "2.4s", "0.4s", "0s", "0.8s", "0.2s"][i] }}
                    />
                  </span>
                  <span className="w-28 text-[13px] font-medium">{l.pattern}</span>
                  <span className="text-[12.5px] text-muted-foreground">{l.meaning}</span>
                </div>
              ))}
            </div>
          </Card>
        </div>
      </div>

      <ConfirmDialog
        open={flash}
        onOpenChange={setFlash}
        title="Flash this board?"
        description="Once flashed, the board applies these changes by itself to an Alpha 7 IV you plug into it, with no computer and no question asked."
        word="FLASH"
        confirmLabel="Flash the board"
        onConfirm={() => startRun({ title: "Flashing the board", mode: "flash", steps: FLASH_STEPS, waitFor: "Waiting for the board in BOOTSEL mode…" })}
      >
        <Note tone="warn" title="This patcher firmware has not run on a camera yet">
          It is built and checked on a computer. Because of that you are asked to type FLASH.
        </Note>
      </ConfirmDialog>
    </div>
  );
}

type Route = ReturnType<typeof cameraRoute>;

const LAYOUT_STEPS: Record<Layout, (usb: string, route: Route) => { t: string; d: string }[]> = {
  ycable: (usb, route) => [
    { t: "Camera link", d: `${route.chain}. The board is the USB host.` },
    {
      t: "Power bank into the power input",
      d: "Its 5 V goes to the board and the camera together. No soldering. Pick a bank with an always-on or low-current mode, or it may switch off.",
    },
    {
      t: "The right part",
      d:
        usb === "micro-USB"
          ? "An OTG Y-cable with a power input, micro-USB plug on the board side. A hard-drive Y-cable (two USB-A plugs) is the other way round. If the board's LED doesn't start with the bank on, try another."
          : "One that passes the bank's 5 V to both ends and keeps the data lines. Charge-only splitters drop the data. If the board's LED doesn't start with the bank on, try another.",
    },
  ],
  link: (usb, route) => [
    { t: "Camera link", d: `${route.chain}. The board is the USB host.` },
    { t: "5 V into VBUS (pin 40)", d: `VBUS is joined to the ${usb} socket, so this also gives the camera the 5 V a USB host must supply. For a build in one box.` },
    { t: "Ground", d: "Supply negative to GND (pin 38). Every part shares one ground." },
  ],
  battery: () => [
    { t: "No camera link", d: "This powers the board only: the camera needs 5 V on the USB link before it sees a host. Use A or B for patching." },
    { t: "Battery into VSYS (pin 39)", d: "Through a Schottky diode (1N5817, SS14), so a USB cable plugged in at the same time can't charge the battery." },
    { t: "Ground", d: "Battery negative to GND (pin 38)." },
  ],
};

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="space-y-1.5">
      <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">{label}</div>
      {children}
    </div>
  );
}

function WiringTab({
  layout,
  setLayout,
  board,
  setBoard,
  cable,
  setCable,
}: {
  layout: Layout;
  setLayout: (l: Layout) => void;
  board: BoardUsb;
  setBoard: (b: BoardUsb) => void;
  cable: CameraCable;
  setCable: (c: CameraCable) => void;
}) {
  const usb = board === "micro" ? "micro-USB" : "USB-C";
  const route = cameraRoute(layout, board, cable);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Board">
            <Segmented
              size="lg"
              value={board}
              onValueChange={(v) => setBoard(v as BoardUsb)}
              options={[
                { value: "micro", label: "Raspberry Pi Pico 2", note: "micro-USB" },
                { value: "usbc", label: "USB-C RP2350 board", note: "same pin-out as the Pico" },
              ]}
            />
          </Field>
          {board === "usbc" && (
            <Field label="To the camera">
              <Segmented
                size="lg"
                value={cable}
                onValueChange={(v) => setCable(v as CameraCable)}
                options={[
                  { value: "c2c", label: "USB-C to USB-C", note: "no adapter · untested" },
                  { value: "a", label: "Through USB-A", note: "OTG adapter + A-to-C cable" },
                ]}
              />
            </Field>
          )}
          <Field label="Power">
            <Segmented
              size="lg"
              value={layout}
              onValueChange={(v) => setLayout(v as Layout)}
              options={[
                { value: "ycable", label: board === "micro" ? "A · Y-cable" : "A · Splitter", note: "power bank, no wiring" },
                { value: "link", label: "B · Wired 5 V", note: "into VBUS (pin 40)" },
                { value: "battery", label: "C · Board only", note: "battery into VSYS (pin 39)" },
              ]}
            />
          </Field>
        </div>
        <Badge tone="test">Draft: check against your board before wiring</Badge>
      </div>
      <Card className="p-4">
        <PicoDiagram layout={layout} board={board} cable={cable} />
      </Card>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {LAYOUT_STEPS[layout](usb, route).map((s, i) => (
          <Card key={s.t} className="p-4">
            <div className="mb-1 flex items-center gap-2">
              <span className="flex size-6 items-center justify-center rounded-full bg-primary/15 text-[12px] font-semibold text-primary">{i + 1}</span>
              <span className="text-[13.5px] font-medium">{s.t}</span>
            </div>
            <p className="text-[12.5px] leading-relaxed text-muted-foreground">{s.d}</p>
          </Card>
        ))}
      </div>
      <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
        {route.c2c ? (
          <Note tone="warn" title="USB-C to USB-C: not tried on a camera yet">
            The board supplies the 5 V and the data either way. What may be missing is the “host here” signal: the camera can wait for a pull-up on the
            cable's CC line (56 kΩ to 5 V) before it connects. Most RP2350 USB-C boards are wired as a device (5.1 kΩ to ground) and don't give it. If the
            camera doesn't connect, use “Through USB-A”: an A-to-C cable always carries that pull-up.
          </Note>
        ) : (
          <Note tone="info" title="Why the USB-A to USB-C cable">
            It carries the pull-up on the CC line (56 kΩ to 5 V) that tells the camera a host is there, so this route doesn't depend on how the board's own
            socket is wired.
          </Note>
        )}
        <Note tone="info" title={board === "micro" ? "Other boards" : "Check the pin-out"}>
          {board === "micro"
            ? "Many RP2350 boards have USB-C instead of micro-USB. Those with the Pico's pin-out wire the same way and can use a USB-C cable to the camera; pick “USB-C RP2350 board” above."
            : "This drawing is the Pico's 40-pin layout. Boards with the same layout match it; smaller boards put VBUS, VSYS and GND elsewhere, so follow their own pin-out."}
        </Note>
      </div>
    </div>
  );
}

const POWER_CARDS = [
  {
    icon: Cable,
    title: "A · Y-cable or splitter: a power bank, no wiring",
    text: "The easiest. An OTG Y-cable (micro-USB) or a USB-C splitter with a power input carries the bank's 5 V to the board and to the camera, and the data between them. Nothing to solder.",
  },
  {
    icon: BatteryCharging,
    title: "B · Wired 5 V into VBUS (pin 40)",
    text: "The same 5 V, wired to the board instead of through a cable: for a patcher built into one box. Use a power bank lead, or a battery with a 5 V boost board.",
  },
  {
    icon: Battery,
    title: "C · Board only: 1.8–5.5 V into VSYS (pin 39)",
    text: "The board's own regulator takes 1.8 to 5.5 V. Fit a Schottky diode (1N5817, SS14) from battery + to VSYS. Nothing reaches the camera this way, so it can't patch on its own.",
  },
];

function PowerTab() {
  return (
    <div className="space-y-5">
      <Note tone="info" title="Can the camera power the board over USB-C?">
        No. The board is the USB host, and a USB host supplies the 5 V on VBUS; the camera only takes power on that port. So the board needs its own 5 V supply,
        and the simplest is a power bank through a Y-cable or USB-C splitter.
      </Note>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {POWER_CARDS.map((c) => (
          <Card key={c.title} className="p-5">
            <div className="mb-2 flex items-center gap-2">
              <c.icon className="size-5 shrink-0 text-primary" />
              <span className="text-[14px] font-semibold">{c.title}</span>
            </div>
            <p className="text-[12.5px] leading-relaxed text-muted-foreground">{c.text}</p>
          </Card>
        ))}
      </div>

      <Card className="overflow-hidden">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b bg-muted/40 text-left text-[11.5px] uppercase tracking-wider text-muted-foreground">
              <th className="px-4 py-2.5 font-medium">Source</th>
              <th className="px-4 py-2.5 font-medium">Volts</th>
              <th className="px-4 py-2.5 font-medium">A / B · 5 V for the camera link</th>
              <th className="px-4 py-2.5 font-medium">C · on VSYS</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {POWER_SOURCES.map((p) => (
              <tr key={p.source} className="hover:bg-accent/30">
                <td className="px-4 py-2.5 font-medium">{p.source}</td>
                <td className="px-4 py-2.5 font-mono text-[12px] text-muted-foreground">{p.volts}</td>
                <td className="px-4 py-2.5 text-foreground/85">{p.link}</td>
                <td className="px-4 py-2.5">
                  {p.vsys === "na" ? (
                    <span className="text-muted-foreground">{p.vsysNote}</span>
                  ) : (
                    <Badge tone={p.vsys === "yes" ? "works" : p.vsys === "caution" ? "test" : "unknown"}>{p.vsysNote}</Badge>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
        <Note tone="warn">Set the camera's USB Power Supply to Off, or it tries to charge from your bank.</Note>
        <Note tone="warn">Never feed more than 5.5 V into VSYS. Fresh 4× NiMH cells straight off the charger can read 5.6 V.</Note>
        <Note tone="info">Some power banks switch off when the current is low. Pick one with an always-on or low-current mode.</Note>
        <Note tone="info">The camera's own battery stays in the camera; the board's supply is separate.</Note>
      </div>
    </div>
  );
}

export function PicoPage() {
  const { params } = useRoute();
  const wanted = params.get("tab");
  const [tab, setTab] = useState(wanted ?? "flash");
  // A jump from the command palette lands on its tab even when this screen is already open.
  useEffect(() => {
    if (wanted) setTab(wanted);
  }, [wanted]);
  const [layout, setLayout] = useState<Layout>("ycable");
  const [board, setBoard] = useState<BoardUsb>("micro");
  const [cable, setCable] = useState<CameraCable>("c2c");

  return (
    <>
      <PageHeader
        icon={Cpu}
        title="Pico patcher"
        description="A Raspberry Pi Pico 2, or another RP2350 board, that applies your RAM patches by itself with no computer: plug the camera in and it does the rest. Flash it here, then connect and power it."
      />
      <DemoBanner page="pico" />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList className="mb-5">
          <TabsTrigger value="flash">
            <Zap /> Flash
          </TabsTrigger>
          <TabsTrigger value="wiring">
            <Cable /> Wiring
          </TabsTrigger>
          <TabsTrigger value="power">
            <Battery /> Power
          </TabsTrigger>
        </TabsList>
        <TabsContent value="flash">
          <FlashTab />
        </TabsContent>
        <TabsContent value="wiring">
          <WiringTab layout={layout} setLayout={setLayout} board={board} setBoard={setBoard} cable={cable} setCable={setCable} />
        </TabsContent>
        <TabsContent value="power">
          <PowerTab />
        </TabsContent>
      </Tabs>
    </>
  );
}
