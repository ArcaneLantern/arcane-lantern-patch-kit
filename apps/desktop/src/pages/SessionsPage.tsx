// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { useState } from "react";
import { Eye, FileArchive, FolderOpen, MessageSquareText, ScrollText } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/overlays";
import { DemoBanner, PageHeader } from "@/components/shell/bits";
import { baseName, saveText } from "@/lib/api";
import { clean } from "@/lib/report";
import { useReport } from "@/store/report";
import { bodyById } from "@/lib/bodies";
import { DEMO_SESSIONS, type SessionRow } from "@/stubs/library";

const RESULT = {
  ok: { label: "Applied", tone: "works" },
  "dry-run": { label: "Dry run", tone: "emulated" },
  stopped: { label: "Stopped", tone: "test" },
  refused: { label: "Refused", tone: "unknown" },
} as const;

function demoLog(s: SessionRow) {
  return [
    `Session ${s.id} · ${s.when} · ${s.body}`,
    `What: ${s.what}`,
    "Waiting for the camera in Mass Storage …",
    "Found 054C:0DA5. Switching to service mode … 054C:0336",
    s.result === "refused" ? "!! Beyond 5.7K is for a camera set to PAL. Nothing was sent." : "Step 1 of 7: Sensor read-out 3:2 … ok",
    s.result === "stopped" ? "STOPPED at step 4: the camera was unplugged." : s.result === "ok" ? "ALL STEPS ARE IN PLACE (RAM only)." : "",
  ]
    .filter(Boolean)
    .join("\n");
}

/** A report about a past session: its camera, what was chosen, how it ended and its log. Demo sessions say so. */
function reportSession(s: SessionRow) {
  const b = bodyById(s.bodyId);
  const [done, total] = s.steps.split("/").map((n) => Number.parseInt(n, 10) || 0);
  useReport.getState().open({
    kind: s.result === "ok" ? "test" : "problem",
    result: s.result === "ok" ? "works" : undefined,
    note: "",
    camera: { model: b.model, name: b.name, firmware: s.firmware, video: "ask", identity: "picked" },
    choice: s.what,
    route: "usb-kit",
    run: { title: s.what, mode: s.result === "dry-run" ? "dry-run" : "apply", steps: [], outcome: RESULT[s.result].label, code: "", done, total },
    log: demoLog(s).split("\n"),
    demo: true,
  });
}

/** Every session's log in one text file, cleaned the same way as a report. */
async function exportAll() {
  const all = DEMO_SESSIONS.map((s) => `== ${s.when} · ${s.body} · ${s.what} · ${RESULT[s.result].label}\n${demoLog(s)}`).join("\n\n");
  const { text } = clean(all);
  try {
    const p = await saveText("Export logs", "ArcaneLantern-sessions.txt", ["txt", "md"], `${text}\n`);
    if (p) toast("Logs exported", { description: `${baseName(p)}. Serial numbers, MAC addresses and user folders are taken out.` });
  } catch (e) {
    toast.error("Could not export the logs", { description: String(e) });
  }
}

export function SessionsPage() {
  const [view, setView] = useState<SessionRow | null>(null);
  return (
    <>
      <PageHeader
        icon={ScrollText}
        title="Sessions"
        description="Every run keeps its full log: what was chosen, every step, and what the camera answered. Export them to share when something goes wrong."
        actions={
          <>
            <Button variant="outline" onClick={() => toast("Opens the sessions folder (demo)")}>
              <FolderOpen /> Open folder
            </Button>
            <Button onClick={() => void exportAll()}>
              <FileArchive /> Export all logs
            </Button>
          </>
        }
      />
      <DemoBanner page="sessions" />
      <Card className="overflow-hidden">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b bg-muted/40 text-left text-[11.5px] uppercase tracking-wider text-muted-foreground">
              <th className="px-4 py-2.5 font-medium">When</th>
              <th className="px-4 py-2.5 font-medium">Camera</th>
              <th className="px-4 py-2.5 font-medium">What</th>
              <th className="px-4 py-2.5 font-medium">Steps</th>
              <th className="px-4 py-2.5 font-medium">Result</th>
              <th className="px-4 py-2.5" />
            </tr>
          </thead>
          <tbody className="divide-y">
            {DEMO_SESSIONS.map((s) => (
              <tr key={s.id} className="hover:bg-accent/30">
                <td className="px-4 py-3 text-muted-foreground tabular">{s.when}</td>
                <td className="px-4 py-3">{s.body}</td>
                <td className="px-4 py-3 font-medium">{s.what}</td>
                <td className="px-4 py-3 font-mono text-[12px]">{s.steps}</td>
                <td className="px-4 py-3">
                  <Badge tone={RESULT[s.result].tone}>{RESULT[s.result].label}</Badge>
                </td>
                <td className="px-4 py-2 text-right">
                  <Button size="sm" variant="ghost" onClick={() => setView(s)}>
                    <Eye /> Log
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => reportSession(s)}>
                    <MessageSquareText /> Report
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <Dialog open={!!view} onOpenChange={(v) => !v && setView(null)}>
        <DialogContent className="w-[min(720px,calc(100vw-48px))]">
          <DialogHeader>
            <DialogTitle>{view?.what}</DialogTitle>
            <DialogDescription>
              {view?.when} · {view?.body}
            </DialogDescription>
          </DialogHeader>
          <pre className="selectable max-h-[50vh] overflow-auto rounded-lg border bg-background/70 p-3 font-mono text-[12px] leading-relaxed">{view && demoLog(view)}</pre>
        </DialogContent>
      </Dialog>
    </>
  );
}
