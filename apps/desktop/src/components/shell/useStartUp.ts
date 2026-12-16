// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// What either build does once at its start: ask the core about itself, and offer to report a run that never ended.

import { useEffect } from "react";
import { toast } from "sonner";
import { getAppInfo } from "@/lib/api";
import { dismissRun, reportFromJournal, unfinishedRuns } from "@/lib/journal";
import { useApp } from "@/store/app";
import { madeWith, useReport } from "@/store/report";

export function useStartUp() {
  const setAppInfo = useApp((s) => s.setAppInfo);

  useEffect(() => {
    getAppInfo()
      .then((info) => {
        setAppInfo(info);
        document.documentElement.dataset.platform = info.os;
      })
      .catch(() => {});
  }, [setAppInfo]);

  // A run the app never saw the end of (the camera froze, the app closed): ask once, newest first, whether to report it.
  // Either answer ends the asking for that run; an older one is asked about at a later start.
  useEffect(() => {
    void unfinishedRuns().then(([u]) => {
      if (!u) return;
      toast("A run did not finish last time", {
        id: `unfinished-${u.session}`,
        description: `${u.head.title}, ${u.head.date}${u.head.real ? "" : " (demo run)"}. Tell us what happened, so it can be looked into.`,
        duration: Number.POSITIVE_INFINITY,
        action: {
          label: "Report it",
          onClick: () => {
            useReport.getState().open(reportFromJournal(u, madeWith()));
            void dismissRun(u.session);
          },
        },
        cancel: { label: "No thanks", onClick: () => void dismissRun(u.session) },
      });
    });
  }, []);
}
