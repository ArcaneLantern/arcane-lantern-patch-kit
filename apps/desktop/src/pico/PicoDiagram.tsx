// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Pico 2 pin-out (the same 40 pins on the Pico, the Pico 2 and USB-C boards that copy its layout), top view, USB at
// the top, with the patcher's wiring. Three layouts:
//   ycable  : a power bank into an OTG Y-cable; 5 V reaches the board and the camera through the cable, no wiring.
//   link    : 5 V wired into VBUS (pin 40); it reaches the camera through the board's USB socket.
//   battery : a battery into VSYS (pin 39) through a Schottky diode; the board only, no 5 V for the camera.

import { cn } from "@/lib/utils";

const LEFT = ["GP0", "GP1", "GND", "GP2", "GP3", "GP4", "GP5", "GND", "GP6", "GP7", "GP8", "GP9", "GND", "GP10", "GP11", "GP12", "GP13", "GND", "GP14", "GP15"];
const RIGHT = ["VBUS", "VSYS", "GND", "3V3_EN", "3V3(OUT)", "ADC_VREF", "GP28", "AGND", "GP27", "GP26", "RUN", "GP22", "GND", "GP21", "GP20", "GP19", "GP18", "GND", "GP17", "GP16"];

const BX = 360; // board left
const BW = 180;
const BY = 92;
const CX = BX + BW / 2; // board centre line (USB socket)
const PITCH = 21;
const pinY = (i: number) => BY + 26 + i * PITCH;
const LX = BX + 14;
const RX = BX + BW - 14;
// Pin labels sit outside the board. A wired pin's label gets a coloured tag, and its wire ends at the tag's outer edge,
// so no wire runs through text.
const labelW = (name: string) => name.length * 6.7 + 12;
const leftEnd = (name: string) => BX - 4 - labelW(name);
const rightEnd = (name: string) => BX + BW + 4 + labelW(name);

// Right-hand boxes (camera, supply) share one column.
const COL_X = 690;
const COL_W = 196;
const COL_MID = COL_X + COL_W / 2;

export type Layout = "ycable" | "link" | "battery";
export type BoardUsb = "micro" | "usbc";
/** How a USB-C board reaches the camera: one USB-C to USB-C cable, or through USB-A (an A-to-C cable). Micro-USB boards always go through USB-A. */
export type CameraCable = "c2c" | "a";

/** The parts between the board's socket and the camera, shared by the drawing and the step cards. */
export function cameraRoute(layout: Layout, board: BoardUsb, cable: CameraCable) {
  const c2c = board === "usbc" && cable === "c2c";
  const power = layout === "ycable";
  // [label in the drawing, name in the step text]; null = no part between socket and cable
  const part: [string, string] | null =
    board === "micro"
      ? power
        ? ["OTG Y-cable with power", "OTG Y-cable with a power input"]
        : ["OTG adapter to USB-A", "OTG adapter"]
      : c2c
        ? power
          ? ["USB-C splitter, power in", "USB-C splitter with a power input"]
          : null
        : power
          ? ["OTG adapter, power in", "USB-C OTG adapter with a power input"]
          : ["USB-C OTG adapter", "USB-C OTG adapter"];
  const cableLabel = c2c ? "USB-C to USB-C cable" : "USB-A to USB-C cable";
  const usb = board === "micro" ? "micro-USB" : "USB-C";
  const chain = [`Board ${usb}`, part?.[1], c2c && part ? "USB-C cable" : cableLabel, "camera"].filter(Boolean).join(" → ");
  return { c2c, hub: part?.[0] ?? null, cableLabel, chain };
}

const TAG: Record<string, string> = {
  power: "fill-[#ef4444]/15 stroke-[#ef4444]",
  gnd: "fill-foreground/10 stroke-foreground/60",
  uart: "fill-emulated/15 stroke-emulated",
};

const RED = "stroke-[#ef4444]";

