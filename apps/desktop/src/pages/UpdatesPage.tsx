// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { useState } from "react";
import { CloudDownload, Download, ExternalLink, FileArchive, LoaderCircle, LogIn, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/controls";
import { Segmented } from "@/components/ui/navigation";
import { DemoBanner, Kv, Note, PageHeader, SectionTitle } from "@/components/shell/bits";
import { DropZone } from "@/components/feature/bits";
import { baseName, openExternal, pickFile } from "@/lib/api";
import { sleep } from "@/lib/utils";
import { REPO_URL, VERSION } from "@/build";
import { CATALOGUE, UPDATE_CHANGES } from "@/stubs/library";

export function UpdatesPage() {
  const [channel, setChannel] = useState<string>(CATALOGUE.channel);
  const [state, setState] = useState<"idle" | "checking" | "found" | "installing" | "current">("idle");

  const check = async () => {
    setState("checking");
    await sleep(1000);
    setState(channel === "testing" ? "found" : "current");
  };

  return (
    <>
      <PageHeader
        icon={CloudDownload}
        title="Updates"
        description="Patches, camera data and menus come from the catalogue, which updates without a new app. The app itself updates separately."
        actions={
          <Button onClick={check} disabled={state === "checking" || state === "installing"}>
            {state === "checking" ? <LoaderCircle className="animate-spin" /> : <RefreshCw />} Check now
          </Button>
        }
      />
      <DemoBanner page="updates" />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1.3fr_1fr]">
        <div className="flex flex-col gap-5">
          <Card>
            <CardHeader>
              <div className="flex-1">
                <CardTitle>Catalogue</CardTitle>
                <CardDescription>
                  {CATALOGUE.bodies} bodies · {CATALOGUE.features} feature families
                </CardDescription>
              </div>
              <Badge tone="test">Unsigned (development)</Badge>
            </CardHeader>
            <CardContent>
              <Kv k="Installed" v={CATALOGUE.version} mono />
              <Separator />
              <Kv
                k="Source"
                v={
                  <button type="button" onClick={() => openExternal(REPO_URL)} className="inline-flex items-center gap-1 text-primary hover:underline">
                    {CATALOGUE.source} <ExternalLink className="size-3.5" />
                  </button>
                }
              />
              <Separator />
              <Kv k="Last checked" v={CATALOGUE.checked} />
              <div className="mt-4 space-y-1.5">
                <div className="text-[12.5px] font-medium text-muted-foreground">Channel</div>
                <Segmented
                  size="lg"
                  value={channel}
                  onValueChange={(v) => (setChannel(v), setState("idle"))}
                  options={[
                    { value: "stable", label: "Stable", note: "what has worked on cameras" },
                    { value: "testing", label: "Testing", note: "built, not yet run (Test)" },
                  ]}
                />
              </div>
              {state === "current" && (
                <Note tone="ok" className="mt-4">
                  You have the newest {channel} catalogue.
                </Note>
              )}
            </CardContent>
          </Card>

          {(state === "found" || state === "installing") && (
            <Card className="animate-in fade-in-0">
              <CardHeader>
                <div className="flex-1">
                  <CardTitle>2026.12.07-1 is available</CardTitle>
                  <CardDescription>Testing channel · 214 KB</CardDescription>
                </div>
                <Button
                  disabled={state === "installing"}
                  onClick={async () => {
                    setState("installing");
                    await sleep(1200);
                    setState("current");
                    toast.success("Catalogue updated (demo)");
                  }}
                >
                  {state === "installing" ? <LoaderCircle className="animate-spin" /> : <Download />} Install
                </Button>
              </CardHeader>
              <CardContent>
                <ul className="space-y-1.5">
                  {UPDATE_CHANGES.map((c) => (
                    <li key={c.text} className="flex items-center gap-2.5 text-[13px]">
                      <Badge tone={c.tag === "New" ? "primary" : c.tag === "Fixed" ? "works" : "neutral"} className="w-16 justify-center">
                        {c.tag}
                      </Badge>
                      {c.text}
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          )}

          <Note tone="warn" title="Release signatures are not set up yet">
            Once the Arcane Lantern release key is issued, the app installs only catalogues signed with it, and shows anything else as untrusted.
          </Note>
        </div>

        <div className="flex flex-col gap-5">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>GitHub access</CardTitle>
                <CardDescription>The repository is private for now: sign in with an account that can see it.</CardDescription>
              </div>
            </CardHeader>
            <CardContent>
              <Button variant="secondary" onClick={() => toast("Not built yet", { description: "GitHub sign-in comes with the real update service." })}>
                <LogIn /> Sign in with GitHub
              </Button>
            </CardContent>
          </Card>

          <div>
            <SectionTitle>Offline</SectionTitle>
            <DropZone
              icon={FileArchive}
              title="Import a catalogue file"
              hint="For computers without internet: a catalogue saved from another machine."
              onPick={async (dropped) => {
                const f = dropped ?? (await pickFile("Catalogue file", ["alcat", "zip"], "catalogue-2026.12.06-1.alcat"));
                if (f) toast(`Read ${baseName(f)} (demo)`);
              }}
            />
          </div>

          <Card className="p-4">
            <div className="text-[13.5px] font-medium">App {VERSION}</div>
            <p className="mt-1 text-[12.5px] text-muted-foreground">
              App updates will come from GitHub Releases. On Android the catalogue is bundled with the app, so new patches there may need an app update.
            </p>
          </Card>
        </div>
      </div>
    </>
  );
}
