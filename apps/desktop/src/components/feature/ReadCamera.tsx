// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// "Read its model and firmware": asks the found camera about itself with read-only queries (lib/usb.ts readCamera),
// and shows what it said. Only in the desktop app, once a camera was found in Mass Storage or PC Remote mode.

import { LoaderCircle, ScanSearch } from "lucide-react";
import { useState } from "react";
import { Note } from "@/components/shell/bits";
import { Button } from "@/components/ui/button";
import { inTauri } from "@/lib/api";
import { cn } from "@/lib/utils";
import { type IdentityOutcome, readCamera } from "@/lib/usb";
import { useApp } from "@/store/app";

/** The camera can be asked: one was found, in a mode the queries use, with a driver the app can reach. */
export function canReadCamera(lastFind: ReturnType<typeof useApp.getState>["lastFind"]): boolean {
  const c = lastFind?.camera;
  return !!c && (c.mode === "ptp" || (c.mode === "msc" && c.access !== "needs-driver"));
}

export function ReadCamera({ className, onRead }: { className?: string; onRead?: (out: IdentityOutcome) => void }) {
  const { lastFind, lastIdentity } = useApp();
  const [reading, setReading] = useState(false);
  if (!inTauri()) return null;
  const can = canReadCamera(lastFind);
  const read = async () => {
    setReading(true);
    const out = await readCamera();
    setReading(false);
    if (out) onRead?.(out);
  };
  if (!can && !lastIdentity) return null;
  return (
    <div className={cn("space-y-2", className)}>
      {can && (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="secondary" onClick={read} disabled={reading}>
            {reading ? <LoaderCircle className="animate-spin" /> : <ScanSearch />}
            {reading ? "Asking…" : "Read its model and firmware"}
          </Button>
          <span className="text-[12px] text-muted-foreground">
            Asks the camera about itself; changes nothing on it.
            {lastFind?.camera?.mode === "msc" ? " In Mass Storage it gives the model only; PC Remote mode gives the firmware too." : ""}
          </span>
        </div>
      )}
      {lastIdentity && <Note tone={lastIdentity.problem ? "warn" : "ok"}>{lastIdentity.text}</Note>}
    </div>
  );
}
