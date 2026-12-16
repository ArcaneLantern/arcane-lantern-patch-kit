// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import React from "react";
import ReactDOM from "react-dom/client";
import "@fontsource-variable/inter";
import "@fontsource/jetbrains-mono/400.css";
import "@fontsource/jetbrains-mono/500.css";
import "./styles/globals.css";
import { ErrorBoundary } from "./components/shell/ErrorBoundary";
import { BODIES } from "./lib/bodies";
import { setHome } from "./lib/router";
import { useApp } from "./store/app";

// An empty address opens on the screen the user chose (Settings > Open on); Start for a new user.
setHome(useApp.getState().openOn);

/** Without the catalogue's list of cameras the app has nothing to show: it says how to make the list. */
function NoCameraList() {
  return (
    <div className="mx-auto mt-24 max-w-lg rounded-lg border bg-card p-6 text-[13px] leading-relaxed">
      <div className="mb-2 text-[15px] font-semibold">The list of cameras is not made yet</div>
      It is made from the catalogue. In apps/desktop run <span className="font-mono">npm run catalogue</span> (it needs Python 3.11 or later), then
      reload.
    </div>
  );
}

// The Setup edition (src/lib/edition.ts) loads its one screen and nothing of the full app: Vite writes the edition in at
// build time, so the other import is never built into it.
const Root = React.lazy(() =>
  import.meta.env.VITE_EDITION === "setup" ? import("./SetupApp").then((m) => ({ default: m.SetupApp })) : import("./App").then((m) => ({ default: m.App })),
);

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <ErrorBoundary where="app">
      {BODIES.length ? (
        <React.Suspense fallback={null}>
          <Root />
        </React.Suspense>
      ) : (
        <NoCameraList />
      )}
    </ErrorBoundary>
  </React.StrictMode>,
);
