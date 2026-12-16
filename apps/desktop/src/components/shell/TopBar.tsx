// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { Check, CloudDownload, Monitor, Moon, Search, Sun, Usb } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Kbd } from "@/components/ui/controls";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "@/components/ui/overlays";
import { navigate } from "@/lib/router";
import { cn } from "@/lib/utils";
import { useApp, type Theme } from "@/store/app";
import { bodyById } from "@/lib/bodies";
import { CATALOGUE } from "@/stubs/library";

const CONNECTION = {
  none: { label: "Not connected", dot: "bg-muted-foreground/50" },
  msc: { label: "Mass Storage", dot: "bg-warn shadow-[0_0_8px_var(--warn)]" },
  service: { label: "Service mode", dot: "bg-works shadow-[0_0_8px_var(--works)]" },
} as const;

function CameraChip() {
  const bodyId = useApp((s) => s.bodyId);
  const firmware = useApp((s) => s.firmware);
  const connection = useApp((s) => s.connection);
  // Before the person has found or picked a camera, don't name one (Start asks first).
  const known = useApp((s) => s.cameraKnown || !!s.lastApplied);
  const body = bodyById(bodyId);
  const c = CONNECTION[connection];
  return (
    <button type="button"
      onClick={() => navigate("camera")}
      className="flex h-9 shrink-0 items-center gap-2.5 rounded-lg border bg-card/70 pr-3 pl-2.5 text-[13px] whitespace-nowrap outline-none transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring/50"
    >
      <Usb className="size-4 text-muted-foreground" />
      {known ? (
        <>
          <span className="font-medium">{body.name}</span>
          <span className="text-muted-foreground tabular">{firmware}</span>
        </>
      ) : (
        <span className="font-medium text-muted-foreground">No camera chosen</span>
      )}
      <span className="mx-0.5 h-4 w-px bg-border" />
      <span className={cn("size-2 rounded-full", c.dot)} />
      <span className="text-muted-foreground">{c.label}</span>
    </button>
  );
}

const THEMES: { value: Theme; label: string; icon: typeof Sun }[] = [
  { value: "system", label: "System", icon: Monitor },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "light", label: "Light", icon: Sun },
];

export function ThemeMenu() {
  const theme = useApp((s) => s.theme);
  const setTheme = useApp((s) => s.setTheme);
  const Current = THEMES.find((t) => t.value === theme)?.icon ?? Monitor;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon-sm" aria-label="Theme">
          <Current />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="min-w-40">
        <DropdownMenuLabel>Theme</DropdownMenuLabel>
        {THEMES.map((t) => (
          <DropdownMenuItem key={t.value} onSelect={() => setTheme(t.value)}>
            <t.icon />
            {t.label}
            {theme === t.value && <Check className="ml-auto !text-primary" />}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function TopBar() {
  const setPaletteOpen = useApp((s) => s.setPaletteOpen);
  const mac = navigator.userAgent.includes("Mac");
  return (
    <div data-tauri-drag-region className="flex h-[60px] shrink-0 items-center gap-2.5 border-b bg-background/70 px-5 backdrop-blur">
      <CameraChip />
      <div data-tauri-drag-region className="h-full flex-1" />
      <button type="button"
        onClick={() => navigate("updates")}
        title={`Catalogue ${CATALOGUE.version}`}
        className="hidden h-9 shrink-0 items-center gap-2 rounded-lg px-2.5 text-[12.5px] whitespace-nowrap text-muted-foreground outline-none hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50 lg:flex"
      >
        <CloudDownload className="size-4" />
        <span className="hidden xl:inline">Catalogue</span> <span className="font-mono text-[11.5px] text-foreground/80">{CATALOGUE.version}</span>
      </button>
      <Button variant="outline" size="sm" onClick={() => setPaletteOpen(true)} className="w-48 shrink-0 justify-start text-muted-foreground xl:w-64">
        <Search />
        <span className="min-w-0 flex-1 truncate text-left">
          Search<span className="hidden xl:inline"> or jump to</span>…
        </span>
        <Kbd>{mac ? "⌘" : "Ctrl"}</Kbd>
        <Kbd>K</Kbd>
      </Button>
      <ThemeMenu />
    </div>
  );
}
