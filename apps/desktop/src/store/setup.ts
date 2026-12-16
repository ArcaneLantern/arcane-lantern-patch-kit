// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Where each camera stands in the start-up loader's setup, kept on this computer between starts: one record per body,
// firmware and card key (lib/setup.ts cameraKey; never a serial number), and the features the person picked for a body.
// The core keeps its own record of a try that worked (src-tauri/src/trial.rs), which is what an install is held to.

import { create } from "zustand";
import { persist } from "zustand/middleware";
import { EMPTY_RECORD, type SetupRecord } from "@/lib/setup";

interface SetupState {
  records: Record<string, SetupRecord>;
  /** The features picked for a body and firmware ("MODEL/FIRMWARE"), in the card's order. */
  picked: Record<string, string[]>;
  /** The last folder a card was written to. */
  cardDir: string | null;
  update: (key: string, patch: Partial<SetupRecord>) => void;
  /** Start one camera's setup again (a new try); the core's own record of a try that worked stays. */
  forget: (key: string) => void;
  setPicked: (body: string, features: string[]) => void;
  setCardDir: (dir: string) => void;
}

export const useSetup = create<SetupState>()(
  persist(
    (set) => ({
      records: {},
      picked: {},
      cardDir: null,
      update: (key, patch) => set((s) => ({ records: { ...s.records, [key]: { ...EMPTY_RECORD, ...s.records[key], ...patch } } })),
      forget: (key) =>
        set((s) => {
          const { [key]: _gone, ...rest } = s.records;
          return { records: rest };
        }),
      setPicked: (body, features) => set((s) => ({ picked: { ...s.picked, [body]: features } })),
      setCardDir: (cardDir) => set({ cardDir }),
    }),
    { name: "alpk.setup", version: 1 },
  ),
);
