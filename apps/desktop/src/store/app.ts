// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { AppInfo } from "@/lib/api";
import { BODIES } from "@/lib/bodies";
import type { FindOutcome, IdentityOutcome } from "@/lib/usb";
import type { Connection } from "@/stubs/types";
import { DEFAULT_SELECTION, type PatchSelection } from "@/stubs/patches";
import type { DemoOutcome } from "@/stubs/runs";

export type Theme = "system" | "dark" | "light";

/** The screen an empty address opens on. */
export type OpenOn = "start" | "camera" | "patches";

/** What was applied last, so the next power-on is one click. */
export interface LastApplied {
  bodyId: string;
  firmware: string;
  /** The preset it came from, or null for the user's own choices on the RAM patches screen. */
  presetId: string | null;
  label: string;
  selection: PatchSelection;
  at: string;
}

interface AppState {
  theme: Theme;
  developerMode: boolean;
  sidebarCollapsed: boolean;
  bodyId: string;
  firmware: string;
  /** The person has found or picked their camera. Until then Start asks, instead of assuming the first body. */
  cameraKnown: boolean;
  /** How the app knows the model and firmware: the camera answered both ("read"), or the person picked them. */
  cameraFrom: "read" | "picked";
  connection: Connection;
  paletteOpen: boolean;
  appInfo: AppInfo | null;
  patches: PatchSelection;
  autoCheck: boolean;
  /** False until the first-run welcome has been answered. */
  welcomed: boolean;
  openOn: OpenOn;
  /** Whether the sidebar's "More tools" group is open. */
  moreTools: boolean;
  lastApplied: LastApplied | null;
  /** The last look for the camera on USB, in the desktop app (lib/usb.ts). Not kept between starts. */
  lastFind: FindOutcome | null;
  /** The last answer the camera gave about itself (lib/usb.ts readCamera). Not kept between starts. */
  lastIdentity: IdentityOutcome | null;
  /** Developer mode only: how demo runs end, so the failure screens can be seen. */
  demoOutcome: DemoOutcome;
  setTheme: (t: Theme) => void;
  setDeveloperMode: (v: boolean) => void;
  toggleSidebar: () => void;
  setBody: (bodyId: string, firmware: string, from?: "read" | "picked") => void;
  setCameraKnown: (v: boolean) => void;
  setConnection: (c: Connection) => void;
  setPaletteOpen: (v: boolean) => void;
  setAppInfo: (i: AppInfo) => void;
  setPatches: (p: Partial<PatchSelection>) => void;
  resetPatches: () => void;
  setAutoCheck: (v: boolean) => void;
  setWelcomed: (v: boolean) => void;
  setOpenOn: (v: OpenOn) => void;
  setMoreTools: (v: boolean) => void;
  setLastApplied: (v: LastApplied | null) => void;
  setDemoOutcome: (v: DemoOutcome) => void;
  setLastFind: (v: FindOutcome | null) => void;
  setLastIdentity: (v: IdentityOutcome | null) => void;
}

export const useApp = create<AppState>()(
  persist(
    (set) => ({
      theme: "system",
      developerMode: false,
      sidebarCollapsed: false,
      // The catalogue's first body and its newest firmware, until the person picks or the camera says.
      bodyId: BODIES[0]?.id ?? "",
      firmware: BODIES[0]?.firmware.at(-1) ?? "",
      cameraKnown: false,
      cameraFrom: "picked",
      connection: "none",
      paletteOpen: false,
      appInfo: null,
      patches: DEFAULT_SELECTION,
      autoCheck: true,
      welcomed: false,
      openOn: "start",
      moreTools: false,
      lastApplied: null,
      demoOutcome: "ok",
      lastFind: null,
      lastIdentity: null,
      setTheme: (theme) => set({ theme }),
      // Leaving developer mode also ends its demo switches.
      setDeveloperMode: (developerMode) => set(developerMode ? { developerMode } : { developerMode, demoOutcome: "ok" }),
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      // Picking a camera is knowing it. Only an answer from the camera itself makes it "read".
      setBody: (bodyId, firmware, from = "picked") => set({ bodyId, firmware, cameraKnown: true, cameraFrom: from }),
      setCameraKnown: (cameraKnown) => set({ cameraKnown }),
      setConnection: (connection) => set({ connection }),
      setPaletteOpen: (paletteOpen) => set({ paletteOpen }),
      setAppInfo: (appInfo) => set({ appInfo }),
      setPatches: (p) => set((s) => ({ patches: { ...s.patches, ...p } })),
      resetPatches: () => set({ patches: DEFAULT_SELECTION }),
      setAutoCheck: (autoCheck) => set({ autoCheck }),
      setWelcomed: (welcomed) => set({ welcomed }),
      setOpenOn: (openOn) => set({ openOn }),
      setMoreTools: (moreTools) => set({ moreTools }),
      setLastApplied: (lastApplied) => set({ lastApplied }),
      setDemoOutcome: (demoOutcome) => set({ demoOutcome }),
      setLastFind: (lastFind) => set({ lastFind }),
      setLastIdentity: (lastIdentity) => set({ lastIdentity }),
    }),
    {
      name: "alpk.settings",
      // Still 1: the keys added since (welcomed, openOn, moreTools, lastApplied, demoOutcome, cameraKnown, cameraFrom) take their defaults when absent.
      version: 1,
      partialize: (s) => ({
        theme: s.theme,
        developerMode: s.developerMode,
        sidebarCollapsed: s.sidebarCollapsed,
        bodyId: s.bodyId,
        firmware: s.firmware,
        cameraKnown: s.cameraKnown,
        cameraFrom: s.cameraFrom,
        patches: s.patches,
        autoCheck: s.autoCheck,
        welcomed: s.welcomed,
        openOn: s.openOn,
        moreTools: s.moreTools,
        lastApplied: s.lastApplied,
        demoOutcome: s.demoOutcome,
      }),
    },
  ),
);
