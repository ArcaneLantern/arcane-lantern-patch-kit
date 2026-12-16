// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The camera driver on Windows: "Set up the camera driver" when the found camera has Windows' own driver on it,
// "Use the app's driver instead of Zadig's" in developer mode when it has Zadig's, and "Put Windows' drivers back" once
// the app's driver is installed. Each changes the computer, so each asks first, saying what changes, and Windows asks
// again for administrator rights. Only in the desktop app.

import { LoaderCircle, Replace, ShieldCheck, Undo2 } from "lucide-react";
import { useState } from "react";
import { ConfirmDialog } from "@/components/feature/ConfirmDialog";
import { Note } from "@/components/shell/bits";
import { Button } from "@/components/ui/button";
import { changeDriver, inTauri } from "@/lib/api";
import { type DriverKind, type DriverOutcome, driverOutcome, usbId } from "@/lib/usb";
import { cn } from "@/lib/utils";
import { useApp } from "@/store/app";

export function DriverSetup({ className, installed = false, onChanged }: { className?: string; installed?: boolean; onChanged?: () => void }) {
  const { lastFind, developerMode } = useApp();
  const [ask, setAsk] = useState<DriverKind | null>(null);
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<DriverOutcome | null>(null);
  if (!inTauri()) return null;
  const canInstall = lastFind?.problem === "needs-driver" && lastFind.camera?.mode === "msc";
  const canReplace = developerMode && lastFind?.camera?.mode === "msc" && lastFind.camera.access === "zadig";
  if (!canInstall && !canReplace && !installed && !out) return null;
  const camId = lastFind?.camera ? usbId(lastFind.camera) : "its USB id";

  const go = async (kind: DriverKind) => {
    setBusy(true);
    const r = await changeDriver(kind);
    setBusy(false);
    if (!r) return;
    setOut(driverOutcome(kind, r));
    onChanged?.();
  };

  return (
    <div className={cn("space-y-2", className)}>
      <div className="flex flex-wrap items-center gap-2">
        {canInstall && (
          <Button size="sm" onClick={() => setAsk("install")} disabled={busy}>
            {busy ? <LoaderCircle className="animate-spin" /> : <ShieldCheck />}
            {busy ? "Waiting for Windows…" : "Set up the camera driver"}
          </Button>
        )}
        {canReplace && (
          <Button size="sm" variant="secondary" onClick={() => setAsk("replace")} disabled={busy}>
            {busy ? <LoaderCircle className="animate-spin" /> : <Replace />}
            {busy ? "Waiting for Windows…" : "Use the app's driver instead of Zadig's"}
          </Button>
        )}
        {installed && (
          <Button size="sm" variant="ghost" onClick={() => setAsk("restore")} disabled={busy}>
            {busy ? <LoaderCircle className="animate-spin" /> : <Undo2 />}
            Put Windows' drivers back
          </Button>
        )}
      </div>
      {out && (
        <Note tone={out.ok ? "ok" : "warn"}>
          {out.text}
          {out.report && (
            <details className="mt-1.5">
              <summary className="cursor-pointer text-[12px] text-muted-foreground">What Windows said</summary>
              <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap text-[11.5px]">{out.report}</pre>
            </details>
          )}
        </Note>
      )}

      <ConfirmDialog
        open={ask === "install"}
        onOpenChange={(v) => !v && setAsk(null)}
        title="Set up the camera driver?"
        description="A one-time change to this computer, so the app can reach the camera. Windows asks for your permission next."
        confirmLabel="Set up the driver"
        onConfirm={() => go("install")}
      >
        <ul className="list-disc space-y-1 pl-5 text-[13px] leading-relaxed text-foreground/85">
          <li>Windows' own USB driver (WinUSB) is used for this camera only ({camId}, and its service mode).</li>
          <li>To sign that driver, the app makes a certificate on this computer and deletes its private key at once, so it can sign nothing else.</li>
          <li>While it is set up, the camera's card doesn't show as a drive when you connect it in Mass Storage. Use a card reader for your files, or put Windows' drivers back on the Camera screen.</li>
          <li>Nothing is sent to the camera.</li>
        </ul>
      </ConfirmDialog>

      <ConfirmDialog
        open={ask === "replace"}
        onOpenChange={(v) => !v && setAsk(null)}
        title="Use the app's driver instead of Zadig's?"
        description="Developer mode. A change to this computer, so the app's own driver has the camera. Windows asks for your permission next."
        confirmLabel="Replace Zadig's driver"
        onConfirm={() => go("replace")}
      >
        <ul className="list-disc space-y-1 pl-5 text-[13px] leading-relaxed text-foreground/85">
          <li>Windows' own USB driver (WinUSB) takes this camera ({camId}, and its service mode) from Zadig's driver.</li>
          <li>To sign that driver, the app makes a certificate on this computer and deletes its private key at once, so it can sign nothing else.</li>
          <li>Zadig's driver stays on this computer, but no longer has this camera. Kits that use it can't reach the camera until you put the drivers back, which hands the camera back to Zadig's driver.</li>
          <li>Nothing is sent to the camera.</li>
        </ul>
      </ConfirmDialog>

      <ConfirmDialog
        open={ask === "restore"}
        onOpenChange={(v) => !v && setAsk(null)}
        title="Put Windows' drivers back?"
        description="Removes the app's camera driver and its certificate. Windows asks for your permission next."
        confirmLabel="Put them back"
        onConfirm={() => go("restore")}
      >
        <ul className="list-disc space-y-1 pl-5 text-[13px] leading-relaxed text-foreground/85">
          <li>The camera goes back to the driver it had before: Zadig's, if it is on this computer, otherwise Windows' own (and its card shows as a drive).</li>
          <li>A driver set up with Zadig for a kit isn't removed.</li>
          <li>To apply again later, the app sets its driver up again.</li>
        </ul>
      </ConfirmDialog>
    </div>
  );
}