export function PicoDiagram({ layout, board, cable, className }: { layout: Layout; board: BoardUsb; cable: CameraCable; className?: string }) {
  const hiL: Record<number, string> = { 0: "uart", 1: "uart", 2: "gnd" };
  const hiR: Record<number, string> = layout === "link" ? { 0: "power", 2: "gnd" } : layout === "battery" ? { 1: "power", 2: "gnd" } : {};
  const pinColor = (k?: string) => (k === "power" ? "fill-[#ef4444]" : k === "gnd" ? "fill-foreground" : k === "uart" ? "fill-emulated" : "fill-[#d4b26a]");
  const usbName = board === "micro" ? "micro-USB" : "USB-C";
  const { c2c, hub, cableLabel } = cameraRoute(layout, board, cable);
  const cableFrom = hub ? CX + 78 : CX; // where the camera cable starts: the hub's right side, or the socket itself
  const noLink = layout === "battery";

  return (
    <svg viewBox="0 0 900 560" className={cn("w-full", className)} role="img" aria-label="Pico wiring diagram">
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 z" className="fill-muted-foreground" />
        </marker>
      </defs>

      {/* Board */}
      <rect x={BX} y={BY} width={BW} height={PITCH * 20 + 30} rx="10" className="fill-[#14532d] stroke-[#22c55e]/40" strokeWidth="1.5" />
      {board === "micro" ? (
        <rect x={CX - 20} y={BY - 12} width="40" height="20" rx="3" className="fill-[#9ca3af] stroke-[#6b7280]" />
      ) : (
        <rect x={CX - 18} y={BY - 10} width="36" height="16" rx="8" className="fill-[#9ca3af] stroke-[#6b7280]" />
      )}
      <text x={CX + 28} y={BY - 3} className="fill-muted-foreground text-[11px]">
        {usbName}
      </text>
      <rect x={BX + 62} y={BY + 40} width="22" height="14" rx="3" className="fill-[#e5e7eb]" />
      <text x={BX + 73} y={BY + 68} textAnchor="middle" className="fill-[#d1fae5] text-[8.5px]">BOOTSEL</text>
      <rect x={BX + 58} y={BY + 170} width="64" height="64" rx="4" className="fill-[#111827] stroke-[#374151]" />
      <text x={CX} y={BY + 207} textAnchor="middle" className="fill-[#9ca3af] text-[10px] font-mono">RP2350</text>
      <text x={CX} y={BY + PITCH * 20 + 20} textAnchor="middle" className="fill-[#d1fae5]/80 text-[11px] font-semibold tracking-widest">
        {board === "micro" ? "PICO 2" : "RP2350 BOARD"}
      </text>

      {LEFT.map((name, i) => (
        <g key={`l${i}`}>
          <circle cx={LX} cy={pinY(i)} r="5.5" className={pinColor(hiL[i])} />
          <text x={LX + 12} y={pinY(i) + 3.5} className="fill-[#d1fae5]/75 text-[9px] font-mono">{i + 1}</text>
          {hiL[i] && <rect x={leftEnd(name)} y={pinY(i) - 8.5} width={labelW(name)} height="17" rx="4" className={TAG[hiL[i]]} strokeWidth="1.25" />}
          <text x={BX - 10} y={pinY(i) + 4} textAnchor="end" className={cn("text-[11px] font-mono", hiL[i] ? "fill-foreground font-semibold" : "fill-muted-foreground")}>
            {name}
          </text>
        </g>
      ))}
      {RIGHT.map((name, i) => (
        <g key={`r${i}`}>
          <circle cx={RX} cy={pinY(i)} r="5.5" className={pinColor(hiR[i])} />
          <text x={RX - 12} y={pinY(i) + 3.5} textAnchor="end" className="fill-[#d1fae5]/75 text-[9px] font-mono">{40 - i}</text>
          {hiR[i] && <rect x={BX + BW + 4} y={pinY(i) - 8.5} width={labelW(name)} height="17" rx="4" className={TAG[hiR[i]]} strokeWidth="1.25" />}
          <text x={BX + BW + 10} y={pinY(i) + 4} className={cn("text-[11px] font-mono", hiR[i] ? "fill-foreground font-semibold" : "fill-muted-foreground")}>
            {name}
          </text>
        </g>
      ))}

      {/* Camera link: board USB → (OTG adapter, Y-cable or splitter) → cable → camera */}
      {hub ? (
        <>
          <path d={`M${CX} ${BY - 12} V56`} className="fill-none stroke-muted-foreground" strokeWidth="3" />
          <rect x={CX - 78} y="24" width="156" height="32" rx="6" className={cn("fill-card", layout === "ycable" ? "stroke-[#ef4444]/60" : "stroke-border")} strokeWidth="1.25" />
          <text x={CX} y="44" textAnchor="middle" className="fill-foreground text-[11px] font-medium">
            {hub}
          </text>
        </>
      ) : (
        <path d={`M${CX} ${BY - 12} V41.5`} className="fill-none stroke-muted-foreground" strokeWidth="3" />
      )}
      <path
        d={`M${cableFrom} 40 H${COL_X - 2}`}
        className="fill-none stroke-muted-foreground"
        strokeWidth="3"
        strokeDasharray={noLink ? "6 5" : undefined}
        markerEnd="url(#arrow)"
      />
      <text x={(cableFrom + COL_X) / 2} y="32" textAnchor="middle" className="fill-muted-foreground text-[10.5px]">
        {cableLabel}
      </text>
      <text
        x={(cableFrom + COL_X) / 2}
        y="58"
        textAnchor="middle"
        className={cn("text-[10.5px]", noLink ? "fill-[#ef4444] font-medium" : c2c ? "fill-test font-medium" : "fill-muted-foreground")}
      >
        {noLink ? "no 5 V for the camera" : c2c ? "untested: see the note" : "the board is the host"}
      </text>
      <rect x={COL_X} y="8" width={COL_W} height="66" rx="10" className="fill-card stroke-primary/60" strokeWidth="1.5" />
      <text x={COL_MID} y="30" textAnchor="middle" className="fill-foreground text-[12.5px] font-semibold">Camera USB-C</text>
      <text x={COL_MID} y="48" textAnchor="middle" className="fill-muted-foreground text-[10.5px]">USB Connection: Mass Storage</text>
      <text x={COL_MID} y="63" textAnchor="middle" className="fill-muted-foreground text-[10.5px]">USB Power Supply: Off</text>

      {/* Power */}
      {layout === "ycable" && (
        <g>
          <rect x="150" y="14" width="150" height="52" rx="10" className="fill-card stroke-[#ef4444]/60" strokeWidth="1.5" />
          <text x="225" y="36" textAnchor="middle" className="fill-foreground text-[12.5px] font-semibold">USB power bank</text>
          <text x="225" y="54" textAnchor="middle" className="fill-muted-foreground text-[10.5px]">always-on mode</text>
          <path d={`M300 40 H${CX - 80}`} className={cn("fill-none", RED)} strokeWidth="3" markerEnd="url(#arrow)" />
          <text x={(300 + CX - 80) / 2} y="33" textAnchor="middle" className="fill-[#ef4444] text-[10.5px] font-semibold">5 V</text>
        </g>
      )}
      {layout === "link" && (
        <g>
          <rect x={COL_X} y="100" width={COL_W} height="64" rx="10" className="fill-card stroke-[#ef4444]/60" strokeWidth="1.5" />
          <text x={COL_MID} y="123" textAnchor="middle" className="fill-foreground text-[12.5px] font-semibold">5 V source</text>
          <text x={COL_MID} y="141" textAnchor="middle" className="fill-muted-foreground text-[10.5px]">power bank, or battery +</text>
          <text x={COL_MID} y="155" textAnchor="middle" className="fill-muted-foreground text-[10.5px]">5 V boost board</text>
          <path d={`M${COL_X} ${pinY(0)} H${rightEnd("VBUS")}`} className={cn("fill-none", RED)} strokeWidth="3" />
          <path d={`M${COL_X} 148 H660 V${pinY(2)} H${rightEnd("GND")}`} className="fill-none stroke-foreground/70" strokeWidth="3" />
          <text x="636" y={pinY(0) - 6} className="fill-[#ef4444] text-[11px] font-semibold">+5 V</text>
          <text x="666" y="176" className="fill-foreground/70 text-[11px] font-semibold">GND</text>
        </g>
      )}
      {layout === "battery" && (
        <g>
          <rect x={COL_X} y="150" width={COL_W} height="64" rx="10" className="fill-card stroke-[#ef4444]/60" strokeWidth="1.5" />
          <text x={COL_MID} y="174" textAnchor="middle" className="fill-foreground text-[12.5px] font-semibold">Battery</text>
          <text x={COL_MID} y="192" textAnchor="middle" className="fill-muted-foreground text-[10.5px]">1.8–5.5 V · e.g. 2× AA, 1× 18650</text>
          {/* + runs up the outer track to VSYS, GND along the inner track to pin 38: the two never cross. */}
          <path d={`M${COL_X} 170 H672 V${pinY(1)} H652 M624 ${pinY(1)} H${rightEnd("VSYS")}`} className={cn("fill-none", RED)} strokeWidth="3" />
          {/* Schottky diode: anode on the battery side, bar (cathode) towards VSYS */}
          <path d={`M652 ${pinY(1) - 10} L652 ${pinY(1) + 10} L626 ${pinY(1)} Z`} className="fill-[#ef4444]" />
          <path d={`M624 ${pinY(1) - 11} V${pinY(1) + 11}`} className={RED} strokeWidth="3" />
          <text x="638" y={pinY(1) - 17} textAnchor="middle" className="fill-[#ef4444] text-[10.5px] font-semibold">Schottky (1N5817)</text>
          <text x="678" y="164" className="fill-[#ef4444] text-[11px] font-semibold">+</text>
          <path d={`M${COL_X} 198 H600 V${pinY(2)} H${rightEnd("GND")}`} className="fill-none stroke-foreground/70" strokeWidth="3" />
          <text x="612" y="214" className="fill-foreground/70 text-[11px] font-semibold">GND</text>
        </g>
      )}

      {/* Optional debug UART */}
      <rect x="20" y="104" width="190" height="78" rx="10" className="fill-card stroke-emulated/50" strokeWidth="1.5" strokeDasharray="5 4" />
      <text x="115" y="128" textAnchor="middle" className="fill-foreground text-[12px] font-semibold">USB–serial adapter</text>
      <text x="115" y="146" textAnchor="middle" className="fill-muted-foreground text-[10.5px]">optional log · 3.3 V · 115200</text>
      <text x="115" y="164" textAnchor="middle" className="fill-muted-foreground text-[10.5px]">RX · TX · GND</text>
      <path d={`M210 ${pinY(0)} H${leftEnd("GP0")}`} className="fill-none stroke-emulated" strokeWidth="2.5" />
      <path d={`M210 ${pinY(1)} H${leftEnd("GP1")}`} className="fill-none stroke-emulated" strokeWidth="2.5" />
      <path d={`M210 ${pinY(2) + 30} H250 V${pinY(2)} H${leftEnd("GND")}`} className="fill-none stroke-foreground/60" strokeWidth="2.5" />
      <text x="216" y={pinY(0) - 5} className="fill-emulated text-[10px] font-mono">RX ← GP0 TX</text>
      <text x="216" y={pinY(1) + 14} className="fill-emulated text-[10px] font-mono">TX → GP1 RX</text>

      {/* Legend */}
      <g transform="translate(20 470)">
        {[
          [
            "fill-[#ef4444]",
            layout === "ycable"
              ? `5 V from the bank: through the ${usbName} socket, no wires`
              : layout === "link"
                ? "VBUS (pin 40): 5 V in"
                : "VSYS (pin 39): 1.8–5.5 V in, board only",
          ],
          ["fill-foreground", layout === "ycable" ? "GND (pin 3): only for the optional log" : "GND (pins 3, 38): shared ground"],
          ["fill-emulated", "GP0 TX / GP1 RX: debug log (optional)"],
        ].map(([c, t], i) => (
          <g key={i} transform={`translate(0 ${i * 22})`}>
            <circle cx="6" cy="0" r="5.5" className={c} />
            <text x="20" y="4" className="fill-muted-foreground text-[11.5px]">{t}</text>
          </g>
        ))}
      </g>
    </svg>
  );
}
